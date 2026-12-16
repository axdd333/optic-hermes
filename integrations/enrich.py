"""Single hook the runner calls. Keeps the new detectors out of the core files.

Failures in one adapter are swallowed here so a missing optional library cannot
abort an audit. The individual adapters raise on their own bugs when tests call
them directly.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

from .. import ontology as onto

_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def attach_local(graph: Any, harvest: Dict[str, Any]) -> None:
    people = graph.of_type("Person")
    if not people:
        return
    findings: List[Any] = []
    samples: List[Dict[str, str]] = []
    try:
        from .documents import metadata_findings

        findings.extend(metadata_findings(harvest or {}))
    except Exception:
        pass
    try:
        from .archives import inspect_archives

        inspected = inspect_archives((harvest or {}).get("archives") or [])
        findings.extend(inspected.get("findings") or [])
        samples.extend(inspected.get("samples") or [])
    except Exception:
        pass
    try:
        from .style import link_finding

        found = link_finding(samples)
        if found:
            findings.append(found)
    except Exception:
        pass
    for finding in findings:
        try:
            onto._attach_finding(graph, people[0], finding, phase=onto.PHASE_LOCAL)
        except Exception:
            continue


def attach_external(graph: Any, results: List[Any]) -> None:
    people = graph.of_type("Person")
    if not people:
        return
    samples = []
    for res in results or []:
        if getattr(res, "meta", {}).get("candidate"):
            continue
        text = " ".join(str(s.get("text") or "") for s in (getattr(res, "snippets", None) or []))
        if len(text.split()) >= 80:
            samples.append({"platform": str(getattr(res, "name", "") or "public"), "text": text[:4000]})
    if len(samples) < 2:
        return
    try:
        from .style import link_finding

        found = link_finding(samples)
    except Exception:
        return
    if found:
        try:
            onto._attach_finding(graph, people[0], found, phase=onto.PHASE_EXTERNAL)
        except Exception:
            return


def annotate_facts(graph: Any, facts: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(facts or {})
    try:
        from .topics import known_for

        out["knownFor"] = known_for(graph)
    except Exception:
        out.setdefault("knownFor", [])
    try:
        from .graphx import linkage_paths

        paths = linkage_paths(graph)
        if paths:
            out["linkagePaths"] = paths
    except Exception:
        pass
    return out


_NOISY_SURFACE_RX = re.compile(
    r"^(?:Local Git Workspace item\b|Hermes Memory \(Local\)$|Local (?:Resume|LinkedIn)\b)",
    re.I,
)


def _lane_for_node(ntype: str) -> str:
    if ntype in ("Person", "Identity", "ContactPoint", "Location"):
        return "identity"
    if ntype in ("Surface", "Artifact", "Claim", "Organization"):
        return "surface"
    if ntype in ("Topic",):
        return "signal"
    return "exposure"


def sketch(graph: Any, limit: int = 32) -> Dict[str, Any]:
    """Clean, deduplicated, lane-classified topology for the interactive desktop map.

    Collapses noisy internal snippet wrapper nodes (e.g. 'Local Git Workspace item ...'
    and raw 'Credential' nodes that duplicate 'Finding' nodes) while bridging their edges
    so account -> repo/surface -> skill/exposure paths remain connected.
    No document text, no raw emails.
    """
    skip_types = {"Audience", "Signal", "Credential"}
    dropped_ids = set()
    raw_nodes = []
    seen_labels = set()

    for node in graph.nodes.values():
        if node.type in skip_types:
            dropped_ids.add(node.id)
            continue
        label = str(node.label or "").strip()
        if not label or _NOISY_SURFACE_RX.search(label):
            dropped_ids.add(node.id)
            continue
        if _EMAIL.search(label):
            label = re.sub(r"[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})", r"***@\1", label)
        # Clean redundant prefixes for crisp display
        clean_label = re.sub(r"\s+\(local\)$", "", label, flags=re.I)
        dedupe_key = (node.type, clean_label.lower())
        if dedupe_key in seen_labels:
            dropped_ids.add(node.id)
            continue
        seen_labels.add(dedupe_key)
        props = getattr(node, "props", {}) or {}
        raw_nodes.append({
            "id": node.id,
            "type": node.type,
            "lane": _lane_for_node(node.type),
            "label": clean_label[:64],
            "severity": str(props.get("severity") or ""),
            "kind": str(props.get("kind") or props.get("platform") or ""),
            "phase": str(getattr(node, "phase", "") or "local"),
        })

    # Prioritize balanced representation across the 4 lanes so no single type floods the view
    by_lane: Dict[str, List[Dict[str, Any]]] = {"identity": [], "surface": [], "signal": [], "exposure": []}
    for n in raw_nodes:
        by_lane.setdefault(n["lane"], []).append(n)
    lane_caps = {"identity": 8, "surface": 9, "signal": 8, "exposure": 7}
    nodes: List[Dict[str, Any]] = []
    for lane_key in ("identity", "surface", "signal", "exposure"):
        nodes.extend(by_lane.get(lane_key, [])[: lane_caps[lane_key]])
    nodes = nodes[:limit]

    kept_ids = {n["id"] for n in nodes}

    # Build direct edges + bridge through collapsed intermediate nodes (1 hop)
    out_adj: Dict[str, List[tuple]] = {}
    in_adj: Dict[str, List[tuple]] = {}
    for edge in graph.edges.values():
        if edge.rel == "reads_as":
            continue
        out_adj.setdefault(edge.src, []).append((edge.dst, edge.rel))
        in_adj.setdefault(edge.dst, []).append((edge.src, edge.rel))

    edge_set = set()
    edges: List[Dict[str, str]] = []
    for edge in graph.edges.values():
        if edge.rel == "reads_as":
            continue
        if edge.src in kept_ids and edge.dst in kept_ids and edge.src != edge.dst:
            k = (edge.src, edge.dst, edge.rel)
            if k not in edge_set:
                edge_set.add(k)
                edges.append({"src": edge.src, "dst": edge.dst, "rel": edge.rel})

    # Bridge across dropped plumbing nodes so findings/topics stay visibly wired to their owner/surface
    for mid in dropped_ids:
        parents = [s for s, _ in in_adj.get(mid, []) if s in kept_ids]
        children = [(d, rel) for d, rel in out_adj.get(mid, []) if d in kept_ids]
        for p in parents[:3]:
            for c, rel in children[:4]:
                if p != c:
                    k = (p, c, rel)
                    if k not in edge_set:
                        edge_set.add(k)
                        edges.append({"src": p, "dst": c, "rel": rel})

    return {"nodes": nodes, "edges": edges[:90]}


def stamp_report(report: Dict[str, Any], graph: Any) -> Dict[str, Any]:
    try:
        report["footprintSketch"] = sketch(graph)
    except Exception:
        report["footprintSketch"] = {"nodes": [], "edges": []}
    return report
