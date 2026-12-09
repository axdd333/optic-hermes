"""Tests for the local-first pipeline, ontology, detectors and resilient fetcher.

No test touches the real network: a fake transport answers every request.
"""
from __future__ import annotations

import importlib.util
import json
import socket
import sys
from pathlib import Path
from typing import Dict, Tuple

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _pkg():
    name = "optic_pipe_pkg"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, str(PLUGIN_DIR / "__init__.py"), submodule_search_locations=[str(PLUGIN_DIR)])
    mod = importlib.util.module_from_spec(spec)
    mod.__path__ = [str(PLUGIN_DIR)]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(autouse=True)
def isolated_home(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    (tmp_path / "hermes").mkdir()
    _pkg()
    yield


def mod(name):
    _pkg()
    return importlib.import_module(f"optic_pipe_pkg.{name}")


RESUME = """Jane Doe
Senior Engineer at Acme Corp   Jan 2021 - Present
Software Engineer, Globex   Jun 2018 - Dec 2020
B.S. Computer Science, State University   2014 - 2018
Built distributed systems in Rust and Python. Contact: jane@example.com
"""
LINKEDIN = """Senior Engineer at Acme Corp   Mar 2021 - Present
Software Engineer, Globex   Jun 2018 - Dec 2020
"""


# ── fake network ─────────────────────────────────────────────────────────
class FakeNet:
    def __init__(self, routes: Dict[str, Tuple[int, dict, object]]):
        self.routes, self.calls = routes, []

    def __call__(self, url, headers, timeout, max_bytes):
        self.calls.append(url)
        for prefix, (code, hdrs, body) in self.routes.items():
            if url.startswith(prefix):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                return code, {k.lower(): v for k, v in hdrs.items()}, data
        return 404, {}, b"{}"


def fetcher(routes, **kw):
    nu = mod("netutil")
    kw.setdefault("sleep", lambda s: None)
    kw.setdefault("min_interval", 0)
    kw.setdefault("host_check", lambda h: True)
    return nu.Fetcher(transport=FakeNet(routes), **kw)


# ── netutil ──────────────────────────────────────────────────────────────
def test_fetcher_retries_then_succeeds():
    nu = mod("netutil")
    seq = [(503, {}, b""), (200, {}, b'{"a":1}')]
    calls = []

    def tr(url, h, t, m):
        calls.append(1)
        return seq[min(len(calls) - 1, 1)]

    f = nu.Fetcher(transport=tr, sleep=lambda s: None, min_interval=0)
    res = f.get("https://example.com/x")
    assert res.ok and res.json() == {"a": 1} and len(calls) == 2


def test_fetcher_reports_rate_limit_not_clean():
    nu = mod("netutil")
    f = nu.Fetcher(transport=lambda *a: (403, {"x-ratelimit-remaining": "0", "retry-after": "999"}, b""), sleep=lambda s: None, min_interval=0)
    assert f.get("https://api.github.com/users/x").status == nu.RATE_LIMITED


def test_fetcher_ssrf_guard_blocks_private():
    nu = mod("netutil")
    f = nu.Fetcher(transport=lambda *a: (200, {}, b"secret"), sleep=lambda s: None)
    assert f.get("http://127.0.0.1/admin", guard_ssrf=True).status == nu.BLOCKED
    assert f.get("file:///etc/passwd").status == nu.ERROR


def test_fetcher_respects_robots():
    nu = mod("netutil")
    f = fetcher({"https://site.test/robots.txt": (200, {}, b"User-agent: *\nDisallow: /private"),
                 "https://site.test/": (200, {}, b"<html>ok</html>")})
    assert f.get("https://site.test/private", respect_robots=True).status == nu.BLOCKED
    assert f.get("https://site.test/", respect_robots=True).ok


def test_cache_hits_and_skips_failures(tmp_path):
    nu = mod("netutil")
    n = {"c": 0}

    def tr(u, h, t, m):
        n["c"] += 1
        return 200, {}, b'{"v":1}'

    f = nu.Fetcher(transport=tr, cache_dir=tmp_path / "c", sleep=lambda s: None, min_interval=0)
    f.get("https://a.test/1"); f.get("https://a.test/1")
    assert n["c"] == 1 and f.stats["cache_hits"] == 1


# ── detectors ────────────────────────────────────────────────────────────
def test_secret_detection_masks_value():
    d = mod("detectors")
    key = "AKIA" + "ABCDEFGHIJKLMNOP"
    out = d.detect_secrets(f"aws_key={key}", platform="GitHub", source_url="u")
    assert out and key not in out[0].excerpt and out[0].severity == "high"


def test_routine_inference_finds_quiet_hours():
    d = mod("detectors")
    # active 13:00-23:00 UTC => asleep ~03:00-12:00 UTC... quiet centre ~08 UTC
    ts = [f"2025-03-{day:02d}T{hr:02d}:10:00Z" for day in range(1, 8) for hr in range(13, 24)] * 1
    r = d.infer_routine(ts)
    assert r and r["events"] == len(ts) and -14 <= r["estimatedUtcOffsetHours"] <= 14
    assert d.infer_routine(ts[:5]) is None


# ── ontology ─────────────────────────────────────────────────────────────








# ── pipeline ─────────────────────────────────────────────────────────────




def test_purge_overwrites_and_deletes_files():
    pl = mod("pipeline")
    ws = pl.LocalWorkspace("run_test")
    p = ws.tmp_file("raw.txt", b"secret resume text")
    ws.stash("resume", "hello")
    r = ws.purge()
    assert r.files_overwritten == 1 and not p.exists() and r.verified and r.chars_cleared == 5


GH = "https://api.github.com/users/janedoe"
ROUTES = {
    GH + "/repos": (200, {}, [{"name": "raftlet", "description": "Rust raft", "language": "Rust", "fork": False,
                               "stargazers_count": 3, "pushed_at": "2025-01-01T00:00:00Z", "default_branch": "main"}]),
    GH + "/events/public": (200, {}, [{"type": "PushEvent", "created_at": "2025-01-01T10:00:00Z",
                                       "payload": {"commits": [{"author": {"email": "jane.real@gmail.com"}}]}}]),
    GH: (200, {}, {"login": "janedoe", "bio": "Rust person", "public_repos": 4, "followers": 2, "email": "jane@public.dev",
                   "blog": "https://jane.test", "twitter_username": "janedoe_x", "updated_at": "2025-01-01T00:00:00Z"}),
    "https://raw.githubusercontent.com/janedoe/raftlet": (200, {}, b"# raftlet\nkey: " + b"AKIA" + b"ABCDEFGHIJKLMNOP"),
    "https://raw.githubusercontent.com/janedoe/janedoe": (404, {}, b""),
    "https://hacker-news.firebaseio.com": (404, {}, b"null"),
    "https://hn.algolia.com": (200, {}, {"hits": []}),
    "https://www.reddit.com": (403, {}, b"blocked"),
    "https://public.api.bsky.app": (400, {}, {}),
    "https://jane.test/robots.txt": (404, {}, b""),
    "https://jane.test": (200, {}, b'<html><title>Jane</title><a rel="me" href="https://github.com/janedoe">gh</a>mail jane@jane.test</html>'),
    "https://web.archive.org": (200, {}, [["timestamp"], ["20200101000000"], ["20200201000000"]]),
    "https://rdap.org": (404, {}, b""),
}








