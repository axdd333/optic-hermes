"""'Are these you?' checks driven by the WhatsMyName site list.

The data file is CC BY-SA 4.0 and lives under third_party/copyleft/whatsmyname
so it can be removed. Only a short allowlist is queried, and only for a handle
the user already confirmed. A hit is a question, never an automatic confirmation.
Sites Optic already checks itself (GitHub, Hacker News, Reddit, Bluesky) are
not in the allowlist.

Sherlock, Maigret and Blackbird consume the same kind of site list. Shipping
their full codebases would duplicate this check and, for several of them, fan
out across hundreds of hosts. The allowlist is the bounded version.
"""

from __future__ import annotations

import json
import urllib.parse
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List

_DATA = Path(__file__).resolve().parent.parent / "third_party" / "copyleft" / "whatsmyname" / "wmn-data.json"

# Official hosts only. Order is the query order; the audit stops at _CAP.
_ALLOW = (
    "gitlab",
    "keybase",
    "pypi",
    "huggingface",
    "npm",
    "dev.to",
    "medium",
    "codeberg",
)
_PLATFORM = {
    "gitlab": "gitlab",
    "keybase": "keybase",
    "pypi": "pypi",
    "huggingface": "huggingface",
    "npm": "npm",
    "dev.to": "devto",
    "medium": "medium",
    "codeberg": "codeberg",
}
_CAP = 8


@lru_cache(maxsize=1)
def _sites() -> Dict[str, Dict[str, Any]]:
    try:
        data = json.loads(_DATA.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    rows = data.get("sites") if isinstance(data, dict) else data
    out: Dict[str, Dict[str, Any]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip().lower()
        uri = str(row.get("uri_check") or "")
        if name in _PLATFORM and uri.startswith("https://") and "{account}" in uri:
            out[name] = row
    return out


def _hit(body: str, status: int, site: Dict[str, Any], account: str) -> bool:
    try:
        e_code = int(site.get("e_code") or 0)
        m_code = int(site.get("m_code") or 0)
    except (TypeError, ValueError):
        return False
    e_string = str(site.get("e_string") or "").replace("{account}", account)
    m_string = str(site.get("m_string") or "").replace("{account}", account)
    if m_code and status == m_code and m_string and m_string in (body or ""):
        return False
    if status != e_code:
        return False
    if e_string and e_string not in (body or ""):
        return False
    return True


def username_search(ctx: Any, handle: str) -> Any:
    from ..sources import S_OK, S_SKIPPED, S_UNAVAILABLE, SourceResult

    account = (handle or "").strip().lstrip("@")
    r = SourceResult("Username search", f"@{account}" if account else "")
    if not account or "@" in account or not _sites():
        r.status = S_SKIPPED
        r.detail = "no confirmed username to check"
        return r
    hits: List[Dict[str, str]] = []
    checked = errors = 0
    for name in _ALLOW:
        if checked >= _CAP:
            break
        site = _sites().get(name)
        if not site:
            continue
        url = site["uri_check"].replace("{account}", urllib.parse.quote(account, safe=""))
        try:
            res = ctx.f.get(url, accept="application/json,text/html;q=0.9,*/*;q=0.8", max_bytes=80_000)
        except Exception:
            errors += 1
            continue
        code = int(res.http_status or 0)
        body = res.text() if getattr(res, "body", b"") else ""
        if code == 0 and getattr(res, "status", "") not in ("ok", "not_found"):
            errors += 1
            continue
        checked += 1
        if _hit(body, code, site, account):
            plat = _PLATFORM[name]
            hits.append({
                "platform": plat,
                "target": f"@{account}",
                "url": url.split("?", 1)[0],
                "status": "ok",
                "reason": "Same username on a site from the WhatsMyName list. Optic can't tell if it's you.",
            })
    r.meta["accountHits"] = hits
    r.meta["sitesChecked"] = checked
    if checked == 0 and errors:
        r.status = S_UNAVAILABLE
        r.detail = "username sites did not answer"
    else:
        r.status = S_OK
        r.detail = f"{len(hits)} possible match(es) across {checked} site(s)"
    return r


def schedule_username_checks(plan: Any, ctx: Any, add: Any) -> None:
    handle = ""
    for h in getattr(plan, "handles", None) or []:
        hh = str(h.get("handle") or "").strip().lstrip("@")
        if hh and "@" not in hh:
            handle = hh
            break
    if not handle:
        return
    add(f"wmn:{handle.lower()}", lambda hh=handle: username_search(ctx, hh))
