"""Synthetic-data tests for the open-source adapters.

No test contacts the public internet. HTTP is a fake transport or is not used.
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import socket
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _pkg():
    name = "optic_int_pkg"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(
        name, str(PLUGIN_DIR / "__init__.py"), submodule_search_locations=[str(PLUGIN_DIR)]
    )
    mod = importlib.util.module_from_spec(spec)
    mod.__path__ = [str(PLUGIN_DIR)]
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def mod(name):
    _pkg()
    return importlib.import_module(f"optic_int_pkg.{name}")


class _Redactor:
    def __init__(self):
        self.calls = 0

    def redact(self, text):
        return text


def _fetcher(routes):
    nu = mod("netutil")

    def tr(url, headers, timeout, max_bytes):
        for prefix, (code, hdrs, body) in routes.items():
            if url.startswith(prefix):
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                return code, {k.lower(): v for k, v in hdrs.items()}, data
        return 404, {}, b"{}"

    fetcher = nu.Fetcher(transport=tr, sleep=lambda s: None, min_interval=0, host_check=lambda h: True)
    fetcher.calls = []
    orig = fetcher._transport

    def wrapped(url, headers, timeout, max_bytes):
        fetcher.calls.append(url)
        return orig(url, headers, timeout, max_bytes)

    fetcher._transport = wrapped
    return fetcher


def _ctx(fetcher):
    return mod("sources").Ctx(fetcher, _Redactor())


def test_purge_destroys_the_key_and_never_writes_plaintext():
    pl = mod("pipeline")
    secret = b"secret resume text"
    ws = pl.LocalWorkspace("run_seal")
    path = ws.tmp_file("raw.txt", secret)
    assert secret not in path.read_bytes()
    assert ws.read_tmp("raw.txt") == secret
    ws.stash("resume", "hello")
    receipt = ws.purge()
    body = receipt.to_dict()
    assert receipt.files_overwritten == 1
    assert not path.exists()
    assert receipt.verified
    assert receipt.chars_cleared == 5
    assert body["keyDestroyed"] is True
    assert body["plaintextOnDisk"] is False
    assert body["overwriteReliable"] is False
    assert body["cipher"] in ("age", "aes-gcm", "hmac-sha256")
    assert ws._sealer.destroyed
    with pytest.raises(Exception):
        ws.read_tmp("raw.txt")


def test_step1_blocks_udp_and_pins_child_proxy():
    pl = mod("pipeline")
    offline = mod("integrations.offline")
    with pl.no_network():
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        with pytest.raises(pl.NetworkBlockedError):
            sock.sendto(b"x", ("203.0.113.1", 53))
        sock.close()
        out = subprocess.check_output(
            [sys.executable, "-c", "import os; print(os.environ.get('ALL_PROXY',''))"],
            text=True,
        )
        assert "127.0.0.1:1" in out
    args, env = offline.prepare_child(["git", "status"], {})
    assert "http.proxy=http://127.0.0.1:1" in args or args[0] == "unshare"
    assert env["ALL_PROXY"] == "http://127.0.0.1:1"


def test_gitleaks_and_detect_secrets_mask_new_token_shapes():
    det = mod("detectors")
    npm = "npm_" + ("a" * 36)
    stripe = "sk_test_" + ("b" * 20)
    out = det.detect_secrets(f"npm={npm}\nstripe={stripe}", platform="GitHub", source_url="u")
    blob = json.dumps([f.to_dict() for f in out])
    assert npm not in blob and stripe not in blob
    titles = " ".join(f.title.lower() for f in out)
    assert "npm" in titles and "stripe" in titles


def test_card_number_is_redacted():
    scrub = mod("scrubber")
    red = scrub.PiiRedactor()
    out = red.redact("pay with 4111111111111111 thanks")
    assert "4111111111111111" not in out
    assert "ID_" in out


def test_username_search_uses_whatsmyname_rules():
    fetcher = _fetcher({
        "https://gitlab.com/": (200, {}, b'[{"id":9,"username":"janedoe"}]'),
    })
    res = mod("integrations.accounts").username_search(_ctx(fetcher), "janedoe")
    hits = res.meta["accountHits"]
    assert any(h["platform"] == "gitlab" for h in hits)
    assert not any(h["platform"] == "pypi" for h in hits)
    assert all("janedoe" in url for url in fetcher.calls)
    blob = json.dumps(hits)
    assert "password" not in blob


def test_hibp_sends_only_the_hash_prefix():
    password = "correct horse battery staple"
    digest = hashlib.sha1(password.encode()).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    fetcher = _fetcher({
        "https://api.pwnedpasswords.com/range/": (200, {}, f"{suffix}:12\nFFFFF:1\n".encode()),
    })
    res = mod("integrations.public_extra").pwned_password(_ctx(fetcher), password)
    assert fetcher.calls and fetcher.calls[0].endswith("/" + prefix)
    assert password not in fetcher.calls[0]
    blob = json.dumps({"meta": res.meta, "detail": res.detail, "findings": [f.to_dict() for f in res.findings]})
    assert password not in blob
    assert digest not in blob
    assert res.findings and res.findings[0].kind == "breach"


def test_pdf_author_email_is_masked(tmp_path):
    PdfWriter = pytest.importorskip("pypdf").PdfWriter

    path = tmp_path / "resume.pdf"
    writer = PdfWriter()
    writer.add_blank_page(width=72, height=72)
    writer.add_metadata({"/Author": "jane.secret@example.com"})
    with path.open("wb") as fh:
        writer.write(fh)
    findings = mod("integrations.documents").metadata_findings({"resumes": [{"path": str(path)}], "linkedinDocs": []})
    blob = json.dumps([f.to_dict() for f in findings])
    assert "jane.secret@example.com" not in blob
    assert findings and "j***@example.com" in blob


def test_archive_gps_takeout_and_tweets_drop_raw_values(tmp_path):
    from PIL import Image
    from PIL.ExifTags import IFD

    img = Image.new("RGB", (8, 8), (1, 2, 3))
    exif = img.getexif()
    gps = exif.get_ifd(IFD.GPSInfo)
    gps[1] = "N"
    gps[2] = (48.0, 8.0, 0.0)
    gps[3] = "E"
    gps[4] = (11.0, 34.0, 0.0)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", exif=exif)
    zpath = tmp_path / "twitter_archive.zip"
    records = b'{"locations":[{"latitudeE7":377749000,"longitudeE7":-1224194000}]}'
    tweets = b'window.YTD.tweets.part0 = [{"tweet":{"full_text":"hello secret@example.com"}}];'
    with zipfile.ZipFile(zpath, "w") as zf:
        zf.writestr("data/photo.jpg", buf.getvalue())
        zf.writestr("data/photo-copy.jpg", buf.getvalue())
        zf.writestr("Takeout/Location History/Records.json", records)
        zf.writestr("data/tweet.js", tweets)
    out = mod("integrations.archives").inspect_archives([{"path": str(zpath), "name": "twitter_archive.zip"}])
    blob = json.dumps({"findings": [f.to_dict() for f in out["findings"]], "samples": out["samples"]})
    assert "377749000" not in blob and "1224194000" not in blob
    assert "secret@example.com" not in blob and "[email]" in blob
    assert any("GPS" in f.title for f in out["findings"])
    assert any("Takeout" in f.title for f in out["findings"])


def test_stylometry_links_copies_and_not_unrelated_prose():
    style = mod("integrations.style")
    same = " ".join(["the", "of", "and", "a", "to", "in"] * 20)
    other = " ".join(["but", "not", "if", "when", "so", "there"] * 20)
    linked = style.link_finding([
        {"platform": "Resume", "text": same},
        {"platform": "X archive", "text": same},
    ])
    assert linked and linked.kind == "identity_link"
    assert style.link_finding([
        {"platform": "Resume", "text": same},
        {"platform": "X archive", "text": other},
    ]) is None


def test_networkx_path_and_known_for_topics():
    onto = mod("ontology")
    graphx = mod("integrations.graphx")
    topics = mod("integrations.topics")
    det = mod("detectors")
    g = onto.FootprintGraph()
    me = g.node("Person", "You", key="self")
    a = g.node("Identity", "@ada (github)", key="github:ada", props={"platform": "github", "handle": "ada"})
    b = g.node("Identity", "@ada (gitlab)", key="gitlab:ada", props={"platform": "gitlab", "handle": "ada"})
    g.edge(me, "owns", a)
    g.edge(me, "owns", b)
    g.edge(a, "same_handle", b)
    g.node("Topic", "Rust", key="Rust")
    onto._attach_finding(g, b, det.Finding(
        id="e1", kind="email_exposure", severity="high", platform="GitLab",
        title="A public email is on that profile", why="because", fix="remove it",
    ), phase="local")
    paths = graphx.linkage_paths(g)
    assert paths and paths[0].get("via") == "networkx"
    assert any("email" in step.lower() for step in paths[0]["steps"])
    assert topics.known_for(g) == ["Rust"]


def test_remediation_links_come_from_vendored_lists():
    rem = mod("integrations.remediation")
    links = rem.deletion_links([{"platform": "github", "handle": "octo"}])
    assert links and "github.com" in links[0]["url"]
    brokers = rem.broker_opt_outs()
    assert brokers and any("acxiom.com" in b["url"] or "spokeo.com" in b["url"] for b in brokers)
    block = rem.build(
        lens="shadow",
        findings=[type("F", (), {"kind": "secret"})()],
        accounts=[{"platform": "github", "handle": "octo"}],
    )
    assert "git-filter-repo" in block["history"]
    assert "AKIA" not in block["history"]


def test_faker_personas_are_seeded_and_detectable():
    personas = mod("integrations.personas")
    det = mod("detectors")
    cons = mod("consistency")
    one = personas.build(1)
    again = personas.build(1)
    other = personas.build(2)
    assert one["name"] == again["name"]
    assert one["name"] != other["name"]
    assert "AKIAIOSFODNN7EXAMPLE" in one["resume"]
    found = det.detect_secrets(one["resume"], platform="Resume", source_url="resume")
    blob = json.dumps([f.to_dict() for f in found])
    assert "AKIAIOSFODNN7EXAMPLE" not in blob and found
    scan = cons.scan_consistency(one["resume"], one["linkedin"], doc_a_label="Resume", doc_b_label="LinkedIn")
    assert scan["mismatchCount"] >= 1


def test_lookalike_and_headers_stay_on_the_fetcher():
    extra = mod("integrations.public_extra")
    assert "m0na.dev" in extra.lookalike_names("mona.dev")
    fetcher = _fetcher({"https://mona.dev/": (200, {}, b"home"), "https://m0na.dev/": (200, {}, b"parked")})
    res = extra.lookalike_check(_ctx(fetcher), "mona.dev")
    assert res.findings and "m0na.dev" in res.findings[0].title
    assert all(url.startswith("https://") for url in fetcher.calls)

    # If the real site doesn't answer either, silence proves nothing: report "couldn't check".
    offline = extra.lookalike_check(_ctx(_fetcher({})), "mona.dev")
    assert offline.status == "unavailable" and not offline.findings


def test_ollama_backend_is_opt_in_and_guarded(monkeypatch):
    steer = mod("steering")
    models = mod("integrations.local_models")

    class _Resp:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"response":"GENEROUS: I see real Rust work.\\nSKEPTICAL: Your dates need a look."}'

    monkeypatch.setenv("OPTIC_LOCAL_BACKEND", "ollama")
    monkeypatch.setattr(models.urllib.request, "urlopen", lambda *a, **k: _Resp())
    sheet = "Shipped work shows: Rust.\nProblem: dates need a look."
    out = steer.audience_reads(sheet, ["career"])
    assert out.get("ok") and out["reads"]["career"]["generous"]
    assert "Rust" in out["reads"]["career"]["generous"]
    monkeypatch.delenv("OPTIC_LOCAL_BACKEND", raising=False)
    assert models.backend_reads("mlx", sheet, ["career"]).get("ok") is False


def test_synthetic_persona_offline_audit_keeps_secrets_out(tmp_path, monkeypatch):
    home, hermes = tmp_path / "home", tmp_path / "hermes"
    (home / "Documents").mkdir(parents=True)
    (hermes / "memories").mkdir(parents=True)
    persona = mod("integrations.personas").build(4)
    (home / "Documents" / "resume.txt").write_text(persona["resume"])
    (home / "Documents" / "linkedin_profile.txt").write_text(persona["linkedin"])
    (hermes / "memories" / "USER.md").write_text(f"Name: {persona['name']}\nGitHub: persona{persona['seed']}\n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("HERMES_HOME", str(hermes))
    monkeypatch.setenv("OPTIC_STEERING_PYTHON", "/nonexistent/python")
    runner = mod("backend.runner")
    out = runner.execute_zero_input_sweep(
        age_18_affirmed=True,
        first_party_consent=True,
        lenses=["career", "shadow"],
        probe_public_urls=False,
        use_steering=False,
    )
    blob = json.dumps(out)
    assert "AKIAIOSFODNN7EXAMPLE" not in blob
    assert persona["email"] not in blob
    receipt = out["purgeReceipt"]
    assert receipt["verified"] and receipt["keyDestroyed"] and receipt["plaintextOnDisk"] is False
    career = out["reportsByLens"]["career"]["readout"]
    assert any("Northwind" in (item.get("title") or "") + (item.get("why") or "") for item in career["fixFirst"])
    assert "git-filter-repo" in (career.get("remediation") or {}).get("history", "")
    assert out["reportsByLens"]["career"]["footprintSketch"]["nodes"]
    assert out["network"]["requests"] == 0
