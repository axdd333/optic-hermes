"""Polite, resilient, logged-out HTTP client for Optic's public-data lookups.

Everything here talks only to public, unauthenticated endpoints. Design goals:

* **Never silently wrong.** Every call returns a :class:`FetchResult` with an
  explicit status (``ok``, ``not_found``, ``rate_limited``, ``blocked``,
  ``timeout``, ``error``) so a failed lookup is never mistaken for "clean".
* **Polite.** Per-host minimum spacing, ``Retry-After`` honoured, bounded
  retries with exponential backoff + jitter, a descriptive User-Agent, and
  robots.txt respected for arbitrary websites.
* **Cheap.** A small on-disk TTL cache means re-running an audit does not burn
  unauthenticated API quotas (GitHub allows 60 requests/hour per IP).
* **Safe.** Arbitrary-website fetches refuse non-http(s) schemes and any host
  that resolves to a private, loopback, link-local or reserved address
  (SSRF guard), and every response is size-capped.
* **Testable.** The network is behind an injectable ``transport`` callable.
"""

from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import random
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import urllib.robotparser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple

USER_AGENT = "OpticSelfAudit/0.4 (+first-party, logged-out, read-only self-audit)"

# status values
OK = "ok"
NOT_FOUND = "not_found"
RATE_LIMITED = "rate_limited"
BLOCKED = "blocked"  # robots.txt / SSRF guard / 401 / 403
TIMEOUT = "timeout"
ERROR = "error"

DEFAULT_MAX_BYTES = 400_000
DEFAULT_TTL_SECONDS = 6 * 3600

# A transport takes (url, headers, timeout, max_bytes) and returns
# (status_code, headers_dict_lowercase, body_bytes). It may raise.
Transport = Callable[[str, Dict[str, str], float, int], Tuple[int, Dict[str, str], bytes]]


@dataclass
class FetchResult:
    url: str
    status: str
    http_status: Optional[int] = None
    body: bytes = b""
    headers: Dict[str, str] = field(default_factory=dict)
    from_cache: bool = False
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == OK

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")

    def json(self) -> Any:
        try:
            return json.loads(self.text())
        except (ValueError, TypeError):
            return None


def _default_transport(url: str, headers: Dict[str, str], timeout: float, max_bytes: int):
    req = urllib.request.Request(url, headers=headers, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read(max_bytes)
            hdrs = {k.lower(): v for k, v in resp.headers.items()}
            return getattr(resp, "status", 200), hdrs, body
    except urllib.error.HTTPError as exc:
        hdrs = {k.lower(): v for k, v in (exc.headers or {}).items()}
        try:
            body = exc.read(max_bytes)
        except Exception:
            body = b""
        return exc.code, hdrs, body


def is_public_host(host: str) -> bool:
    """True only if every address the host resolves to is publicly routable."""
    if not host:
        return False
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            return False
    return True


class Fetcher:
    """Resilient GET-only client with caching, pacing and retries."""

    def __init__(
        self,
        *,
        transport: Optional[Transport] = None,
        cache_dir: Optional[Path] = None,
        ttl_seconds: int = DEFAULT_TTL_SECONDS,
        min_interval: float = 0.35,
        retries: int = 2,
        timeout: float = 8.0,
        sleep: Callable[[float], None] = time.sleep,
        host_check: Callable[[str], bool] = is_public_host,
        offline: bool = False,
    ) -> None:
        self._transport = transport or _default_transport
        self._cache_dir = cache_dir
        self._ttl = ttl_seconds
        self._min_interval = min_interval
        self._retries = max(0, retries)
        self._timeout = timeout
        self._sleep = sleep
        self._host_check = host_check
        self._offline = offline
        self._last_hit: Dict[str, float] = {}
        self._lock = threading.Lock()
        self._robots: Dict[str, Optional[urllib.robotparser.RobotFileParser]] = {}
        self.stats = {"requests": 0, "cache_hits": 0, "retries": 0}
        if cache_dir:
            try:
                cache_dir.mkdir(parents=True, exist_ok=True)
            except OSError:
                self._cache_dir = None

    # ── cache ────────────────────────────────────────────────────────────
    def _cache_path(self, url: str) -> Optional[Path]:
        if not self._cache_dir:
            return None
        return self._cache_dir / (hashlib.sha256(url.encode()).hexdigest()[:40] + ".json")

    def _cache_get(self, url: str) -> Optional[FetchResult]:
        p = self._cache_path(url)
        if not p or not p.is_file():
            return None
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if time.time() - float(data["t"]) > self._ttl:
                return None
            return FetchResult(
                url=url,
                status=data["status"],
                http_status=data.get("http"),
                body=data.get("body", "").encode("utf-8"),
                from_cache=True,
            )
        except (OSError, ValueError, KeyError):
            return None

    def _cache_put(self, res: FetchResult) -> None:
        # Only cache definitive answers, never transient failures.
        if res.status not in (OK, NOT_FOUND):
            return
        p = self._cache_path(res.url)
        if not p:
            return
        try:
            tmp = p.with_suffix(".tmp")
            tmp.write_text(
                json.dumps({"t": time.time(), "status": res.status, "http": res.http_status,
                            "body": res.text()}),
                encoding="utf-8",
            )
            tmp.replace(p)
        except OSError:
            pass

    def clear_cache(self) -> int:
        n = 0
        if self._cache_dir and self._cache_dir.is_dir():
            for f in self._cache_dir.glob("*.json"):
                try:
                    f.unlink()
                    n += 1
                except OSError:
                    pass
        return n

    # ── pacing ───────────────────────────────────────────────────────────
    def _pace(self, host: str) -> None:
        with self._lock:
            now = time.monotonic()
            wait = self._last_hit.get(host, 0.0) + self._min_interval - now
            self._last_hit[host] = max(now, self._last_hit.get(host, 0.0) + self._min_interval)
        if wait > 0:
            self._sleep(wait)

    # ── robots ───────────────────────────────────────────────────────────
    def allowed_by_robots(self, url: str) -> bool:
        parsed = urllib.parse.urlparse(url)
        origin = f"{parsed.scheme}://{parsed.netloc}"
        if origin not in self._robots:
            rp = urllib.robotparser.RobotFileParser()
            res = self.get(origin + "/robots.txt", cache=True, max_bytes=100_000, _skip_robots=True)
            if res.ok:
                rp.parse(res.text().splitlines())
                self._robots[origin] = rp
            elif res.status == NOT_FOUND:
                self._robots[origin] = None  # no robots.txt: allowed
            else:
                # Cannot read robots.txt for another reason: be conservative.
                self._robots[origin] = rp
                rp.disallow_all = True
        rp = self._robots[origin]
        return True if rp is None else rp.can_fetch(USER_AGENT, url)

    # ── main entry ───────────────────────────────────────────────────────
    def get(
        self,
        url: str,
        *,
        accept: str = "application/json",
        cache: bool = True,
        max_bytes: int = DEFAULT_MAX_BYTES,
        guard_ssrf: bool = False,
        respect_robots: bool = False,
        _skip_robots: bool = False,
    ) -> FetchResult:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return FetchResult(url, ERROR, detail="unsupported URL")
        if self._offline:
            return FetchResult(url, ERROR, detail="offline mode")
        if guard_ssrf and not self._host_check(parsed.hostname):
            return FetchResult(url, BLOCKED, detail="host is not publicly routable")
        if respect_robots and not _skip_robots and not self.allowed_by_robots(url):
            return FetchResult(url, BLOCKED, detail="disallowed by robots.txt")

        if cache:
            hit = self._cache_get(url)
            if hit:
                self.stats["cache_hits"] += 1
                return hit

        headers = {"User-Agent": USER_AGENT, "Accept": accept}
        attempt = 0
        last = FetchResult(url, ERROR, detail="no attempt")
        while True:
            self._pace(parsed.hostname)
            self.stats["requests"] += 1
            try:
                code, hdrs, body = self._transport(url, headers, self._timeout, max_bytes)
            except (socket.timeout, TimeoutError):
                last = FetchResult(url, TIMEOUT, detail="timed out")
            except urllib.error.URLError as exc:
                reason = getattr(exc, "reason", exc)
                kind = TIMEOUT if isinstance(reason, (socket.timeout, TimeoutError)) else ERROR
                last = FetchResult(url, kind, detail=type(reason).__name__)
            except Exception as exc:  # noqa: BLE001 - classify, never crash an audit
                last = FetchResult(url, ERROR, detail=type(exc).__name__)
            else:
                if 200 <= code < 300:
                    res = FetchResult(url, OK, code, body, hdrs)
                    if cache:
                        self._cache_put(res)
                    return res
                if code == 404 or code == 410:
                    res = FetchResult(url, NOT_FOUND, code, body, hdrs)
                    if cache:
                        self._cache_put(res)
                    return res
                if code == 429 or (code == 403 and hdrs.get("x-ratelimit-remaining") == "0"):
                    last = FetchResult(url, RATE_LIMITED, code, body, hdrs, detail="rate limited")
                    delay = _retry_after(hdrs)
                    # Do not sleep for minutes inside an interactive audit.
                    if delay is not None and delay > 10:
                        return last
                elif code in (401, 403):
                    return FetchResult(url, BLOCKED, code, body, hdrs, detail="gated or blocked")
                elif 500 <= code < 600:
                    last = FetchResult(url, ERROR, code, body, hdrs, detail=f"server error {code}")
                else:
                    return FetchResult(url, ERROR, code, body, hdrs, detail=f"unexpected status {code}")

            if attempt >= self._retries:
                return last
            attempt += 1
            self.stats["retries"] += 1
            base = _retry_after(last.headers) if last.headers else None
            self._sleep(base if base is not None else (0.6 * (2 ** (attempt - 1)) + random.random() * 0.3))

    def get_json(self, url: str, **kw: Any) -> Tuple[FetchResult, Any]:
        res = self.get(url, **kw)
        return res, (res.json() if res.ok else None)


def _retry_after(headers: Dict[str, str]) -> Optional[float]:
    raw = (headers or {}).get("retry-after")
    if not raw:
        reset = (headers or {}).get("x-ratelimit-reset")
        if reset and reset.isdigit():
            return max(0.0, float(reset) - time.time())
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        return None


def default_cache_dir() -> Optional[Path]:
    """Cache lives under the plugin's own data dir so ``wipe`` removes it too."""
    try:
        from .storage import get_optic_data_dir

        return get_optic_data_dir() / "http-cache"
    except Exception:  # noqa: BLE001
        return None


def make_default_fetcher(**kw: Any) -> Fetcher:
    if os.environ.get("OPTIC_OFFLINE") == "1":
        kw.setdefault("offline", True)
    kw.setdefault("cache_dir", default_cache_dir())
    return Fetcher(**kw)
