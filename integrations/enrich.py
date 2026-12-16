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


def sketch(graph: Any, limit: int = 36) -> Dict[str, Any]:
    """Redacted nodes and edges for the desktop map. No document text, no raw emails."""
    skip = {"Audience", "Signal"}
    nodes = []
    for node in graph.nodes.values():
        if node.type in skip:
            continue
        label = str(node.label or "")
        if _EMAIL.search(label):
            label = "[redacted]"
        nodes.append({"id": node.id, "type": node.type, "label": label[:80]})
        if len(nodes) >= limit:
            break
    ids = {n["id"] for n in nodes}
    edges = [
        {"src": edge.src, "dst": edge.dst, "rel": edge.rel}
        for edge in graph.edges.values()
        if edge.src in ids and edge.dst in ids and edge.rel not in ("reads_as",)
    ][:80]
    return {"nodes": nodes, "edges": edges}


def stamp_report(report: Dict[str, Any], graph: Any) -> Dict[str, Any]:
    try:
        report["footprintSketch"] = sketch(graph)
    except Exception:
        report["footprintSketch"] = {"nodes": [], "edges": []}
    return report
