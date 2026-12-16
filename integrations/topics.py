"""What the footprint is known for, from topics already on the graph.

BERTopic and sentence-transformers are optional and run only when
OPTIC_USE_BERTOPIC=1. They see redacted excerpts already stored on the graph,
not the raw documents, and a failure falls back to topic counts.
"""

from __future__ import annotations

import os
from typing import Any, List


def known_for(graph: Any) -> List[str]:
    if os.environ.get("OPTIC_USE_BERTOPIC") == "1":
        labels = _bertopic_labels(graph)
        if labels:
            return labels
    scores: dict = {}
    for node in graph.of_type("Topic"):
        scores[node.label] = scores.get(node.label, 0) + 1 + len(graph.inc(node))
    ranked = sorted(scores, key=lambda label: (-scores[label], label))
    return ranked[:6]


def _bertopic_labels(graph: Any) -> List[str]:
    docs = []
    for node in graph.of_type("Artifact"):
        excerpt = str(node.props.get("excerpt") or "")
        if len(excerpt.split()) >= 8:
            docs.append(excerpt[:400])
    if len(docs) < 5:
        return []
    try:
        from bertopic import BERTopic
        from sentence_transformers import SentenceTransformer

        embed = SentenceTransformer("all-MiniLM-L6-v2")
        model = BERTopic(embedding_model=embed, verbose=False, calculate_probabilities=False)
        topics, _ = model.fit_transform(docs[:40])
    except Exception:
        return []
    labels = []
    for topic in model.get_topic_info().head(4).itertuples(index=False):
        name = str(getattr(topic, "Name", "") or "")
        if name and not name.startswith("-1"):
            labels.append(name.split("_", 1)[-1][:80])
    return labels[:4]
