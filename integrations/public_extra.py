"""Phase-3 checks that go through Optic's own fetcher.

* Security headers on the user's site (the same header questions Lissy93/web-check
  asks). The implementation is Optic's; web-check itself is an AGPL web app and
  is not vendored.
* mf2py for rel=me and h-card when the package imports. The existing HTML parser
  still runs.
* crt.sh certificate transparency for the user's domain only.
* A small lookalike-domain generator in the spirit of dnstwist, checked through
  the fetcher (cap 4). dnstwist is not imported: it does its own DNS outside
  the SSRF guard and the audit deadline.
* HIBP Pwned Passwords range API. Only the first 5 hex characters of the SHA-1
  hash are sent. The password is not stored and is not a CLI flag.
"""

from __future__ import annotations

import hashlib
import re
import urllib.parse
from typing import Any, Dict, List

from .. import detectors as det

_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_HANDLE_FROM_URL = (
    ("github", re.compile(r"github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)", re.I)),
    ("bluesky", re.compile(r"bsky\.app/profile/([A-Za-z0-9._:-]{2,80})", re.I)),
    ("mastodon", re.compile(r"https?://([^/]+)/@([A-Za-z0-9_]{1,40})", re.I)),
)
_SWAPS = {"o": "0", "i": "1", "l": "1", "a": "4", "e": "3", "s": "5"}
_HEADER_NAMES = (
    ("strict-transport-security", "HSTS"),
    ("content-security-policy", "Content-Security-Policy"),
    ("x-content-type-options", "X-Content-Type-Options"),
    ("referrer-policy", "Referrer-Policy"),
)


def _handles_from_url(url: str) -> List[Dict[str, str]]:
    found = []
    for plat, rx in _HANDLE_FROM_URL:
        m = rx.search(url or "")
        if not m:
            continue
        if plat == "mastodon":
            found.append({"platform": "mastodon", "handle": f"{m.group(2)}@{m.group(1)}"})
        else:
            found.append({"platform": plat, "handle": m.group(1)})
    return found


def enrich_website(ctx: Any, result: Any, fetch: Any, url: str) -> None:
    """Add header findings and mf2py discoveries onto a website SourceResult."""
    try:
        headers = {str(k).lower(): v for k, v in (getattr(fetch, "headers", None) or {}).items()}
        if url.startswith("https://"):
            missing = [label for key, label in _HEADER_NAMES if key not in headers]
            if len(missing) >= 2:
                host = urllib.parse.urlparse(url).hostname or url
                result.findings.append(det.Finding(
                    id="web-headers",
                    kind="domain",
                    severity="low",
                    platform="Personal website",
                    title=f"{host} does not send {missing[0]} or {missing[1]}",
                    why="These headers tell browsers how to treat your site. Without them, a copied page or a snooping referrer is easier.",
                    fix="Turn on HTTPS headers at your host (HSTS and a Content-Security-Policy are the two that matter most).",
                    excerpt="",
                    source_url=url,
                ))
    except Exception:
        pass
    try:
        import mf2py

        parsed = mf2py.parse(doc=fetch.text())
    except Exception:
        return
    urls: List[str] = list((parsed.get("rels") or {}).get("me") or [])
    for item in parsed.get("items") or []:
        if "h-card" not in (item.get("type") or []):
            continue
        for card_url in (item.get("properties") or {}).get("url") or []:
            if isinstance(card_url, str):
                urls.append(card_url)
    seen = {(d.get("platform"), str(d.get("handle") or "").lower()) for d in result.discovered}
    for card_url in urls:
        for disc in _handles_from_url(card_url):
            key = (disc["platform"], disc["handle"].lower())
            if key in seen:
                continue
            seen.add(key)
            result.discovered.append(disc)


def _from_fetch(res: Any) -> tuple:
    from ..netutil import BLOCKED, ERROR, NOT_FOUND, OK, RATE_LIMITED, TIMEOUT
    from ..sources import S_NOT_FOUND, S_OK, S_UNAVAILABLE

    if res.status == OK:
        return S_OK, ""
    if res.status == NOT_FOUND:
        return S_NOT_FOUND, "not found"
    label = {RATE_LIMITED: "rate limited", BLOCKED: "blocked or gated", TIMEOUT: "timed out"}.get(res.status, "error")
    detail = getattr(res, "detail", "") or ""
    if detail and res.status == ERROR:
        label = f"{label} ({detail})"
    return S_UNAVAILABLE, label


def certificate_transparency(ctx: Any, domain: str) -> Any:
    from ..sources import S_NOT_FOUND, S_OK, S_UNAVAILABLE, SourceResult

    r = SourceResult("Certificate transparency", domain)
    url = f"https://crt.sh/?q={urllib.parse.quote(domain)}&output=json"
    try:
        res, data = ctx.f.get_json(url, accept="application/json")
    except Exception as exc:
        r.status = S_UNAVAILABLE
        r.detail = type(exc).__name__
        return r
    r.status, r.detail = _from_fetch(res)
    if r.status != S_OK or not isinstance(data, list):
        if r.status == S_NOT_FOUND:
            r.detail = "no certificates listed"
        return r
    emails = set()
    names = set()
    for row in data[:40]:
        if not isinstance(row, dict):
            continue
        blob = str(row.get("name_value") or "")
        for part in blob.splitlines():
            part = part.strip().lower().lstrip("*.")
            if "@" in part:
                emails.add(part)
            elif part.endswith(domain) or part == domain:
                names.add(part)
    r.meta.update(hostnameCount=len(names), emailCount=len(emails))
    if emails:
        masked = ", ".join(det.email_mask(e) for e in list(emails)[:3])
        r.findings.append(det.Finding(
            id=f"crt-{domain[:20]}",
            kind="email_exposure",
            severity="medium",
            platform="Certificate transparency",
            title=f"A certificate for {domain} lists an email address",
            why="Certificate logs are public and are not deleted when you reissue. The address in the certificate stays searchable.",
            fix="Reissue without an email in the certificate name, or use a privacy-preserving address. The old log entry will still exist.",
            excerpt=masked,
            source_url=f"https://crt.sh/?q={domain}",
        ))
    r.detail = f"{len(names)} hostname(s) in certificate logs"
    return r


def lookalike_names(hostname: str, limit: int = 4) -> List[str]:
    host = (hostname or "").strip(".").lower()
    if host.count(".") < 1:
        return []
    name, _, rest = host.partition(".")
    out: List[str] = []
    for i, ch in enumerate(name):
        if ch in _SWAPS:
            cand = name[:i] + _SWAPS[ch] + name[i + 1:] + "." + rest
            if cand != host and cand not in out:
                out.append(cand)
        if len(out) >= limit:
            return out[:limit]
    if "m" in name:
        cand = name.replace("m", "rn", 1) + "." + rest
        if cand != host and cand not in out:
            out.append(cand)
    tld = name + (".com" if rest != "com" else ".net")
    if tld != host and tld not in out:
        out.append(tld)
    return out[:limit]


def lookalike_check(ctx: Any, hostname: str) -> Any:
    from ..sources import S_OK, S_UNAVAILABLE, SourceResult

    r = SourceResult("Lookalike domains", hostname)
    # A lookalike that doesn't answer only means something if the real site does;
    # offline, every name fails the same way and "none found" would be a false all-clear.
    try:
        own = ctx.f.get(f"https://{hostname}/", accept="text/html", max_bytes=20_000, guard_ssrf=True)
        reachable = bool(getattr(own, "ok", False))
    except Exception:
        reachable = False
    if not reachable:
        r.status = S_UNAVAILABLE
        r.detail = f"couldn't reach {hostname}, so lookalikes weren't checked"
        return r
    live: List[str] = []
    for cand in lookalike_names(hostname):
        try:
            res = ctx.f.get(f"https://{cand}/", accept="text/html", max_bytes=20_000, guard_ssrf=True)
        except Exception:
            continue
        if getattr(res, "ok", False):
            live.append(cand)
    r.status = S_OK
    r.meta["checked"] = lookalike_names(hostname)
    r.meta["live"] = live
    r.detail = f"{len(live)} lookalike(s) answered" if live else "no lookalike answered"
    if live:
        r.findings.append(det.Finding(
            id=f"lookalike-{hostname[:20]}",
            kind="domain",
            severity="medium",
            platform="Lookalike domains",
            title=f"A lookalike of {hostname} answers on the web ({live[0]})",
            why="A domain that looks like yours can host a copy of your site or collect mail meant for you.",
            fix="Register the close variants you care about, or watch them. Optic only checked a few obvious spellings.",
            excerpt="",
            source_url=f"https://{live[0]}/",
        ))
    return r


def pwned_password(ctx: Any, password: str) -> Any:
    """HIBP range API. ``password`` is hashed in memory; only a 5-character prefix is requested."""
    from ..sources import S_OK, S_SKIPPED, S_UNAVAILABLE, SourceResult

    r = SourceResult("Pwned Passwords", "k-anonymity range")
    if not password:
        r.status = S_SKIPPED
        return r
    digest = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    url = f"https://api.pwnedpasswords.com/range/{prefix}"
    # Drop our only copy of the full digest's link to the password string as soon as the prefix is taken.
    del password
    try:
        res = ctx.f.get(url, accept="text/plain", max_bytes=1_000_000, cache=False)
    except Exception as exc:
        r.status = S_UNAVAILABLE
        r.detail = type(exc).__name__
        return r
    r.status, r.detail = _from_fetch(res)
    if r.status != S_OK:
        return r
    count = 0
    for line in res.text().splitlines():
        part, _, n = line.partition(":")
        if part.strip().upper() == suffix:
            try:
                count = int(n.strip())
            except ValueError:
                count = 1
            break
    r.meta["pwnedCount"] = count
    r.meta["prefixLength"] = 5
    r.detail = "not in the range sample" if count == 0 else f"seen {count} time(s) in breach corpora"
    if count:
        r.findings.append(det.Finding(
            id="hibp-password",
            kind="breach",
            severity="high" if count >= 100 else "medium",
            platform="Pwned Passwords",
            title="This password has appeared in public breach data",
            why=f"The range check sent only the first 5 characters of the SHA-1 hash and found the suffix {count} time(s). "
                "The password itself was not sent and is not stored.",
            fix="Choose a new unique password and turn on two-factor authentication. Optic did not keep the password.",
            excerpt="",
            source_url="https://haveibeenpwned.com/Passwords",
        ))
    return r


def schedule_password_check(plan: Any, ctx: Any, add: Any) -> None:
    pw = getattr(plan, "hibp_password", "") or ""
    if not pw:
        return
    add("hibp:range", lambda pw=pw: pwned_password(ctx, pw))


def schedule_domain_checks(ctx: Any, hostname: str, add: Any) -> None:
    host = (hostname or "").strip(".").lower()
    if not host or "." not in host or host in ("localhost",):
        return
    add(f"crt:{host}", lambda hn=host: certificate_transparency(ctx, hn))
    add(f"twist:{host}", lambda hn=host: lookalike_check(ctx, hn))
