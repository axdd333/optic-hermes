"""v0.5 behaviour: one engine, saved identity, concrete readouts, grounded first impressions.

Every test runs against a throwaway HOME / HERMES_HOME and a fake network.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, Tuple

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent
PKG = "optic_engine_pkg"


def _pkg():
    if PKG in sys.modules:
        return sys.modules[PKG]
    spec = importlib.util.spec_from_file_location(PKG, str(PLUGIN_DIR / "__init__.py"),
                                                  submodule_search_locations=[str(PLUGIN_DIR)])
    m = importlib.util.module_from_spec(spec)
    m.__path__ = [str(PLUGIN_DIR)]
    sys.modules[PKG] = m
    spec.loader.exec_module(m)
    return m


def mod(name: str):
    _pkg()
    return importlib.import_module(f"{PKG}.{name}")


KEY = "AKIA" + "QWERTYUIOPASDFGH"
SECRETS = ("mona.private@gmail.com", "415 555 0134", KEY, "742 Evergreen", "sk-never-leak-0000")


@pytest.fixture()
def person(tmp_path, monkeypatch):
    home, hermes = tmp_path / "home", tmp_path / "hermes"
    (home / "Documents").mkdir(parents=True)
    (hermes / "memories").mkdir(parents=True)
    (hermes / "memories" / "USER.md").write_text(
        "Name: Mona Octavia\nGitHub: monadev\nLooking for a staff distributed-systems role in 2027.\n")
    (hermes / "memories" / "MEMORY.md").write_text("My cofounder's GitHub: bobbuilder\n")
    (hermes / ".env").write_text("OPENAI_KEY=sk-never-leak-0000\n")
    (home / "Documents" / "resume.txt").write_text(
        "Mona Octavia — mona.private@gmail.com — +1 415 555 0134\n"
        "My home address is 742 Evergreen Terrace\n"
        f"Old key: {KEY}\n"
        "Staff Software Engineer at Acme Cloud   Jan 2022 - Present\n"
        "Senior Software Engineer, Globex Systems   Jun 2018 - Dec 2021\n")
    (home / "Documents" / "linkedin_profile.txt").write_text(
        "Staff Software Engineer at Acme Cloud   Mar 2022 - Present\n"
        "Senior Software Engineer, Globex Systems   Jun 2018 - Dec 2021\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HERMES_HOME", str(hermes))
    monkeypatch.setenv("OPTIC_STEERING_ALLOW_GLOBAL_VENV", "0")
    monkeypatch.setenv("OPTIC_STEERING_PYTHON", "/nonexistent/python")
    _pkg()
    return tmp_path


def fake_fetcher(routes: Dict[str, Tuple[int, dict, Any]]):
    nu = mod("netutil")
    calls = []

    def tr(url, hdrs, timeout, max_bytes):
        calls.append(url)
        for prefix, (code, h, body) in routes.items():
            if url.startswith(prefix):
                return code, h, body if isinstance(body, bytes) else json.dumps(body).encode()
        return 404, {}, b"{}"

    f = nu.Fetcher(transport=tr, sleep=lambda s: None, min_interval=0, host_check=lambda h: True)
    f.calls = calls
    return f


GH = "https://api.github.com/users/monadev"
ROUTES = {
    GH + "/repos": (200, {}, [{"name": "raftlet", "description": "Raft consensus in Rust", "language": "Rust", "fork": False,
                               "stargazers_count": 3, "default_branch": "main", "pushed_at": "2026-01-01T00:00:00Z"}]),
    GH + "/events/public": (200, {}, [{"type": "PushEvent", "created_at": "2026-01-01T10:00:00Z",
                                       "payload": {"commits": [{"author": {"email": "mona.private@gmail.com"}}]}}]),
    GH: (200, {}, {"login": "monadev", "bio": "Distributed systems", "public_repos": 4, "followers": 2,
                   "blog": "https://mona.dev", "twitter_username": "mona_x"}),
    "https://raw.githubusercontent.com/": (404, {}, b""),
    "https://mona.dev/robots.txt": (404, {}, b""),
    "https://mona.dev": (200, {}, b'<html><title>Mona</title><a rel="me" href="https://bsky.app/profile/mona.bsky.social">b</a></html>'),
    "https://web.archive.org": (200, {}, [["timestamp"], ["20240101000000"]]),
    "https://rdap.org": (404, {}, b""),
    "https://hacker-news.firebaseio.com": (200, {}, {"id": "monadev", "karma": 3, "about": "I hate my boss"}),
    "https://hn.algolia.com": (200, {}, {"hits": []}),
    "https://www.reddit.com": (403, {}, b"blocked"),
    "https://public.api.bsky.app": (400, {}, {}),
}


def run(fetcher=None, **kw):
    runner = mod("backend.runner")
    kw.setdefault("lenses", ["career", "founder", "visa", "shadow"])
    return runner.execute_zero_input_sweep(age_18_affirmed=True, first_party_consent=True, use_steering=False,
                                           fetcher=fetcher or fake_fetcher(ROUTES), **kw)


def everything_on_disk(root: Path) -> str:
    return "\n".join(p.read_text(errors="ignore") for p in root.rglob("*") if p.is_file() and p.suffix in (".json", ".db", ".md", ""))


# ── discovery & saved identity ───────────────────────────────────────────
def test_finds_own_accounts_but_not_other_peoples(person):
    h = mod("harvester").harvest_hermes_scope()
    ident = h["identity"]
    assert ident["name"] == "Mona Octavia"
    assert [a["handle"] for a in ident["handles"]] == ["monadev"]
    assert any(c["handle"] == "bobbuilder" for c in ident["candidateHandles"])  # MEMORY.md may be about others
    assert "staff distributed-systems role" in h["inferredSignals"]["career"]
    assert "student" not in h["inferredSignals"]["visa"].lower()


def test_labelled_handles_parse():
    idn = mod("identity")
    got = idn.handles_from_text("GitHub: octo\nmy twitter is @jane_x\nHN - pgfan\nMastodon: @me@hachyderm.io\nx: 5 apples")
    pairs = {(g["platform"], g["handle"]) for g in got}
    assert {("github", "octo"), ("x", "jane_x"), ("hackernews", "pgfan"), ("mastodon", "me@hachyderm.io")} <= pairs
    assert not any(p == "x" and h == "5" for p, h in pairs)


def test_profile_decisions_win_and_persist(person):
    idn = mod("identity")
    idn.merge_discovered([{"platform": "bluesky", "handle": "monadev", "status": "candidate", "source": "same username"}])
    idn.decide("bluesky", "monadev", mine=False)
    idn.merge_discovered([{"platform": "bluesky", "handle": "monadev", "status": "confirmed", "source": "x"}])
    assert idn.is_rejected("bluesky", "monadev")  # discovery never overrides "not me"


# ── the audit ────────────────────────────────────────────────────────────
def test_full_audit_is_concrete_private_and_remembers(person):
    f = fake_fetcher(ROUTES)
    out = run(f)
    blob = json.dumps(out)
    for s in SECRETS:
        assert s not in blob, s
    for s in SECRETS:  # nothing sensitive is left anywhere Optic writes
        assert s not in everything_on_disk(person / "hermes" / "plugin-data"), s
    assert out["purgeReceipt"]["verified"]

    career = out["reportsByLens"]["career"]["readout"]
    titles = [x["title"] for x in career["fixFirst"]]
    assert any("Acme Cloud" in t for t in titles), titles  # the exact date mismatch survives the purge
    mismatch = next(x for x in career["fixFirst"] if "Acme Cloud" in x["title"])
    assert "Jan 2022" in mismatch["why"] and "Mar 2022" in mismatch["why"]
    assert any("email" in t.lower() for t in titles)  # real email in public commits
    assert career["working"] and not any("calm reviews" in json.dumps(career) for _ in [0])

    # bobbuilder (someone else) is never checked; HN same-name account is a question, not a finding
    assert not any("bobbuilder" in u for u in f.calls)
    assert "hate my boss" not in blob
    assert any(p.get("platform") == "Hacker News" for p in career["possibleProfiles"])

    # the visa readout lists the accounts to disclose
    assert any(a["handle"] == "monadev" for a in out["reportsByLens"]["visa"]["readout"]["accountsToList"])

    # remembered for next time: confirmed accounts + website, linked accounts, candidates
    saved = mod("identity").load()
    by = {(a["platform"], a["handle"]): a["status"] for a in saved["accounts"]}
    assert by[("github", "monadev")] == "confirmed"
    assert by.get(("hackernews", "monadev")) == "candidate"
    assert any(w["url"].startswith("https://mona.dev") for w in saved["websites"])


def test_second_run_needs_no_input_and_respects_not_me(person):
    run()
    idn = mod("identity")
    idn.decide("hackernews", "monadev", mine=False)
    out = run()
    assert not any(p.get("platform") == "Hacker News" for p in out["possibleProfiles"])


def test_unavailable_sources_are_never_called_clean(person):
    routes = dict(ROUTES)
    routes[GH] = (403, {"x-ratelimit-remaining": "0", "retry-after": "999"}, b"")
    out = run(fake_fetcher(routes))
    r = out["reportsByLens"]["career"]["readout"]
    assert r["unchecked"] and "may be incomplete" in r["headline"]


def test_offline_audit_never_touches_network(person, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("network used")

    monkeypatch.setattr(socket, "create_connection", boom)
    out = run(lenses=["career"], probe_public_urls=False)
    assert out["network"]["requests"] == 0
    assert "Only your local files" in out["reportsByLens"]["career"]["readout"]["headline"]


def test_no_filler_when_nothing_is_wrong(person):
    (person / "home" / "Documents" / "resume.txt").write_text("Engineer at Acme Cloud   Jan 2022 - Present\n")
    (person / "home" / "Documents" / "linkedin_profile.txt").write_text("Engineer at Acme Cloud   Jan 2022 - Present\n")
    out = run(lenses=["shadow"], probe_public_urls=False)
    r = out["reportsByLens"]["shadow"]
    assert r["readout"]["fixFirst"] == [] and r["hygieneChecklist"] == []
    assert r["readout"]["headline"].startswith("Nothing here would worry")


def test_markdown_reads_like_a_person_wrote_it(person):
    out = run(lenses=["career"])
    md = mod("analyzer").render_markdown_dossier(out["reportsByLens"]["career"])
    assert md.startswith("# How you read to a recruiter")
    assert "## Fix first" in md and "## Are these you?" in md
    for jargon in ("ontology", "neuron", "qwen", "lens", "scanId", "triage"):
        assert jargon not in md.lower(), jargon


# ── first impressions ────────────────────────────────────────────────────
def test_guard_drops_invented_facts_and_accusations():
    st = mod("steering")
    facts = "Wants to be seen as: a staff engineer.\nPublic accounts: Github @monadev.\nShipped work shows: Rust.\nProblem: date mismatch at Acme Cloud."
    assert st.guard_read("I see real Rust work on your GitHub. Your Acme Cloud dates need a look.", facts).count(".") == 2
    assert st.guard_read("You worked at Google in 2019, which is impressive.", facts) == ""
    assert st.guard_read("They might be involved in hacking.", facts) == ""
    assert st.guard_read("Your email is mona@x.com.", facts) == "" or "mona@x.com" not in st.guard_read("Your email is mona@x.com.", facts)


def test_first_impressions_attach_to_reports(person, monkeypatch):
    st = mod("steering")
    monkeypatch.setattr(st, "steering_status", lambda model_id=None: {"available": True})
    monkeypatch.setattr(st, "audience_reads", lambda sheet, lenses, **kw: {
        "ok": True, "engine": "x", "modelId": "m", "device": "cpu",
        "reads": {l: {"audience": l, "generous": "I see real Rust work.", "skeptical": "Your dates need a look."} for l in lenses}})
    runner = mod("backend.runner")
    out = runner.execute_zero_input_sweep(lenses=["career"], age_18_affirmed=True, first_party_consent=True,
                                          use_steering=True, fetcher=fake_fetcher(ROUTES))
    rep = out["reportsByLens"]["career"]
    assert rep["readout"]["audienceRead"]["skeptical"] == "Your dates need a look."
    md = mod("analyzer").render_markdown_dossier(rep)
    assert "On a skeptical day" in md


def test_fact_sheet_has_no_sensitive_data(person):
    out = run(lenses=["career"])
    st = mod("steering")
    r = out["reportsByLens"]["career"]["readout"]
    sheet = st.fact_sheet(intended_signal="x", accounts=[{"platform": "github", "handle": "monadev"}],
                          facts=out["ontologyFacts"], fixes=r["fixFirst"], working=r["working"])
    for s in SECRETS:
        assert s not in sheet


def test_worker_cannot_be_hijacked_by_a_stdlib_named_file(tmp_path):
    """A plugin file named like a stdlib module must not shadow it inside the model worker."""
    src = (PLUGIN_DIR / "steering_worker.py").read_text()
    d = tmp_path / "plug"
    d.mkdir()
    (d / "steering_worker.py").write_text(src.split("import argparse", 1)[0] + "import json\nprint(json.__file__)\n")
    (d / "json.py").write_text("raise SystemExit('shadowed')\n")
    out = subprocess.run([sys.executable, str(d / "steering_worker.py")], capture_output=True, text=True)
    assert out.returncode == 0 and str(d) not in out.stdout


# ── surfaces ─────────────────────────────────────────────────────────────
class Ctx:
    def __init__(self):
        self.tools, self.commands, self.cli, self.skills, self.prompts, self.llm = {}, {}, {}, {}, {}, None

    def get_config(self, k, d=None):
        return d

    def register_tool(self, name, toolset, schema, handler, **kw):
        self.tools[name] = handler

    def register_command(self, name, handler, **kw):
        self.commands[name] = handler

    def register_cli_command(self, name, help, setup_fn, handler_fn=None, **kw):
        self.cli[name] = setup_fn

    def register_skill(self, name, path, **kw):
        self.skills[name] = path

    def register_system_prompt_section(self, id, content, **kw):
        self.prompts[id] = content


def test_four_tools_and_gate(person):
    ctx = Ctx()
    _pkg().register(ctx)
    assert set(ctx.tools) == {"optic_audit", "optic_report", "optic_profile", "optic_forget"}
    assert json.loads(ctx.tools["optic_audit"]({"offline": True}))["ok"] is False  # 18+ / self-only gate
    assert json.loads(ctx.tools["optic_forget"]({}))["ok"] is False  # must confirm
    out = json.loads(ctx.tools["optic_audit"]({"age_18_affirmed": True, "first_party_consent": True, "offline": True,
                                               "lenses": ["career"]}))
    assert out["ok"] and out["readouts"]["career"]["headline"]
    rep = json.loads(ctx.tools["optic_report"]({"lens": "career"}))
    assert rep["ok"] and "# How you read" in rep["markdown"]
    assert "How you read" in ctx.commands["optic"]("")
    prof = json.loads(ctx.tools["optic_profile"]({"action": "reject", "platform": "github", "handle": "bobbuilder"}))
    assert any(a["handle"] == "bobbuilder" and a["status"] == "rejected" for a in prof["profile"]["accounts"])
    assert json.loads(ctx.tools["optic_forget"]({"confirm": True}))["ok"]
    assert mod("identity").load()["accounts"] == []


def test_api_profile_and_job(person, monkeypatch):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    client = TestClient(mod("backend.api").create_app())
    base = "/api/plugins/optic"
    assert client.get(base + "/overview").json()["ok"]
    assert client.post(base + "/profile", json={"action": "confirm", "platform": "bluesky", "handle": "mona.bsky.social"}).status_code == 200
    assert client.post(base + "/profile", json={"action": "bogus"}).status_code == 400
    job = client.post(base + "/jobs/auto", json={"age_18_affirmed": True, "first_party_consent": True, "external": False,
                                                  "lenses": ["career"]}).json()["job"]
    for _ in range(100):
        st = client.get(f"{base}/jobs/{job['jobId']}").json()["job"]
        if st["status"] in ("completed", "failed"):
            break
        time.sleep(0.05)
    assert st["status"] == "completed", st.get("error")
    assert "# How you read" in st["markdownByLens"]["career"]


def test_opt_in_and_repo_readmes_do_not_false_positive_immigration():
    det = mod("detectors")
    # Technical copy containing "opt-in", "opt-out", "/opt/", or "F-1 racing" must not flag immigration
    benign = det.detect_sensitive_topics(
        "Dual-currency One-Time Passes, Opt-In Shadow Shield, known breaches (opt-in), /opt/homebrew, F-1 racing",
        platform="GitHub",
        source_url="https://github.com/monadev/optic",
    )
    assert not any(f.kind == "sensitive_topic" for f in benign)

    # Real immigration status disclosures still match
    real = det.detect_sensitive_topics(
        "I am currently on F-1 OPT waiting for my EAD card approval after STEM OPT extension.",
        platform="Reddit",
        source_url="https://reddit.com/u/monadev",
    )
    assert any("Immigration" in f.title for f in real)


def test_resume_filename_matching_uses_word_boundaries():
    hv = mod("harvester")
    assert hv._looks_like_resume("Jane_Resume_2026")
    assert hv._looks_like_resume("jane-cv")
    assert hv._looks_like_resume("curriculum_vitae")
    assert not hv._looks_like_resume("opencv_guide")
    assert not hv._looks_like_resume("microbiology_jstor")
    assert not hv._looks_like_resume("company_profile_2025")


def test_steering_resolves_cached_model_fallback(tmp_path, monkeypatch):
    st = mod("steering")
    hub = tmp_path / "hf_hub"
    snap = hub / "models--Qwen--Qwen2.5-0.5B-Instruct" / "snapshots" / "abc123"
    snap.mkdir(parents=True)
    (snap / "config.json").write_text("{}", encoding="utf-8")
    monkeypatch.setenv("HF_HUB_CACHE", str(hub))
    # Even when default is 1.5B, offline fallback picks the cached 0.5B model cleanly
    assert st.resolve_cached_model("Qwen/Qwen2.5-1.5B-Instruct") == "Qwen/Qwen2.5-0.5B-Instruct"


def test_desktop_plugin_uses_v05_tool_names():
    js = (PLUGIN_DIR / "desktop" / "plugin.js").read_text(encoding="utf-8")
    assert "optic_export_report" not in js
    assert "optic_report(" in js

