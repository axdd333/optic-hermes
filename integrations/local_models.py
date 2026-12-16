"""Optional on-device model backends besides the built-in Qwen worker.

* Ollama: only 127.0.0.1:11434, and only when OPTIC_LOCAL_BACKEND=ollama.
  The prompt is the same redacted fact sheet. Output still goes through the
  readout guard.
* MLX: reported when ``mlx`` imports (Apple Silicon). Generation runs only if
  OPTIC_MLX_MODEL points at a local folder and mlx_lm imports. Optic does not
  download MLX weights.
* repeng: detected when the package imports. The built-in worker already adds
  activation vectors; Optic does not load a second steering stack unless you
  set OPTIC_LOCAL_BACKEND=repeng, which currently explains that it needs a
  local model and is not invoked automatically.
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any, Dict, Iterable, List


def backend_status() -> Dict[str, Any]:
    mlx_ok = repeng_ok = False
    try:
        import mlx.core  # noqa: F401

        mlx_ok = True
    except Exception:
        pass
    try:
        import repeng  # noqa: F401

        repeng_ok = True
    except Exception:
        pass
    return {
        "ollama": "Set OPTIC_LOCAL_BACKEND=ollama to use a model already running at 127.0.0.1:11434.",
        "mlx": mlx_ok,
        "repeng": repeng_ok,
    }


def backend_reads(backend: str, sheet: str, lenses: Iterable[str]) -> Dict[str, Any]:
    name = (backend or "").strip().lower()
    if name == "ollama":
        return _ollama(sheet, list(lenses))
    if name == "mlx":
        return _mlx(sheet, list(lenses))
    if name == "repeng":
        return {
            "ok": False,
            "available": bool(backend_status().get("repeng")),
            "error": "repeng is not selected automatically. The built-in on-device worker already applies activation vectors.",
        }
    return {"ok": False, "error": f"unknown local backend {name}"}


def _guard(text: str, sheet: str) -> str:
    from .. import steering as steer

    return steer.guard_read(text, sheet)


def _pack(raw: str, sheet: str, lenses: List[str]) -> Dict[str, Any]:
    generous = skeptical = ""
    for line in (raw or "").splitlines():
        low = line.lower()
        if low.startswith("generous:"):
            generous = line.split(":", 1)[1].strip()
        elif low.startswith("skeptical:"):
            skeptical = line.split(":", 1)[1].strip()
    if not generous and not skeptical:
        parts = [p.strip() for p in re_split(raw) if p.strip()]
        generous = parts[0] if parts else ""
        skeptical = parts[1] if len(parts) > 1 else ""
    reads = {}
    for lens in lenses:
        g = _guard(generous, sheet)
        s = _guard(skeptical, sheet)
        if g or s:
            reads[lens] = {"audience": lens, "generous": g, "skeptical": s}
    return {"ok": True, "engine": "ollama", "modelId": os.environ.get("OPTIC_OLLAMA_MODEL", "qwen2.5:1.5b"),
            "device": "localhost", "reads": reads}


def re_split(raw: str) -> List[str]:
    import re
    return re.split(r"\n\s*\n", raw or "")


def _ollama(sheet: str, lenses: List[str]) -> Dict[str, Any]:
    model = os.environ.get("OPTIC_OLLAMA_MODEL", "qwen2.5:1.5b")
    prompt = (
        "You are writing two short first impressions of the user from the notes below. "
        "Address them as you. Do not invent employers, years, or accusations. "
        "Reply in exactly two lines:\n"
        "GENEROUS: ...\nSKEPTICAL: ...\n\nNotes:\n" + (sheet or "")[:1400]
    )
    body = json.dumps({"model": model, "prompt": prompt, "stream": False}).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:11434/api/generate",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=float(os.environ.get("OPTIC_OLLAMA_TIMEOUT", "30"))) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except Exception as exc:
        return {"ok": False, "available": False, "error": f"Ollama at 127.0.0.1:11434 did not answer ({type(exc).__name__})."}
    return _pack(str(payload.get("response") or ""), sheet, lenses)


def _mlx(sheet: str, lenses: List[str]) -> Dict[str, Any]:
    model_path = os.environ.get("OPTIC_MLX_MODEL", "").strip()
    try:
        import mlx.core  # noqa: F401
    except Exception:
        return {"ok": False, "available": False, "error": "MLX is not installed. It runs on Apple Silicon."}
    if not model_path:
        return {"ok": False, "available": True, "error": "Set OPTIC_MLX_MODEL to a local model folder. Optic will not download one."}
    try:
        from mlx_lm import generate, load
    except Exception:
        return {"ok": False, "available": True, "error": "mlx_lm is not installed."}
    try:
        model, tokenizer = load(model_path)
        prompt = "GENEROUS and SKEPTICAL first impressions, two lines, from these notes:\n" + sheet[:1200]
        text = generate(model, tokenizer, prompt=prompt, max_tokens=120, verbose=False)
    except Exception as exc:
        return {"ok": False, "error": f"MLX generation failed ({type(exc).__name__})."}
    packed = _pack(str(text), sheet, lenses)
    packed["engine"] = "mlx"
    packed["modelId"] = model_path
    return packed
