"""Free, open, key-less public-data sources for the Optic footprint sweep.

Each source answers one question about the *user's own* public footprint and
returns a :class:`SourceResult` that says honestly whether the lookup worked.
A source that could not be reached is reported as such, and the analyzer then
refuses to treat silence as "clean".

Sources (all unauthenticated, read-only, free):

=============  ==============================================================
GitHub         REST API: profile, repos, public events (commit-email exposure),
               README secret scan, linked accounts
Hacker News    Firebase profile + Algolia full comment history
Reddit         public ``.json`` endpoints (often gated; reported honestly)
Bluesky        public AppView ``app.bsky`` XRPC (profile + author feed)
Mastodon       any instance's public ``/api/v1/accounts/lookup`` + statuses
Gravatar       email-hash lookup (only the SHA-256 hash leaves the machine)
Wayback        Internet Archive CDX: is your page/site permanently archived?
Website        robots-respecting, SSRF-guarded fetch; ``rel=me`` links, public
               emails/phones, secrets, plus RDAP domain registration data
XposedOrNot    OPT-IN breach exposure check for an email you own
=============  ==============================================================
"""

from __future__ import annotations

import hashlib
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import detectors as det
from .detectors import Finding
from .netutil import BLOCKED, ERROR, NOT_FOUND, OK, RATE_LIMITED, TIMEOUT, Fetcher

# Source statuses reported to the user
S_OK = "ok"
S_NOT_FOUND = "not_found"
S_UNAVAILABLE = "unavailable"  # rate limited / blocked / timeout / error
S_SKIPPED = "skipped"


@dataclass
class SourceResult:
    name: str
    target: str
    status: str = S_SKIPPED
    detail: str = ""
    snippets: List[Dict[str, Any]] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    meta: Dict[str, Any] = field(default_factory=dict)
    timestamps: List[Any] = field(default_factory=list)
    discovered: List[Dict[str, str]] = field(default_factory=list)  # {platform, handle}

    def to_coverage(self) -> Dict[str, Any]:
        return {"source": self.name, "target": self.target, "status": self.status, "detail": self.detail}


def _status_from_fetch(res: Any) -> Tuple[str, str]:
    if res.status == OK:
        return S_OK, ""
    if res.status == NOT_FOUND:
        return S_NOT_FOUND, "not found"
    label = {RATE_LIMITED: "rate limited", BLOCKED: "blocked or gated", TIMEOUT: "timed out"}.get(res.status, "error")
    return S_UNAVAILABLE, f"{label}{(' (' + res.detail + ')') if res.detail and res.status == ERROR else ''}"


class Ctx:
    """Shared, thread-safe context handed to every source."""

    def __init__(self, fetcher: Fetcher, redactor: Any) -> None:
        self.f = fetcher
        self._redactor = redactor
        self._lock = threading.Lock()

    def redact(self, text: str) -> str:
        with self._lock:
            return self._redactor.redact(text)


def _snippet(ctx: Ctx, *, id: str, platform: str, url: str, text: str, date: Optional[str] = None,
             triage: int = 65) -> Dict[str, Any]:
    red = ctx.redact(text)
    return {"id": id, "platform": platform, "sourceFile": url, "date": date, "text": red[:800],
            "triageScore": triage, "culturalHint": False, "piiPresentOriginally": red != text}


def _scan_text(ctx: Ctx, res: SourceResult, text: str, *, platform: str, url: str, prefix: str) -> None:
    res.findings += det.detect_secrets(text, platform=platform, source_url=url, prefix=f"{prefix}-sec")
    res.findings += det.detect_sensitive_topics(text, platform=platform, source_url=url, prefix=f"{prefix}-top")
    res.findings += det.detect_location_overshare(text, platform=platform, source_url=url, prefix=f"{prefix}-loc")


# ── GitHub ───────────────────────────────────────────────────────────────
_NOREPLY_RX = re.compile(r"@users\.noreply\.github\.com$", re.I)


def github(ctx: Ctx, handle: str) -> SourceResult:
    r = SourceResult("GitHub", f"@{handle}")
    base = f"https://api.github.com/users/{urllib.parse.quote(handle)}"
    pres, prof = ctx.f.get_json(base)
    r.status, r.detail = _status_from_fetch(pres)
    if r.status != S_OK or not isinstance(prof, dict):
        return r
    url = f"https://github.com/{handle}"
    bio, company, location = (str(prof.get(k) or "").strip() for k in ("bio", "company", "location"))
    blog, pub_email, tw = (str(prof.get(k) or "").strip() for k in ("blog", "email", "twitter_username"))
    parts = [f"GitHub profile @{handle}."]
    for label, val in (("Bio", bio), ("Company", company), ("Location", location), ("Website", blog)):
        if val:
            parts.append(f"{label}: {val}.")
    parts.append(f"{prof.get('public_repos', 0)} public repos, {prof.get('followers', 0)} followers.")
    r.snippets.append(_snippet(ctx, id=f"gh-profile-{handle}", platform="GitHub", url=url, text=" ".join(parts),
                               date=str(prof.get("updated_at") or "")[:10] or None, triage=80))
    _scan_text(ctx, r, " ".join(parts), platform="GitHub", url=url, prefix="gh")
    r.meta.update(found=True, publicRepos=prof.get("public_repos", 0), followers=prof.get("followers", 0),
                  hasBio=bool(bio), publicEmailExposed=bool(pub_email), blog=blog or None,
                  createdAt=str(prof.get("created_at") or "")[:10] or None)
    if pub_email:
        r.findings.append(Finding(
            id="gh-profile-email", kind="email_exposure", severity="medium", platform="GitHub",
            title="Your profile shows a public email address",
            why="A public address on your profile is collected by scrapers and recruiter tools, and invites spam and phishing.",
            fix="Remove it under GitHub Settings → Public profile, or point it at your GitHub no-reply address.",
            excerpt=det.email_mask(pub_email), source_url=url))
    if tw:
        r.discovered.append({"platform": "x", "handle": tw})
    if blog:
        r.meta["websiteCandidate"] = blog

    # Repos
    _, repos = ctx.f.get_json(base + "/repos?sort=pushed&per_page=10")
    langs: Dict[str, int] = {}
    own_repos: List[Dict[str, Any]] = []
    if isinstance(repos, list):
        lines = []
        for rp in repos[:10]:
            if not isinstance(rp, dict):
                continue
            lang = rp.get("language") or ""
            if lang:
                langs[lang] = langs.get(lang, 0) + 1
            if not rp.get("fork"):
                own_repos.append(rp)
            lines.append(f"{rp.get('name')}{' (fork)' if rp.get('fork') else ''} [{lang or 'n/a'}, ★{rp.get('stargazers_count', 0)}]: "
                         f"{(rp.get('description') or 'no description').strip()}")
            _scan_text(ctx, r, str(rp.get("description") or ""), platform="GitHub",
                       url=str(rp.get("html_url") or url), prefix=f"gh-repo-{rp.get('name')}")
        if lines:
            r.snippets.append(_snippet(ctx, id=f"gh-repos-{handle}", platform="GitHub", url=url + "?tab=repositories",
                                       text="Recent repositories: " + " | ".join(lines),
                                       date=str(repos[0].get("pushed_at") or "")[:10] or None, triage=72))
        r.meta["topLanguages"] = [k for k, _ in sorted(langs.items(), key=lambda kv: -kv[1])][:5]
        r.meta["ownRepoCount"] = len(own_repos)
        r.meta["undescribedRepos"] = sum(1 for x in own_repos if not (x.get("description") or "").strip())

    # README secret scan (raw CDN: does not consume the API quota).
    # Project READMEs describe software domains, not personal life — scan strictly for leaked credentials.
    for rp in own_repos[:4]:
        name = rp.get("name")
        branch = rp.get("default_branch") or "HEAD"
        raw_url = f"https://raw.githubusercontent.com/{handle}/{name}/{branch}/README.md"
        rr = ctx.f.get(raw_url, accept="text/plain", max_bytes=120_000)
        if rr.ok:
            text = rr.text()
            r.findings += det.detect_secrets(
                text, platform="GitHub", source_url=f"https://github.com/{handle}/{name}", prefix=f"gh-readme-{name}-sec"
            )
            r.meta.setdefault("readmesScanned", 0)
            r.meta["readmesScanned"] += 1
    # Profile README (github.com/<user>/<user>)
    pr = ctx.f.get(f"https://raw.githubusercontent.com/{handle}/{handle}/HEAD/README.md", accept="text/plain", max_bytes=120_000)
    r.meta["hasProfileReadme"] = pr.ok
    if pr.ok:
        _scan_text(ctx, r, pr.text(), platform="GitHub", url=f"https://github.com/{handle}/{handle}", prefix="gh-profreadme")
        r.snippets.append(_snippet(ctx, id="gh-profile-readme", platform="GitHub", url=f"https://github.com/{handle}",
                                   text="Profile README: " + re.sub(r"\s+", " ", pr.text())[:500], triage=70))

    # Public events: commit emails + activity timestamps
    _, events = ctx.f.get_json(base + "/events/public?per_page=100")
    if isinstance(events, list):
        email_counts: Dict[str, int] = {}
        for ev in events:
            if not isinstance(ev, dict):
                continue
            if ev.get("created_at"):
                r.timestamps.append(ev["created_at"])
            if ev.get("type") == "PushEvent":
                for c in ((ev.get("payload") or {}).get("commits") or []):
                    em = str(((c or {}).get("author") or {}).get("email") or "").strip().lower()
                    if em and "@" in em and not _NOREPLY_RX.search(em):
                        email_counts[em] = email_counts.get(em, 0) + 1
        # Only the dominant author address is almost surely the user's own.
        if email_counts:
            top, n = max(email_counts.items(), key=lambda kv: kv[1])
            r.meta["commitEmailDomain"] = top.split("@", 1)[1]
            r.findings.append(Finding(
                id="gh-commit-email", kind="email_exposure", severity="medium", platform="GitHub",
                title="Your real email is attached to public commits",
                why=f"{n} recent public commit(s) carry {det.email_mask(top)}. Commit metadata is public and permanent, "
                    "and bulk scrapers harvest it.",
                fix="Turn on “Keep my email addresses private” and “Block command line pushes that expose my email” in GitHub "
                    "Settings → Emails, then set git config user.email to your no-reply address. Old commits keep the old address.",
                excerpt=det.email_mask(top), source_url=url))
        r.meta["eventsSampled"] = len(events)
    return r


# ── Hacker News ──────────────────────────────────────────────────────────
def hackernews(ctx: Ctx, handle: str) -> SourceResult:
    r = SourceResult("Hacker News", f"@{handle}")
    pres, user = ctx.f.get_json(f"https://hacker-news.firebaseio.com/v0/user/{urllib.parse.quote(handle)}.json")
    r.status, r.detail = _status_from_fetch(pres)
    if r.status == S_OK and not (isinstance(user, dict) and user.get("id")):
        r.status, r.detail = S_NOT_FOUND, "not found"
    if r.status != S_OK:
        return r
    url = f"https://news.ycombinator.com/user?id={handle}"
    about = re.sub(r"<[^>]+>", " ", str(user.get("about") or "")).strip()
    r.meta.update(found=True, karma=user.get("karma", 0), hasAbout=bool(about))
    r.snippets.append(_snippet(ctx, id=f"hn-profile-{handle}", platform="Hacker News", url=url,
                               text=f"Hacker News profile (karma {user.get('karma', 0)}): {about or 'no bio'}", triage=62))
    _scan_text(ctx, r, about, platform="Hacker News", url=url, prefix="hn")
    # Algolia: full searchable comment history, not just the last few
    api = ("https://hn.algolia.com/api/v1/search_by_date?tags=comment,author_"
           + urllib.parse.quote(handle) + "&hitsPerPage=100")
    _, data = ctx.f.get_json(api)
    hits = (data or {}).get("hits") if isinstance(data, dict) else None
    texts: List[str] = []
    if isinstance(hits, list):
        r.meta["commentsSampled"] = len(hits)
        for h in hits:
            body = re.sub(r"<[^>]+>", " ", str(h.get("comment_text") or "")).strip()
            if h.get("created_at_i"):
                r.timestamps.append(h["created_at_i"])
            if len(body) < 20:
                continue
            texts.append(body)
            link = f"https://news.ycombinator.com/item?id={h.get('objectID')}"
            _scan_text(ctx, r, body, platform="Hacker News", url=link, prefix=f"hn-{h.get('objectID')}")
        for i, body in enumerate(texts[:8], 1):
            r.snippets.append(_snippet(ctx, id=f"hn-comment-{i}", platform="Hacker News", url=url,
                                       text=body[:400], date=None, triage=58))
        r.meta["profanity"] = det.profanity_ratio(texts)
    return r


# ── Reddit ───────────────────────────────────────────────────────────────
def reddit(ctx: Ctx, handle: str) -> SourceResult:
    r = SourceResult("Reddit", f"u/{handle}")
    q = urllib.parse.quote(handle)
    pres, about = ctx.f.get_json(f"https://www.reddit.com/user/{q}/about.json")
    r.status, r.detail = _status_from_fetch(pres)
    if r.status == S_OK and not (isinstance(about, dict) and about.get("data")):
        r.status, r.detail = S_NOT_FOUND, "not found"
    if r.status != S_OK:
        return r
    url = f"https://www.reddit.com/user/{handle}"
    _, com = ctx.f.get_json(f"https://www.reddit.com/user/{q}/comments.json?limit=50")
    kids = (((com or {}).get("data") or {}).get("children")) if isinstance(com, dict) else None
    subs: Dict[str, int] = {}
    texts: List[str] = []
    for ch in kids or []:
        d = (ch or {}).get("data") or {}
        body = str(d.get("body") or "").strip()
        if d.get("created_utc"):
            r.timestamps.append(d["created_utc"])
        sub = str(d.get("subreddit") or "")
        if sub:
            subs[sub] = subs.get(sub, 0) + 1
        if len(body) >= 20:
            texts.append(f"r/{sub}: {body}")
            _scan_text(ctx, r, body, platform="Reddit", url=url, prefix=f"rd-{d.get('id')}")
    r.meta.update(found=True, subreddits=[s for s, _ in sorted(subs.items(), key=lambda kv: -kv[1])][:12],
                  commentsSampled=len(kids or []), profanity=det.profanity_ratio(texts))
    if subs:
        r.snippets.append(_snippet(ctx, id=f"rd-summary-{handle}", platform="Reddit", url=url,
                                   text=f"Public Reddit activity spans: {', '.join(r.meta['subreddits'])}.", triage=68))
    for i, t in enumerate(texts[:6], 1):
        r.snippets.append(_snippet(ctx, id=f"rd-comment-{i}", platform="Reddit", url=url, text=t[:400], triage=58))
    return r


# ── Bluesky ──────────────────────────────────────────────────────────────
def bluesky(ctx: Ctx, handle: str) -> SourceResult:
    r = SourceResult("Bluesky", f"@{handle}")
    actor = handle if "." in handle else f"{handle}.bsky.social"
    q = urllib.parse.quote(actor)
    root = "https://public.api.bsky.app/xrpc"
    pres, prof = ctx.f.get_json(f"{root}/app.bsky.actor.getProfile?actor={q}")
    r.status, r.detail = _status_from_fetch(pres)
    # Bluesky answers 400 for unknown actors
    if pres.http_status == 400:
        r.status, r.detail = S_NOT_FOUND, "not found"
    if r.status != S_OK or not isinstance(prof, dict):
        return r
    url = f"https://bsky.app/profile/{actor}"
    r.meta.update(found=True, posts=prof.get("postsCount", 0), followers=prof.get("followersCount", 0),
                  hasBio=bool((prof.get("description") or "").strip()))
    r.snippets.append(_snippet(ctx, id=f"bsky-profile-{handle}", platform="Bluesky", url=url,
                               text=f"Bluesky profile: {prof.get('displayName') or ''}. {prof.get('description') or 'no bio'}", triage=62))
    _scan_text(ctx, r, str(prof.get("description") or ""), platform="Bluesky", url=url, prefix="bsky")
    _, feed = ctx.f.get_json(f"{root}/app.bsky.feed.getAuthorFeed?actor={q}&limit=50&filter=posts_no_replies")
    texts: List[str] = []
    for item in (feed or {}).get("feed", []) if isinstance(feed, dict) else []:
        rec = ((item or {}).get("post") or {}).get("record") or {}
        t = str(rec.get("text") or "").strip()
        if rec.get("createdAt"):
            r.timestamps.append(rec["createdAt"])
        if len(t) >= 20:
            texts.append(t)
            _scan_text(ctx, r, t, platform="Bluesky", url=url, prefix="bsky")
    for i, t in enumerate(texts[:6], 1):
        r.snippets.append(_snippet(ctx, id=f"bsky-post-{i}", platform="Bluesky", url=url, text=t[:400], triage=58))
    r.meta["profanity"] = det.profanity_ratio(texts)
    return r


# ── Mastodon / fediverse ─────────────────────────────────────────────────
_ACCT_RX = re.compile(r"^@?([A-Za-z0-9_]{1,30})@([A-Za-z0-9.-]+\.[A-Za-z]{2,})$")


def mastodon(ctx: Ctx, acct: str) -> SourceResult:
    m = _ACCT_RX.match(acct)
    r = SourceResult("Mastodon", acct)
    if not m:
        r.detail = "not a user@instance address"
        return r
    user, inst = m.group(1), m.group(2).lower()
    base = f"https://{inst}/api/v1"
    pres, acc = ctx.f.get_json(f"{base}/accounts/lookup?acct={urllib.parse.quote(user)}", guard_ssrf=True)
    r.status, r.detail = _status_from_fetch(pres)
    if r.status != S_OK or not isinstance(acc, dict):
        return r
    note = re.sub(r"<[^>]+>", " ", str(acc.get("note") or "")).strip()
    url = str(acc.get("url") or f"https://{inst}/@{user}")
    r.meta.update(found=True, statuses=acc.get("statuses_count", 0), followers=acc.get("followers_count", 0))
    r.snippets.append(_snippet(ctx, id=f"masto-profile-{user}", platform="Mastodon", url=url,
                               text=f"Mastodon profile: {acc.get('display_name') or ''}. {note or 'no bio'}", triage=60))
    _scan_text(ctx, r, note, platform="Mastodon", url=url, prefix="masto")
    _, sts = ctx.f.get_json(f"{base}/accounts/{acc.get('id')}/statuses?limit=40&exclude_replies=true", guard_ssrf=True)
    texts: List[str] = []
    for s in sts if isinstance(sts, list) else []:
        t = re.sub(r"<[^>]+>", " ", str((s or {}).get("content") or "")).strip()
        if s.get("created_at"):
            r.timestamps.append(s["created_at"])
        if len(t) >= 20:
            texts.append(t)
            _scan_text(ctx, r, t, platform="Mastodon", url=url, prefix="masto")
    for i, t in enumerate(texts[:5], 1):
        r.snippets.append(_snippet(ctx, id=f"masto-post-{i}", platform="Mastodon", url=url, text=t[:400], triage=58))
    return r


# ── Gravatar (email → linked accounts) ───────────────────────────────────
def gravatar(ctx: Ctx, email: str) -> SourceResult:
    masked = det.email_mask(email)
    r = SourceResult("Gravatar", masked)
    digest = hashlib.sha256(email.strip().lower().encode()).hexdigest()  # only the hash leaves the machine
    pres, data = ctx.f.get_json(f"https://gravatar.com/{digest}.json")
    r.status, r.detail = _status_from_fetch(pres)
    if r.status != S_OK:
        return r
    entry = ((data or {}).get("entry") or [{}])[0] if isinstance(data, dict) else {}
    accounts = [a for a in (entry.get("accounts") or []) if isinstance(a, dict)]
    urls = [u.get("value") for u in (entry.get("urls") or []) if isinstance(u, dict) and u.get("value")]
    r.meta.update(found=True, displayName=entry.get("displayName"), linkedAccounts=[a.get("shortname") or a.get("domain") for a in accounts],
                  urls=urls[:6])
    for a in accounts:
        short = str(a.get("shortname") or "").lower()
        uname = str(a.get("username") or "").strip()
        if short and uname:
            r.discovered.append({"platform": short, "handle": uname})
    r.findings.append(Finding(
        id="gravatar-linked", kind="identity_link", severity="low", platform="Gravatar",
        title="Your email address links to a public Gravatar profile",
        why="Anyone who knows your email can look up this profile, including any accounts and websites you attached to it. "
            f"It currently lists {len(accounts)} linked account(s) and {len(urls)} link(s).",
        fix="Review the profile at gravatar.com and remove links you do not want tied to this email.",
        source_url=f"https://gravatar.com/{digest[:10]}…", verdict="Prepare Honest Context"))
    return r


# ── Internet Archive ─────────────────────────────────────────────────────
def wayback(ctx: Ctx, url: str, label: str) -> SourceResult:
    r = SourceResult("Wayback Machine", label)
    q = urllib.parse.quote(url, safe="")
    api = (f"https://web.archive.org/cdx/search/cdx?url={q}&output=json&fl=timestamp&filter=statuscode:200"
           "&collapse=timestamp:6&limit=300")
    pres, rows = ctx.f.get_json(api)
    r.status, r.detail = _status_from_fetch(pres)
    if pres.ok and not isinstance(rows, list):
        r.status, r.detail = S_OK, ""
        rows = []
    if r.status != S_OK:
        return r
    stamps = [row[0] for row in (rows or [])[1:] if row]
    r.meta.update(found=bool(stamps), months=len(stamps),
                  oldest=(stamps[0][:8] if stamps else None), newest=(stamps[-1][:8] if stamps else None))
    if stamps:
        oldest = f"{stamps[0][:4]}-{stamps[0][4:6]}"
        r.findings.append(Finding(
            id=f"wb-{hashlib.sha1(url.encode()).hexdigest()[:6]}", kind="archive", severity="low", platform="Internet Archive",
            title=f"{label} has been saved by the Internet Archive since {oldest}",
            why=f"Captured in {len(stamps)} separate month(s). Anything that was on this page in those snapshots can still be read, "
                "even after you edit or delete it.",
            fix="Edit going forward and do not rely on deletion alone. You can ask the Archive to exclude a page via info@archive.org.",
            source_url=f"https://web.archive.org/web/*/{url}", verdict="Keep / Safe"))
    return r


# ── Personal website + RDAP ──────────────────────────────────────────────
class _SiteParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.title = ""
        self.desc = ""
        self.rel_me: List[str] = []
        self.mailto: List[str] = []
        self.generator = ""
        self._in_title = False
        self._skip = 0
        self.text: List[str] = []

    def handle_starttag(self, tag, attrs):
        a = {k: (v or "") for k, v in attrs}
        if tag == "title":
            self._in_title = True
        elif tag in ("script", "style", "noscript"):
            self._skip += 1
        elif tag == "meta":
            n = (a.get("name") or a.get("property") or "").lower()
            if n in ("description", "og:description") and not self.desc:
                self.desc = a.get("content", "")
            if n == "generator":
                self.generator = a.get("content", "")
        elif tag in ("a", "link") and a.get("href"):
            if "me" in a.get("rel", "").lower().split():
                self.rel_me.append(a["href"])
            if a["href"].lower().startswith("mailto:"):
                self.mailto.append(a["href"][7:].split("?")[0])

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag in ("script", "style", "noscript") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self._skip:
            self.text.append(data)


_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RX = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)")
_HANDLE_FROM_URL = (
    ("github", re.compile(r"github\.com/([A-Za-z0-9-]{1,39})/?$", re.I)),
    ("x", re.compile(r"(?:twitter|x)\.com/([A-Za-z0-9_]{1,15})/?$", re.I)),
    ("bluesky", re.compile(r"bsky\.app/profile/([A-Za-z0-9_.-]+)/?$", re.I)),
    ("linkedin", re.compile(r"linkedin\.com/in/([A-Za-z0-9_-]+)/?$", re.I)),
    ("instagram", re.compile(r"instagram\.com/([A-Za-z0-9_.]{1,30})/?$", re.I)),
    ("youtube", re.compile(r"youtube\.com/@([A-Za-z0-9_.-]+)/?$", re.I)),
)


def website(ctx: Ctx, url: str) -> SourceResult:
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    host = urllib.parse.urlparse(url).hostname or ""
    r = SourceResult("Personal website", host)
    pres = ctx.f.get(url, accept="text/html,application/xhtml+xml", max_bytes=250_000, guard_ssrf=True, respect_robots=True)
    r.status, r.detail = _status_from_fetch(pres)
    if r.status != S_OK:
        return r
    html_text = pres.text()
    p = _SiteParser()
    try:
        p.feed(html_text)
    except Exception:  # noqa: BLE001 - malformed HTML must not crash the audit
        pass
    rel_me_links: List[str] = list(p.rel_me)
    hcard_emails: List[str] = []
    hcard_phones: List[str] = []
    # Optional MIT microformats parser (mf2py) for proper rel="me" and h-card extraction
    try:
        import mf2py  # type: ignore

        parsed_mf2 = mf2py.parse(doc=html_text, url=url) or {}
        for href in (parsed_mf2.get("rels") or {}).get("me") or []:
            if isinstance(href, str) and href not in rel_me_links:
                rel_me_links.append(href)
        for item in parsed_mf2.get("items") or []:
            if "h-card" in (item.get("type") or []):
                props = item.get("properties") or {}
                for em in props.get("email") or []:
                    s = str(em).replace("mailto:", "").strip().lower()
                    if "@" in s:
                        hcard_emails.append(s)
                for ph in props.get("tel") or []:
                    s = str(ph).replace("tel:", "").strip()
                    if s:
                        hcard_phones.append(s)
                for u in props.get("url") or []:
                    if isinstance(u, str) and u not in rel_me_links:
                        rel_me_links.append(u)
        r.meta["mf2py"] = True
    except Exception:
        pass
    body = re.sub(r"\s+", " ", " ".join(p.text)).strip()
    title = re.sub(r"\s+", " ", p.title).strip()[:160]
    r.meta.update(found=True, title=title, description=p.desc[:300], url=url, generator=p.generator or None,
                  isHttps=url.startswith("https://"))
    r.snippets.append(_snippet(ctx, id="web-site-1", platform="Personal Website", url=url,
                               text=f"Website '{title}'. {p.desc[:300]} {body[:500]}", triage=75))
    _scan_text(ctx, r, body, platform="Personal Website", url=url, prefix="web")
    emails = sorted(
        {e.lower() for e in _EMAIL_RX.findall(body)}
        | {e.lower() for e in p.mailto if "@" in e}
        | set(hcard_emails)
    )
    phones = sorted(set(_PHONE_RX.findall(body)) | set(hcard_phones))
    if emails or phones:
        r.findings.append(Finding(
            id="web-contact", kind="email_exposure", severity="medium", platform="Personal Website",
            title="Your website lists a plain-text email or phone number",
            why="Contact details written as plain text on a public page are harvested by scrapers and attract spam and phishing.",
            fix="Use a contact form, or an alias address you can switch off. If you prefer plain text, keep an alias, not your main inbox.",
            excerpt=", ".join(det.email_mask(e) for e in emails[:3]) + (f" + {len(phones)} phone number(s)" if phones else ""),
            source_url=url))
    # rel="me" is the open identity-linking standard (IndieWeb / Mastodon verification)
    seen_disc = set()
    for href in rel_me_links[:16]:
        for plat, rx in _HANDLE_FROM_URL:
            m = rx.search(href)
            if m:
                key = (plat, m.group(1).lower())
                if key not in seen_disc:
                    seen_disc.add(key)
                    r.discovered.append({"platform": plat, "handle": m.group(1)})
                break
    r.meta["relMeLinks"] = len(rel_me_links)
    if not url.startswith("https://"):
        r.findings.append(Finding(
            id="web-http", kind="domain", severity="low", platform="Personal Website",
            title="Your website loads without HTTPS",
            why="Browsers show a warning on plain-HTTP pages, which undercuts the credibility of a site you are using as proof.",
            fix="Enable HTTPS (free via Let's Encrypt or your host's one-click option).", source_url=url))
    return r


def rdap(ctx: Ctx, domain: str) -> SourceResult:
    r = SourceResult("Domain registration (RDAP)", domain)
    pres, data = ctx.f.get_json(f"https://rdap.org/domain/{urllib.parse.quote(domain)}", accept="application/rdap+json, application/json")
    r.status, r.detail = _status_from_fetch(pres)
    if (r.status != S_OK or not isinstance(data, dict)) and isinstance(ctx.f, Fetcher):
        # Optional MIT fallback via whoisit when direct rdap.org lookup fails
        try:
            import whoisit  # type: ignore

            if not whoisit.is_bootstrapped():
                whoisit.bootstrap()
            wdata = whoisit.domain(domain)
            if isinstance(wdata, dict):
                r.status, r.detail = S_OK, ""
                r.meta.update(found=True, registered=str(wdata.get("registration_date") or "")[:10] or None,
                              registrantExposed=bool((wdata.get("entities") or {}).get("registrant")), via="whoisit")
                if (wdata.get("entities") or {}).get("registrant"):
                    r.findings.append(Finding(
                        id="rdap-registrant", kind="domain", severity="medium", platform="Domain registration",
                        title=f"{domain} appears to list registrant details publicly",
                        why="Public domain records can include a name, address or email. Many registrars hide these by default.",
                        fix="Enable WHOIS/RDAP privacy at your registrar (usually free).",
                        source_url=f"https://rdap.org/domain/{domain}"))
                return r
        except Exception:
            pass
    if r.status != S_OK or not isinstance(data, dict):
        return r
    reg = next((e.get("eventDate", "")[:10] for e in data.get("events", []) if e.get("eventAction") == "registration"), "")
    exposed: List[str] = []

    def walk(ents):
        for ent in ents or []:
            roles = ent.get("roles") or []
            card = (ent.get("vcardArray") or [None, []])[1]
            text = " ".join(str(x) for item in card for x in (item[3:] if isinstance(item, list) else []) if isinstance(x, (str, list)))
            if "registrant" in roles and text and not re.search(r"redact|privacy|proxy|withheld|not disclosed", text, re.I) \
                    and (_EMAIL_RX.search(text) or re.search(r"\d{2,}", text)):
                exposed.append("registrant")
            walk(ent.get("entities"))

    walk(data.get("entities"))
    r.meta.update(found=True, registered=reg or None, registrantExposed=bool(exposed))
    if exposed:
        r.findings.append(Finding(
            id="rdap-registrant", kind="domain", severity="medium", platform="Domain registration",
            title=f"{domain} appears to list registrant details publicly",
            why="Public domain records can include a name, address or email. Many registrars hide these by default.",
            fix="Enable WHOIS/RDAP privacy at your registrar (usually free).", source_url=f"https://rdap.org/domain/{domain}"))
    return r


# ── Breach exposure (opt-in) ─────────────────────────────────────────────
def breaches(ctx: Ctx, email: str) -> SourceResult:
    masked = det.email_mask(email)
    r = SourceResult("XposedOrNot", masked)
    pres, data = ctx.f.get_json(f"https://api.xposedornot.com/v1/check-email/{urllib.parse.quote(email)}", cache=False)
    # 404 means "not found in any breach": a real, good answer
    if pres.status == NOT_FOUND:
        r.status, r.detail = S_OK, "no known breaches"
        r.meta.update(breachCount=0)
        return r
    r.status, r.detail = _status_from_fetch(pres)
    if r.status != S_OK or not isinstance(data, dict):
        return r
    names: List[str] = []
    for grp in data.get("breaches") or []:
        names += [str(x) for x in (grp if isinstance(grp, list) else [grp])]
    r.meta.update(breachCount=len(names), breaches=names[:15])
    if names:
        r.findings.append(Finding(
            id="breach-email", kind="breach", severity="high" if len(names) >= 5 else "medium", platform="Data breaches",
            title=f"{masked} appears in {len(names)} known data breach(es)",
            why="Breached addresses are used in phishing and credential-stuffing. Examples: " + ", ".join(names[:5]) + ".",
            fix="Change the password on any account that used it, enable two-factor authentication, and use a unique password per site "
                "(a password manager makes this easy).", source_url="https://xposedornot.com"))
    return r


def _mark_candidate(res: SourceResult) -> SourceResult:
    res.meta["candidate"] = True
    return res


# ── orchestrator ─────────────────────────────────────────────────────────
@dataclass
class SweepPlan:
    handles: List[Dict[str, str]] = field(default_factory=list)  # {platform, handle}
    website_url: str = ""
    emails: List[str] = field(default_factory=list)
    check_breaches: bool = False
    # Platforms to try the primary handle on as *unverified candidates*. Same name != same person.
    candidate_platforms: List[str] = field(default_factory=list)


_HANDLE_SOURCES: Dict[str, Callable[[Ctx, str], SourceResult]] = {
    "github": github, "hackernews": hackernews, "reddit": reddit, "bluesky": bluesky,
}


def run_sources(plan: SweepPlan, ctx: Ctx, *, deadline_s: float = 45.0, max_workers: int = 6,
                max_rounds: int = 2) -> Tuple[List[SourceResult], Dict[str, Any]]:
    """Run all planned lookups concurrently, then follow links discovered along the way.

    Round 1 runs the planned sources. Round 2 chases accounts and websites that
    round 1 *discovered* (e.g. a GitHub ``blog`` URL, ``rel=me`` links, Gravatar
    accounts). Slow sources are abandoned at the deadline and reported as unavailable.
    """
    results: List[SourceResult] = []
    queued: set = set()
    t0 = time.monotonic()

    def task_list(round_no: int, discovered: List[Dict[str, str]]) -> List[Tuple[str, Callable[[], SourceResult]]]:
        tasks: List[Tuple[str, Callable[[], SourceResult]]] = []

        def add(key: str, fn: Callable[[], SourceResult]) -> None:
            if key not in queued:
                queued.add(key)
                tasks.append((key, fn))

        entries = (plan.handles if round_no == 1 else []) + discovered
        for h in entries:
            plat = (h.get("platform") or "").lower()
            handle = (h.get("handle") or "").strip().lstrip("@")
            if not handle:
                continue
            plat = {"hn": "hackernews", "hacker news": "hackernews", "gh": "github"}.get(plat, plat)
            if plat == "mastodon" or _ACCT_RX.match(handle):
                add(f"masto:{handle.lower()}", lambda hh=handle: mastodon(ctx, hh))
            elif plat in _HANDLE_SOURCES:
                add(f"{plat}:{handle.lower()}", lambda p=plat, hh=handle: _HANDLE_SOURCES[p](ctx, hh))
        if round_no == 1:
            known = {(h.get("platform") or "").lower() for h in plan.handles}
            primary = (plan.handles[0]["handle"] if plan.handles else "").lstrip("@")
            for plat in plan.candidate_platforms:
                if primary and plat not in known and plat in _HANDLE_SOURCES:
                    add(f"cand:{plat}:{primary.lower()}", lambda p=plat, hh=primary: _mark_candidate(_HANDLE_SOURCES[p](ctx, hh)))
            for em in plan.emails:
                add(f"gravatar:{em.lower()}", lambda e=em: gravatar(ctx, e))
                if plan.check_breaches:
                    add(f"breach:{em.lower()}", lambda e=em: breaches(ctx, e))
            if plan.website_url:
                add(f"site:{plan.website_url}", lambda: website(ctx, plan.website_url))
        else:
            for h in discovered:
                pass
        return tasks

    def run_batch(tasks):
        if not tasks:
            return []
        remaining = max(1.0, deadline_s - (time.monotonic() - t0))
        ex = ThreadPoolExecutor(max_workers=max_workers)
        futs = {ex.submit(fn): key for key, fn in tasks}
        done, pending = wait(list(futs), timeout=remaining)
        out: List[SourceResult] = []
        for f in done:
            try:
                out.append(f.result())
            except Exception as exc:  # noqa: BLE001
                out.append(SourceResult(futs[f].split(":")[0], futs[f], S_UNAVAILABLE, f"internal error ({type(exc).__name__})"))
        for f in pending:
            f.cancel()
            out.append(SourceResult(futs[f].split(":")[0], futs[f], S_UNAVAILABLE, "timed out"))
        ex.shutdown(wait=False, cancel_futures=True)
        return out

    batch = run_batch(task_list(1, []))
    results += batch
    for round_no in range(2, max_rounds + 1):
        disc: List[Dict[str, str]] = []
        extra_sites: List[str] = []
        for res in batch:
            disc += res.discovered
            cand = res.meta.get("websiteCandidate")
            if cand and not plan.website_url:
                extra_sites.append(cand)
        tasks = task_list(round_no, disc)
        for url in extra_sites[:1]:
            tasks.append((f"site:{url}", lambda u=url: website(ctx, u)))
            queued.add(f"site:{url}")
        # Archive + RDAP for every website we ended up looking at
        sites = ([plan.website_url] if plan.website_url else []) + extra_sites[:1]
        for u in sites:
            hostname = urllib.parse.urlparse(u if u.startswith("http") else "https://" + u).hostname or ""
            if hostname and f"wb:{hostname}" not in queued:
                queued.add(f"wb:{hostname}")
                tasks.append((f"wb:{hostname}", lambda uu=u, hn=hostname: wayback(ctx, hn, f"Your website ({hn})")))
                queued.add(f"rdap:{hostname}")
                root = ".".join(hostname.split(".")[-2:])
                tasks.append((f"rdap:{hostname}", lambda r_=root: rdap(ctx, r_)))
        for res in results:
            if res.name == "GitHub" and res.status == S_OK and f"wb:gh:{res.target}" not in queued:
                queued.add(f"wb:gh:{res.target}")
                h = res.target.lstrip("@")
                tasks.append((f"wb:gh:{h}", lambda hh=h: wayback(ctx, f"github.com/{hh}", f"Your GitHub profile (@{hh})")))
        if not tasks:
            break
        batch = run_batch(tasks)
        results += batch

    core = [r for r in results if not r.meta.get("candidate")]
    coverage = {
        "attempted": len(core),
        "ok": sum(1 for r in core if r.status == S_OK),
        "notFound": sum(1 for r in core if r.status == S_NOT_FOUND),
        "unavailable": sum(1 for r in core if r.status == S_UNAVAILABLE),
        "elapsedSeconds": round(time.monotonic() - t0, 1),
        "sources": [r.to_coverage() for r in core],
        "possibleProfiles": [{"platform": r.name, "target": r.target, "status": r.status,
                              "url": (r.snippets[0]["sourceFile"] if r.snippets else "")}
                             for r in results if r.meta.get("candidate") and r.status == S_OK],
    }
    return results, coverage
