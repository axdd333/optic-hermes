"""The readout: what a person actually reads at the end of an audit.

Rules it follows:

* Lead with the answer: one line on how you come across to this audience.
* Only say things Optic saw. Every fix points to a finding; every strength to a node.
* No filler. If there is nothing to fix, say so in one line instead of inventing advice.
* Say what could not be checked, so silence is never mistaken for "clean".
* Plain words: no scores in the headline, no jargon, no internal names.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import detectors as det

AUDIENCE = {
    "career": ("a recruiter", "Recruiter"),
    "founder": ("an investor", "Investor"),
    "visa": ("a background check", "Background check"),
    "shadow": ("a stranger", "Stranger"),
    "privacy": ("a stranger", "Stranger"),
}

# How much each kind of finding matters to each audience (0 = not shown for this audience).
_WEIGHT = {
    "career": {"mismatch": 3, "secret": 3, "tone": 2, "sensitive_topic": 1, "email_exposure": 1, "breach": 1,
               "location": 1, "domain": 1, "identity_link": 0, "archive": 0, "pattern_of_life": 0},
    "founder": {"mismatch": 2, "secret": 3, "tone": 2, "sensitive_topic": 1, "email_exposure": 1, "breach": 1,
                "location": 1, "domain": 2, "identity_link": 0, "archive": 0, "pattern_of_life": 0},
    "visa": {"mismatch": 3, "sensitive_topic": 2, "secret": 1, "tone": 1, "email_exposure": 0, "breach": 0,
             "location": 1, "domain": 0, "identity_link": 1, "archive": 1, "pattern_of_life": 0},
    "shadow": {"email_exposure": 3, "location": 3, "secret": 3, "breach": 3, "identity_link": 2, "domain": 2,
               "pattern_of_life": 2, "archive": 1, "sensitive_topic": 2, "mismatch": 0, "tone": 0},
}
_SEV = {"high": 3, "medium": 2, "low": 1}


def _lens(lens: str) -> str:
    return "shadow" if lens == "privacy" else lens


def rank_fixes(findings: List[det.Finding], lens: str, limit: int = 5) -> List[Dict[str, Any]]:
    w = _WEIGHT[_lens(lens)]
    scored = []
    seen_titles = set()
    for f in findings:
        weight = w.get(f.kind, 1)
        if weight == 0 or f.severity == "low" and weight < 2:
            continue
        if f.title in seen_titles:
            continue
        seen_titles.add(f.title)
        scored.append((_SEV.get(f.severity, 1) * weight, f))
    scored.sort(key=lambda t: -t[0])
    out = []
    for score, f in scored[:limit]:
        out.append({
            "id": f"fix-{f.id}"[:60],
            "title": f.title,
            "why": f.why,
            "fix": f.fix,
            "priority": "high" if score >= 6 else ("medium" if score >= 3 else "low"),
            "where": f.source_url if f.source_url.startswith(("http://", "https://")) else "",
            "kind": f.kind,
        })
    return out


def _unchecked(coverage: Optional[Dict[str, Any]]) -> List[str]:
    if not coverage:
        return []
    out = []
    for s in coverage.get("sources") or []:
        if s.get("status") == "unavailable":
            out.append(f"{s.get('source')} {s.get('target')} ({s.get('detail') or 'unavailable'})".strip())
    return out


def _lower_phrase(text: str) -> str:
    if not text or len(text) < 2 or not text[0].isupper() or not text[1].islower():
        return text
    first = text.split()[0]
    if any(c.isupper() for c in first[1:]):  # preserve CamelCase like TypeScript
        return text
    return text[0].lower() + text[1:]


def _improve(lens: str, intended_signal: str, facts: Dict[str, Any], fixes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Grounded ways to make the intended signal land. Each is triggered by a fact, never a default."""
    out: List[Dict[str, Any]] = []
    sup = facts.get("signalSupport") or {}
    demo = sup.get("demonstratedTopics") or []
    if _lens(lens) in ("career", "founder") and sup.get("independentSources", 0) <= 1:
        out.append({
            "id": "imp-second-source", "priority": "medium",
            "title": "Give a reviewer a second place to confirm what you want to be known for",
            "rationale": "Only one source backs up the way you want to come across. People trust a claim more when two "
                         "unrelated places agree, such as your resume and a pinned project.",
        })
    if _lens(lens) in ("career", "founder") and demo:
        topic_label = _lower_phrase(demo[0]) if " " in demo[0] else demo[0]
        out.append({
            "id": "imp-pin", "priority": "low",
            "title": f"Put your {topic_label} work where people look first",
            "rationale": "Your strongest proof is real shipped work. Pin it at the top of your main profile so a "
                         "reviewer sees it in the first few seconds.",
            "suggestedRewrite": f"{intended_signal.rstrip('.')}. See {demo[0]} work pinned above.",
        })
    return out[:3]


REGION_NOTES: Dict[str, str] = {
    "global": "Calibrated for cross-border international audiences (US, UK, EU, India).",
    "us": "Calibrated for U.S. recruiter/ATS expectations and American idioms.",
    "india": "Calibrated for Indian English/Hinglish banter and India-to-U.S. mobility context.",
}


def build(*, lens: str, intended_signal: str, findings: List[det.Finding], facts: Dict[str, Any],
          coverage: Optional[Dict[str, Any]], possible_profiles: Optional[List[Dict[str, Any]]] = None,
          audience_read: Optional[Dict[str, Any]] = None, external_checked: bool = True,
          accounts: Optional[List[Dict[str, Any]]] = None, region: str = "global") -> Dict[str, Any]:
    who, label = AUDIENCE.get(lens, AUDIENCE["career"])
    fixes = rank_fixes(findings, lens)
    working = list(facts.get("strengths") or [])
    unchecked = _unchecked(coverage)
    try:
        from .integrations.remediation import build as build_remediation
        remediation = build_remediation(lens=lens, findings=findings, accounts=accounts or [])
    except Exception:
        remediation = {}
    high = [f for f in fixes if f["priority"] == "high"]

    if high:
        headline = (f"{len(high)} thing{'s' if len(high) > 1 else ''} could hurt how {who} reads you. "
                    f"Start with: {_lower_phrase(high[0]['title'])}.")
    elif fixes:
        headline = (f"Mostly solid. {len(fixes)} thing{'s' if len(fixes) > 1 else ''} worth fixing before {who} looks.")
    else:
        headline = f"Nothing here would worry {who}."
    if not external_checked:
        headline += " (Only your local files were checked.)"
    elif unchecked:
        headline += f" Couldn't check {len(unchecked)} place{'s' if len(unchecked) > 1 else ''}, so this may be incomplete."

    chains = facts.get("linkagePaths") or facts.get("exposureChains") or []
    if _lens(lens) not in ("shadow", "visa"):
        chains = [c for c in chains if c.get("severity") == "high"]

    return {
        "audience": label,
        "region": region,
        "regionNote": REGION_NOTES.get(region, REGION_NOTES["global"]),
        "headline": headline,
        "intendedSignal": intended_signal,
        "fixFirst": fixes,
        "working": working,
        "connectable": chains,
        "improve": _improve(lens, intended_signal, facts, fixes),
        "unchecked": unchecked,
        "possibleProfiles": [p for p in (possible_profiles or [])][:6],
        "audienceRead": audience_read,
        # Visa forms (e.g. the U.S. DS-160) can ask for every social media identifier used in the last five years.
        # Optic lists what it knows so you can check it is complete; it never advises leaving anything out.
        "accountsToList": [{"platform": a["platform"], "handle": a["handle"]} for a in (accounts or [])]
        if _lens(lens) == "visa" else [],
        "knownFor": list(facts.get("knownFor") or [])[:6],
        "remediation": remediation,
    }


def apply_to_report(report: Dict[str, Any], readout: Dict[str, Any]) -> Dict[str, Any]:
    """Write the readout into the report fields the desktop window and older clients already show."""
    report["readout"] = readout
    report["inferredSummary"] = readout["headline"]
    top = readout["fixFirst"][0] if readout["fixFirst"] else None
    report["primaryAccessRisk"] = (f"Fix first: {top['title']}." if top else "Nothing urgent to fix.") + (
        f" Not checked: {', '.join(readout['unchecked'][:3])}." if readout["unchecked"] else "")
    report["hygieneChecklist"] = [
        {"id": f["id"], "title": f["title"], "priority": f["priority"], "rationale": f"{f['why']} How to fix: {f['fix']}"}
        for f in readout["fixFirst"]
    ]
    report["signalUpgrades"] = list(readout["improve"])
    return report


def to_markdown(report: Dict[str, Any]) -> str:
    r = report.get("readout") or {}
    if not r:
        return ""
    lines = [f"# How you read to {AUDIENCE.get(report.get('lens', 'career'), AUDIENCE['career'])[0]}", "", f"**{r['headline']}**", ""]
    if r.get("intendedSignal"):
        lines += [f"You want to come across as: _{r['intendedSignal']}_", ""]
    ar = r.get("audienceRead") or {}
    if ar.get("generous") or ar.get("skeptical"):
        lines += ["## First impression", "_Written by a small model on your computer. A gut reaction, not a finding._"]
        if ar.get("generous"):
            lines.append(f"- **On a good day:** {ar['generous']}")
        if ar.get("skeptical"):
            lines.append(f"- **On a skeptical day:** {ar['skeptical']}")
        lines.append("")
    if r.get("fixFirst"):
        lines.append("## Fix first")
        for i, f in enumerate(r["fixFirst"], 1):
            lines.append(f"{i}. **{f['title']}**  \n   {f['why']}  \n   _How:_ {f['fix']}" + (f"  \n   {f['where']}" if f.get("where") else ""))
        lines.append("")
    else:
        lines += ["## Fix first", "Nothing urgent.", ""]
    if r.get("working"):
        lines += ["## Already working"] + [f"- {w}" for w in r["working"]] + [""]
    if r.get("connectable"):
        lines.append("## What a stranger could connect")
        for c in r["connectable"]:
            lines.append("- " + " → ".join(c["steps"]))
        lines.append("")
    if r.get("improve"):
        lines += ["## Make your signal land"] + [f"- **{i['title']}.** {i['rationale']}" for i in r["improve"]] + [""]
    if r.get("possibleProfiles"):
        lines.append("## Are these you?")
        lines += [f"- {p.get('platform')} {p.get('target')} {p.get('url', '')}".rstrip() for p in r["possibleProfiles"]]
        lines += ["", "Tell Optic yes or no and it will remember (`hermes optic profile`).", ""]
    if r.get("accountsToList"):
        lines.append("## Accounts you may need to list")
        lines += [f"- {a['platform']}: {a['handle']}" for a in r["accountsToList"]]
        lines += ["", "Some visa forms ask for every social account used in the last five years. Check this list is complete, "
                  "including old or inactive accounts. Optic does not give legal advice.", ""]
    if r.get("knownFor"):
        lines += ["## What you're known for", ", ".join(r["knownFor"]) + ".", ""]
    rem = r.get("remediation") or {}
    if rem.get("history") or rem.get("accountDeletion") or rem.get("dataBrokers"):
        lines += ["## If you want to close or clean something", rem.get("note") or ""]
        if rem.get("history"):
            lines += ["", rem["history"]]
        for item in rem.get("accountDeletion") or []:
            lines.append(f"- Close {item.get('name')}: {item.get('url')}")
        if rem.get("dataBrokers"):
            lines += ["", "Data-broker opt-out pages (you do this yourself; Optic does not send them anything):"]
            for item in rem["dataBrokers"]:
                lines.append(f"- {item.get('name')}: {item.get('url')}")
        lines.append("")
    if r.get("unchecked"):
        lines += ["## Couldn't check", *[f"- {u}" for u in r["unchecked"]], ""]
    return "\n".join(lines).rstrip() + "\n"
