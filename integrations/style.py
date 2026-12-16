"""Burrows' Delta on the user's own writing, for the privacy lens.

The method is the one used by stylometry libraries such as faststylometry
(compare function-word rates). This file does not import that package or NLTK,
so an audit does not download a corpus. A low delta means two bodies of the
user's own text would be linkable by writing style. It is never run on someone
else's text, and the samples are not stored.
"""

from __future__ import annotations

import math
import re
from typing import Dict, List, Optional

from .. import detectors as det

_WORDS = (
    "the", "of", "and", "a", "to", "in", "is", "that", "it", "for", "on", "with",
    "as", "was", "at", "by", "an", "be", "this", "from", "or", "are", "but", "not",
    "have", "had", "were", "which", "you", "their", "his", "her", "they", "we",
    "can", "if", "about", "into", "than", "then", "so", "there", "when", "what",
)
_TOKEN = re.compile(r"[a-z']+")


def _freq(text: str) -> Dict[str, float]:
    tokens = _TOKEN.findall((text or "").lower())
    if not tokens:
        return {}
    counts = {w: 0 for w in _WORDS}
    for tok in tokens:
        if tok in counts:
            counts[tok] += 1
    n = float(len(tokens))
    return {w: counts[w] / n for w in _WORDS}


def delta(a: str, b: str) -> float:
    """Mean absolute difference of z-scores. 0 means the two samples match."""
    fa, fb = _freq(a), _freq(b)
    if not fa or not fb:
        return 99.0
    diffs = []
    for w in _WORDS:
        pair = (fa.get(w, 0.0), fb.get(w, 0.0))
        mean = (pair[0] + pair[1]) / 2
        var = ((pair[0] - mean) ** 2 + (pair[1] - mean) ** 2) / 2
        std = math.sqrt(var)
        if std < 1e-9:
            diffs.append(0.0 if abs(pair[0] - pair[1]) < 1e-9 else 1.0)
        else:
            za = (pair[0] - mean) / std
            zb = (pair[1] - mean) / std
            diffs.append(abs(za - zb))
    return sum(diffs) / len(diffs)


def link_finding(samples: List[Dict[str, str]]) -> Optional[det.Finding]:
    usable = [s for s in samples or [] if len(str(s.get("text") or "").split()) >= 80]
    by_platform: Dict[str, str] = {}
    for s in usable:
        plat = str(s.get("platform") or "writing")
        if plat not in by_platform:
            by_platform[plat] = str(s["text"])
    names = list(by_platform)
    if len(names) < 2:
        return None
    a, b = names[0], names[1]
    score = delta(by_platform[a], by_platform[b])
    if score >= 0.4:
        return None
    return det.Finding(
        id=f"style-{a[:8]}-{b[:8]}",
        kind="identity_link",
        severity="low",
        platform=f"{a} vs {b}",
        title=f"Writing in {a} and {b} is similar enough to link the two",
        why=f"A stylometry check (function-word rates) scores these two samples at {score:.2f}. "
            "Closer to zero means they read as the same person. A stranger with both texts could guess they match.",
        fix="Nothing here is posted for you. If these are meant to be separate audiences, don't reuse the same long passages.",
        excerpt="",
        source_url="",
    )
