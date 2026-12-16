"""Stranger-linkage paths on the footprint graph.

Uses NetworkX shortest paths when the package imports. The shape matches the
chains Optic already shows (a list of steps). When NetworkX is missing the
caller keeps the pure-Python chains in ``ontology.exposure_chains``.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

_CHAIN_KINDS = {"email_exposure", "location", "secret", "breach", "identity_link", "domain", "pattern_of_life"}


def _surface(node: Any) -> str:
    if node.type == "Identity":
        plat = str(node.props.get("platform") or "an account")
        handle = str(node.props.get("handle") or "")
        return f"{plat.capitalize()} @{handle}".strip()
    return re.sub(r"\s+@", " @", str(node.label))


def linkage_paths(graph: Any, limit: int = 3) -> List[Dict[str, Any]]:
    try:
        import networkx as nx
    except Exception:
        return []
    G = nx.Graph()
    for edge in graph.edges.values():
        if edge.rel in ("same_handle", "links_to"):
            G.add_edge(edge.src, edge.dst, rel=edge.rel)
    risky: Dict[str, List[Any]] = {}
    for finding in graph.of_type("Finding"):
        if finding.props.get("kind") in _CHAIN_KINDS and finding.props.get("severity") in ("high", "medium"):
            for src in graph.inc(finding, "evidences"):
                if src.type in ("Surface", "Identity"):
                    risky.setdefault(src.id, []).append(finding)
    chains: List[Dict[str, Any]] = []
    seen = set()
    starts = [n.id for n in graph.nodes.values() if n.type in ("Identity", "Surface") and n.id in G]
    for start in starts:
        for dest, findings in risky.items():
            if start == dest or dest not in G:
                continue
            try:
                path = nx.shortest_path(G, start, dest)
            except Exception:
                continue
            if not 2 <= len(path) <= 4:
                continue
            for finding in findings:
                key = (start, finding.id)
                if key in seen:
                    continue
                seen.add(key)
                steps = [_surface(graph.nodes[path[0]])]
                for i in range(len(path) - 1):
                    rel = G.edges[path[i], path[i + 1]].get("rel")
                    nxt = _surface(graph.nodes[path[i + 1]])
                    steps.append(f"same username on {nxt}" if rel == "same_handle" else f"which links to {nxt}")
                steps.append(str(finding.props.get("title") or "").rstrip("."))
                chains.append({
                    "steps": steps,
                    "severity": finding.props.get("severity"),
                    "endsAt": finding.props.get("kind"),
                    "via": "networkx",
                })
    chains.sort(key=lambda c: (0 if c.get("severity") == "high" else 1, len(c.get("steps") or [])))
    return chains[:limit]
