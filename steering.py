"""Optic Local Tiny-Qwen Neuron Steering Bridge.

Runs completely offline once the tiny Qwen model weights are cached locally
(default: ``Qwen/Qwen2.5-0.5B-Instruct``). Zero heavy dependencies are required
in Hermes Agent's own Python interpreter: if ``torch`` and ``transformers`` are
not importable in-process, Optic launches ``steering_worker.py`` using a
configured or auto-discovered local Python runtime (e.g.
``$HERMES_HOME/plugin-data/optic/steering-venv/bin/python`` or
``OPTIC_STEERING_PYTHON``) and keeps the tiny model warm over stdio.

Privacy boundary: ONLY non-sensitive public identifiers (handles, websites,
public links) and redacted structural summaries (claims, topics, masked
findings) ever reach the steering model. Emails, phone numbers, credentials,
DMs, and raw local documents are scrubbed beforehand.
"""

from __future__ import annotations

import atexit
from collections import deque
import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any, Deque, Dict, Iterable, List, Optional

from . import detectors as det
from .schemas import normalize_lens, sanitize_compliance_text
from .storage import get_optic_data_dir

DEFAULT_STEERING_MODEL = os.environ.get("OPTIC_STEERING_MODEL", "Qwen/Qwen2.5-1.5B-Instruct")
_WORKER_SCRIPT = Path(__file__).resolve().parent / "steering_worker.py"

_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_PHONE_RX = re.compile(r"(?<!\d)(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)|\d{3})[\s.-]\d{3}[\s.-]\d{4}(?!\d)")


def scrub_sensitive_keep_public(text: str) -> str:
    """Strip sensitive PII/secrets while preserving public handles, websites, and links."""
    s = _EMAIL_RX.sub("[EMAIL]", text or "")
    s = _PHONE_RX.sub("[PHONE]", s)
    for _lbl, rx in det._SECRET_PATTERNS:
        s = rx.sub("[SECRET]", s)
    return s


def build_footprint_prompt_text(
    *,
    intended_signal: str = "",
    public_footprint: Optional[Dict[str, Any]] = None,
    graph_facts: Optional[Dict[str, Any]] = None,
    structural_items: Optional[List[Dict[str, Any]]] = None,
    report: Optional[Dict[str, Any]] = None,
) -> str:
    """Compose a compact, zero-sensitive-data summary for tiny-Qwen neuron steering.

    Includes handles, websites, public links, demonstrated topics, claims,
    contradictions, and top findings — strictly zero emails, phones, secrets,
    DMs, or raw local documents.
    """
    lines: List[str] = []
    sig = intended_signal or (report.get("intendedSignal") if report else "") or ""
    if sig:
        lines.append(f"Intended signal: {sig}")

    pub = public_footprint or (report.get("publicFootprint") if report else None) or {}
    handles = pub.get("handles") or []
    websites = pub.get("websites") or []
    links = pub.get("links") or []
    if handles:
        lines.append(
            "Public handles: "
            + ", ".join(
                f"{h.get('platform', 'web')}:@{h.get('handle', '')}"
                + (f" ({h['url']})" if h.get("url") else "")
                for h in handles[:12]
            )
        )
    if websites:
        lines.append("Websites: " + ", ".join(str(w) for w in websites[:5]))
    if links:
        lines.append("Linked public pages: " + ", ".join(str(l.get("url") if isinstance(l, dict) else l) for l in links[:8]))

    facts = graph_facts or {}
    sup = facts.get("signalSupport") or {}
    if sup.get("demonstratedTopics"):
        lines.append("Shipped / demonstrated topics: " + ", ".join(sup["demonstratedTopics"][:8]))
    if facts.get("contradictions"):
        lines.append(f"Cross-document contradictions detected: {len(facts['contradictions'])}")
        for c in facts["contradictions"][:3]:
            lines.append(f"  - {c.get('a')} vs {c.get('b')}")
    if facts.get("uncorroboratedRoles"):
        lines.append("Uncorroborated roles: " + "; ".join(facts["uncorroboratedRoles"][:4]))
    if facts.get("linkableIdentityClusters"):
        lines.append(
            "Reused / linkable handle clusters: "
            + "; ".join(" + ".join(cl) for cl in facts["linkableIdentityClusters"][:3])
        )

    for it in (structural_items or [])[:16]:
        txt = str(it.get("text") or "").strip()
        if txt:
            lines.append(f"- [{it.get('platform', 'Item')}] {txt[:220]}")

    if report and not structural_items:
        sc = report.get("categoryScores") or {}
        if sc:
            lines.append(
                f"Scores: clarity={sc.get('narrativeClarity')}/100, "
                f"consistency={sc.get('crossSourceConsistency')}/100, "
                f"policy={sc.get('policyRiskExposure')}/100, "
                f"privacy={sc.get('privacyResidueHygiene')}/100"
            )
        for card in (report.get("evidenceCards") or [])[:6]:
            lines.append(f"- [{card.get('platform')}] ({card.get('verdict')}): {card.get('excerpt', '')[:160]}")

    return scrub_sensitive_keep_public("\n".join(lines))[:2600]


_DEPS_CACHE: Dict[str, bool] = {}


def _clean_worker_env() -> Dict[str, str]:
    """Build a clean environment for the isolated steering Python venv.

    Hermes Agent's ``hermes_bootstrap`` sets ``PYTHONPATH`` to its Python 3.14
    site-packages; inheriting that into a Python 3.12/3.13 PyTorch venv causes
    binary C-extension ABI mismatches (e.g. numpy).
    """
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV")
    }
    env["TOKENIZERS_PARALLELISM"] = "false"
    env["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    env["HF_HUB_DISABLE_XET"] = "1"
    return env


def _python_has_steering_deps(py_exe: str) -> bool:
    if not py_exe or not Path(py_exe).is_file():
        return False
    if py_exe in _DEPS_CACHE:
        return _DEPS_CACHE[py_exe]
    try:
        proc = subprocess.run(
            [py_exe, "-c", "import torch, transformers"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=False,
            env=_clean_worker_env(),
        )
        ok = proc.returncode == 0
    except Exception:
        ok = False
    _DEPS_CACHE[py_exe] = ok
    return ok


def resolve_steering_python() -> Optional[str]:
    """Locate a Python interpreter that has ``torch`` and ``transformers``."""
    candidates: List[str] = []
    env_py = os.environ.get("OPTIC_STEERING_PYTHON", "").strip()
    if env_py:
        candidates.append(str(Path(env_py).expanduser()))

    data_venv = get_optic_data_dir() / "steering-venv" / "bin" / "python"
    candidates.append(str(data_venv))

    # Also check global ~/.hermes/plugin-data/optic/steering-venv when running under isolated HERMES_HOME?
    # Only if OPTIC_STEERING_ALLOW_GLOBAL_VENV != "0" (off during offline unit tests if desired).
    if os.environ.get("OPTIC_STEERING_ALLOW_GLOBAL_VENV", "1") != "0":
        global_venv = Path.home() / ".hermes" / "plugin-data" / "optic" / "steering-venv" / "bin" / "python"
        if str(global_venv) not in candidates:
            candidates.append(str(global_venv))

    # Current interpreter if it happens to have torch + transformers directly
    candidates.append(sys.executable)

    seen = set()
    for c in candidates:
        if c in seen:
            continue
        seen.add(c)
        if _python_has_steering_deps(c):
            return c
    return None


class _WorkerPool:
    """Thread-safe persistent stdio worker keeping the tiny Qwen model warm."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None
        self._model_id: Optional[str] = None
        self._py_exe: Optional[str] = None
        self._info: Optional[Dict[str, Any]] = None
        self._stderr_tail: Deque[str] = deque(maxlen=40)
        self.offline = True
        atexit.register(self.stop)

    def _start_stderr_drain(self, proc: subprocess.Popen) -> None:
        """Continuously drain worker stderr so the OS pipe buffer can never deadlock."""
        self._stderr_tail.clear()
        stream = proc.stderr
        if stream is None:
            return

        def _drain() -> None:
            try:
                for line in stream:
                    cleaned = line.strip()
                    if cleaned:
                        self._stderr_tail.append(cleaned)
            except Exception:
                pass

        t = threading.Thread(target=_drain, name="optic-steering-stderr", daemon=True)
        t.start()

    def _recent_stderr(self) -> str:
        return " | ".join(list(self._stderr_tail)[-8:])[:600]

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.poll() is None and self._proc.stdin:
                    self._proc.stdin.write(json.dumps({"cmd": "shutdown"}) + "\n")
                    self._proc.stdin.flush()
                    self._proc.wait(timeout=3)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None
            self._info = None

    def _ensure_started_locked(self, py_exe: str, model_id: str) -> Dict[str, Any]:
        if (
            self._proc is not None
            and self._proc.poll() is None
            and self._model_id == model_id
            and self._py_exe == py_exe
            and self._info
        ):
            return self._info

        self._stop_locked()
        cache_dir = get_optic_data_dir() / "steering_cache"
        cache_dir.mkdir(parents=True, exist_ok=True)
        env = _clean_worker_env()
        if self.offline:
            env["HF_HUB_OFFLINE"] = "1"  # audits never download a model; `hermes optic setup` does that
        proc = subprocess.Popen(
            [py_exe, str(_WORKER_SCRIPT), "--model", model_id, "--cache-dir", str(cache_dir), "--serve-stdio"],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        self._start_stderr_drain(proc)
        assert proc.stdout is not None
        ready_line = proc.stdout.readline()
        if not ready_line:
            proc.wait(timeout=2)
            err = self._recent_stderr()
            proc.kill()
            raise RuntimeError(f"Steering worker exited during startup: {err}")
        info = json.loads(ready_line)
        self._proc = proc
        self._model_id = model_id
        self._py_exe = py_exe
        self._info = info
        return info

    def request(self, payload: Dict[str, Any], *, model_id: str = DEFAULT_STEERING_MODEL,
                timeout: float = 300.0) -> Dict[str, Any]:
        py_exe = resolve_steering_python()
        if not py_exe:
            return {
                "ok": False,
                "available": False,
                "error": (
                    "No Python runtime with PyTorch + Transformers found for local Qwen neuron steering. "
                    "Point OPTIC_STEERING_PYTHON to a Python with torch & transformers, or create "
                    "$HERMES_HOME/plugin-data/optic/steering-venv."
                ),
            }
        with self._lock:
            box: Dict[str, Any] = {}

            def _go() -> None:
                try:
                    self._ensure_started_locked(py_exe, model_id)
                    assert self._proc is not None and self._proc.stdin is not None and self._proc.stdout is not None
                    self._proc.stdin.write(json.dumps(payload, ensure_ascii=False) + "\n")
                    self._proc.stdin.flush()
                    box["line"] = self._proc.stdout.readline()
                except Exception as exc:  # noqa: BLE001
                    box["error"] = exc

            t = threading.Thread(target=_go, daemon=True)
            t.start()
            t.join(timeout)
            if t.is_alive():
                self._kill_locked()
                return {"ok": False, "error": f"Local model took longer than {int(timeout)}s; skipped."}
            if "error" in box:
                self._stop_locked()
                return {"ok": False, "error": f"{type(box['error']).__name__}: {box['error']} {self._recent_stderr()}"[:500]}
            if not box.get("line"):
                err = self._recent_stderr()
                self._stop_locked()
                return {"ok": False, "error": f"Local model stopped unexpectedly: {err}"[:500]}
            return json.loads(box["line"])

    def _kill_locked(self) -> None:
        if self._proc is not None:
            try:
                self._proc.kill()
            except Exception:
                pass
        self._proc = None
        self._info = None


_POOL = _WorkerPool()


def _hf_hub_dir() -> Path:
    hf_hub = os.environ.get("HF_HUB_CACHE", "").strip()
    if hf_hub:
        return Path(hf_hub).expanduser()
    hf_home = os.environ.get("HF_HOME", "").strip()
    if hf_home:
        return Path(hf_home).expanduser() / "hub"
    return Path.home() / ".cache" / "huggingface" / "hub"


def is_model_cached(model_id: str) -> bool:
    """True when the Hugging Face model snapshot is already on disk for offline use."""
    if not model_id or "/" not in model_id:
        return False
    snaps = _hf_hub_dir() / f"models--{model_id.replace('/', '--')}" / "snapshots"
    try:
        return snaps.is_dir() and any(snaps.iterdir())
    except OSError:
        return False


def resolve_cached_model(preferred: Optional[str] = None) -> Optional[str]:
    """Pick the best local Qwen model already cached on disk (prefer requested, then 1.5B, then 0.5B)."""
    ordered = [preferred or DEFAULT_STEERING_MODEL, "Qwen/Qwen2.5-1.5B-Instruct", "Qwen/Qwen2.5-0.5B-Instruct"]
    seen = set()
    for mid in ordered:
        if not mid or mid in seen:
            continue
        seen.add(mid)
        if is_model_cached(mid):
            return mid
    return None


def steering_status(model_id: Optional[str] = None) -> Dict[str, Any]:
    """Report whether tiny-Qwen neuron steering is ready on this machine (fast, non-blocking)."""
    py_exe = resolve_steering_python()
    cache_dir = get_optic_data_dir() / "steering_cache"
    cached_files = [p.name for p in cache_dir.glob("steering_*.pt")] if cache_dir.is_dir() else []
    requested = model_id or DEFAULT_STEERING_MODEL
    cached_model = resolve_cached_model(requested)
    running_info = _POOL._info if (_POOL._proc is not None and _POOL._proc.poll() is None) else None
    ready = bool(py_exe and (running_info or cached_model))
    status = {
        "available": ready,
        "pythonAvailable": bool(py_exe),
        "modelCached": bool(cached_model),
        "warm": bool(running_info),
        "modelId": (running_info or {}).get("modelId", cached_model or requested),
        "requestedModelId": requested,
        "device": (running_info or {}).get("device", "auto (mps/cpu)"),
        "targetLayers": (running_info or {}).get("targetLayers", [10, 12, 14, 16, 18]),
        "hiddenSize": (running_info or {}).get("hiddenSize", 896),
        "pythonPath": py_exe,
        "cachedVectorFiles": cached_files,
        "setupHint": (
            None
            if ready
            else "Run `hermes optic setup` once to install the local first-impressions model."
        ),
    }
    try:
        from .integrations.local_models import backend_status
        status["optionalBackends"] = backend_status()
    except Exception:
        pass
    return status


def run_steered_perspectives(
    footprint_text: str,
    *,
    lenses: Optional[Iterable[str]] = None,
    alpha: float = 1.15,
    skepticism: float = 0.1,
    top_k: int = 96,
    mode: str = "hybrid",
    include_baseline: bool = False,
    max_new_tokens: int = 145,
    manual_neurons: Optional[List[Dict[str, Any]]] = None,
    model_id: str = DEFAULT_STEERING_MODEL,
) -> Dict[str, Any]:
    """Run local perspective generation and enforce Optic compliance guardrails."""
    clean_text = scrub_sensitive_keep_public(footprint_text).strip()
    if not clean_text:
        return {"ok": False, "available": bool(resolve_steering_python()), "error": "Empty footprint summary."}

    norm_lenses = [normalize_lens(l) for l in (lenses or ("career", "founder", "visa", "shadow"))]
    clamped_alpha = max(-2.5, min(2.5, float(alpha)))
    clamped_skep = max(-2.0, min(2.0, float(skepticism)))
    clamped_k = max(0, min(4096, int(top_k)))

    chosen_model = resolve_cached_model(model_id) or (model_id or DEFAULT_STEERING_MODEL)
    resp = _POOL.request(
        {
            "cmd": "perspectives",
            "footprintText": clean_text,
            "lenses": norm_lenses,
            "alpha": clamped_alpha,
            "skepticism": clamped_skep,
            "topK": clamped_k,
            "mode": mode if mode in ("pure_neuron", "hybrid") else "hybrid",
            "includeBaseline": bool(include_baseline),
            "maxNewTokens": max(40, min(240, int(max_new_tokens))),
            "manualNeurons": manual_neurons or [],
        },
        model_id=chosen_model,
    )

    if not resp.get("ok"):
        return resp

    # Enforce Optic's non-negotiable compliance guardrails on every generated string
    if isinstance(resp.get("baseline"), dict) and resp["baseline"].get("text"):
        safe_base, _ = sanitize_compliance_text(resp["baseline"]["text"])
        resp["baseline"]["text"] = safe_base
    for lk, pdata in (resp.get("perspectives") or {}).items():
        if isinstance(pdata, dict) and pdata.get("text"):
            safe_txt, violations = sanitize_compliance_text(pdata["text"])
            pdata["text"] = safe_txt
            if violations:
                pdata["complianceRedactions"] = violations
    return resp


# ── first-impression reads (the user-facing feature) ─────────────────────
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")
_ALWAYS_OK = {
    "i", "i'm", "i've", "you", "your", "you're", "you've", "github", "linkedin", "hacker", "news", "bluesky",
    "reddit", "mastodon", "gravatar", "rust", "python", "go", "typescript", "javascript", "ai", "however", "but",
    "overall", "also", "this", "that", "there", "it", "my", "at", "the", "a", "an", "and", "on", "in",
}
_BAD = re.compile(r"\b(?:hack\w*|criminal|crime\w*|fraud\w*|illegal|scam\w*|terroris\w*|drug\w*|suspicious of you|"
                  r"they|their|them|he|she|his|her|this (?:user|person|individual)|the (?:user|person|individual))\b", re.I)


def guard_read(text: str, facts: str, *, max_sentences: int = 2) -> str:
    """Keep only sentences whose names and numbers appear in the facts.

    A small model sometimes invents a company, a year or an accusation. A sentence that
    names anything not in the facts, refers to the user in the third person, or accuses
    them of wrongdoing is dropped rather than shown.
    """
    fact_low = (facts or "").lower()
    kept: List[str] = []
    text = re.sub(r"(?i)\b(?:based (?:solely |only )?on (?:the )?(?:information|facts|details) (?:provided|given|above)|"
                  r"based on what i(?:'ve| have) (?:observed|seen|read)(?: (?:from|in|on) [^,]{1,60})?|"
                  r"from (?:the )?(?:information|facts) (?:provided|given)|after (?:a )?(?:quick )?(?:30[- ]second )?(?:look|review)),\s*", "", text or "")
    for sent in _SENT_SPLIT.split(re.sub(r"\s+", " ", (text or "").replace("`", "")).strip()):
        sent = sent.strip()
        if len(sent) < 12 or _BAD.search(sent) or "@" in sent and _EMAIL_RX.search(sent) or _PHONE_RX.search(sent):
            continue
        words = re.findall(r"[A-Za-z][A-Za-z0-9.+#'-]*|\d[\d,.]*", sent)
        ok = True
        for i, w in enumerate(words):
            wl = w.lower().strip(".'")
            if wl in _ALWAYS_OK:
                continue
            is_num = w[0].isdigit()
            is_proper = w[0].isupper() and i > 0
            if (is_num or is_proper) and wl not in fact_low:
                ok = False
                break
        if ok:
            safe, _ = sanitize_compliance_text(sent)
            kept.append(safe[0].upper() + safe[1:])
        if len(kept) >= max_sentences or sum(len(k.split()) for k in kept) > 45:
            break
    return " ".join(kept)


def fact_sheet(*, intended_signal: str, accounts: List[Dict[str, Any]], facts: Dict[str, Any],
               fixes: List[Dict[str, Any]], working: List[str], lens: str = "career",
               connectable: Optional[List[Dict[str, Any]]] = None, region: str = "global") -> str:
    """Short, plain lines for one audience. Public identifiers only; never emails, phones or document text."""
    lines = []
    privacy = normalize_lens(lens) == "shadow"
    if region == "india":
        lines.append("Context: India (Indian English/Hinglish banter is normal; judge factual consistency and shipped proof).")
    elif region == "us":
        lines.append("Context: US (American tech/startup idioms are normal; judge factual consistency and shipped proof).")
    if intended_signal and not privacy:
        lines.append(f"Wants to be seen as: {intended_signal.rstrip('.')}.")
    if accounts:
        lines.append("Public accounts: " + ", ".join(f"{a['platform'].capitalize()} @{a['handle']}" for a in accounts[:6]) + ".")
    demo = (facts.get("signalSupport") or {}).get("demonstratedTopics") or []
    if demo and not privacy:
        lines.append("Shipped work shows: " + ", ".join(demo[:4]) + ".")
    if privacy:
        clusters = facts.get("linkableIdentityClusters") or []
        if clusters:
            lines.append("Same username used on: " + ", ".join(clusters[0][:4]) + ".")
        for c in (connectable or [])[:2]:
            lines.append("Can be connected: " + " -> ".join(c.get("steps") or []) + ".")
    for w in ([] if privacy else working[:2]):
        lines.append("Good: " + w)
    for f in fixes[:3]:
        lines.append("Problem: " + f["title"].rstrip(".") + ".")
    if not fixes:
        lines.append("No problems found in what was checked.")
    return scrub_sensitive_keep_public("\n".join(lines))[:1400]


def audience_reads(sheet: str, lenses: Iterable[str], *, model_id: Optional[str] = None,
                   timeout: float = 240.0) -> Dict[str, Any]:
    """Generous and skeptical first impressions per audience, from the local steered model.

    Returns {"ok", "reads": {lens: {"generous", "skeptical", "audience"}}}; any read that fails
    the guard is left out rather than shown.
    """
    backend = os.environ.get("OPTIC_LOCAL_BACKEND", "").strip().lower()
    if backend in ("ollama", "mlx", "repeng"):
        from .integrations.local_models import backend_reads
        return backend_reads(backend, sheet, lenses)
    if not resolve_steering_python():
        return {"ok": False, "available": False, "error": "Local model not set up. Run: hermes optic setup"}
    if not re.search(r"^(?:Problem|Good|Can be connected|Same username|Shipped work)", sheet, re.M):
        return {"ok": True, "reads": {}, "note": "Nothing substantive to react to."}  # no fluff
    chosen_model = resolve_cached_model(model_id) or (model_id or DEFAULT_STEERING_MODEL)
    resp = _POOL.request({"cmd": "reads", "facts": sheet, "lenses": [normalize_lens(l) for l in lenses]},
                         model_id=chosen_model, timeout=timeout)
    if not resp.get("ok"):
        return resp
    clean: Dict[str, Any] = {}
    for lk, r in (resp.get("reads") or {}).items():
        g = guard_read(r.get("generous", ""), sheet)
        k = guard_read(r.get("skeptical", ""), sheet)
        if g or k:
            clean[lk] = {"audience": r.get("audience"), "generous": g, "skeptical": k}
    return {**resp, "reads": clean}


# ── one-time setup: private Python env + model download (the only time Optic downloads a model) ──
def _find_base_python() -> Optional[str]:
    import shutil
    for name in ("python3.12", "python3.13", "python3.11", "python3"):
        exe = shutil.which(name)
        if not exe:
            continue
        try:
            v = subprocess.run([exe, "-c", "import sys;print(sys.version_info[:2] >= (3, 10) and sys.version_info[:2] <= (3, 13))"],
                               capture_output=True, text=True, timeout=10, env=_clean_worker_env())
            if v.stdout.strip() == "True":
                return exe
        except Exception:
            continue
    return None


def setup_local_model(model_id: Optional[str] = None, *, log=print) -> Dict[str, Any]:
    """Create Optic's own Python env with torch + transformers, download the model and calibrate it once."""
    model_id = model_id or DEFAULT_STEERING_MODEL
    py = resolve_steering_python()
    if not py:
        base = _find_base_python()
        if not base:
            return {"ok": False, "error": "Need Python 3.10–3.13 to set up the local model (e.g. `brew install python@3.12`)."}
        venv = get_optic_data_dir() / "steering-venv"
        log(f"Creating a private Python environment at {venv} …")
        subprocess.run([base, "-m", "venv", str(venv)], check=True, env=_clean_worker_env())
        py = str(venv / "bin" / "python")
        log("Installing PyTorch and Transformers (about 1 GB, one time) …")
        subprocess.run([py, "-m", "pip", "install", "-q", "--upgrade", "pip"], check=True, env=_clean_worker_env())
        subprocess.run([py, "-m", "pip", "install", "-q", "torch", "transformers>=4.45", "safetensors"], check=True,
                       env=_clean_worker_env())
        _DEPS_CACHE.pop(py, None)
    log(f"Downloading and calibrating {model_id} (about 3 GB for the default model, one time) …")
    cache_dir = get_optic_data_dir() / "steering_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run([py, str(_WORKER_SCRIPT), "--model", model_id, "--cache-dir", str(cache_dir), "--info"],
                          capture_output=True, text=True, env=_clean_worker_env())
    if proc.returncode != 0:
        return {"ok": False, "error": (proc.stderr or proc.stdout)[-600:]}
    try:
        info = json.loads(proc.stdout.strip().splitlines()[-1])
    except Exception:
        info = {}
    return {"ok": True, "python": py, "modelId": model_id, "device": info.get("device")}
