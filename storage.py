"""Local-only profile-scoped persistence for Optic sessions and reports.

Stores ONLY active session state, redacted payloads (never raw archives), and
generated InferenceReport JSON under ``$HERMES_HOME/plugin-data/optic/``.
Supports instant one-call deletion via :func:`wipe_all_data`.
"""

from __future__ import annotations

import json
import os
import shutil
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

_LOCK = threading.Lock()


def get_optic_data_dir() -> Path:
    """Resolve profile-scoped ``$HERMES_HOME/plugin-data/optic`` directory."""
    env_home = os.environ.get("HERMES_HOME")
    if env_home:
        base = Path(env_home).expanduser()
    else:
        try:
            from hermes_constants import get_hermes_home
            base = Path(get_hermes_home())
        except Exception:
            base = Path.home() / ".hermes"
    data_dir = base / "plugin-data" / "optic"
    data_dir.mkdir(parents=True, exist_ok=True)
    return data_dir


def _sessions_dir() -> Path:
    d = get_optic_data_dir() / "sessions"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _reports_dir() -> Path:
    d = get_optic_data_dir() / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_id(raw_id: str) -> str:
    cleaned = "".join(c for c in str(raw_id or "") if c.isalnum() or c in ("-", "_"))
    if not cleaned:
        raise ValueError("Invalid Optic identifier.")
    return cleaned[:80]


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def save_session(session: Dict[str, Any]) -> Dict[str, Any]:
    sid = _safe_id(session["sessionId"])
    session = {**session, "sessionId": sid, "updatedAt": now_iso()}
    with _LOCK:
        path = _sessions_dir() / f"{sid}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(session, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    return session


def load_session(session_id: str) -> Optional[Dict[str, Any]]:
    sid = _safe_id(session_id)
    path = _sessions_dir() / f"{sid}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_sessions(limit: int = 20) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for p in sorted(_sessions_dir().glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            items.append({
                "sessionId": data.get("sessionId"),
                "lens": data.get("lens"),
                "region": data.get("region"),
                "intendedSignal": data.get("intendedSignal"),
                "createdAt": data.get("createdAt"),
                "updatedAt": data.get("updatedAt"),
                "hasHandles": bool(data.get("handleCheck")),
                "hasConsistency": bool(data.get("consistencyScan")),
                "hasScrubbedArchive": bool(data.get("scrubbedArchive")),
                "lastScanId": data.get("lastScanId"),
            })
        except Exception:
            continue
        if len(items) >= limit:
            break
    return items


def save_report(report: Dict[str, Any]) -> Dict[str, Any]:
    scan_id = _safe_id(report["scanId"])
    with _LOCK:
        path = _reports_dir() / f"{scan_id}.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
    return report


def load_report(scan_id: str) -> Optional[Dict[str, Any]]:
    sid = _safe_id(scan_id)
    path = _reports_dir() / f"{sid}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def list_reports(limit: int = 20) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for p in sorted(_reports_dir().glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            pub = data.get("publicFootprint") or {}
            items.append({
                "scanId": data.get("scanId"),
                "lens": data.get("lens"),
                "region": data.get("region"),
                "phase": data.get("phase") or "final",
                "localScanId": data.get("localScanId"),
                "intendedSignal": data.get("intendedSignal"),
                "inferredSummary": data.get("inferredSummary"),
                "primaryAccessRisk": data.get("primaryAccessRisk"),
                "categoryScores": data.get("categoryScores"),
                "evidenceCount": len(data.get("evidenceCards") or []),
                "hasSteering": bool(data.get("steeredPerspectives")),
                "publicCounts": {
                    "handles": len(pub.get("handles") or []),
                    "websites": len(pub.get("websites") or []),
                    "links": len(pub.get("links") or []),
                },
                "generatedAt": data.get("generatedAt"),
            })
        except Exception:
            continue
        if len(items) >= limit:
            break
    return items


_PRESERVED_RUNTIME_ENTRIES = frozenset({"steering-venv", "steering_cache"})


def wipe_all_data() -> Dict[str, Any]:
    """Immediately delete all local Optic sessions, reports, jobs DB, caches, and working files.

    Preserves local runtime tooling (``steering-venv`` and ``steering_cache``) so
    wiping audit data does not break the local tiny-Qwen steering engine.
    """
    with _LOCK:
        data_dir = get_optic_data_dir()
        sessions_removed = len(list((data_dir / "sessions").glob("*.json"))) if (data_dir / "sessions").is_dir() else 0
        reports_removed = len(list((data_dir / "reports").glob("*.json"))) if (data_dir / "reports").is_dir() else 0
        if data_dir.exists():
            for child in list(data_dir.iterdir()):
                if child.name in _PRESERVED_RUNTIME_ENTRIES:
                    continue
                try:
                    if child.is_symlink() or child.is_file():
                        child.unlink(missing_ok=True)
                    elif child.is_dir():
                        shutil.rmtree(child, ignore_errors=True)
                except OSError:
                    continue
    return {
        "wiped": True,
        "sessionsRemoved": sessions_removed,
        "reportsRemoved": reports_removed,
        "directory": str(data_dir),
    }
