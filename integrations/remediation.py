"""Remediation links for the readout. Optic does not delete anything.

* JustDeleteMe (MIT) — deletion URLs for accounts the user already confirmed.
* Big Ass Data Broker Opt-Out List (CC BY-NC-SA) — shown on the privacy lens.
  The list is non-commercial; it lives under third_party/copyleft and the
  readout only points at the public opt-out pages.
* git-filter-repo — guidance only, and only when a credential was found.
  The tool is GPL-2.0 and is not bundled. Optic never rewrites git history.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

_JDM = Path(__file__).resolve().parent.parent / "third_party" / "jdm" / "sites.json"
_BROKERS = Path(__file__).resolve().parent.parent / "third_party" / "copyleft" / "badbool" / "README.md"

_NAMES = {
    "github": ("GitHub",),
    "x": ("Twitter", "X"),
    "hackernews": ("Hacker News",),
    "reddit": ("Reddit",),
    "linkedin": ("LinkedIn",),
    "instagram": ("Instagram",),
    "facebook": ("Facebook",),
    "bluesky": ("Bluesky",),
    "mastodon": ("Mastodon.social", "Mastodon"),
    "gitlab": ("GitLab",),
    "medium": ("Medium",),
    "youtube": ("YouTube",),
    "tiktok": ("TikTok",),
    "devto": ("DEV", "dev.to"),
}

_HISTORY = (
    "A credential showed up in what Optic read. Deleting the copy you can see does not remove it from git history. "
    "Optic will not rewrite your repositories. Rotate the credential first. If it was committed, git-filter-repo "
    "(a separate GPL-2.0 tool you install yourself) is the usual way to strip it from history you control. "
    "Force-pushing rewrites history for everyone who cloned the repo. This is not a suggestion to delete posts in bulk."
)


@lru_cache(maxsize=1)
def _jdm_index() -> Dict[str, Dict[str, Any]]:
    try:
        rows = json.loads(_JDM.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(row.get("name") or "").lower(): row for row in rows if isinstance(row, dict)}


def deletion_links(accounts: List[Dict[str, Any]], limit: int = 6) -> List[Dict[str, str]]:
    index = _jdm_index()
    out: List[Dict[str, str]] = []
    seen = set()
    for account in accounts or []:
        plat = str(account.get("platform") or "").lower()
        for name in _NAMES.get(plat, ()):
            row = index.get(name.lower())
            if not row or name.lower() in seen:
                continue
            seen.add(name.lower())
            out.append({
                "name": str(row.get("name") or name),
                "url": str(row.get("url") or ""),
                "difficulty": str(row.get("difficulty") or ""),
                "platform": plat,
            })
            break
        if len(out) >= limit:
            break
    return [row for row in out if row["url"]]


def broker_opt_outs(limit: int = 8) -> List[Dict[str, str]]:
    try:
        text = _BROKERS.read_text(encoding="utf-8")
    except OSError:
        return []
    sections: List[Dict[str, Any]] = []
    current: Dict[str, Any] | None = None
    for line in text.splitlines():
        if line.startswith("### "):
            if current:
                sections.append(current)
            current = {"title": line[4:].strip(), "body": []}
        elif current is not None:
            current["body"].append(line)
    if current:
        sections.append(current)
    out: List[Dict[str, str]] = []
    for section in sections:
        title = section["title"]
        if "☠" not in title:
            continue
        body = "\n".join(section["body"])
        match = re.search(r"\((https?://[^)\s]+)\)", body)
        if not match:
            continue
        name = re.sub(r"^[^\w(]+", "", title)
        name = re.sub(r"\s{2,}", " ", name).strip()
        out.append({"name": name, "url": match.group(1), "source": "Big Ass Data Broker Opt-Out List"})
        if len(out) >= limit:
            break
    return out


def build(*, lens: str, findings: List[Any], accounts: List[Dict[str, Any]]) -> Dict[str, Any]:
    privacy = lens in ("shadow", "privacy")
    secrets = any(getattr(f, "kind", "") == "secret" or (isinstance(f, dict) and f.get("kind") == "secret") for f in findings or [])
    block: Dict[str, Any] = {
        "accountDeletion": deletion_links(accounts),
        "dataBrokers": broker_opt_outs() if privacy else [],
        "history": _HISTORY if secrets else "",
        "note": "Optic does not close accounts, opt you out, or rewrite git history. These are links and steps for you to use if you want them.",
    }
    if not block["accountDeletion"] and not block["dataBrokers"] and not block["history"]:
        return {}
    return block
