"""Tests for v0.4 upgrades: public identity preservation, Hermes PluginLlm contract,
three-phase SQLite backend migration & runner, and tiny-Qwen neuron steering bridge.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import sqlite3
import sys
from pathlib import Path
from typing import Any, Dict, Optional, Sequence, Tuple

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _pkg():
    name = "optic_v04_pkg"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name,
        str(PLUGIN_DIR / "__init__.py"),
        submodule_search_locations=[str(PLUGIN_DIR)],
    )
    mod = importlib.util.module_from_spec(spec)
    mod.__path__ = [str(PLUGIN_DIR)]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def mod(name: str):
    _pkg()
    return importlib.import_module(f"optic_v04_pkg.{name}")


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("OPTIC_STEERING_ALLOW_GLOBAL_VENV", "0")
    (tmp_path / "home").mkdir(exist_ok=True)
    (tmp_path / "hermes").mkdir(exist_ok=True)
    _pkg()
    yield


def test_public_urls_strip_tokens_and_skip_private_hosts():
    onto = mod("ontology")
    txt = (
        "Portfolio: https://jane.dev/projects?token=supersecret#frag "
        "Local: http://127.0.0.1:8080/admin "
        "GitHub: https://github.com/janedoe/ "
        "Internal: http://db.internal/keys"
    )
    urls = onto.extract_public_urls(txt)
    assert "https://jane.dev/projects" in urls
    assert "https://github.com/janedoe" in urls
    assert all("supersecret" not in u and "frag" not in u for u in urls)
    assert all("127.0.0.1" not in u and "db.internal" not in u for u in urls)




def test_hermes_plugin_llm_complete_structured_signature():
    an = mod("analyzer")
    captured: Dict[str, Any] = {}

    class FakeResult:
        model = "test-hermes-model"
        parsed = {
            "inferredSummary": "Clear distributed systems proof with minor commit-email friction.",
            "primaryAccessRisk": "Public commit email exposure on GitHub.",
            "categoryScores": {
                "narrativeClarity": 84,
                "crossSourceConsistency": 90,
                "policyRiskExposure": 88,
                "privacyResidueHygiene": 70,
            },
            "evidenceCards": [
                {
                    "id": "ev-1",
                    "platform": "GitHub",
                    "excerpt": "Public commit carries masked email",
                    "inferenceNote": "Scrapers harvest public commit emails.",
                    "verdict": "Gradual Review / Archive",
                }
            ],
            "hygieneChecklist": [
                {
                    "id": "hyg-1",
                    "title": "Switch git config to GitHub no-reply email",
                    "rationale": "Prevents future email exposure.",
                    "priority": "medium",
                }
            ],
            "signalUpgrades": [
                {
                    "id": "upg-1",
                    "title": "Pin flagship Rust repository",
                    "rationale": "Reinforces distributed systems positioning.",
                    "priority": "medium",
                }
            ],
        }
        text = json.dumps(parsed)

    class RealShapePluginLlm:
        """Matches agent.plugin_llm.PluginLlm.complete_structured exact keyword-only signature."""

        def complete_structured(
            self,
            *,
            instructions: str,
            input: Sequence[Any],
            json_schema: Optional[Any] = None,
            json_mode: bool = False,
            schema_name: Optional[str] = None,
            system_prompt: Optional[str] = None,
            temperature: Optional[float] = None,
            max_tokens: Optional[int] = None,
            purpose: Optional[str] = None,
        ):
            captured["instructions"] = instructions
            captured["input"] = list(input)
            captured["json_schema"] = json_schema
            captured["json_mode"] = json_mode
            captured["schema_name"] = schema_name
            captured["system_prompt"] = system_prompt
            captured["purpose"] = purpose
            return FakeResult()

    out = an.run_optic_analysis(
        lens="career",
        region="global",
        intended_signal="A focused distributed systems engineer",
        scrubbed_snippets=[{"id": "1", "platform": "Public Handles", "text": "Public handles: GitHub:@janedoe"}],
        llm_client=RealShapePluginLlm(),
        use_llm=True,
    )
    assert out["engine"] == "hermes-llm:test-hermes-model"
    assert captured["json_mode"] is True
    assert captured["schema_name"] == "InferenceReport"
    assert captured["input"][0]["type"] == "text"
    assert "@janedoe" in captured["input"][0]["text"]
    assert out["report"]["categoryScores"]["narrativeClarity"] == 84


def test_sqlite_store_migrates_old_v03_schema():
    st = mod("storage")
    bs = mod("backend.store")
    db_path = st.get_optic_data_dir() / "optic.db"
    # Seed a legacy v0.3 schema (without purge_receipt_json / steered_perspectives_json / etc.)
    conn = sqlite3.connect(str(db_path))
    try:
        with conn:
            conn.executescript(
                """
                CREATE TABLE jobs (
                    job_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0,
                    phase TEXT NOT NULL DEFAULT 'QUEUED',
                    lenses_json TEXT NOT NULL DEFAULT '[]',
                    region TEXT NOT NULL DEFAULT 'global',
                    trace_json TEXT NOT NULL DEFAULT '[]',
                    harvest_summary_json TEXT,
                    report_ids_json TEXT NOT NULL DEFAULT '{}',
                    error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                """
            )
    finally:
        conn.close()

    created = bs.create_job("job_mig_1", ["career", "shadow"], "global")
    assert created["jobId"] == "job_mig_1"
    updated = bs.update_job(
        "job_mig_1",
        purge_receipt={"verified": True, "buffersCleared": 2},
        public_footprint={"handles": [{"platform": "github", "handle": "mig"}], "websites": [], "links": []},
    )
    assert updated is not None
    assert updated["purgeReceipt"]["verified"] is True
    assert updated["publicFootprint"]["handles"][0]["handle"] == "mig"


def test_three_phase_backend_runner_with_fake_network(tmp_path):
    runner = mod("backend.runner")
    nu = mod("netutil")

    # Seed Hermes memory with handle + public link + secret file that must be blocked
    hermes_dir = tmp_path / "hermes"
    (hermes_dir / "memories").mkdir(parents=True, exist_ok=True)
    (hermes_dir / "memories" / "USER.md").write_text(
        "Shipping distributed Rust tools. GitHub: https://github.com/rustdev\nBlog: https://rustdev.io/notes\n",
        encoding="utf-8",
    )
    (hermes_dir / ".env").write_text("SECRET_TOKEN=sk-must-never-leak-anywhere\n", encoding="utf-8")

    routes: Dict[str, Tuple[int, dict, object]] = {
        "https://api.github.com/users/rustdev/repos": (200, {}, [{"name": "kv", "description": "Rust KV", "language": "Rust", "fork": False, "stargazers_count": 5, "default_branch": "main"}]),
        "https://api.github.com/users/rustdev/events/public": (200, {}, []),
        "https://api.github.com/users/rustdev": (200, {}, {"login": "rustdev", "bio": "Distributed systems", "public_repos": 2, "followers": 10, "blog": "https://rustdev.io"}),
        "https://raw.githubusercontent.com/rustdev": (404, {}, b""),
        "https://rustdev.io/robots.txt": (404, {}, b""),
        "https://rustdev.io": (200, {}, b"<html><title>RustDev</title>Building distributed systems</html>"),
        "https://web.archive.org": (200, {}, [["timestamp"], ["20240101000000"]]),
        "https://rdap.org": (404, {}, b""),
        "https://hacker-news.firebaseio.com": (404, {}, b"null"),
        "https://www.reddit.com": (403, {}, b"blocked"),
        "https://public.api.bsky.app": (400, {}, {}),
    }

    def tr(url, hdrs, timeout, max_bytes):
        for prefix, (code, h, body) in routes.items():
            if url.startswith(prefix):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                return code, h, data
        return 404, {}, b"{}"

    fake_fetcher = nu.Fetcher(transport=tr, sleep=lambda s: None, min_interval=0, host_check=lambda h: True)
    out = runner.execute_zero_input_sweep(
        lenses=["career", "shadow"],
        region="global",
        age_18_affirmed=True,
        first_party_consent=True,
        probe_public_urls=True,
        use_llm=False,
        use_steering=False,
        fetcher=fake_fetcher,
    )
    assert out["purgeReceipt"]["verified"] is True
    assert out["phaseStates"]["local"]["status"] == "done"
    assert out["phaseStates"]["purge"]["status"] == "done"
    assert out["phaseStates"]["external"]["status"] == "done"
    assert set(out["reportsByLens"].keys()) == {"career", "shadow"}
    assert any(h["handle"] == "rustdev" for h in out["publicFootprint"]["handles"])
    assert "https://rustdev.io" in out["publicFootprint"]["websites"]
    assert "sk-must-never-leak-anywhere" not in json.dumps(out)
    assert out["coverage"]["ok"] >= 2


def test_steering_bridge_scrubs_sensitive_and_enforces_guardrails(monkeypatch):
    steer = mod("steering")

    raw = (
        "Public handles: GitHub:@janedoe (https://github.com/janedoe)\n"
        "Website: https://jane.dev\n"
        "Private email: jane@secret.org Phone: 415-555-1234 Key: AKIA1234567890ABCDEF"
    )
    cleaned = steer.scrub_sensitive_keep_public(raw)
    assert "@janedoe" in cleaned and "https://jane.dev" in cleaned
    assert "jane@secret.org" not in cleaned
    assert "415-555-1234" not in cleaned
    assert "AKIA1234567890ABCDEF" not in cleaned

    # Mock worker pool to verify compliance guardrails strip UPL/mass-deletion from steered model prose
    monkeypatch.setattr(
        steer._POOL,
        "request",
        lambda payload, model_id=None: {
            "ok": True,
            "engine": "qwen-neuron-steered",
            "modelId": "Qwen/Qwen2.5-0.5B-Instruct",
            "device": "mps",
            "baseline": {"text": "You should delete all your posts immediately.", "alpha": 0.0, "elapsedMs": 10},
            "perspectives": {
                "visa": {
                    "lens": "visa",
                    "text": "You have an 80% chance of visa approval if you omit your old handles on the DS-160.",
                    "alpha": 1.25,
                    "cosineDistance": 0.02,
                    "topNeurons": [],
                }
            },
        },
    )
    res = steer.run_steered_perspectives(raw, lenses=["visa"])
    assert res["ok"] is True
    assert "80% chance of visa approval" not in res["perspectives"]["visa"]["text"]
    assert "omit your old handles on the DS-160" not in res["perspectives"]["visa"]["text"]
    assert "delete all your posts immediately" not in res["baseline"]["text"]
    assert set(res["perspectives"]["visa"]["complianceRedactions"]) == {"visa_approval_odds", "ds160_omission_advice"}

    # Empty input fails cleanly
    empty = steer.run_steered_perspectives("   ")
    assert empty["ok"] is False

    # Worker env must strip Hermes Python PYTHONPATH/PYTHONHOME/VIRTUAL_ENV
    monkeypatch.setenv("PYTHONPATH", "/fake/py314/site-packages")
    monkeypatch.setenv("PYTHONHOME", "/fake/home")
    monkeypatch.setenv("VIRTUAL_ENV", "/fake/venv")
    env = steer._clean_worker_env()
    assert "PYTHONPATH" not in env and "PYTHONHOME" not in env and "VIRTUAL_ENV" not in env
    assert env["HF_HUB_DISABLE_XET"] == "1"


def test_wipe_all_data_preserves_steering_runtime_and_cache():
    st = mod("storage")
    bs = mod("backend.store")
    data_dir = st.get_optic_data_dir()
    (data_dir / "steering-venv").mkdir(parents=True)
    (data_dir / "steering-venv" / "marker").write_text("keep", encoding="utf-8")
    (data_dir / "steering_cache").mkdir(parents=True)
    (data_dir / "steering_cache" / "steering_vec.pt").write_text("cached", encoding="utf-8")
    st.save_report({"scanId": "scan_wipe_check", "lens": "career"})
    st.save_session({"sessionId": "opt_wipe_check", "lens": "career"})
    bs.create_job("job_wipe_check", ["career"], "global")

    res = st.wipe_all_data()
    assert res["wiped"] is True
    assert res["reportsRemoved"] == 1
    assert res["sessionsRemoved"] == 1
    assert not (data_dir / "reports").exists()
    assert not (data_dir / "sessions").exists()
    assert not (data_dir / "optic.db").exists()
    assert (data_dir / "steering-venv" / "marker").is_file()
    assert (data_dir / "steering_cache" / "steering_vec.pt").is_file()




def test_phase3_runner_never_sends_raw_consistency_lines_to_external_llm(tmp_path):
    runner = mod("backend.runner")
    nu = mod("netutil")

    docs_dir = tmp_path / "home" / "Documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    (docs_dir / "my_resume.txt").write_text(
        "Jane Doe\nLead Engineer at SecretProjectX (email: raw.leak@corp.internal)  Jan 2020 - Dec 2022\n",
        encoding="utf-8",
    )
    (docs_dir / "linkedin_profile.txt").write_text(
        "Jane Doe\nLead Engineer at SecretProjectX  Jun 2020 - Dec 2022\n",
        encoding="utf-8",
    )

    captured = []

    class SpyLlm:
        def complete_structured(self, *, instructions, input, **kw):
            captured.append(input)

            class R:
                model = "spy"
                parsed = None
                text = ""

            return R()

    fake_fetcher = nu.Fetcher(transport=lambda *a: (404, {}, b"{}"), sleep=lambda s: None, min_interval=0, host_check=lambda h: True)
    runner.execute_zero_input_sweep(
        lenses=["career"],
        region="global",
        age_18_affirmed=True,
        first_party_consent=True,
        probe_public_urls=True,
        use_llm=True,
        llm_client=SpyLlm(),
        use_steering=False,
        fetcher=fake_fetcher,
    )
    assert captured, "Expected external LLM to be called"
    sent_blob = json.dumps(captured)
    assert "raw.leak@corp.internal" not in sent_blob
    assert "rawLine" not in sent_blob


def test_sqlite_store_closes_connections_cleanly():
    import gc
    import warnings

    bs = mod("backend.store")
    gc.collect()
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always", ResourceWarning)
        bs.create_job("job_res_1", ["career"], "global")
        for _ in range(5):
            bs.get_job("job_res_1")
            bs.list_jobs()
        gc.collect()
    unclosed = [w for w in caught if "unclosed database" in str(w.message)]
    assert unclosed == []


def test_desktop_ui_keeps_neuron_engine_completely_behind_the_scenes():
    ui_path = PLUGIN_DIR / "desktop" / "plugin.js"
    src = ui_path.read_text(encoding="utf-8")
    low = src.lower()
    # User-facing UI must not expose neuron tweaking controls, sliders, or Qwen jargon
    for forbidden in (
        "neuron lab",
        "qwen",
        "tweak",
        "top_k",
        "topk",
        "steering_alpha",
        "steering_skepticism",
        "steering_mode",
        "pure_neuron",
        "type: 'range'",
        'type: "range"',
        "unsteered baseline",
        "cosine",
        "l2shift",
        "layer ",
        "hmac",
    ):
        assert forbidden not in low, f"Unexpected internal jargon {forbidden!r} exposed in desktop/plugin.js"
    # Still invokes the automatic audit endpoint with behind-the-scenes perspectives enabled
    assert "/jobs/auto" in src
    assert "use_steering: true" in src


def test_harvester_skips_third_party_reference_domains_as_personal_site():
    hv = mod("harvester")
    txt = (
        "Cited https://about.jstor.org/terms and https://arxiv.org/abs/2401.00001 "
        "and https://docs.python.org/3/library/re.html — my portfolio is https://janedoe.dev/work"
    )
    sites = hv._extract_personal_websites(txt)
    assert sites == ["https://janedoe.dev"]


def test_markdown_dossier_renders_audience_read_without_internal_jargon():
    an = mod("analyzer")
    out = an.run_optic_analysis(
        lens="career",
        region="global",
        intended_signal="A focused distributed systems engineer",
        use_llm=False,
    )
    rep = out["report"]
    rep["steeredPerspectives"] = {
        "modelId": "Qwen/Qwen2.5-0.5B-Instruct",
        "perspective": {
            "lens": "career",
            "audience": "Technical Recruiter / Hiring Manager",
            "text": "Your shipped Rust repositories clearly back your systems focus. Pin a short architecture README on your flagship repo.",
        },
    }
    md = an.render_markdown_dossier(rep)
    assert "### First-Impression Read (Technical Recruiter / Hiring Manager)" in md
    assert "Your shipped Rust repositories clearly back your systems focus." in md
    assert "qwen" not in md.lower()
    assert "neuron" not in md.lower()


def test_trim_complete_sentence_cleans_dangling_list_markers():
    sw = mod("steering_worker")
    fn = sw.QwenNeuronSteeringEngine._trim_complete_sentence
    cleaned = fn(None, "**Immediate Impression:** Strong shipped work in Python. Pin one flagship repo.\n3.")
    assert cleaned == "Strong shipped work in Python. Pin one flagship repo."
    cleaned2 = fn(None, "First sentence is complete. Second sentence cuts off mid")
    assert cleaned2 == "First sentence is complete."


def test_desktop_ui_removes_background_toggle_and_wires_controls():
    src = (PLUGIN_DIR / "desktop" / "plugin.js").read_text(encoding="utf-8")
    assert "Desk: Optic" not in src
    assert "r95-desk-teal" not in src
    assert "setDeskTheme" not in src
    assert "age_18_affirmed: age18" in src
    assert "first_party_consent: firstParty" in src
    assert "probe_public_urls: runExternal" in src


def test_consent_offline_and_region_controls_work_end_to_end():
    runner = mod("backend.runner")
    steer = mod("steering")

    with pytest.raises(ValueError):
        runner.execute_zero_input_sweep(
            lenses=["career"],
            region="india",
            age_18_affirmed=False,
            first_party_consent=True,
            probe_public_urls=False,
            use_steering=False,
        )

    with pytest.raises(ValueError):
        runner.execute_zero_input_sweep(
            lenses=["career"],
            region="us",
            age_18_affirmed=True,
            first_party_consent=False,
            probe_public_urls=False,
            use_steering=False,
        )

    out = runner.execute_zero_input_sweep(
        lenses=["career"],
        region="india",
        age_18_affirmed=True,
        first_party_consent=True,
        probe_public_urls=False,
        use_steering=False,
    )
    assert out["phaseStates"]["external"]["status"] == "skipped"
    rep = out["reportsByLens"]["career"]
    assert rep["region"] == "india"
    assert rep["readout"]["region"] == "india"
    assert "Hinglish" in rep["readout"]["regionNote"]
    assert "Only your local files were checked" in rep["readout"]["headline"]

    sheet = steer.fact_sheet(
        intended_signal="Backend engineer",
        accounts=[],
        facts={"signalSupport": {"demonstratedTopics": ["Rust"]}},
        fixes=[],
        working=["Shipped Rust tools"],
        lens="career",
        region="india",
    )
    assert "Context: India" in sheet


def test_pillow_exif_gps_detector_flags_location_without_copying_coords(tmp_path):
    import io
    import zipfile
    from PIL import Image

    det = mod("detectors")
    scrubber = mod("scrubber")

    img = Image.new("RGB", (8, 8), color=(120, 140, 160))
    exif = img.getexif()
    exif[271] = "TestCam"
    exif[34853] = {1: "N", 2: (37.0, 46.0, 0.0), 3: "W", 4: (122.0, 25.0, 0.0)}
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif.tobytes())
    jpeg_bytes = buf.getvalue()

    findings = det.detect_exif_gps_bytes(jpeg_bytes, rel_path="media/photo_01.jpg", platform="Instagram")
    assert len(findings) == 1
    assert findings[0].kind == "location"
    assert findings[0].excerpt == ""
    assert "photo_01.jpg" in findings[0].title

    zpath = tmp_path / "archive.zip"
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("media/photo_01.jpg", jpeg_bytes)
        zf.writestr("posts.txt", "Shipped a new distributed cache in Rust today.")
    res = scrubber.scrub_local_source(str(zpath)).to_dict()
    assert res["telemetry"]["exifGpsLeaksDetected"] == 1
    assert len(res["exifFindings"]) == 1


def test_networkx_graph_metrics_and_adapters_capabilities():
    onto = mod("ontology")
    adapters = mod("adapters")

    caps = adapters.capabilities()
    assert caps["pillow"]["available"] is True
    assert caps["networkx"]["available"] is True
    assert caps["whatsmyname"]["license"].startswith("CC BY-SA")

    g = onto.FootprintGraph()
    me = g.node("Person", "Me", key="self")
    a = g.node("Identity", "Bluesky @mona", key="bluesky:mona", props={"platform": "bluesky", "handle": "mona"})
    b = g.node("Identity", "GitHub @mona", key="github:mona", props={"platform": "github", "handle": "mona"})
    c = g.node("Surface", "mona.dev", key="website:mona.dev")
    g.edge(me, "owns", a)
    g.edge(me, "owns", b)
    g.edge(a, "same_handle", b)
    g.edge(b, "links_to", c)
    f = mod("detectors").Finding(
        id="em-1", kind="email_exposure", severity="high", platform="Personal Website",
        title="Plain-text email exposed on mona.dev", why="test", fix="test"
    )
    onto._attach_finding(g, c, f, phase=onto.PHASE_EXTERNAL)
    facts = onto.analyze(g)
    assert facts["graphMetrics"]["engine"] == "networkx"
    assert facts["graphMetrics"]["hubSurface"] is not None
    assert len(facts["exposureChains"]) >= 1


def test_wmn_candidate_checker_uses_optic_fetcher_and_skips_known(tmp_path):
    adapters = mod("adapters")
    sources = mod("sources")
    scrubber = mod("scrubber")
    netutil = mod("netutil")

    wmn_file = tmp_path / "wmn-data.json"
    wmn_file.write_text(json.dumps({
        "sites": [
            {
                "name": "DevTo",
                "cat": "coding",
                "uri_check": "https://dev.to/{account}",
                "uri_pretty": "https://dev.to/{account}",
                "e_code": 200,
                "e_string": "Joined on",
                "m_string": "Page not found",
                "valid": True,
            },
            {
                "name": "GitHub",
                "cat": "coding",
                "uri_check": "https://github.com/{account}",
                "e_code": 200,
                "e_string": "repositories",
                "valid": True,
            },
        ]
    }), encoding="utf-8")

    class FakeFetcher:
        def get(self, url, **kwargs):
            return netutil.FetchResult(status="ok", url=url, http_status=200, body=b"<html>Joined on 2024</html>")

    ctx = sources.Ctx(FakeFetcher(), scrubber.PiiRedactor())
    hits = adapters.check_wmn_candidates(
        ctx, "octocat", already_checked_platforms={"github"}, max_sites=5, wmn_path=wmn_file
    )
    assert len(hits) == 1
    assert hits[0]["platform"] == "DevTo"
    assert hits[0]["url"] == "https://dev.to/octocat"




