"""Autonomous Footprint Investigation Engine for Optic for Hermes.

Instead of waiting on multi-turn manual prompts, this engine executes a full
logged-out, first-party footprint investigation autonomously in one run:

1. Optional local self-discovery (git user.name/email, candidate resume files
   and official social export ZIPs in ~/Downloads, ~/Desktop, ~/Documents —
   never reads DMs or unrelated files).
2. Cross-platform handle expansion & logged-out reachability checks (flags
   reused/forgotten accounts across 12+ platforms; never scrapes LinkedIn).
3. Live public-surface extraction (GitHub REST API repos/bio/email exposure,
   Reddit public JSON posts/comments/subreddits, Hacker News public API, and
   personal website metadata — all scrubbed through PiiRedactor locally).
4. Cross-document consistency scan (if resume/LinkedIn/bio documents provided).
5. Local zero-knowledge archive scrubbing (if local archive path provided).
6. Multi-lens InferenceReport synthesis with a step-by-step execution trace.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .analyzer import run_optic_analysis
from .consistency import scan_consistency
from .handles import PUBLIC_PROFILE_URLS, check_handles
from .schemas import normalize_lens, normalize_region, validate_start_session
from .scrubber import (
    DEFAULT_MAX_ARCHIVE_FILES,
    DEFAULT_MAX_ARCHIVE_MB,
    DEFAULT_MAX_OUTBOUND_KB,
    PiiRedactor,
    scrub_local_source,
)
from .storage import new_id, now_iso, save_report, save_session

_UA = "OpticAutonomousAudit/0.2 (first-party logged-out self-audit)"
_AUTO_EXPAND_PLATFORMS = (
    "github",
    "x",
    "reddit",
    "instagram",
    "hackernews",
    "youtube",
    "medium",
    "substack",
    "bluesky",
)

_ARCHIVE_NAME_HINTS = (
    "twitter",
    "x-archive",
    "instagram",
    "facebook",
    "linkedin",
    "reddit",
    "takeout",
)
_RESUME_NAME_HINTS = ("resume", "cv", "curriculum_vitae", "bio")


def _http_get_json(url: str, timeout: float = 6.0) -> Optional[Any]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(250_000).decode("utf-8", errors="replace")
            return json.loads(raw)
    except Exception:
        return None


def _http_get_html_summary(url: str, timeout: float = 6.0) -> Optional[Dict[str, str]]:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _UA,
            "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            html = resp.read(120_000).decode("utf-8", errors="replace")
    except Exception:
        return None

    title_m = re.search(r"<title[^>]*>(.*?)</title>", html, flags=re.I | re.S)
    desc_m = re.search(
        r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']+)["\']',
        html,
        flags=re.I,
    )
    if not desc_m:
        desc_m = re.search(
            r'<meta[^>]+property=["\']og:description["\'][^>]+content=["\']([^"\']+)["\']',
            html,
            flags=re.I,
        )
    cleaned = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.I | re.S)
    cleaned = re.sub(r"<[^>]+>", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return {
        "url": url,
        "title": re.sub(r"\s+", " ", title_m.group(1)).strip()[:180] if title_m else "",
        "description": re.sub(r"\s+", " ", desc_m.group(1)).strip()[:320] if desc_m else "",
        "excerpt": cleaned[:1000],
    }


def discover_local_footprint() -> Dict[str, Any]:
    """Safely discover first-party identity hints and candidate files on the local machine.

    Reads only `git config` metadata and filenames in `~/Downloads`, `~/Desktop`,
    and `~/Documents` — never opens private DMs or uploads raw files.
    """
    git_name = ""
    git_email = ""
    git_handle = ""
    try:
        git_name = subprocess.check_output(
            ["git", "config", "--global", "user.name"], text=True, timeout=2, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        pass
    try:
        git_email = subprocess.check_output(
            ["git", "config", "--global", "user.email"], text=True, timeout=2, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        pass
    if git_email:
        # Handle GitHub noreply emails like 12345+octocat@users.noreply.github.com
        m = re.match(r"^(?:\d+\+)?([A-Za-z0-9_-]+)@users\.noreply\.github\.com$", git_email, re.I)
        if m:
            git_handle = m.group(1)
        elif "@" in git_email:
            local_part = git_email.split("@", 1)[0]
            if re.fullmatch(r"[A-Za-z0-9_.-]{2,30}", local_part):
                git_handle = local_part

    candidate_archives: List[Dict[str, Any]] = []
    candidate_resumes: List[Dict[str, Any]] = []
    home = Path.home()
    for folder_name in ("Downloads", "Desktop", "Documents"):
        folder = home / folder_name
        try:
            if not folder.is_dir():
                continue
            entries = sorted(folder.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            continue
        for p in entries[:150]:
            low = p.name.lower()
            try:
                if p.is_file() and p.suffix.lower() == ".zip" and any(h in low for h in _ARCHIVE_NAME_HINTS):
                    candidate_archives.append({
                        "name": p.name,
                        "path": str(p),
                        "sizeMb": round(p.stat().st_size / (1024 * 1024), 2),
                    })
                elif (
                    p.is_file()
                    and p.suffix.lower() in (".txt", ".md")
                    and any(h in low for h in _RESUME_NAME_HINTS)
                ):
                    candidate_resumes.append({
                        "name": p.name,
                        "path": str(p),
                        "sizeKb": round(p.stat().st_size / 1024, 1),
                    })
            except OSError:
                continue

    return {
        "gitIdentity": {
            "name": git_name or None,
            "emailDomain": git_email.split("@", 1)[1] if "@" in git_email else None,
            "inferredHandle": git_handle or None,
        },
        "candidateArchives": candidate_archives[:10],
        "candidateResumes": candidate_resumes[:10],
    }


def parse_handle_specs(raw_handles: Any) -> List[Dict[str, Any]]:
    """Parse flexible handle input: list of dicts, list of strings, or comma-separated string.

    Accepts forms like:
    - ``"octocat"`` (expands to a primary handle across major surfaces)
    - ``"github:octocat, x:octocat, reddit:octo_dev"``
    - ``[{"platform": "GitHub", "handle": "octocat"}, ...]``
    """
    parsed: List[Dict[str, Any]] = []
    if isinstance(raw_handles, str):
        tokens = [t.strip() for t in re.split(r"[,\n;]+", raw_handles) if t.strip()]
    elif isinstance(raw_handles, list):
        tokens = raw_handles
    else:
        tokens = []

    for item in tokens:
        if isinstance(item, dict):
            plat = str(item.get("platform") or "").strip()
            h = str(item.get("handle") or "").strip().lstrip("@")
            if plat and h:
                parsed.append({
                    "platform": plat,
                    "handle": h,
                    "status": str(item.get("status") or "active"),
                    "used_in_last_5_years": bool(item.get("used_in_last_5_years", True)),
                    "is_pseudonymous": bool(item.get("is_pseudonymous", False)),
                })
        elif isinstance(item, str):
            s = item.strip()
            if not s:
                continue
            if ":" in s and not s.startswith(("http://", "https://")):
                plat, h = s.split(":", 1)
                plat = plat.strip()
                h = h.strip().lstrip("@")
                if plat and h:
                    parsed.append({"platform": plat, "handle": h, "status": "active"})
            else:
                h = s.lstrip("@")
                if h:
                    parsed.append({"platform": "GitHub", "handle": h, "status": "active", "_autoExpand": True})
    return parsed


def _extract_github_public(handle: str, redactor: PiiRedactor) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract logged-out public profile + top recent repos from GitHub REST API."""
    profile = _http_get_json(f"https://api.github.com/users/{handle}")
    if not isinstance(profile, dict) or profile.get("message") == "Not Found":
        return [], {"found": False}

    snippets: List[Dict[str, Any]] = []
    bio = str(profile.get("bio") or "").strip()
    company = str(profile.get("company") or "").strip()
    location = str(profile.get("location") or "").strip()
    blog = str(profile.get("blog") or "").strip()
    pub_email = str(profile.get("email") or "").strip()
    tw = str(profile.get("twitter_username") or "").strip()

    summary_parts = [f"GitHub profile @{handle}:"]
    if bio:
        summary_parts.append(f"Bio: {bio}.")
    if company:
        summary_parts.append(f"Company: {company}.")
    if location:
        summary_parts.append(f"Location: {location}.")
    if blog:
        summary_parts.append(f"Website: {blog}.")
    if pub_email:
        summary_parts.append(f"Public email exposed: {pub_email}.")
    if tw:
        summary_parts.append(f"Linked X handle: @{tw}.")
    summary_parts.append(
        f"Public repos: {profile.get('public_repos', 0)}, Followers: {profile.get('followers', 0)}."
    )

    raw_summary = " ".join(summary_parts)
    redacted_summary = redactor.redact(raw_summary)
    snippets.append({
        "id": f"gh-profile-{handle}",
        "platform": "GitHub",
        "sourceFile": f"https://github.com/{handle}",
        "date": str(profile.get("updated_at") or "")[:10] or None,
        "text": redacted_summary[:800],
        "triageScore": 85 if pub_email or not bio else 65,
        "culturalHint": False,
        "piiPresentOriginally": bool(pub_email),
    })

    repos = _http_get_json(f"https://api.github.com/users/{handle}/repos?sort=updated&per_page=8")
    repo_summaries: List[str] = []
    languages: List[str] = []
    if isinstance(repos, list):
        for r in repos[:8]:
            if not isinstance(r, dict):
                continue
            rname = r.get("name", "")
            rdesc = (r.get("description") or "No description").strip()
            rlang = r.get("language") or "Unspecified"
            stars = r.get("stargazers_count", 0)
            fork = " (fork)" if r.get("fork") else ""
            languages.append(rlang)
            repo_summaries.append(f"{rname}{fork} [{rlang}, ★{stars}]: {rdesc}")
        if repo_summaries:
            repo_text = "Recent GitHub repositories: " + " | ".join(repo_summaries)
            snippets.append({
                "id": f"gh-repos-{handle}",
                "platform": "GitHub",
                "sourceFile": f"https://github.com/{handle}?tab=repositories",
                "date": str(repos[0].get("pushed_at") or "")[:10] if repos else None,
                "text": redactor.redact(repo_text)[:800],
                "triageScore": 75,
                "culturalHint": False,
                "piiPresentOriginally": False,
            })

    meta = {
        "found": True,
        "publicRepos": profile.get("public_repos", 0),
        "followers": profile.get("followers", 0),
        "hasBio": bool(bio),
        "publicEmailExposed": bool(pub_email),
        "linkedTwitter": tw or None,
        "blog": blog or None,
        "topLanguages": sorted(set(l for l in languages if l and l != "Unspecified"))[:6],
    }
    return snippets, meta


def _extract_reddit_public(handle: str, redactor: PiiRedactor) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract logged-out public Reddit profile and recent comments/posts."""
    about = _http_get_json(f"https://www.reddit.com/user/{handle}/about.json")
    if not isinstance(about, dict) or "data" not in about:
        return [], {"found": False}

    snippets: List[Dict[str, Any]] = []
    subreddits: set[str] = set()
    comments = _http_get_json(f"https://www.reddit.com/user/{handle}/comments.json?limit=10")
    children = ((comments or {}).get("data") or {}).get("children") or []
    for idx, child in enumerate(children[:10], start=1):
        d = (child or {}).get("data") or {}
        body = str(d.get("body") or "").strip()
        sub = str(d.get("subreddit") or "")
        if sub:
            subreddits.add(sub)
        if len(body) >= 15:
            raw = f"r/{sub}: {body[:400]}"
            redacted = redactor.redact(raw)
            snippets.append({
                "id": f"rd-comment-{idx}",
                "platform": "Reddit",
                "sourceFile": f"https://www.reddit.com/user/{handle}",
                "date": None,
                "text": redacted[:600],
                "triageScore": 60,
                "culturalHint": False,
                "piiPresentOriginally": raw != redacted,
            })

    if subreddits:
        snippets.insert(0, {
            "id": f"rd-summary-{handle}",
            "platform": "Reddit",
            "sourceFile": f"https://www.reddit.com/user/{handle}",
            "date": None,
            "text": f"Public Reddit activity for @{handle} spans subreddits: {', '.join(sorted(subreddits)[:12])}.",
            "triageScore": 70,
            "culturalHint": False,
            "piiPresentOriginally": False,
        })
    return snippets, {"found": True, "subreddits": sorted(subreddits)[:12], "commentsSampled": len(children)}


def _extract_hn_public(handle: str, redactor: PiiRedactor) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Extract logged-out public Hacker News user profile."""
    user = _http_get_json(f"https://hacker-news.firebaseio.com/v0/user/{handle}.json")
    if not isinstance(user, dict) or not user.get("id"):
        return [], {"found": False}
    about = re.sub(r"<[^>]+>", " ", str(user.get("about") or "")).strip()
    raw = f"Hacker News profile '{handle}' (karma: {user.get('karma', 0)}): {about or 'No bio listed.'}"
    redacted = redactor.redact(raw)
    snippet = {
        "id": f"hn-profile-{handle}",
        "platform": "Hacker News",
        "sourceFile": f"https://news.ycombinator.com/user?id={handle}",
        "date": None,
        "text": redacted[:600],
        "triageScore": 65,
        "culturalHint": False,
        "piiPresentOriginally": raw != redacted,
    }
    return [snippet], {"found": True, "karma": user.get("karma", 0), "hasAbout": bool(about)}


def run_autonomous_audit(
    *,
    lens: str,
    intended_signal: str,
    region: str = "global",
    age_18_affirmed: bool = False,
    first_party_consent: bool = False,
    handles: Any = None,
    website_url: str = "",
    self_names: Iterable[str] = (),
    resume_text: str = "",
    resume_path: str = "",
    linkedin_text: str = "",
    linkedin_path: str = "",
    archive_path: str = "",
    quick_text: str = "",
    auto_expand_handles: bool = True,
    probe_public_urls: bool = True,
    llm_client: Any = None,
    use_llm: bool = True,
    max_archive_mb: int = DEFAULT_MAX_ARCHIVE_MB,
    max_archive_files: int = DEFAULT_MAX_ARCHIVE_FILES,
    max_outbound_kb: int = DEFAULT_MAX_OUTBOUND_KB,
) -> Dict[str, Any]:
    """Execute a complete autonomous first-party Optic investigation in one pass."""
    t0 = time.monotonic()
    validated = validate_start_session(
        lens=lens,
        intended_signal=intended_signal,
        region=region,
        age_18_affirmed=age_18_affirmed,
        first_party_consent=first_party_consent,
    )
    norm_lens = validated["lens"]
    norm_region = validated["region"]
    signal = validated["intendedSignal"]

    trace: List[Dict[str, Any]] = []

    def log_step(code: str, status: str, detail: str) -> None:
        trace.append({
            "step": len(trace) + 1,
            "code": code,
            "status": status,
            "detail": detail,
            "elapsedMs": int((time.monotonic() - t0) * 1000),
        })

    log_step("GATE_OK", "ok", f"18+ & first-party consent verified | lens={norm_lens} | region={norm_region}")

    # 1. Normalize & expand handles autonomously
    parsed_handles = parse_handle_specs(handles)
    seed_handles: List[str] = []
    for h in parsed_handles:
        if h["handle"].lower() not in seed_handles:
            seed_handles.append(h["handle"].lower())

    expanded_handles = list(parsed_handles)
    if auto_expand_handles and seed_handles:
        primary = seed_handles[0]
        existing_plats = {h["platform"].strip().lower() for h in expanded_handles}
        added = 0
        for plat in _AUTO_EXPAND_PLATFORMS:
            if plat not in existing_plats:
                expanded_handles.append({
                    "platform": plat,
                    "handle": primary,
                    "status": "active",
                    "_autoExpanded": True,
                })
                added += 1
        if added:
            log_step("EXPAND_SURFACES", "ok", f"Auto-expanded '@{primary}' across {added} additional public platforms")

    # 2. Logged-out public reachability + handle reuse audit
    handle_result: Optional[Dict[str, Any]] = None
    if expanded_handles:
        raw_check = check_handles(expanded_handles, lens=norm_lens, probe_public_urls=probe_public_urls)
        # Keep explicitly supplied handles + any auto-expanded handles that actually exist publicly
        explicit_set = {(h["platform"].lower(), h["handle"].lower()) for h in parsed_handles}
        filtered_handles = []
        discovered_extra = 0
        for entry in raw_check["handles"]:
            key = (entry["platform"].lower(), entry["handle"].lower())
            if key in explicit_set or entry.get("visibility") == "public_reachable":
                filtered_handles.append(entry)
                if key not in explicit_set:
                    discovered_extra += 1
        # Recompute clean handle check on the real surface set (without re-probing)
        handle_result = {
            **raw_check,
            "handles": filtered_handles,
            "totalHandles": len(filtered_handles),
            "discoveredAdditionalPublicProfiles": discovered_extra,
        }
        log_step(
            "PROBE_HANDLES",
            "ok",
            f"Checked {len(expanded_handles)} surface(s): {len(filtered_handles)} active/relevant, "
            f"{discovered_extra} extra public profile(s) discovered via handle reuse",
        )
    else:
        log_step("PROBE_HANDLES", "skip", "No handles supplied")

    # 3. Autonomous live extraction from public APIs (GitHub, Reddit, HN, Website)
    redactor = PiiRedactor(self_names=self_names, self_handles=seed_handles)
    collected_snippets: List[Dict[str, Any]] = []
    extraction_meta: Dict[str, Any] = {}

    if probe_public_urls and handle_result:
        seen_extracts: set[Tuple[str, str]] = set()
        for entry in handle_result["handles"]:
            plat = entry.get("normalizedPlatform", "")
            h = entry.get("handle", "")
            if not h or (plat, h.lower()) in seen_extracts:
                continue
            seen_extracts.add((plat, h.lower()))

            if plat == "github":
                snips, meta = _extract_github_public(h, redactor)
                if meta.get("found"):
                    collected_snippets.extend(snips)
                    extraction_meta[f"github:{h}"] = meta
                    log_step(
                        "EXTRACT_GITHUB",
                        "ok",
                        f"GitHub @{h}: {meta['publicRepos']} repos, bio={'yes' if meta['hasBio'] else 'no'}, "
                        f"publicEmail={'EXPOSED' if meta['publicEmailExposed'] else 'hidden'}",
                    )
                    if meta.get("blog") and not website_url:
                        website_url = str(meta["blog"])
            elif plat == "reddit":
                snips, meta = _extract_reddit_public(h, redactor)
                if meta.get("found"):
                    collected_snippets.extend(snips)
                    extraction_meta[f"reddit:{h}"] = meta
                    log_step(
                        "EXTRACT_REDDIT",
                        "ok",
                        f"Reddit u/{h}: {meta['commentsSampled']} public comments across {len(meta['subreddits'])} subreddit(s)",
                    )
            elif plat == "hackernews":
                snips, meta = _extract_hn_public(h, redactor)
                if meta.get("found"):
                    collected_snippets.extend(snips)
                    extraction_meta[f"hn:{h}"] = meta
                    log_step("EXTRACT_HN", "ok", f"Hacker News '{h}': karma={meta['karma']}")

    if probe_public_urls and website_url:
        site = _http_get_html_summary(website_url)
        if site and (site.get("title") or site.get("excerpt")):
            raw_site = f"Personal website ({site['url']}): Title='{site['title']}'. Description='{site['description']}'. Excerpt: {site['excerpt'][:500]}"
            redacted_site = redactor.redact(raw_site)
            collected_snippets.append({
                "id": "web-site-1",
                "platform": "Personal Website",
                "sourceFile": site["url"],
                "date": None,
                "text": redacted_site[:800],
                "triageScore": 78,
                "culturalHint": False,
                "piiPresentOriginally": raw_site != redacted_site,
            })
            extraction_meta["website"] = {"url": site["url"], "title": site["title"]}
            log_step("EXTRACT_WEBSITE", "ok", f"Fetched personal site: {site['url']}")

    # 4. Cross-document consistency scan (Resume vs LinkedIn / Bio)
    doc_a = (resume_text or "").strip()
    doc_b = (linkedin_text or "").strip()
    if not doc_a and resume_path:
        p = Path(resume_path).expanduser()
        if p.is_file():
            doc_a = p.read_text(encoding="utf-8", errors="replace")
    if not doc_b and linkedin_path:
        p = Path(linkedin_path).expanduser()
        if p.is_file():
            doc_b = p.read_text(encoding="utf-8", errors="replace")

    consistency_result: Optional[Dict[str, Any]] = None
    if doc_a and doc_b:
        consistency_result = scan_consistency(
            doc_a, doc_b, doc_a_label="Resume / Primary Doc", doc_b_label="LinkedIn / Public Profile"
        )
        log_step(
            "CONSISTENCY_SCAN",
            "ok",
            f"Consistency score {consistency_result['consistencyScore']}/100 "
            f"({consistency_result['mismatchCount']} mismatch(es))",
        )
    elif doc_a or doc_b:
        # Include single document as scrubbed quick text for narrative analysis
        extra = doc_a or doc_b
        quick_text = (quick_text + "\n\n" + redactor.redact(extra[:6000])).strip()
        log_step("DOC_INGEST", "ok", "Ingested single profile/resume document (redacted locally)")

    # 5. Local Zero-Knowledge Archive Scrubbing
    scrub_result_dict: Optional[Dict[str, Any]] = None
    if archive_path:
        try:
            sc = scrub_local_source(
                archive_path,
                self_names=self_names,
                self_handles=seed_handles,
                max_archive_mb=max_archive_mb,
                max_archive_files=max_archive_files,
                max_outbound_kb=max_outbound_kb,
            )
            scrub_result_dict = sc.to_dict()
            collected_snippets.extend(scrub_result_dict["outboundPayload"]["snippets"])
            tel = scrub_result_dict["telemetry"]
            log_step(
                "SCRUB_ARCHIVE",
                "ok",
                f"Scrubbed {tel['filesExtracted']} file(s), dropped {tel['dmsDiscardedLocally']} DM(s), "
                f"redacted {tel['piiRedaction']['totalRedactions']} PII token(s)",
            )
        except Exception as exc:
            log_step("SCRUB_ARCHIVE", "warn", f"Archive scrub skipped: {exc}")

    # 6. Multi-Lens Synthesis -> Canonical InferenceReport
    log_step("SYNTHESIZE", "ok", f"Running {norm_lens} lens inference over {len(collected_snippets)} redacted artifact(s)")
    analysis = run_optic_analysis(
        lens=norm_lens,
        region=norm_region,
        intended_signal=signal,
        handle_check=handle_result,
        consistency_scan=consistency_result,
        scrubbed_snippets=collected_snippets,
        quick_text=redactor.redact(quick_text[:12000]) if quick_text else "",
        llm_client=llm_client,
        use_llm=use_llm,
    )

    session_id = new_id("opt")
    report = analysis["report"]
    save_report(report)
    save_session({
        "sessionId": session_id,
        **validated,
        "createdAt": now_iso(),
        "handleCheck": handle_result,
        "consistencyScan": consistency_result,
        "scrubbedArchive": scrub_result_dict,
        "extractionMeta": extraction_meta,
        "executionTrace": trace,
        "lastScanId": report["scanId"],
    })
    log_step("COMPLETE", "ok", f"Saved report {report['scanId']} via {analysis['engine']}")

    return {
        "sessionId": session_id,
        "report": report,
        "anonymizedCard": analysis["anonymizedCard"],
        "engine": analysis["engine"],
        "boundary": analysis["boundary"],
        "executionTrace": trace,
        "extractionMeta": extraction_meta,
        "handleCheck": handle_result,
        "consistencyScan": consistency_result,
        "piiRedactionStats": redactor.stats(),
        "scrubTelemetry": scrub_result_dict["telemetry"] if scrub_result_dict else None,
    }
