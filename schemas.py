"""Canonical Optic schemas, verdicts, and non-negotiable compliance guardrails.

Mirrors ``src/lib/schemas/report.ts`` and ``src/lib/schemas/api-contracts.ts``
from the Optic platform so reports generated inside Hermes Agent are 100%
schema-compatible with the Optic web platform.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

VALID_LENSES = ("career", "founder", "visa", "shadow")
LENS_ALIASES = {
    "privacy": "shadow",
    "digital_shadow": "shadow",
    "digital-shadow": "shadow",
    "recruiter": "career",
    "credibility": "founder",
    "mobility": "visa",
}

VALID_REGIONS = ("india", "us", "global")

VALID_VERDICTS = (
    "Keep / Safe",
    "Strengthen Signal",
    "Fix Fact / Date Mismatch",
    "Prepare Honest Context",
    "Gradual Review / Archive",
    "Escalate to Licensed Professional",
)

VALID_PRIORITIES = ("high", "medium", "low")

# Patterns that violate Optic's non-negotiable UPL / mass-deletion / FCRA guardrails.
_UPL_PROHIBITED_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "visa_approval_odds",
        re.compile(
            r"\b(?:\d{1,3}\s*%\s*(?:chance|likelihood|probability|odds)\s+of\s+(?:visa\s+)?(?:approval|rejection|denial)"
            r"|you\s+will\s+(?:likely\s+)?be\s+(?:approved|denied|rejected)\s+for\s+(?:your\s+)?visa)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "ds160_omission_advice",
        re.compile(
            r"\b(?:omit|hide|leave\s+off|don'?t\s+(?:list|disclose|report))\s+(?:your\s+)?(?:old\s+|dormant\s+)?(?:handle|account|profile)s?\s+(?:on|from)\s+(?:the\s+)?(?:ds-?160|visa\s+application)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "overnight_mass_deletion",
        re.compile(
            r"\b(?:delete|wipe|nuke|purge)\s+(?:all|every|your\s+entire)\s+(?:your\s+)?(?:posts?|tweets?|history|accounts?|profiles?)\s+(?:immediately|overnight|right\s+now)\b",
            re.IGNORECASE,
        ),
    ),
)

COMPLIANCE_NOTICE = (
    "Optic is an informational, first-party self-audit tool for adults (18+). "
    "It is not a Consumer Reporting Agency (CRA) and does not provide legal, "
    "immigration, or hiring advice. Never use Optic to investigate another person."
)


def normalize_lens(lens: str) -> str:
    """Normalize a lens identifier (accepts ``privacy`` as alias for ``shadow``)."""
    cleaned = (lens or "").strip().lower()
    cleaned = LENS_ALIASES.get(cleaned, cleaned)
    if cleaned not in VALID_LENSES:
        raise ValueError(
            f"Unsupported lens {lens!r}. Expected one of: career, founder, visa, shadow (or privacy)."
        )
    return cleaned


def normalize_region(region: Optional[str]) -> str:
    """Normalize regional cultural calibration."""
    cleaned = (region or "global").strip().lower()
    if cleaned in ("in", "ind"):
        cleaned = "india"
    elif cleaned in ("usa", "united states", "u.s."):
        cleaned = "us"
    if cleaned not in VALID_REGIONS:
        raise ValueError(
            f"Unsupported region {region!r}. Expected one of: india, us, global."
        )
    return cleaned


def normalize_verdict(verdict: str) -> str:
    """Coerce a verdict string to one of Optic's 6 canonical verdicts."""
    raw = (verdict or "").strip()
    if raw in VALID_VERDICTS:
        return raw
    low = raw.lower()
    if "escalate" in low or "attorney" in low or "lawyer" in low or "licensed" in low:
        return "Escalate to Licensed Professional"
    if "date" in low or "fact" in low or "mismatch" in low:
        return "Fix Fact / Date Mismatch"
    if "strengthen" in low or "rewrite" in low or "pin" in low:
        return "Strengthen Signal"
    if "context" in low or "prepare" in low:
        return "Prepare Honest Context"
    if "archive" in low or "review" in low or "gradual" in low:
        return "Gradual Review / Archive"
    return "Keep / Safe"


def clamp_score(value: Any, default: int = 50) -> int:
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(0, min(100, n))


def sanitize_compliance_text(text: str) -> Tuple[str, List[str]]:
    """Enforce Optic's UPL and anti-mass-deletion guardrails on generated prose.

    Returns ``(safe_text, violations_caught)``.
    """
    if not text:
        return "", []
    violations: List[str] = []
    safe = text
    for code, pattern in _UPL_PROHIBITED_PATTERNS:
        if pattern.search(safe):
            violations.append(code)
            if code == "visa_approval_odds":
                safe = pattern.sub(
                    "[removed: Optic does not predict visa approval outcomes; consult a licensed immigration attorney]",
                    safe,
                )
            elif code == "ds160_omission_advice":
                safe = pattern.sub(
                    "[removed: Optic never advises omitting required disclosures; consult a licensed immigration attorney]",
                    safe,
                )
            elif code == "overnight_mass_deletion":
                safe = pattern.sub(
                    "review and gradually archive specific items rather than wiping your entire history overnight",
                    safe,
                )
    return safe, violations


@dataclass
class CategoryScores:
    narrativeClarity: int
    crossSourceConsistency: int
    policyRiskExposure: int
    privacyResidueHygiene: int

    def to_dict(self) -> Dict[str, int]:
        return {
            "narrativeClarity": clamp_score(self.narrativeClarity),
            "crossSourceConsistency": clamp_score(self.crossSourceConsistency),
            "policyRiskExposure": clamp_score(self.policyRiskExposure),
            "privacyResidueHygiene": clamp_score(self.privacyResidueHygiene),
        }


@dataclass
class EvidenceCard:
    id: str
    platform: str
    excerpt: str
    inferenceNote: str
    verdict: str
    date: Optional[str] = None
    culturalCalibrationNote: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        safe_note, _ = sanitize_compliance_text(self.inferenceNote)
        out: Dict[str, Any] = {
            "id": str(self.id),
            "platform": str(self.platform),
            "excerpt": str(self.excerpt),
            "inferenceNote": safe_note,
            "verdict": normalize_verdict(self.verdict),
        }
        if self.date:
            out["date"] = str(self.date)
        if self.culturalCalibrationNote:
            out["culturalCalibrationNote"] = str(self.culturalCalibrationNote)
        return out


@dataclass
class ActionItem:
    id: str
    title: str
    rationale: str
    priority: str = "medium"
    suggestedRewrite: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        prio = (self.priority or "medium").strip().lower()
        if prio not in VALID_PRIORITIES:
            prio = "medium"
        safe_title, _ = sanitize_compliance_text(self.title)
        safe_rationale, _ = sanitize_compliance_text(self.rationale)
        out: Dict[str, Any] = {
            "id": str(self.id),
            "title": safe_title,
            "rationale": safe_rationale,
            "priority": prio,
        }
        if self.suggestedRewrite:
            safe_rw, _ = sanitize_compliance_text(self.suggestedRewrite)
            out["suggestedRewrite"] = safe_rw
        return out


@dataclass
class InferenceReport:
    scanId: str
    lens: str
    region: str
    intendedSignal: str
    inferredSummary: str
    primaryAccessRisk: str
    categoryScores: CategoryScores
    evidenceCards: List[EvidenceCard] = field(default_factory=list)
    hygieneChecklist: List[ActionItem] = field(default_factory=list)
    signalUpgrades: List[ActionItem] = field(default_factory=list)
    generatedAt: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    )

    def to_dict(self) -> Dict[str, Any]:
        safe_summary, _ = sanitize_compliance_text(self.inferredSummary)
        safe_risk, _ = sanitize_compliance_text(self.primaryAccessRisk)
        return {
            "scanId": self.scanId,
            "lens": normalize_lens(self.lens),
            "region": normalize_region(self.region),
            "intendedSignal": self.intendedSignal.strip()[:280],
            "inferredSummary": safe_summary,
            "primaryAccessRisk": safe_risk,
            "categoryScores": self.categoryScores.to_dict(),
            "evidenceCards": [c.to_dict() for c in self.evidenceCards],
            "hygieneChecklist": [a.to_dict() for a in self.hygieneChecklist],
            "signalUpgrades": [a.to_dict() for a in self.signalUpgrades],
            "generatedAt": self.generatedAt,
        }

    def to_anonymized_card(self) -> Dict[str, Any]:
        """Return a zero-PII Before/After Mirror Card safe for sharing."""
        d = self.to_dict()
        return {
            "scanId": d["scanId"],
            "lens": d["lens"],
            "region": d["region"],
            "intendedSignal": d["intendedSignal"],
            "inferredSummary": d["inferredSummary"],
            "primaryAccessRisk": d["primaryAccessRisk"],
            "categoryScores": d["categoryScores"],
            "findingCount": len(d["evidenceCards"]),
            "hygieneActionCount": len(d["hygieneChecklist"]),
            "signalUpgradeCount": len(d["signalUpgrades"]),
            "generatedAt": d["generatedAt"],
            "disclaimer": "Anonymized Optic Inference Card — zero PII, first-party self-audit.",
        }


def validate_start_session(
    *,
    lens: str,
    intended_signal: str,
    region: str = "global",
    age_18_affirmed: bool = False,
    first_party_consent: bool = False,
) -> Dict[str, Any]:
    """Validate Stage-0 compliance entry gate matching StartSessionSchema."""
    if age_18_affirmed is not True:
        raise ValueError(
            "Optic is strictly for adults (18+). You must confirm age_18_affirmed=true "
            "(required by India DPDP Rules 10-11 and U.S. COPPA)."
        )
    if first_party_consent is not True:
        raise ValueError(
            "Optic is strictly a first-party self-audit tool. You must confirm "
            "first_party_consent=true and only audit your own footprint (never another person)."
        )
    norm_lens = normalize_lens(lens)
    norm_region = normalize_region(region)
    sig = (intended_signal or "").strip()
    if len(sig) < 3 or len(sig) > 280:
        raise ValueError(
            "intended_signal must be between 3 and 280 characters describing how you intend to come across."
        )
    return {
        "lens": norm_lens,
        "region": norm_region,
        "intendedSignal": sig,
        "age18Affirmed": True,
        "firstPartyConsent": True,
    }
