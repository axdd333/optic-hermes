"""Optional, license-vetted third-party adapters for Optic for Hermes.

Design principles:
- Core Optic stays zero-heavy-deps and MIT-clean.
- Permissive packages (MIT, BSD, Apache-2.0) are auto-detected and used seamlessly when installed.
- Share-alike data (WhatsMyName `wmn-data.json`, CC BY-SA 4.0) is NEVER vendored into this repo;
  it is loaded optionally at runtime from `~/.hermes/plugin-data/optic/wmn-data.json` with attribution
  and checked strictly through Optic's own rate-limited Fetcher (`ctx.f`).
- Copyleft binaries (ExifTool GPL/Artistic, TruffleHog AGPL) are never required or bundled.
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import detectors as det
from .storage import get_optic_data_dir

WMN_DATA_URL = "https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json"
WMN_ATTRIBUTION = "WhatsMyName project (WebBreacher) — CC BY-SA 4.0"

# High-signal developer / creator / public-footprint categories when scanning wmn-data.json
_WMN_PREFERRED_CATS = {"coding", "tech", "social", "business", "blog", "news", "portfolio", "forum"}

_PRESIDIO_ENGINE: Any = None
_PRESIDIO_INIT_TRIED = False
_GLINER_MODEL: Any = None
_GLINER_INIT_TRIED = False


def _has_module(name: str) -> bool:
    try:
        return importlib.util.find_spec(name) is not None
    except Exception:
        return False


def wmn_cache_path() -> Path:
    return get_optic_data_dir() / "wmn-data.json"


def capabilities() -> Dict[str, Dict[str, Any]]:
    """Report which optional adapters are currently available in this environment."""
    wmn_file = wmn_cache_path()
    return {
        "pillow": {"available": _has_module("PIL"), "license": "MIT-CMU", "role": "EXIF/GPS photo leak detection"},
        "networkx": {"available": _has_module("networkx"), "license": "BSD-3", "role": "Shortest-path exposure chains & hub metrics"},
        "gitleaks": {"available": bool(shutil.which("gitleaks")), "license": "MIT", "role": "Offline git-history secret scanning"},
        "detect_secrets": {"available": _has_module("detect_secrets"), "license": "Apache-2.0", "role": "Python secret scanner fallback"},
        "pdfplumber": {"available": _has_module("pdfplumber"), "license": "MIT", "role": "Multi-column resume PDF extraction"},
        "mf2py": {"available": _has_module("mf2py"), "license": "MIT", "role": "rel=\"me\" and h-card microformat parsing"},
        "whoisit": {"available": _has_module("whoisit"), "license": "MIT", "role": "RDAP domain lookup fallback"},
        "waybackpy": {"available": _has_module("waybackpy"), "license": "MIT", "role": "Internet Archive fallback"},
        "atproto": {"available": _has_module("atproto"), "license": "MIT", "role": "Bluesky AT Protocol client"},
        "mastodon": {"available": _has_module("mastodon"), "license": "MIT", "role": "Mastodon.py client"},
        "presidio": {"available": _has_module("presidio_analyzer"), "license": "MIT", "role": "Local PII detection & redaction"},
        "gliner": {"available": _has_module("gliner"), "license": "Apache-2.0", "role": "Local zero-shot sensitive-topic NER"},
        "whatsmyname": {
            "available": wmn_file.is_file(),
            "license": "CC BY-SA 4.0 (runtime data)",
            "role": "600+ site candidate handle discovery (Optic rate-limited)",
            "path": str(wmn_file),
        },
        "maigret": {"available": bool(shutil.which("maigret")) or _has_module("maigret"), "license": "MIT", "role": "Optional candidate profile discovery"},
        "sherlock": {"available": bool(shutil.which("sherlock")) or _has_module("sherlock"), "license": "MIT", "role": "Optional candidate fallback"},
        "repeng": {"available": _has_module("repeng"), "license": "MIT", "role": "Control-vector steering library"},
        "llama_cpp": {"available": bool(shutil.which("llama-cli")), "license": "MIT", "role": "Fast Metal local model runner on macOS"},
    }


# ── Presidio (MIT) local PII redaction helper ────────────────────────────
_PRESIDIO_ENTITIES = [
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "CREDIT_CARD",
    "US_SSN",
    "IP_ADDRESS",
]


def presidio_redact(text: str) -> Optional[str]:
    """Optional Microsoft Presidio (MIT) PII redaction pass. Returns None if unavailable."""
    global _PRESIDIO_ENGINE, _PRESIDIO_INIT_TRIED
    if not text or not _has_module("presidio_analyzer"):
        return None
    if not _PRESIDIO_INIT_TRIED:
        _PRESIDIO_INIT_TRIED = True
        try:
            from presidio_analyzer import AnalyzerEngine  # type: ignore

            _PRESIDIO_ENGINE = AnalyzerEngine()
        except Exception:
            _PRESIDIO_ENGINE = None
    if _PRESIDIO_ENGINE is None:
        return None
    try:
        results = _PRESIDIO_ENGINE.analyze(text=text, entities=_PRESIDIO_ENTITIES, language="en")
        if not results:
            return text
        out = text
        for res in sorted(results, key=lambda r: r.start, reverse=True):
            if getattr(res, "score", 0.0) >= 0.65:
                tag = f"[{res.entity_type}]"
                out = out[: res.start] + tag + out[res.end :]
        return out
    except Exception:
        return None


# ── GLiNER (Apache-2.0) local zero-shot sensitive-topic NER ──────────────
_GLINER_LABEL_MAP = {
    "health condition": "health",
    "visa status": "immigration",
    "religious belief": "religion",
    "political affiliation": "politics",
    "home address": "location",
    "personal income": "finance",
}


def gliner_detect_sensitive_topics(
    text: str,
    *,
    platform: str,
    source_url: str,
    prefix: str = "gliner",
    threshold: float = 0.62,
) -> List[det.Finding]:
    """Optional GLiNER (Apache-2.0) zero-shot sensitive-topic detector.

    Only runs when `gliner` is installed AND `OPTIC_ENABLE_GLINER=1` (or a local cached model
    path is set via `OPTIC_GLINER_MODEL`), so standard audits never trigger surprise downloads.
    Strictly obeys 'flag the location, never copy the sensitive text'.
    """
    global _GLINER_MODEL, _GLINER_INIT_TRIED
    if not text or len(text) < 25 or not _has_module("gliner"):
        return []
    model_ref = os.environ.get("OPTIC_GLINER_MODEL", "").strip()
    if not model_ref and os.environ.get("OPTIC_ENABLE_GLINER", "").strip() != "1":
        return []
    if not _GLINER_INIT_TRIED:
        _GLINER_INIT_TRIED = True
        try:
            from gliner import GLiNER  # type: ignore

            _GLINER_MODEL = GLiNER.from_pretrained(model_ref or "urchade/gliner_small-v2.1", local_files_only=not bool(os.environ.get("OPTIC_ENABLE_GLINER")))
        except Exception:
            _GLINER_MODEL = None
    if _GLINER_MODEL is None:
        return []
    try:
        preds = _GLINER_MODEL.predict_entities(text[:1200], list(_GLINER_LABEL_MAP.keys()), threshold=threshold)
    except Exception:
        return []
    out: List[det.Finding] = []
    seen_topics: set = set()
    for ent in preds or []:
        topic = _GLINER_LABEL_MAP.get(str(ent.get("label", "")).lower())
        if not topic or topic in seen_topics:
            continue
        seen_topics.add(topic)
        if topic == "location":
            out.append(
                det.Finding(
                    id=f"{prefix}-loc",
                    kind="location",
                    severity="medium",
                    platform=platform,
                    title="Public text appears to mention a home address or specific location",
                    why="Specific addresses or routines can be pieced together by strangers.",
                    fix="Edit or remove the specific address while keeping the rest of the post.",
                    excerpt="",  # never copy private text
                    source_url=source_url,
                    verdict="Gradual Review / Archive",
                )
            )
        elif topic in det._TOPIC_COPY:
            title, why, fix = det._TOPIC_COPY[topic]
            out.append(
                det.Finding(
                    id=f"{prefix}-{topic}",
                    kind="sensitive_topic",
                    severity="medium" if topic == "immigration" else "low",
                    platform=platform,
                    title=title,
                    why=why,
                    fix=fix,
                    excerpt="",  # never copy health/belief/status text
                    source_url=source_url,
                    verdict="Prepare Honest Context" if topic == "immigration" else "Gradual Review / Archive",
                )
            )
    return out


# ── WhatsMyName (CC BY-SA 4.0 data, Optic-controlled rate-limited checker) ──
def load_wmn_sites(max_sites: int = 24, *, path: Optional[Path] = None) -> List[Dict[str, Any]]:
    """Load cached WhatsMyName site rules (never vendored; user/runtime-cached)."""
    p = path or wmn_cache_path()
    if not p.is_file():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    sites = data.get("sites") if isinstance(data, dict) else []
    if not isinstance(sites, list):
        return []
    # Prioritize coding/tech/social/portfolio sites with clear positive status & string checks
    preferred: List[Dict[str, Any]] = []
    for s in sites:
        if not isinstance(s, dict):
            continue
        if not s.get("valid", True):
            continue
        cat = str(s.get("cat") or "").lower()
        uri = str(s.get("uri_check") or "")
        if "{account}" not in uri or not uri.startswith("https://"):
            continue
        if cat in _WMN_PREFERRED_CATS:
            preferred.append(s)
        if len(preferred) >= max_sites:
            break
    return preferred


def sync_wmn_dataset(fetcher: Any) -> Dict[str, Any]:
    """Download WhatsMyName wmn-data.json into Optic's local data dir (CC BY-SA 4.0)."""
    pres, data = fetcher.get_json(WMN_DATA_URL, cache=False)
    if not pres.ok or not isinstance(data, dict) or not isinstance(data.get("sites"), list):
        return {"ok": False, "error": pres.error or f"HTTP {pres.http_status}"}
    dest = wmn_cache_path()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return {
        "ok": True,
        "sites": len(data["sites"]),
        "path": str(dest),
        "attribution": WMN_ATTRIBUTION,
    }


def check_wmn_candidates(
    ctx: Any,
    username: str,
    *,
    already_checked_platforms: Optional[set] = None,
    max_sites: int = 12,
    wmn_path: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Rate-limited WhatsMyName candidate check through Optic's own Fetcher (`ctx.f`).

    Returns candidate dicts (`platform`, `target`, `url`, `reason`) for the "Are these you?" list.
    """
    sites = load_wmn_sites(max_sites=max_sites * 2, path=wmn_path)
    if not sites or not username:
        return []
    skip = {p.lower() for p in (already_checked_platforms or set())}
    q_user = urllib.parse.quote(username, safe="")
    found: List[Dict[str, Any]] = []
    checked = 0
    for site in sites:
        if checked >= max_sites:
            break
        name = str(site.get("name") or "").strip()
        if not name or name.lower() in skip:
            continue
        uri_check = str(site.get("uri_check") or "").replace("{account}", q_user)
        uri_pretty = str(site.get("uri_pretty") or uri_check).replace("{account}", q_user)
        e_code = site.get("e_code", 200)
        e_string = str(site.get("e_string") or "")
        m_string = str(site.get("m_string") or "")
        checked += 1
        pres = ctx.f.get(uri_check, max_bytes=100_000, guard_ssrf=True)
        if pres.http_status != e_code:
            continue
        body = pres.text()
        if m_string and m_string in body:
            continue
        if e_string and e_string not in body:
            continue
        found.append(
            {
                "platform": name,
                "target": f"@{username}",
                "url": uri_pretty,
                "reason": f"Matched username on {name} via WhatsMyName rules — confirm if this is you.",
            }
        )
    return found
