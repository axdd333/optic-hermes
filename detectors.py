"""Local, dependency-free detectors that turn public text into grounded findings.

Every detector works only on text that has already been fetched from the
user's own public surfaces. Nothing here makes a network call. Excerpts are
always masked or redacted before they reach a report.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

SEVERITIES = ("high", "medium", "low")


@dataclass
class Finding:
    id: str
    kind: str  # secret | email_exposure | breach | sensitive_topic | location | tone | archive | pattern_of_life | identity_link | domain
    severity: str
    platform: str
    title: str
    why: str
    fix: str
    excerpt: str = ""
    source_url: str = ""
    date: Optional[str] = None
    verdict: str = "Gradual Review / Archive"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id, "kind": self.kind, "severity": self.severity,
            "platform": self.platform, "title": self.title, "why": self.why,
            "fix": self.fix, "excerpt": self.excerpt, "sourceUrl": self.source_url,
            "date": self.date, "verdict": self.verdict,
        }


# ── secrets ──────────────────────────────────────────────────────────────
# Well-known, publicly documented credential formats. Matches are masked and
# never stored in full.
_SECRET_PATTERNS = (
    ("AWS access key ID", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("GitHub token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{40,})\b")),
    ("Slack token", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}\b")),
    ("Google API key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("Stripe live key", re.compile(r"\b[sr]k_live_[0-9A-Za-z]{20,}\b")),
    ("Anthropic API key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{20,}\b")),
    ("OpenAI-style API key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{32,}\b")),
    ("Private key block", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----")),
    ("JSON Web Token", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
)


def _mask(secret: str) -> str:
    return secret[:4] + "…" + f"({len(secret)} chars)" if len(secret) > 8 else "****"


def detect_secrets(text: str, *, platform: str, source_url: str, prefix: str = "sec") -> List[Finding]:
    out: List[Finding] = []
    seen: set = set()
    for label, rx in _SECRET_PATTERNS:
        for m in rx.finditer(text or ""):
            val = m.group(0)
            if val in seen:
                continue
            seen.add(val)
            out.append(Finding(
                id=f"{prefix}-{len(out) + 1}",
                kind="secret", severity="high", platform=platform,
                title=f"A {label} is visible in public text",
                why="Anyone can copy a published credential, and automated scanners find them within minutes of publishing. "
                    "A leaked key also reads as careless to a reviewer.",
                fix="Revoke or rotate the credential first, then remove it from the file. Deleting it alone does not help, "
                    "because git history and web archives keep a copy.",
                excerpt=_mask(val), source_url=source_url,
                verdict="Gradual Review / Archive",
            ))
    return out


# ── sensitive topics ─────────────────────────────────────────────────────
# Topic presence only. These are not judgments: lots of people share these
# things on purpose. The goal is "did you mean for a stranger to see this?"
_TOPICS: Dict[str, re.Pattern] = {
    "health": re.compile(r"\b(?:diagnosed|diagnosis|therapy|therapist|antidepressants?|anxiety disorder|depression|"
                         r"adhd|bipolar|chemo(?:therapy)?|surgery|rehab|my (?:doctor|psychiatrist)|panic attacks?)\b", re.I),
    "religion": re.compile(r"\b(?:my (?:church|mosque|temple|synagogue)|praying|atheist|born again|ramadan|"
                           r"my faith|devout)\b", re.I),
    "politics": re.compile(r"\b(?:vote(?:d)? for|maga|democrat(?:s)?|republican(?:s)?|bjp|congress party|"
                           r"leftists?|liberals? are|conservatives? are|abolish the|protest(?:ing|ed)?)\b", re.I),
    "immigration": re.compile(
        r"\b(?:h-?1b|stem\s+opt|f-?1\s+(?:visa|status|opt|student)|"
        r"on\s+(?:my\s+|an?\s+)?(?:f-?1|opt|h-?1b|ead)\b|"
        r"opt\s+(?:ead|visa|status|card|authorization|extension)|"
        r"ead\s+(?:card|approval|pending|renewal)|"
        r"green card|visa\s+(?:denied|rejected|refusal|overstay|interview|stamped|stamping)|"
        r"undocumented|deport(?:ed|ation)|work permit)\b",
        re.I,
    ),
    "finance": re.compile(r"\b(?:in debt|bankrupt(?:cy)?|can't pay (?:rent|bills)|my salary is|i make \$?\d)\b", re.I),
}
_TOPIC_COPY = {
    "health": ("Health details are public",
               "Health information is easy to misread and can follow you into hiring and visa decisions.",
               "Decide whether you want this attached to your name. Moving it to a friends-only account keeps the story and removes the reach."),
    "religion": ("Religious belief is stated publicly",
                 "Reviewers should not weigh this, but it can still colour first impressions or invite profiling.",
                 "Keep it if it is part of who you are in public. Otherwise tighten who can see it."),
    "politics": ("Political opinion is stated publicly",
                 "Sharp political posts are the most common thing a reviewer remembers about a profile.",
                 "Keep considered views. Consider archiving the heated ones from old threads, gradually rather than all at once."),
    "immigration": ("Immigration or work-authorization details are public",
                    "Specifics about status, rejections or timelines can be quoted back at you in screening.",
                    "Make sure what is public matches your official filings exactly. Ask an immigration attorney before changing anything tied to a filing."),
    "finance": ("Personal finances are public",
                "Money stress or exact income figures are easy to screenshot and hard to take back.",
                "Consider removing exact figures. Keep the lesson, drop the numbers."),
}


def detect_sensitive_topics(text: str, *, platform: str, source_url: str, prefix: str = "top") -> List[Finding]:
    out: List[Finding] = []
    seen_ids: set = set()
    for topic, rx in _TOPICS.items():
        m = rx.search(text or "")
        if not m:
            continue
        title, why, fix = _TOPIC_COPY[topic]
        fid = f"{prefix}-{topic}"
        seen_ids.add(topic)
        out.append(Finding(
            id=fid, kind="sensitive_topic", severity="low" if topic != "immigration" else "medium",
            platform=platform, title=title, why=why, fix=fix,
            excerpt="", source_url=source_url,  # point to it; never copy health/belief/status text
            verdict="Prepare Honest Context" if topic == "immigration" else "Gradual Review / Archive",
        ))
    # Optional GLiNER (Apache-2.0) zero-shot sensitive-topic NER when installed & enabled
    try:
        from . import adapters as _adapters

        for gf in _adapters.gliner_detect_sensitive_topics(
            text, platform=platform, source_url=source_url, prefix=f"{prefix}-gl"
        ):
            topic_key = gf.id.rsplit("-", 1)[-1]
            if topic_key not in seen_ids:
                seen_ids.add(topic_key)
                out.append(gf)
    except Exception:
        pass
    return out


# ── location & routine oversharing ───────────────────────────────────────
_LOCATION_RX = re.compile(
    r"\b(?:i live (?:at|on|in the)|my (?:home )?address is|home alone|out of town (?:until|till|for)|"
    r"flying (?:out )?(?:tomorrow|tonight)|leaving for \w+ (?:tomorrow|tonight)|"
    r"checked in at|my (?:apartment|flat) (?:number|no\.?) is)\b", re.I)


def detect_location_overshare(text: str, *, platform: str, source_url: str, prefix: str = "loc") -> List[Finding]:
    m = _LOCATION_RX.search(text or "")
    if not m:
        return []
    return [Finding(
        id=f"{prefix}-1", kind="location", severity="medium", platform=platform,
        title="A post shares where you live or when you are away",
        why="Live location and travel plans make it easy for a stranger to find you or know when you are away.",
        fix="Edit or archive the post. Share trips after you are back.",
        excerpt="", source_url=source_url,  # point to it; never copy an address or travel plan
        verdict="Gradual Review / Archive",
    )]


_PROFANITY_RX = re.compile(r"\b(?:fuck\w*|shit\w*|bitch\w*|asshole\w*|bastard\w*|dick\w*|pussy|cunt\w*|"
                           r"slut\w*|retard\w*|faggot\w*|nigg\w+)\b", re.I)


def profanity_ratio(texts: Iterable[str]) -> Dict[str, Any]:
    total = hits = flagged = 0
    for t in texts:
        total += 1
        n = len(_PROFANITY_RX.findall(t or ""))
        hits += n
        flagged += 1 if n else 0
    return {"items": total, "flaggedItems": flagged, "terms": hits,
            "ratio": round(flagged / total, 3) if total else 0.0}


# ── pattern of life (timestamps -> routine & rough time zone) ────────────
def _parse_ts(value: Any) -> Optional[datetime]:
    if isinstance(value, (int, float)) and value > 10_000_000:
        try:
            return datetime.fromtimestamp(float(value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(value, str) and value:
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def infer_routine(timestamps: Iterable[Any], *, min_events: int = 30) -> Optional[Dict[str, Any]]:
    """Estimate a rough UTC offset from when someone is quiet.

    People post least in the middle of their night. The quietest 6-hour window
    (UTC) is assumed to be centred on ~03:30 local time. This is a rough
    estimate and is reported as such. A single day of travel can shift it.
    """
    dts = [d for d in (_parse_ts(t) for t in timestamps) if d]
    if len(dts) < min_events:
        return None
    hours = Counter(d.hour for d in dts)
    counts = [hours.get(h, 0) for h in range(24)]
    best_start, best_sum = 0, 10 ** 9
    for s in range(24):
        total = sum(counts[(s + k) % 24] for k in range(6))
        if total < best_sum:
            best_start, best_sum = s, total
    quiet_center_utc = (best_start + 3) % 24  # centre of 6h window (+3h)
    offset = round(3.5 - quiet_center_utc)  # local = utc + offset
    if offset > 14:
        offset -= 24
    if offset < -12:
        offset += 24
    weekend = sum(1 for d in dts if d.weekday() >= 5) / len(dts)
    confidence = "medium" if best_sum / len(dts) < 0.05 and len(dts) >= 60 else "low"
    return {
        "events": len(dts),
        "quietWindowUtc": f"{best_start:02d}:00–{(best_start + 6) % 24:02d}:00",
        "estimatedUtcOffsetHours": offset,
        "confidence": confidence,
        "weekendShare": round(weekend, 2),
        "firstSeen": min(dts).date().isoformat(),
        "lastSeen": max(dts).date().isoformat(),
    }


def routine_finding(routine: Dict[str, Any], *, platform: str, source_url: str) -> Finding:
    off = routine["estimatedUtcOffsetHours"]
    sign = "+" if off >= 0 else "−"
    return Finding(
        id=f"rtn-{platform.lower().replace(' ', '')}", kind="pattern_of_life", severity="low", platform=platform,
        title=f"Your posting times hint at your time zone (about UTC{sign}{abs(off)})",
        why=f"Across {routine['events']} public items on {platform}, the quiet hours fall at "
            f"{routine['quietWindowUtc']} UTC. That is enough for a rough guess at where you live and when you sleep. "
            f"Confidence: {routine['confidence']}.",
        fix="Nothing needs deleting. If location matters to you, scheduling posts or batching them blurs the pattern.",
        source_url=source_url, verdict="Keep / Safe",
    )


def email_mask(addr: str) -> str:
    if "@" not in addr:
        return "***"
    local, domain = addr.split("@", 1)
    return (local[:1] + "***" if local else "***") + "@" + domain


# ── EXIF / GPS photo metadata leak detector (Pillow MIT-CMU; optional ExifTool fallback) ──
_GPS_IFD_TAG = 34853
_CAMERA_TAGS = {271, 272}  # Make, Model


def detect_exif_gps_bytes(
    raw_bytes: bytes,
    *,
    rel_path: str,
    platform: str = "Archive",
    prefix: str = "exif",
) -> List[Finding]:
    """Inspect image bytes in-memory for GPS coordinates or device EXIF metadata.

    Strictly follows Optic's 'flag the location, never copy the coordinates' rule.
    Uses Pillow (MIT-CMU) when installed; returns [] cleanly otherwise.
    """
    if not raw_bytes or len(raw_bytes) > 15 * 1024 * 1024:
        return []
    has_gps = False
    has_camera = False
    try:
        import io
        from PIL import Image  # type: ignore

        with Image.open(io.BytesIO(raw_bytes)) as img:
            exif = img.getexif()
            if exif:
                gps_ifd = None
                try:
                    gps_ifd = exif.get_ifd(_GPS_IFD_TAG)
                except Exception:
                    gps_ifd = exif.get(_GPS_IFD_TAG)
                if isinstance(gps_ifd, dict) and any(k in gps_ifd for k in (1, 2, 3, 4)):
                    has_gps = True
                elif gps_ifd:
                    has_gps = True
                if any(exif.get(tag) for tag in _CAMERA_TAGS):
                    has_camera = True
    except Exception:
        return []

    if not has_gps:
        return []

    detail = "GPS coordinates" + (" and camera model" if has_camera else "")
    safe_name = rel_path.split("/")[-1][:80]
    return [
        Finding(
            id=f"{prefix}-{abs(hash(rel_path)) % 100000}",
            kind="location",
            severity="medium",
            platform=platform,
            title=f"Photo '{safe_name}' contains embedded {detail} in EXIF metadata",
            why=(
                "Photos uploaded to personal websites, GitHub repos, or forums that do not strip EXIF "
                "carry exact latitude/longitude of where they were taken (often home or workplace)."
            ),
            fix=(
                "Strip EXIF/GPS metadata before publishing photos (e.g. macOS Preview export without "
                "location, or disable location tagging on your camera)."
            ),
            excerpt="",  # never copy raw GPS coordinates
            source_url=rel_path,
            verdict="Gradual Review / Archive",
        )
    ]


# ── Git history secret scanning (gitleaks MIT, optional detect-secrets Apache-2.0) ──
def scan_git_repo_secrets(
    repo_path: str,
    *,
    platform: str = "Local Git Repo",
    prefix: str = "gitsec",
    timeout_s: float = 10.0,
) -> List[Finding]:
    """Scan a local git repository (including commit history) for leaked credentials.

    Uses `gitleaks` (MIT) if on PATH, falling back to `detect-secrets` (Apache-2.0) if installed.
    Runs 100% offline. Masks every match so raw credentials never enter findings.
    """
    import json
    import shutil
    import subprocess
    from pathlib import Path

    rp = Path(repo_path)
    if not rp.is_dir():
        return []

    findings: List[Finding] = []
    seen: set = set()
    repo_name = rp.name

    gitleaks_bin = shutil.which("gitleaks")
    if gitleaks_bin:
        try:
            proc = subprocess.run(
                [
                    gitleaks_bin,
                    "detect",
                    "--source",
                    str(rp),
                    "--no-banner",
                    "--redact",
                    "--report-format",
                    "json",
                    "--report-path",
                    "-",
                    "--exit-code",
                    "0",
                ],
                capture_output=True,
                text=True,
                timeout=timeout_s,
                check=False,
            )
            raw_out = (proc.stdout or "").strip()
            if raw_out.startswith("["):
                items = json.loads(raw_out)
                for item in items[:15]:
                    rule = str(item.get("Description") or item.get("RuleID") or "Secret")
                    fpath = str(item.get("File") or "")
                    commit = str(item.get("Commit") or "")[:8]
                    key = (rule, fpath, commit)
                    if key in seen:
                        continue
                    seen.add(key)
                    loc = f"{repo_name}/{fpath}" + (f" (commit {commit})" if commit else "")
                    findings.append(
                        Finding(
                            id=f"{prefix}-{len(findings) + 1}",
                            kind="secret",
                            severity="high",
                            platform=platform,
                            title=f"{rule} found in git history of {repo_name}",
                            why=(
                                "Credentials committed to git history stay recoverable even after deleting "
                                "the file in a later commit. If this repo is pushed publicly, automated "
                                "scanners find exposed keys within minutes."
                            ),
                            fix=(
                                "Revoke and rotate the credential first, then scrub it from git history "
                                "(e.g. `git filter-repo`) before pushing."
                            ),
                            excerpt=f"[REDACTED] in {loc[:120]}",
                            source_url=loc,
                            verdict="Gradual Review / Archive",
                        )
                    )
                return findings
        except Exception:
            pass

    # Optional Apache-2.0 fallback: Yelp detect-secrets
    try:
        from detect_secrets.core.secrets_collection import SecretsCollection  # type: ignore
        from detect_secrets.settings import default_settings  # type: ignore

        secrets = SecretsCollection()
        with default_settings():
            for child in list(rp.glob("*"))[:40]:
                if child.is_file() and child.stat().st_size < 250_000:
                    secrets.scan_file(str(child))
        for fname, sec_set in secrets.data.items():
            for sec in list(sec_set)[:3]:
                rel = Path(fname).name
                key = (sec.type, rel)
                if key in seen:
                    continue
                seen.add(key)
                findings.append(
                    Finding(
                        id=f"{prefix}-ds-{len(findings) + 1}",
                        kind="secret",
                        severity="high",
                        platform=platform,
                        title=f"{sec.type} detected in {repo_name}/{rel}",
                        why="Possible credential in repository file; if pushed publicly, scanners harvest it quickly.",
                        fix="Revoke/rotate if real, move to environment variables, and add the file to .gitignore.",
                        excerpt=f"[REDACTED] in {repo_name}/{rel}",
                        source_url=f"{repo_name}/{rel}",
                        verdict="Gradual Review / Archive",
                    )
                )
    except Exception:
        pass

    return findings

