"""Optic backend: the HTTP surface the Hermes Desktop window talks to.

Mounted inside Hermes at ``/api/plugins/optic/*``, or standalone via ``hermes optic serve``.
Endpoints are kept to what the window uses, plus ``/profile`` for "is this you?" answers.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Body, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .. import identity as prof
from .. import steering as steer
from ..analyzer import render_markdown_dossier
from ..harvester import harvest_hermes_scope
from ..lenses import EXPORT_GUIDES, LENSES
from ..schemas import COMPLIANCE_NOTICE, normalize_lens
from ..storage import list_reports, list_sessions, load_report, wipe_all_data
from .runner import compute_drift_by_lens, hydrate_job_reports, simulate_what_if, start_zero_input_job
from .store import (
    add_scope_path,
    clear_resolutions,
    get_extra_scope_paths,
    get_job,
    get_resolutions,
    list_jobs,
    remove_scope_path,
    set_resolution,
)

VERSION = "0.6.0"
router = APIRouter()


def _lenses(raw: Any) -> Optional[List[str]]:
    if raw in (None, "", []):
        return None
    items = [s.strip() for s in raw.split(",")] if isinstance(raw, str) else [str(s).strip() for s in raw]
    try:
        return [normalize_lens(l) for l in items if l]
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _scope_view(harvest: Dict[str, Any], extra: List[str]) -> Dict[str, Any]:
    return {k: harvest[k] for k in ("allowedRoots", "identity", "hermesMemoryFiles", "localRepos", "resumes",
                                    "linkedinDocs", "archives", "inferredSignals")} | {"extraRoots": extra}


@router.get("/health")
def get_health() -> Dict[str, Any]:
    return {"ok": True, "service": "optic-backend", "version": VERSION, "steering": steer.steering_status()}


@router.get("/scope")
def get_scope() -> Dict[str, Any]:
    extra = get_extra_scope_paths()
    return {"ok": True, **_scope_view(harvest_hermes_scope(extra_roots=extra), extra)}


@router.post("/scope")
def post_scope(body: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    action = str(body.get("action") or "add").strip().lower()
    path = str(body.get("path") or "").strip()
    if not path:
        raise HTTPException(status_code=400, detail="Provide 'path'.")
    if action == "remove":
        return {"ok": True, "extraRoots": remove_scope_path(path)}
    resolved = Path(path).expanduser()
    if not resolved.is_dir():
        raise HTTPException(status_code=400, detail=f"Folder not found: {resolved}")
    return {"ok": True, "extraRoots": add_scope_path(str(resolved))}


@router.get("/profile")
def get_profile() -> Dict[str, Any]:
    return {"ok": True, "profile": prof.load()}


@router.post("/profile")
def post_profile(body: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Actions: confirm | reject | add (account) | add_website | remove_website."""
    action = str(body.get("action") or "").strip().lower()
    platform = str(body.get("platform") or "")
    handle = str(body.get("handle") or "")
    if action in ("confirm", "reject", "add"):
        if not platform or not handle:
            raise HTTPException(status_code=400, detail="Provide 'platform' and 'handle'.")
        entry = prof.decide(platform, handle, mine=action != "reject")
        if entry is None:
            raise HTTPException(status_code=400, detail="That doesn't look like a valid handle.")
    elif action == "add_website":
        if not prof.add_website(str(body.get("url") or ""), source="you"):
            raise HTTPException(status_code=400, detail="That doesn't look like a website address.")
    elif action == "remove_website":
        prof.remove_website(str(body.get("url") or ""))
    else:
        raise HTTPException(status_code=400, detail="Unknown action.")
    return {"ok": True, "profile": prof.load()}


@router.get("/overview")
def get_overview() -> Dict[str, Any]:
    extra = get_extra_scope_paths()
    jobs = list_jobs(limit=10)
    return {
        "ok": True,
        "service": "optic-backend",
        "version": VERSION,
        "lenses": LENSES,
        "exportGuides": EXPORT_GUIDES,
        "complianceNotice": COMPLIANCE_NOTICE,
        "steering": steer.steering_status(),
        "scope": _scope_view(harvest_hermes_scope(extra_roots=extra), extra),
        "profile": prof.load(),
        "resolutions": get_resolutions(),
        "driftByLens": compute_drift_by_lens(jobs),
        "latestJob": hydrate_job_reports(jobs[0]) if jobs else None,
        "jobs": jobs,
        "sessions": list_sessions(limit=20),
        "reports": list_reports(limit=30),
    }


@router.get("/resolutions")
def api_get_resolutions() -> Dict[str, Any]:
    return {"ok": True, "resolutions": get_resolutions()}


@router.post("/resolutions")
def api_post_resolution(body: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    key = str(body.get("finding_key") or "").strip()
    status = str(body.get("status") or "open").strip().lower()
    title = str(body.get("title") or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Provide 'finding_key'.")
    if status not in ("fixed", "ignored", "open", "reset"):
        raise HTTPException(status_code=400, detail="Status must be fixed, ignored, or open.")
    return {"ok": True, "resolutions": set_resolution(key, status, title)}


@router.post("/simulate")
def api_post_simulate(body: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    try:
        return simulate_what_if(body)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/actions/strip-exif")
def api_post_strip_exif(body: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    """Create a GPS/EXIF-free copy (`<name>_clean.<ext>`) of a local image inside allowed scope roots."""
    raw_path = str(body.get("path") or "").strip()
    if not raw_path:
        raise HTTPException(status_code=400, detail="Provide 'path'.")
    target = Path(raw_path).expanduser().resolve()
    if not target.is_file():
        raise HTTPException(status_code=404, detail=f"Image file not found: {target}")
    extra = get_extra_scope_paths()
    allowed = [Path(r["path"]).expanduser().resolve() for r in harvest_hermes_scope(extra_roots=extra).get("allowedRoots") or [] if r.get("path")]
    if not any(target == root or root in target.parents for root in allowed):
        raise HTTPException(status_code=403, detail="Image is outside Optic's allowed folders.")
    try:
        from PIL import Image, ImageOps  # type: ignore

        with Image.open(target) as img:
            transposed = ImageOps.exif_transpose(img)
            clean = Image.new(transposed.mode, transposed.size)
            clean.putdata(list(transposed.getdata()))
            out_path = target.with_name(f"{target.stem}_clean{target.suffix}")
            clean.save(out_path)
        return {"ok": True, "cleanPath": str(out_path)}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Could not strip EXIF metadata: {exc}")


@router.post("/jobs/auto")
def post_start_job(body: Optional[Dict[str, Any]] = Body(default=None)) -> Dict[str, Any]:
    """Start an audit: local read (offline) → cleanup → public check → first impressions."""
    p = body or {}
    external = p.get("external")
    probe = bool(p.get("probe_public_urls", True)) if external is None else bool(external)
    emails = p.get("emails") or []
    if isinstance(emails, str):
        emails = [e.strip() for e in emails.split(",") if e.strip()]
    try:
        job = start_zero_input_job(
            lenses=_lenses(p.get("lenses")),
            region=str(p.get("region") or "global"),
            age_18_affirmed=bool(p.get("age_18_affirmed", False)),
            first_party_consent=bool(p.get("first_party_consent", False)),
            extra_handles=p.get("handles"),
            extra_website=str(p.get("website_url") or ""),
            emails=emails,
            check_breaches=bool(p.get("check_breaches", False)),
            signal_overrides=p.get("signal_overrides"),
            probe_public_urls=probe,
            use_llm=bool(p.get("use_llm", False)),
            use_steering=bool(p.get("use_steering", True)),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"ok": True, "job": job}


@router.get("/jobs/{job_id}")
def get_job_status(job_id: str) -> Dict[str, Any]:
    job = get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")
    return {"ok": True, "job": hydrate_job_reports(job)}


@router.get("/jobs/{job_id}/stream")
async def stream_job_sse(job_id: str):
    if get_job(job_id) is None:
        raise HTTPException(status_code=404, detail=f"Job not found: {job_id}")

    async def _gen():
        last = ""
        for _ in range(1200):  # up to 10 minutes
            job = get_job(job_id)
            if job is None:
                break
            data = json.dumps(hydrate_job_reports(job) if job["status"] == "completed" else job, ensure_ascii=False)
            if data != last:
                yield f"data: {data}\n\n"
                last = data
            if job["status"] in ("completed", "failed"):
                break
            await asyncio.sleep(0.5)

    return StreamingResponse(_gen(), media_type="text/event-stream")


@router.get("/reports")
def get_reports() -> Dict[str, Any]:
    return {"ok": True, "reports": list_reports(limit=30)}


@router.get("/reports/{scan_id}")
def get_report(scan_id: str) -> Dict[str, Any]:
    try:
        report = load_report(scan_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if report is None:
        raise HTTPException(status_code=404, detail=f"Report not found: {scan_id}")
    return {"ok": True, "report": report, "markdown": render_markdown_dossier(report)}


@router.post("/wipe")
def post_wipe() -> Dict[str, Any]:
    clear_resolutions()
    return {"ok": True, **wipe_all_data()}


def create_app() -> FastAPI:
    app = FastAPI(title="Optic Backend", version=VERSION)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://127.0.0.1:3000", "http://localhost:3000", "http://127.0.0.1:9119", "http://localhost:9119"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router, prefix="/api/v1/optic")
    app.include_router(router, prefix="/api/plugins/optic")
    return app
