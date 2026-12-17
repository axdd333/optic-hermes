# Coordination

Gemini (in Antigravity, on the owner's local copy) is also working on Optic for Hermes. This branch is `cursor/optic-oss-integrations-7f44`. Rebase or coordinate before editing the files below. Prefer new modules over edits to the core.

## What this branch adds

Open-source adapters wired into the existing three-phase audit:

- Step 1 still cannot open the network (socket guard, plus a dead proxy on child processes; `unshare -n` when the kernel allows it).
- Step 2 keeps working files as ciphertext under a one-time age key (pyrage, with AES-GCM or HMAC-SHA256 if age is missing) and the purge receipt says the key was destroyed. It does not claim an overwrite erased plaintext.
- Username questions from the WhatsMyName site list, only for a confirmed handle.
- Secret rules from gitleaks plus Yelp detect-secrets; card-number redaction; optional Presidio and GLiNER.
- PDF/DOCX text and metadata via pdfplumber, pypdf and python-docx.
- Photo GPS counts, perceptual hashes, X archive text and Google Takeout location presence. Coordinates and raw emails are not stored.
- Certificate transparency, a few lookalike domains, security headers, and mf2py `rel=me` / h-card parsing, all through Optic's fetcher.
- HIBP Pwned Passwords k-anonymity when `execute_zero_input_sweep(hibp_password=...)` is passed. Not a CLI flag.
- NetworkX linkage paths, a topic list ("what you're known for"), Burrows' delta stylometry, and a remediation section (JustDeleteMe, the data-broker opt-out list, git-filter-repo guidance).
- Optional Ollama / MLX backends behind `OPTIC_LOCAL_BACKEND`.
- An interactive footprint map in the desktop plugin.
- Faker personas for tests.

`THIRD_PARTY.md` lists licenses, including what was skipped and why. Copyleft and share-alike data is only under `third_party/copyleft/` so it can be deleted later.

## Files this branch touches

Existing files (small hooks only; no renames and no reformatting):

- `pipeline.py` — encrypted temp files, honest receipt, child-process offline guard
- `detectors.py` — gitleaks / detect-secrets / optional GLiNER; separate wording for keys in local files and in public text
- `scrubber.py` — card numbers and optional Presidio
- `harvester.py` — pdfplumber / python-docx before the stdlib fallback
- `identity.py` — profile URLs for the extra username sites
- `sources.py` — username search, headers, mf2, crt.sh, lookalikes, HIBP
- `readout.py` — known-for line and remediation section
- `backend/runner.py` — calls `integrations.enrich`, accepts `hibp_password`, and returns `draftCheck` from `/simulate`
- `steering.py` — optional local backends
- `__init__.py` — those fields in the compact tool result; `hermes optic setup` and `run` open the terminal scene
- `desktop/plugin.js` — compact Windows 95 UI, setup wizard (with its animated pixel monitor), footprint map and remediation block
- `plugin.yaml` — version 1.0.0

New files:

- `integrations/`
- `third_party/` (includes `third_party/copyleft/`)
- `tests/test_integrations.py` and `tests/personas.py` (Faker personas)
- `backend/draft_check.py` and `tests/test_draft_check.py` (Test a Draft)
- `cli_scene.py` and `tests/test_cli_scene.py` (the carpet scene for `hermes optic setup`; stdlib only, plain lines when not a terminal)
- `desktop/preview/` (browser preview against the real backend)
- `requirements.txt`
- `THIRD_PARTY.md`
- `AGENTS.md`
- `COORDINATION.md`
- `README.md` (short note at the end)

Do not move these hooks into other core files without checking this list. Gemini should rebase onto this branch, or leave these files for a merge, before editing them.
