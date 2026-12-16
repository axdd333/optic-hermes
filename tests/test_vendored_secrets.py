"""Keys that upstream projects publish in vendored data must not be reported as the owner's leak."""

from __future__ import annotations

import importlib
import importlib.util
import json
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _pkg():
    name = "optic_vendored_pkg"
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
    return importlib.import_module(f"optic_vendored_pkg.{name}")


@pytest.fixture(autouse=True)
def isolated_env(tmp_path, monkeypatch):
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))


def test_public_datasets_and_vendored_generic_hits_are_noise():
    noise = mod("integrations.secrets_ext")._is_vendored_noise

    # The WhatsMyName list Optic bundles is skipped whatever rule matched.
    assert noise("third_party/copyleft/whatsmyname/wmn-data.json", "generic-api-key")
    assert noise("data/wmn-data.json", "gcp-api-key")

    # In vendored trees only the noisy generic rule is dropped.
    assert noise("third_party/sdk/config.py", "generic-api-key")
    assert noise("vendor/github.com/acme/client.go", "generic-api-key")
    assert noise("web\\node_modules\\pkg\\index.js", "Detected a Generic API Key")
    assert not noise("third_party/sdk/config.py", "stripe-access-token")
    assert not noise("vendor/keys.pem", "private-key")

    # The owner's own files are never treated as vendored.
    assert not noise("src/config/settings.py", "generic-api-key")
    assert not noise("src/vendors.py", "generic-api-key")
    assert not noise("docs/third-party-notes.md", "generic-api-key")


def test_git_scan_drops_bundled_dataset_but_keeps_real_secrets(tmp_path, monkeypatch):
    sec = mod("integrations.secrets_ext")
    repo = tmp_path / "optic-hermes"
    repo.mkdir()
    gitleaks_report = [
        {"RuleID": "generic-api-key", "Description": "Detected a Generic API Key",
         "File": "third_party/copyleft/whatsmyname/wmn-data.json", "Commit": "5c681b4aa1", "Match": "REDACTED"},
        {"RuleID": "stripe-access-token", "Description": "Stripe Access Token",
         "File": "third_party/payments/config.py", "Commit": "1111111aa1", "Match": "REDACTED"},
        {"RuleID": "generic-api-key", "Description": "Detected a Generic API Key",
         "File": "src/settings.py", "Commit": "2222222aa1", "Match": "REDACTED"},
    ]
    monkeypatch.setattr(shutil, "which", lambda name: "/usr/local/bin/gitleaks" if name == "gitleaks" else None)
    monkeypatch.setattr(
        subprocess, "run",
        lambda *args, **kwargs: SimpleNamespace(stdout=json.dumps(gitleaks_report), stderr="", returncode=0),
    )

    findings = sec.scan_git_repo_secrets(str(repo), platform="Local Git (optic-hermes)")

    assert sorted(f.source_url for f in findings) == [
        "optic-hermes/src/settings.py (commit 2222222a)",
        "optic-hermes/third_party/payments/config.py (commit 1111111a)",
    ]
    assert all("wmn-data.json" not in f.title for f in findings)
