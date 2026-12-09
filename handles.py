"""Stage-1 Handle & Surface Inventory + Logged-Out Public Visibility Checker.

Checks user-supplied first-party handles strictly logged out (no authenticated
scraping, and explicitly skips LinkedIn scraping per Optic's compliance rules).
Also detects cross-platform handle reuse and generates the 5-year DS-160 handle
inventory checklist for the Visa lens.
"""

from __future__ import annotations

import urllib.error
import urllib.request
from collections import defaultdict
from typing import Any, Dict, List, Optional

from .lenses import DS160_PLATFORMS, OTHER_PLATFORMS

# Logged-out public profile URL templates (no auth cookies, no LinkedIn scraping)
PUBLIC_PROFILE_URLS: Dict[str, str] = {
    "github": "https://github.com/{handle}",
    "x": "https://x.com/{handle}",
    "twitter": "https://x.com/{handle}",
    "reddit": "https://www.reddit.com/user/{handle}/",
    "instagram": "https://www.instagram.com/{handle}/",
    "youtube": "https://www.youtube.com/@{handle}",
    "tiktok": "https://www.tiktok.com/@{handle}",
    "threads": "https://www.threads.net/@{handle}",
    "bluesky": "https://bsky.app/profile/{handle}",
    "medium": "https://medium.com/@{handle}",
    "substack": "https://{handle}.substack.com",
    "hackernews": "https://news.ycombinator.com/user?id={handle}",
    "quora": "https://www.quora.com/profile/{handle}",
}

# Platforms we intentionally do NOT scrape (user pastes profile text or archive instead)
NO_SCRAPE_PLATFORMS = {"linkedin", "facebook", "discord", "whatsapp"}


def _normalize_platform(name: str) -> str:
    low = (name or "").strip().lower()
    aliases = {
        "x (twitter)": "x",
        "twitter": "x",
        "hacker news": "hackernews",
        "hn": "hackernews",
        "ig": "instagram",
        "li": "linkedin",
        "gh": "github",
    }
    return aliases.get(low, low)


def _probe_logged_out(url: str, timeout: float = 5.0) -> Dict[str, Any]:
    """Perform a single logged-out HTTP check with no cookies or credentials."""
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "User-Agent": "OpticSelfAudit/0.1 (logged-out public visibility check)",
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = getattr(resp, "status", 200)
            body_sample = resp.read(4096).decode("utf-8", errors="ignore").lower()
            if "this account is private" in body_sample or "protected tweets" in body_sample:
                visibility = "private_or_locked"
            elif "page not found" in body_sample or "this account doesn’t exist" in body_sample:
                visibility = "not_found"
            else:
                visibility = "public_reachable"
            return {"statusCode": status, "visibility": visibility}
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return {"statusCode": 404, "visibility": "not_found"}
        if exc.code in (401, 403):
            return {"statusCode": exc.code, "visibility": "gated_or_rate_limited"}
        return {"statusCode": exc.code, "visibility": "indeterminate"}
    except Exception as exc:
        return {"statusCode": None, "visibility": "unreachable", "note": type(exc).__name__}


def check_handles(
    handles: List[Dict[str, Any]],
    *,
    lens: str = "career",
    probe_public_urls: bool = True,
) -> Dict[str, Any]:
    """Audit a user's first-party handle inventory.

    Each item in ``handles`` should be a dict with:
    ``platform`` (str), ``handle`` (str), optional ``status`` (active|dormant|deleted),
    optional ``used_in_last_5_years`` (bool), optional ``is_pseudonymous`` (bool).
    """
    results: List[Dict[str, Any]] = []
    by_handle_lower: Dict[str, List[str]] = defaultdict(list)
    pseudonymous_handles: set[str] = set()
    dormant_public: List[Dict[str, Any]] = []

    for item in handles:
        if not isinstance(item, dict):
            continue
        raw_platform = str(item.get("platform") or "").strip()
        raw_handle = str(item.get("handle") or "").strip().lstrip("@")
        if not raw_platform or not raw_handle:
            continue
        norm_platform = _normalize_platform(raw_platform)
        status = str(item.get("status") or "active").strip().lower()
        used_5y = bool(item.get("used_in_last_5_years", True))
        is_pseudo = bool(item.get("is_pseudonymous", False))

        by_handle_lower[raw_handle.lower()].append(raw_platform)
        if is_pseudo:
            pseudonymous_handles.add(raw_handle.lower())

        entry: Dict[str, Any] = {
            "platform": raw_platform,
            "normalizedPlatform": norm_platform,
            "handle": raw_handle,
            "status": status,
            "usedInLast5Years": used_5y,
            "isPseudonymous": is_pseudo,
        }

        if norm_platform in NO_SCRAPE_PLATFORMS:
            entry["visibility"] = "not_scraped_by_policy"
            entry["note"] = (
                f"Optic does not scrape {raw_platform}. Paste profile text or use a local export instead."
            )
        elif norm_platform in PUBLIC_PROFILE_URLS:
            url = PUBLIC_PROFILE_URLS[norm_platform].format(handle=raw_handle)
            entry["url"] = url
            if probe_public_urls:
                probe = _probe_logged_out(url)
                entry.update(probe)
            else:
                entry["visibility"] = "unchecked_offline"
        else:
            entry["visibility"] = "manual_review"

        if status == "dormant" and entry.get("visibility") in ("public_reachable", "unchecked_offline"):
            dormant_public.append(entry)
        results.append(entry)

    # Detect username reuse across platforms (especially linking pseudonymous + real-name profiles)
    reused_handles: List[Dict[str, Any]] = []
    for h_low, platforms in by_handle_lower.items():
        unique_platforms = sorted(set(platforms))
        if len(unique_platforms) >= 2:
            reused_handles.append({
                "handle": h_low,
                "platforms": unique_platforms,
                "linksPseudonymousAccount": h_low in pseudonymous_handles,
                "riskNote": (
                    "Reusing the same handle across platforms allows a stranger or automated "
                    "search to correlate these accounts."
                ),
            })

    out: Dict[str, Any] = {
        "totalHandles": len(results),
        "handles": results,
        "reusedHandles": reused_handles,
        "dormantHandles": dormant_public,
    }

    if lens == "visa":
        covered = {r["normalizedPlatform"] for r in results}
        out["ds160Checklist"] = {
            "standardPlatforms": DS160_PLATFORMS,
            "otherCommonPlatforms": OTHER_PLATFORMS,
            "coveredNormalizedPlatforms": sorted(covered),
            "reminder": (
                "Form DS-160 asks for social media identifiers used during the past five years. "
                "Optic helps you organize a complete inventory — never omit required handles, and "
                "consult a licensed immigration attorney for any disclosure questions."
            ),
        }

    return out
