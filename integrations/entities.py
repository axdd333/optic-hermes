"""PII helpers. The always-on piece is a Luhn check for card numbers.

Microsoft Presidio and GLiNER are optional. Presidio is tried once and then
remembered as unavailable if the package or its spaCy model is missing, so a
normal audit never downloads a model. GLiNER runs only when OPTIC_GLINER=1,
because loading it fetches weights.
"""

from __future__ import annotations

import os
import re
from typing import Any, List, Optional

_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)")
_PRESIDIO_FAILED = False
_PRESIDIO_ENGINE: Any = None


def _luhn(digits: str) -> bool:
    nums = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(nums) <= 19:
        return False
    total = 0
    alt = False
    for n in reversed(nums):
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0 and len(nums) >= 13


def extra_redact(text: str, redactor: Any) -> str:
    """Mask payment-card numbers. Optionally defer to Presidio for the same text."""
    if not text:
        return ""

    def repl(match: re.Match[str]) -> str:
        raw = match.group(0)
        if _luhn(raw):
            return redactor._get_token("ID", raw)
        return raw

    out = _CARD.sub(repl, text)
    if os.environ.get("OPTIC_PRESIDIO", "1") == "0":
        return out
    return _presidio_redact(out, redactor)


def _presidio_redact(text: str, redactor: Any) -> str:
    global _PRESIDIO_FAILED, _PRESIDIO_ENGINE
    if _PRESIDIO_FAILED:
        return text
    try:
        if _PRESIDIO_ENGINE is None:
            from presidio_analyzer import AnalyzerEngine

            _PRESIDIO_ENGINE = AnalyzerEngine()
        hits = _PRESIDIO_ENGINE.analyze(text=text, language="en", entities=[
            "CREDIT_CARD", "IBAN_CODE", "US_SSN", "PHONE_NUMBER", "EMAIL_ADDRESS",
        ])
    except Exception:
        _PRESIDIO_FAILED = True
        _PRESIDIO_ENGINE = None
        return text
    if not hits:
        return text
    # Replace from the end so spans stay valid. Never keep the raw span.
    chars = list(text)
    for hit in sorted(hits, key=lambda h: h.start, reverse=True):
        raw = text[hit.start:hit.end]
        kind = "EMAIL" if hit.entity_type == "EMAIL_ADDRESS" else (
            "PHONE" if hit.entity_type == "PHONE_NUMBER" else "ID"
        )
        token = redactor._get_token(kind, raw)
        chars[hit.start:hit.end] = list(token)
    return "".join(chars)


def gliner_topics(text: str) -> List[str]:
    """Sensitive-topic labels from GLiNER, only when OPTIC_GLINER=1. Empty otherwise."""
    if os.environ.get("OPTIC_GLINER") != "1" or not text:
        return []
    try:
        from gliner import GLiNER

        model_name = os.environ.get("OPTIC_GLINER_MODEL", "urchade/gliner_small-v2.1")
        model = GLiNER.from_pretrained(model_name)
        labels = ["health condition", "religion", "political affiliation", "home address", "immigration status"]
        entities = model.predict_entities(text[:4000], labels, threshold=0.55)
    except Exception:
        return []
    found = []
    for ent in entities or []:
        label = str(ent.get("label") or "")
        if label and label not in found:
            found.append(label)
    return found[:6]
