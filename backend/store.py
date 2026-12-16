"""Dedicated SQLite store for Optic's standalone backend.

Lives at ``$HERMES_HOME/plugin-data/optic/optic.db``. Stores ONLY:
- Three-phase job state (LOCAL -> PURGE -> EXTERNAL + QWEN STEERING), progress
  (0..100), and timestamped execution traces.
- Verified purge receipts, public source coverage, ontology facts, non-sensitive
  public footprint inventory (handles, websites, public links), possible profiles,
  and local Qwen neuron-steered perspectives.
- User-configured extra allowed scope paths (non-secret).
- Multi-lens report metadata index (zero raw archives, zero DMs, zero secrets).
"""

from __future__ import annotations

import contextlib
import json
import sqlite3
import threading
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from ..storage import get_optic_data_dir, now_iso

_DB_LOCK = threading.Lock()

_EXTRA_JOB_COLUMNS = (
    ("local_report_ids_json", "TEXT NOT NULL DEFAULT '{}'"),
    ("purge_receipt_json", "TEXT"),
    ("coverage_json", "TEXT"),
    ("ontology_facts_json", "TEXT"),
    ("ontology_counts_json", "TEXT"),
    ("public_footprint_json", "TEXT"),
    ("possible_profiles_json", "TEXT"),
    ("steered_perspectives_json", "TEXT"),
    ("phase_states_json", "TEXT"),
)


def _db_path() -> Path:
    return get_optic_data_dir() / "optic.db"


@contextlib.contextmanager
def _connect() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(str(_db_path()), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0,
                phase TEXT NOT NULL DEFAULT 'QUEUED',
                lenses_json TEXT NOT NULL DEFAULT '[]',
                region TEXT NOT NULL DEFAULT 'global',
                trace_json TEXT NOT NULL DEFAULT '[]',
                harvest_summary_json TEXT,
                report_ids_json TEXT NOT NULL DEFAULT '{}',
                local_report_ids_json TEXT NOT NULL DEFAULT '{}',
                purge_receipt_json TEXT,
                coverage_json TEXT,
                ontology_facts_json TEXT,
                ontology_counts_json TEXT,
                public_footprint_json TEXT,
                possible_profiles_json TEXT,
                steered_perspectives_json TEXT,
                phase_states_json TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS scope_paths (
                path TEXT PRIMARY KEY,
                added_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS finding_resolutions (
                finding_key TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                title TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL
            );
            """
        )
        # Safe in-place migration for existing v0.3 optic.db tables
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
        for col, ddl in _EXTRA_JOB_COLUMNS:
            if col not in existing:
                conn.execute(f"ALTER TABLE jobs ADD COLUMN {col} {ddl}")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def create_job(job_id: str, lenses: List[str], region: str) -> Dict[str, Any]:
    now = now_iso()
    initial_phases = {
        "local": {"status": "running", "detail": "Reading local workspace & files offline"},
        "purge": {"status": "pending", "detail": "Waiting for local read to finish"},
        "external": {"status": "pending", "detail": "Runs after local cleanup completes"},
    }
    with _DB_LOCK:
        with _connect() as conn:
            conn.execute(
                """
                INSERT INTO jobs (
                    job_id, status, progress, phase, lenses_json, region, trace_json,
                    report_ids_json, local_report_ids_json, phase_states_json, created_at, updated_at
                )
                VALUES (?, 'running', 5, 'Step 1: Local Read (Offline)', ?, ?, '[]', '{}', '{}', ?, ?, ?)
                """,
                (job_id, json.dumps(lenses), region, json.dumps(initial_phases), now, now),
            )
    return get_job(job_id) or {}


def update_job(
    job_id: str,
    *,
    status: Optional[str] = None,
    progress: Optional[int] = None,
    phase: Optional[str] = None,
    trace: Optional[List[Dict[str, Any]]] = None,
    harvest_summary: Optional[Dict[str, Any]] = None,
    report_ids: Optional[Dict[str, str]] = None,
    local_report_ids: Optional[Dict[str, str]] = None,
    purge_receipt: Optional[Dict[str, Any]] = None,
    coverage: Optional[Dict[str, Any]] = None,
    ontology_facts: Optional[Dict[str, Any]] = None,
    ontology_counts: Optional[Dict[str, Any]] = None,
    public_footprint: Optional[Dict[str, Any]] = None,
    possible_profiles: Optional[List[Dict[str, Any]]] = None,
    steered_perspectives: Optional[Dict[str, Any]] = None,
    phase_states: Optional[Dict[str, Any]] = None,
    error: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    fields: List[str] = ["updated_at = ?"]
    values: List[Any] = [now_iso()]
    if status is not None:
        fields.append("status = ?")
        values.append(status)
    if progress is not None:
        fields.append("progress = ?")
        values.append(max(0, min(100, int(progress))))
    if phase is not None:
        fields.append("phase = ?")
        values.append(phase)
    if trace is not None:
        fields.append("trace_json = ?")
        values.append(json.dumps(trace, ensure_ascii=False))
    if harvest_summary is not None:
        fields.append("harvest_summary_json = ?")
        values.append(json.dumps(harvest_summary, ensure_ascii=False))
    if report_ids is not None:
        fields.append("report_ids_json = ?")
        values.append(json.dumps(report_ids, ensure_ascii=False))
    if local_report_ids is not None:
        fields.append("local_report_ids_json = ?")
        values.append(json.dumps(local_report_ids, ensure_ascii=False))
    if purge_receipt is not None:
        fields.append("purge_receipt_json = ?")
        values.append(json.dumps(purge_receipt, ensure_ascii=False))
    if coverage is not None:
        fields.append("coverage_json = ?")
        values.append(json.dumps(coverage, ensure_ascii=False))
    if ontology_facts is not None:
        fields.append("ontology_facts_json = ?")
        values.append(json.dumps(ontology_facts, ensure_ascii=False))
    if ontology_counts is not None:
        fields.append("ontology_counts_json = ?")
        values.append(json.dumps(ontology_counts, ensure_ascii=False))
    if public_footprint is not None:
        fields.append("public_footprint_json = ?")
        values.append(json.dumps(public_footprint, ensure_ascii=False))
    if possible_profiles is not None:
        fields.append("possible_profiles_json = ?")
        values.append(json.dumps(possible_profiles, ensure_ascii=False))
    if steered_perspectives is not None:
        fields.append("steered_perspectives_json = ?")
        values.append(json.dumps(steered_perspectives, ensure_ascii=False))
    if phase_states is not None:
        fields.append("phase_states_json = ?")
        values.append(json.dumps(phase_states, ensure_ascii=False))
    if error is not None:
        fields.append("error = ?")
        values.append(error)
    values.append(job_id)

    with _DB_LOCK:
        with _connect() as conn:
            conn.execute(f"UPDATE jobs SET {', '.join(fields)} WHERE job_id = ?", values)
    return get_job(job_id)


def _loads(raw: Optional[str], default: Any = None) -> Any:
    if not raw:
        return default
    try:
        return json.loads(raw)
    except Exception:
        return default


def _row_to_job(row: sqlite3.Row) -> Dict[str, Any]:
    return {
        "jobId": row["job_id"],
        "status": row["status"],
        "progress": row["progress"],
        "phase": row["phase"],
        "lenses": _loads(row["lenses_json"], []),
        "region": row["region"],
        "trace": _loads(row["trace_json"], []),
        "harvestSummary": _loads(row["harvest_summary_json"]),
        "reportIds": _loads(row["report_ids_json"], {}),
        "localReportIds": _loads(row["local_report_ids_json"], {}),
        "purgeReceipt": _loads(row["purge_receipt_json"]),
        "coverage": _loads(row["coverage_json"]),
        "ontologyFacts": _loads(row["ontology_facts_json"]),
        "ontologyCounts": _loads(row["ontology_counts_json"]),
        "publicFootprint": _loads(row["public_footprint_json"]),
        "possibleProfiles": _loads(row["possible_profiles_json"], []),
        "steeredPerspectives": _loads(row["steered_perspectives_json"]),
        "phaseStates": _loads(row["phase_states_json"]),
        "error": row["error"],
        "createdAt": row["created_at"],
        "updatedAt": row["updated_at"],
    }


def get_job(job_id: str) -> Optional[Dict[str, Any]]:
    with _DB_LOCK:
        with _connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
            return _row_to_job(row) if row else None


def list_jobs(limit: int = 15) -> List[Dict[str, Any]]:
    with _DB_LOCK:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT * FROM jobs ORDER BY updated_at DESC LIMIT ?", (int(limit),)
            ).fetchall()
            return [_row_to_job(r) for r in rows]


def get_extra_scope_paths() -> List[str]:
    with _DB_LOCK:
        with _connect() as conn:
            rows = conn.execute("SELECT path FROM scope_paths ORDER BY added_at ASC").fetchall()
            return [r["path"] for r in rows]


def add_scope_path(path: str) -> List[str]:
    resolved = str(Path(path).expanduser().resolve())
    with _DB_LOCK:
        with _connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO scope_paths (path, added_at) VALUES (?, ?)",
                (resolved, now_iso()),
            )
    return get_extra_scope_paths()


def remove_scope_path(path: str) -> List[str]:
    with _DB_LOCK:
        with _connect() as conn:
            conn.execute("DELETE FROM scope_paths WHERE path = ?", (path,))
    return get_extra_scope_paths()


def get_resolutions() -> Dict[str, Dict[str, Any]]:
    with _DB_LOCK:
        with _connect() as conn:
            rows = conn.execute(
                "SELECT finding_key, status, title, updated_at FROM finding_resolutions ORDER BY updated_at DESC"
            ).fetchall()
            return {
                r["finding_key"]: {
                    "key": r["finding_key"],
                    "status": r["status"],
                    "title": r["title"],
                    "updatedAt": r["updated_at"],
                }
                for r in rows
            }


def set_resolution(finding_key: str, status: str, title: str = "") -> Dict[str, Dict[str, Any]]:
    key = str(finding_key or "").strip()[:160]
    norm_status = str(status or "open").strip().lower()
    if not key:
        return get_resolutions()
    with _DB_LOCK:
        with _connect() as conn:
            if norm_status in ("open", "reset", "active", ""):
                conn.execute("DELETE FROM finding_resolutions WHERE finding_key = ?", (key,))
            elif norm_status in ("fixed", "ignored"):
                conn.execute(
                    """
                    INSERT INTO finding_resolutions (finding_key, status, title, updated_at)
                    VALUES (?, ?, ?, ?)
                    ON CONFLICT(finding_key) DO UPDATE SET
                        status = excluded.status,
                        title = CASE WHEN excluded.title != '' THEN excluded.title ELSE finding_resolutions.title END,
                        updated_at = excluded.updated_at
                    """,
                    (key, norm_status, str(title or "")[:240], now_iso()),
                )
    return get_resolutions()


def clear_resolutions() -> None:
    with _DB_LOCK:
        with _connect() as conn:
            conn.execute("DELETE FROM finding_resolutions")

