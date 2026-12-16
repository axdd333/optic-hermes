"""Test a Draft: check a headline, bio or summary against what Optic found.

Plain rules, with no network and no model, so every install gets a useful answer.
The draft is compared with the goal, with the topics the last check could back up,
with contradictions in the user's own files, and with the limits of the places a
short draft usually goes.
"""
from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from ..ontology import topics_in

READER = {"career": "a recruiter", "founder": "an investor", "visa": "a visa reviewer", "shadow": "a stranger"}
# Topic names (ontology.TOPIC_LEXICON keys) that keep their capital mid-sentence.
_PROPER = {"Python", "TypeScript / JavaScript", "Rust", "Go", "AI agents"}
_HYPE = (
    "world-class", "world class", "rockstar", "rock star", "ninja", "guru", "10x", "best-in-class",
    "visionary", "thought leader", "results-driven", "synergy", "disruptive", "game-changer",
    "game changer", "passionate", "self-starter", "go-getter", "unicorn", "cutting-edge", "seasoned",
)
_ROLE_RX = re.compile(
    r"\b(engineer|developer|dev|builder|architect|founder|co-?founder|cto|ceo|designer|researcher|scientist|"
    r"analyst|manager|lead|consultant|student|maintainer|writer|programmer|hacker|operator|investor|advisor)s?\b",
    re.I,
)
_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RX = re.compile(r"(?<![\w/])\+?\(?\d[\d ().-]{7,}\d(?![\w/])")
_KEY_RX = re.compile(r"\b(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9_-]{20,}|xox[abpr]-[A-Za-z0-9-]{10,})\b")
_PROOF_RX = re.compile(r"\d|https?://|\b[\w-]+\.(?:com|io|dev|org|app|ai|net)\b", re.I)
_CONTRA_RX = re.compile(r"·\s*(?P<org>[^(·]+?)\s*\((?P<when>[^)]*)\)")
_RANGE_SPLIT = re.compile(r"\s*(?:–|—|-|\bto\b)\s*")
# Places a short draft usually goes, with their character limits.
_BIO_LIMIT, _HEADLINE_LIMIT, _ABOUT_LIMIT = 160, 220, 2600


def _join(items: Iterable[str]) -> str:
    items = [i for i in items if i]
    if len(items) < 2:
        return items[0] if items else ""
    return ", ".join(items[:-1]) + " and " + items[-1]


def _topic(name: str) -> str:
    return name if name in _PROPER else name[:1].lower() + name[1:]


def _lc(label: str) -> str:
    """Lower-case a label's first letter mid-sentence, but keep names like LinkedIn."""
    first = (label or "").split(" ")[0]
    if len(first) < 2 or any(c.isupper() for c in first[1:]):
        return label
    return label[:1].lower() + label[1:]


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _has_phone(text: str) -> bool:
    for m in _PHONE_RX.finditer(text):
        if sum(c.isdigit() for c in m.group(0)) >= 10:
            return True
    return False


def _contradiction(c: Dict[str, Any]) -> Optional[Tuple[str, str]]:
    """(organisation, what disagrees) for 'Role · Org (Jan 2020–Present)' style pairs."""
    ma, mb = _CONTRA_RX.search(str(c.get("a") or "")), _CONTRA_RX.search(str(c.get("b") or ""))
    if not ma or not mb or ma.group("org").strip().lower() != mb.group("org").strip().lower():
        return None
    ra = _RANGE_SPLIT.split(ma.group("when").strip(), maxsplit=1) + [""]
    rb = _RANGE_SPLIT.split(mb.group("when").strip(), maxsplit=1) + [""]
    if ra[0] != rb[0]:
        what = f"start date ({ra[0]} vs {rb[0]})"
    elif ra[1] != rb[1]:
        what = f"end date ({ra[1] or 'none'} vs {rb[1] or 'none'})"
    else:
        what = "dates"
    return ma.group("org").strip(), what


def _resolved(fix: Dict[str, Any], resolved: set) -> bool:
    fid = str(fix.get("id") or "").lower()
    keys = {fid, f"hyg-{fid}", f"ev-{fid}", str(fix.get("title") or "").lower()}
    if fid.startswith("fix-"):
        keys.add("ev-" + fid[4:])
    return bool(keys & resolved)


def check_draft(
    draft: str,
    *,
    goal: str = "",
    lens: str = "career",
    facts: Optional[Dict[str, Any]] = None,
    readout: Optional[Dict[str, Any]] = None,
    resolved: Iterable[str] = (),
) -> Dict[str, Any]:
    """Return a headline, short checks and two reader reactions for one draft."""
    text = " ".join(str(draft or "").split())
    facts, readout = facts or {}, readout or {}
    reader = READER.get(lens, READER["career"])
    if not text:
        return {"headline": "Paste a draft to test it.", "checks": [], "reads": {}, "readsAs": [], "backed": [], "unbacked": []}

    low = text.lower()
    known = list(dict.fromkeys([*(facts.get("knownFor") or []), *(readout.get("knownFor") or [])]))
    drafted = topics_in(text)
    wanted = topics_in(goal)
    backed = [t for t in drafted if t in known]
    unbacked = [t for t in drafted if t not in known]
    left_out = [t for t in known if t not in drafted]
    goal_missing = [t for t in wanted if t not in drafted]

    checks: List[Dict[str, str]] = []
    doubts: List[str] = []  # the skeptical reader's first question, most serious first
    praise: List[str] = []

    def add(level: str, line: str) -> None:
        checks.append({"level": level, "text": line})

    # Private details never belong in a public bio.
    if _KEY_RX.search(text):
        add("bad", "Contains what looks like an API key. Remove it and rotate the key.")
        doubts.append("Is that an API key in a public bio?")
    if _EMAIL_RX.search(text):
        add("bad", "Includes an email address. Keep it out of public bios.")
        doubts.append("Why is an email address in the bio?")
    if _has_phone(text):
        add("bad", "Includes a phone number. Keep it out of public bios.")
        doubts.append("Why is a phone number in the bio?")

    # What the draft claims, against what the user's files and profiles show.
    if unbacked:
        add("warn", f"No evidence found for: {_join(_topic(t) for t in unbacked)}.")
        if left_out:
            doubts.append(f"Why lead with {_topic(unbacked[0])} when their work is {_topic(left_out[0])}?")
        else:
            doubts.append(f"Says {_topic(unbacked[0])}, but I can’t find any {_topic(unbacked[0])} work.")
    if backed:
        add("good", f"Backed by your files: {_join(_topic(t) for t in backed)}.")
        claim = "claims check" if len(backed) > 1 else "claim checks"
        praise.append(f"The {_join(_topic(t) for t in backed)} {claim} out.")
    elif left_out and not goal_missing:
        add("warn", f"Leaves out your strongest topic: {_topic(left_out[0])}.")

    if goal.strip() and wanted:
        if goal_missing:
            add("warn", f"Your goal says {_join(_topic(t) for t in goal_missing)}; the draft doesn’t.")
        else:
            add("good", "Matches your goal.")
            praise.append("Says exactly what they want to be known for.")

    # Anything the draft names that the user's own documents disagree on.
    flagged_orgs: List[str] = []
    for c in facts.get("contradictions") or []:
        hit = _contradiction(c)
        if hit and hit[0].lower() in low:
            org, what = hit
            flagged_orgs.append(org.lower())
            docs = f"your {_lc(str(c.get('docA') or 'resume'))} and {_lc(str(c.get('docB') or 'LinkedIn'))}"
            add("warn", f"Mentions {org}, but {docs} disagree on its {what}.")
            doubts.append(f"Which {org} {what.split(' (')[0]} is right?")

    hype = [w for w in _HYPE if re.search(rf"(?<![\w-]){re.escape(w)}(?![\w-])", low)]
    if hype:
        add("warn", f"Reads as hype: {_join(f'“{w}”' for w in hype[:3])}. Show proof instead.")
        doubts.append(f"“{hype[0]}” is a claim, not proof.")
    if lens in ("career", "founder") and not _ROLE_RX.search(text):
        add("warn", "Doesn’t say what you do. Add a role.")
        doubts.append("What do they actually do?")
    elif _ROLE_RX.search(text) and drafted:
        praise.append(f"Clear about the work: {_topic(drafted[0])}.")
    if len(text) > 80 and not _PROOF_RX.search(text):
        add("info", "No number, project or link yet. One concrete proof point helps.")

    n = len(text)
    if n <= _BIO_LIMIT:
        add("good", f"Fits a GitHub or X bio ({n}/{_BIO_LIMIT}).")
    elif n <= _HEADLINE_LIMIT:
        add("info", f"Fits a LinkedIn headline ({n}/{_HEADLINE_LIMIT}), not a GitHub or X bio ({_BIO_LIMIT}).")
    elif n <= _ABOUT_LIMIT:
        add("info", f"{n} characters: About-section length, too long for a headline.")
    else:
        add("warn", f"{n} characters: over LinkedIn’s {_ABOUT_LIMIT:,} About limit.")
        doubts.append("Too long to skim.")

    done = {str(k).strip().lower() for k in resolved if str(k).strip()}
    still_open = next(
        (f for f in readout.get("fixFirst") or []
         if f.get("title") and not _resolved(f, done) and not any(o in str(f["title"]).lower() for o in flagged_orgs)),
        None,
    )
    if still_open:
        add("info", f"Still open in your profile: {_lc(str(still_open['title']))}.")

    reads_as = _join(_topic(t) for t in drafted[:3])
    who = _cap(reader)
    worst = next((lvl for lvl in ("bad", "warn") if any(c["level"] == lvl for c in checks)), "good")
    if worst == "bad":
        headline = f"Don’t post this yet. {next(c['text'] for c in checks if c['level'] == 'bad')}"
    elif unbacked and left_out:
        headline = f"{who} reads this as {reads_as}, but your work shows {_join(_topic(t) for t in left_out[:2])}."
    elif not reads_as:
        first = next((c["text"] for c in checks if c["level"] == "warn"), "")
        headline = f"{who} can’t tell what you work on from this. {first}".strip()
    elif worst == "warn":
        first = next(c["text"] for c in checks if c["level"] == "warn")
        headline = f"{who} reads this as {reads_as}. {first}"
    elif backed:
        headline = f"{who} reads this as {reads_as}, and your files back it."
    else:
        headline = f"{who} reads this as {reads_as}."

    return {
        "headline": headline,
        "checks": checks,
        "reads": {
            "generous": praise[0] if praise else ("Short and easy to skim." if n <= _HEADLINE_LIMIT else "Detailed and specific."),
            "skeptical": doubts[0] if doubts else "Nothing here raises a doubt.",
        },
        "readsAs": drafted,
        "backed": backed,
        "unbacked": unbacked,
    }
