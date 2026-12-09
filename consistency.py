"""Stage-1 Cross-Document Consistency Matcher.

Compares two or more first-party documents (e.g., Resume / CV / Investor Bio /
DS-160 Employment & Education History vs. LinkedIn profile text or public bios).
Runs deterministic date-range parsing, employer/organization matching, and title
alignment checks with zero hallucinated mismatches.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

_MONTHS = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

_MONTH_PAT = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|"
    r"Jul(?:y)?|Aug(?:ust)?|Sep(?:t(?:ember)?)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)

_DATE_POINT = rf"(?:(?P<m>{_MONTH_PAT})\.?\s+)?(?P<y>(?:19|20)\d{{2}})"
_RANGE_RE = re.compile(
    rf"(?P<s_m>{_MONTH_PAT})?\.?\s*(?P<s_y>(?:19|20)\d{{2}})\s*(?:[-–—]|to)\s*"
    rf"(?:(?P<present>Present|Current|Now)|(?:(?P<e_m>{_MONTH_PAT})?\.?\s*(?P<e_y>(?:19|20)\d{{2}})))",
    re.IGNORECASE,
)

_TITLE_KEYWORDS = (
    "engineer", "developer", "architect", "manager", "director", "founder", "co-founder",
    "cofounder", "ceo", "cto", "vp", "vice president", "lead", "principal", "staff",
    "senior", "analyst", "scientist", "designer", "consultant", "intern", "student",
    "researcher", "fellow", "associate", "advisor", "head of", "product",
)


@dataclass
class TimelineEntry:
    source: str
    raw_line: str
    label: str
    org_tokens: List[str]
    start_ym: Tuple[int, int]
    end_ym: Optional[Tuple[int, int]]  # None = Present
    start_str: str
    end_str: str

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "label": self.label,
            "start": self.start_str,
            "end": self.end_str,
            "rawLine": self.raw_line,
        }


def _parse_ym(month_str: Optional[str], year_str: str) -> Tuple[int, int]:
    y = int(year_str)
    m = _MONTHS.get((month_str or "").strip().lower(), 1)
    return (y, m)


def _format_ym(month_str: Optional[str], year_str: str) -> str:
    if month_str:
        return f"{month_str.strip().capitalize()[:3]} {year_str}"
    return year_str


def _ym_months(ym: Tuple[int, int]) -> int:
    return ym[0] * 12 + (ym[1] - 1)


def _tokenize_org(text: str) -> List[str]:
    stop = {
        "the", "and", "for", "with", "from", "present", "current", "now", "inc",
        "llc", "ltd", "corp", "co", "pvt", "remote", "hybrid", "full", "time",
        "at", "in", "of", "to", "a", "an", "on", "as",
    }
    tokens = re.findall(r"[a-z0-9]{2,}", text.lower())
    return [t for t in tokens if t not in stop and not t.isdigit() and t not in _MONTHS]


def extract_timeline_entries(text: str, source_name: str) -> List[TimelineEntry]:
    """Extract dated role/education/project lines from a document."""
    entries: List[TimelineEntry] = []
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    for idx, line in enumerate(lines):
        match = _RANGE_RE.search(line)
        if not match:
            continue
        start_ym = _parse_ym(match.group("s_m"), match.group("s_y"))
        start_str = _format_ym(match.group("s_m"), match.group("s_y"))
        if match.group("present"):
            end_ym = None
            end_str = "Present"
        else:
            end_ym = _parse_ym(match.group("e_m"), match.group("e_y"))
            end_str = _format_ym(match.group("e_m"), match.group("e_y"))

        # Remove the date span from the line to isolate role/org text; peek at previous line if bare
        label = (line[: match.start()] + " " + line[match.end() :]).strip(" -–—|•·,()")
        if len(label) < 4 and idx > 0:
            label = lines[idx - 1].strip(" -–—|•·")
        label = re.sub(r"\s+", " ", label).strip()[:140] or "(unlabeled period)"
        org_tokens = _tokenize_org(label)
        entries.append(
            TimelineEntry(
                source=source_name,
                raw_line=line[:200],
                label=label,
                org_tokens=org_tokens,
                start_ym=start_ym,
                end_ym=end_ym,
                start_str=start_str,
                end_str=end_str,
            )
        )
    return entries


def _jaccard(a: List[str], b: List[str]) -> float:
    sa, sb = set(a), set(b)
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / len(sa | sb)


def _extract_title_signals(text: str) -> List[str]:
    low = text.lower()
    return sorted({kw for kw in _TITLE_KEYWORDS if re.search(r"\b" + re.escape(kw) + r"\b", low)})


def scan_consistency(
    doc_a_text: str,
    doc_b_text: str,
    *,
    doc_a_label: str = "Resume / Primary Document",
    doc_b_label: str = "LinkedIn / Public Profile",
) -> Dict[str, Any]:
    """Deterministically compare two first-party documents for date, title, and narrative drift."""
    entries_a = extract_timeline_entries(doc_a_text, doc_a_label)
    entries_b = extract_timeline_entries(doc_b_text, doc_b_label)

    now = datetime.now()
    now_ym = (now.year, now.month)

    mismatches: List[Dict[str, Any]] = []
    matched_b: set[int] = set()
    exact_matches = 0

    for ea in entries_a:
        best_idx = -1
        best_sim = 0.0
        for j, eb in enumerate(entries_b):
            if j in matched_b:
                continue
            sim = _jaccard(ea.org_tokens, eb.org_tokens)
            # Also allow matching by close start year when token overlap is partial
            year_close = abs(ea.start_ym[0] - eb.start_ym[0]) <= 1
            score = sim + (0.15 if year_close and sim > 0 else 0.0)
            if score > best_sim:
                best_sim = score
                best_idx = j

        if best_idx == -1 or best_sim < 0.25:
            mismatches.append({
                "kind": "unmatched_entry",
                "severity": "medium",
                "summary": f"Entry in {doc_a_label} not clearly matched in {doc_b_label}: '{ea.label}' ({ea.start_str} – {ea.end_str})",
                "docA": ea.to_dict(),
                "docB": None,
                "verdict": "Fix Fact / Date Mismatch",
            })
            continue

        matched_b.add(best_idx)
        eb = entries_b[best_idx]
        start_diff = abs(_ym_months(ea.start_ym) - _ym_months(eb.start_ym))
        end_a = ea.end_ym or now_ym
        end_b = eb.end_ym or now_ym
        end_diff = 0 if (ea.end_ym is None and eb.end_ym is None) else abs(_ym_months(end_a) - _ym_months(end_b))

        if start_diff >= 2 or end_diff >= 2 or (ea.end_ym is None) != (eb.end_ym is None):
            mismatches.append({
                "kind": "date_mismatch",
                "severity": "high",
                "summary": (
                    f"Date mismatch for '{ea.label}': {doc_a_label} says {ea.start_str} – {ea.end_str}, "
                    f"while {doc_b_label} says {eb.start_str} – {eb.end_str}."
                ),
                "startDiffMonths": start_diff,
                "endDiffMonths": end_diff,
                "docA": ea.to_dict(),
                "docB": eb.to_dict(),
                "verdict": "Fix Fact / Date Mismatch",
            })
        elif ea.label.lower() != eb.label.lower() and _jaccard(ea.org_tokens, eb.org_tokens) < 0.6:
            mismatches.append({
                "kind": "title_or_org_variation",
                "severity": "medium",
                "summary": (
                    f"Title/organization wording differs for {ea.start_str} – {ea.end_str}: "
                    f"'{ea.label}' vs. '{eb.label}'."
                ),
                "docA": ea.to_dict(),
                "docB": eb.to_dict(),
                "verdict": "Fix Fact / Date Mismatch",
            })
        else:
            exact_matches += 1

    for j, eb in enumerate(entries_b):
        if j not in matched_b:
            mismatches.append({
                "kind": "unmatched_entry",
                "severity": "medium",
                "summary": f"Entry in {doc_b_label} not clearly matched in {doc_a_label}: '{eb.label}' ({eb.start_str} – {eb.end_str})",
                "docA": None,
                "docB": eb.to_dict(),
                "verdict": "Fix Fact / Date Mismatch",
            })

    # Compare high-level positioning / role title keywords
    titles_a = _extract_title_signals(doc_a_text)
    titles_b = _extract_title_signals(doc_b_text)
    only_a = sorted(set(titles_a) - set(titles_b))
    only_b = sorted(set(titles_b) - set(titles_a))
    if only_a and only_b and not (set(titles_a) & set(titles_b)):
        mismatches.append({
            "kind": "positioning_divergence",
            "severity": "medium",
            "summary": (
                f"Role framing diverges across documents: {doc_a_label} emphasizes {', '.join(only_a[:4])}, "
                f"while {doc_b_label} emphasizes {', '.join(only_b[:4])}."
            ),
            "verdict": "Strengthen Signal",
        })

    # Compute deterministic consistency score (0–100)
    total_checked = max(1, len(entries_a) + len(entries_b))
    high_count = sum(1 for m in mismatches if m["severity"] == "high")
    med_count = sum(1 for m in mismatches if m["severity"] == "medium")
    if not entries_a and not entries_b:
        consistency_score = 70 if not mismatches else 55
    else:
        penalty = high_count * 18 + med_count * 9
        consistency_score = max(15, min(100, 100 - penalty))

    return {
        "docALabel": doc_a_label,
        "docBLabel": doc_b_label,
        "entriesExtracted": {
            doc_a_label: [e.to_dict() for e in entries_a],
            doc_b_label: [e.to_dict() for e in entries_b],
        },
        "exactTimelineMatches": exact_matches,
        "mismatchCount": len(mismatches),
        "highSeverityCount": high_count,
        "consistencyScore": consistency_score,
        "mismatches": mismatches,
        "titleSignals": {"docA": titles_a, "docB": titles_b},
    }
