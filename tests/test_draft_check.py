"""Test a Draft: the rule-based check that compares a draft with what Optic found.

Synthetic data only. No network, no model.
"""

from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path

PLUGIN_DIR = Path(__file__).resolve().parent.parent


def _mod(name):
    pkg = "optic_draft_pkg"
    if pkg not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            pkg, str(PLUGIN_DIR / "__init__.py"), submodule_search_locations=[str(PLUGIN_DIR)]
        )
        m = importlib.util.module_from_spec(spec)
        m.__path__ = [str(PLUGIN_DIR)]
        sys.modules[pkg] = m
        spec.loader.exec_module(m)
    return importlib.import_module(f"{pkg}.{name}")


FACTS = {
    "knownFor": ["Distributed systems", "Rust"],
    "contradictions": [
        {
            "a": "Senior Engineer · Northwind Labs (Jan 2020–Present)",
            "b": "Senior Engineer · Northwind Labs (Mar 2020–Present)",
            "docA": "Resume",
            "docB": "LinkedIn export",
        }
    ],
}
READOUT = {
    "knownFor": ["Distributed systems", "Rust"],
    "fixFirst": [
        {"id": "fix-doc-Res-1", "title": "An AWS access key ID is in your files"},
        {"id": "fix-mismatch-x", "title": "Your resume and LinkedIn export disagree on when you started at Northwind Labs"},
    ],
}
GOAL = "A builder with real, shipped work in Rust and distributed systems."


def _check(draft, **kw):
    dc = _mod("backend.draft_check")
    args = dict(goal=GOAL, lens="career", facts=FACTS, readout=READOUT, resolved=[])
    args.update(kw)
    return dc.check_draft(draft, **args)


def _texts(result, level=None):
    return [c["text"] for c in result["checks"] if level is None or c["level"] == level]


def test_draft_that_leads_with_an_unbacked_topic_is_called_out():
    r = _check("A builder with real, shipped work in Python and distributed systems.")
    assert r["headline"] == "A recruiter reads this as Python and distributed systems, but your work shows Rust."
    assert "Python" in r["reads"]["skeptical"] and "Rust" in r["reads"]["skeptical"]
    assert any("No evidence found for: Python" in t for t in _texts(r, "warn"))
    assert any("distributed systems" in t for t in _texts(r, "good"))
    assert any(t.startswith("Your goal says Rust") for t in _texts(r, "warn"))
    assert r["unbacked"] == ["Python"]


def test_backed_draft_reads_well_and_flags_the_open_date_mismatch():
    r = _check("Senior engineer at Northwind Labs. I build distributed systems in Rust: 3 open-source crates, 2k stars.")
    assert r["headline"].startswith("A recruiter reads this as")
    assert not _texts(r, "bad")
    mismatch = [t for t in _texts(r, "warn") if "Northwind Labs" in t]
    assert mismatch and "Jan 2020 vs Mar 2020" in mismatch[0]
    # The open fix about the same employer is not repeated as a reminder.
    assert not any("Still open" in t and "Northwind" in t for t in _texts(r))


def test_private_details_block_the_draft():
    r = _check("Passionate, world-class 10x ninja. Call me at +1 415 555 0123 or jane@example.com")
    assert r["headline"].startswith("Don’t post this yet.")
    bad = " ".join(_texts(r, "bad"))
    assert "email" in bad.lower() and "phone" in bad.lower()
    assert any("world-class" in t or "ninja" in t for t in _texts(r, "warn"))


def test_year_ranges_are_not_phone_numbers():
    r = _check("Rust engineer building distributed databases, 2016 - 2019 at Contoso.")
    assert not _texts(r, "bad")


def test_draft_with_no_topic_says_so():
    r = _check("Love hiking and coffee.")
    assert "can’t tell what you work on" in r["headline"]


def test_simulate_returns_the_draft_check(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("HERMES_HOME", str(tmp_path / "hermes"))
    runner = _mod("backend.runner")
    res = runner.simulate_what_if({"lens": "career", "intended_signal": GOAL, "draft_text": "I write Python."})
    assert "draftCheck" in res
    check = res["draftCheck"]
    assert check and check["headline"] and isinstance(check["checks"], list)
