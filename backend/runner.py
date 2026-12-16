"""Three-Phase Autonomous Sweep Runner for Optic's standalone & Hermes Desktop backend.

Enforces the exact three-phase privacy architecture across all requested lenses:
  PHASE 1  LOCAL     Read Hermes memory, git/gh identity, workspace repos, resumes,
                     LinkedIn docs and local social ZIPs with **NO network**
                     (enforced by ``pipeline.no_network()``). Build the typed
                     ontology graph and save local reports.
  PHASE 2  PURGE     Overwrite and remove Optic's working files, clear raw in-memory
                     document buffers, strip private graph props, preserve ONLY
                     non-sensitive public handles, websites and links, and issue an
                     HMAC-signed ``PurgeReceipt``.
  PHASE 3  EXTERNAL  Only after verifying the purge receipt: query free, key-less
                     public sources (GitHub, Hacker News, Bluesky, Mastodon, Reddit,
                     Gravatar, Wayback, personal site, RDAP, opt-in XposedOrNot),
                     optionally run host LLM (ctx.llm) on non-sensitive public
                     identity + redacted graph structure, and optionally run local
                     tiny-Qwen neuron-tweaked perspectives across all 4 lenses.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, Iterable, List, Optional

from .. import detectors as det
from .. import ontology as onto
from .. import steering as steer
from .. import identity as prof
from .. import readout as ro
from ..analyzer import render_markdown_dossier, run_optic_analysis
from ..consistency import scan_consistency
from ..integrations.enrich import annotate_facts, attach_external, attach_local, stamp_report
from ..harvester import _harvest_hermes_memory, harvest_hermes_scope
from ..netutil import Fetcher, make_default_fetcher
from ..pipeline import (
    LocalResult,
    LocalWorkspace,
    PurgeReceipt,
    no_network,
    purge_local_workspace,
)
from ..schemas import VALID_LENSES, normalize_lens, normalize_region
from ..scrubber import (
    DEFAULT_MAX_ARCHIVE_FILES,
    DEFAULT_MAX_ARCHIVE_MB,
    DEFAULT_MAX_OUTBOUND_KB,
    PiiRedactor,
    scrub_local_source,
)
from ..sources import Ctx, SweepPlan, run_sources
from ..storage import load_report, new_id, now_iso, save_report, save_session
from .store import create_job, get_extra_scope_paths, update_job


def _host_llm():
    try:
        from agent.plugin_llm import PluginLlm
        return PluginLlm(plugin_id="optic")
    except Exception:
        return None


def execute_zero_input_sweep(
    *,
    job_id: Optional[str] = None,
    lenses: Optional[List[str]] = None,
    region: str = "global",
    age_18_affirmed: bool = False,
    first_party_consent: bool = False,
    extra_handles: Any = None,
    extra_website: str = "",
    emails: Optional[Iterable[str]] = None,
    check_breaches: bool = False,
    hibp_password: Optional[str] = None,
    signal_overrides: Optional[Dict[str, str]] = None,
    probe_public_urls: bool = True,
    use_llm: bool = False,
    llm_client: Any = None,
    use_steering: bool = False,
    steering_alpha: float = 1.15,
    steering_skepticism: float = 0.1,
    steering_top_k: int = 96,
    steering_mode: str = "hybrid",
    fetcher: Optional[Fetcher] = None,
) -> Dict[str, Any]:
    """Run a complete zero-input three-phase multi-lens audit (sync or inside job thread)."""
    if age_18_affirmed is not True or first_party_consent is not True:
        raise ValueError(
            "Optic requires age_18_affirmed=true and first_party_consent=true (strictly 18+ self-audit only)."
        )

    norm_region = normalize_region(region)
    target_lenses = [normalize_lens(l) for l in (lenses or list(VALID_LENSES))]
    t0 = time.monotonic()
    trace: List[Dict[str, Any]] = []
    phase_states: Dict[str, Dict[str, Any]] = {
        "local": {"status": "running", "detail": "Reading local workspace & files offline"},
        "purge": {"status": "pending", "detail": "Waiting for local read to finish"},
        "external": {
            "status": "pending" if probe_public_urls else "skipped",
            "detail": "Runs after local cleanup completes" if probe_public_urls else "Skipped (offline mode)",
        },
    }

    def emit(code: str, status: str, detail: str, progress: int, phase_label: str) -> None:
        trace.append({
            "step": len(trace) + 1,
            "code": code,
            "status": status,
            "detail": detail,
            "elapsedMs": int((time.monotonic() - t0) * 1000),
        })
        if job_id:
            update_job(job_id, progress=progress, phase=phase_label, trace=trace, phase_states=phase_states)

    emit(
        "GATE_VERIFIED",
        "ok",
        f"18+ self-audit confirmed | lenses={','.join(target_lenses)} | region={norm_region}",
        6,
        "Step 1: Local Read (Offline)",
    )

    run_id = new_id("run")
    ws = LocalWorkspace(run_id)
    scrub_telemetry_list: List[Dict[str, Any]] = []
    local_reports_by_lens: Dict[str, Dict[str, Any]] = {}
    local_report_ids: Dict[str, str] = {}

    # ══════════════════════════════════════════════════════════════════════
    # PHASE 1: LOCAL — enforced no-network read, graph build & local reports
    # ══════════════════════════════════════════════════════════════════════
    with no_network():
        extra_roots = get_extra_scope_paths()
        harvest = harvest_hermes_scope(extra_roots=extra_roots)
        identity = dict(harvest.get("identity") or {})
        # Accounts = found locally + saved in your profile + typed in now, minus anything you said isn't you.
        saved = prof.load()
        rejected = {(a["platform"], a["handle"].lower()) for a in saved["accounts"] if a["status"] == prof.REJECTED}
        handles_list: List[Dict[str, Any]] = []
        candidates: List[Dict[str, Any]] = []

        def _merge(h: Dict[str, Any], status: str, source: str, reason: str = "") -> None:
            p_ = prof.norm_platform(h.get("platform", ""))
            hh = prof.norm_handle(p_, h.get("handle", ""))
            if not hh or (p_, hh.lower()) in rejected:
                return
            target = handles_list if status == prof.CONFIRMED else candidates
            if any(x["platform"] == p_ and x["handle"].lower() == hh.lower() for x in handles_list + candidates):
                return
            target.append({"platform": p_, "handle": hh, "status": status, "source": source,
                           "reason": reason or h.get("reason", "")})

        for h in prof.parse_handles(extra_handles):
            _merge(h, prof.CONFIRMED, "you", "You entered this.")
        for a in saved["accounts"]:
            if a["status"] == prof.CONFIRMED:
                _merge(a, prof.CONFIRMED, a.get("source", "profile"), a.get("reason", ""))
        for h in identity.get("handles") or []:
            _merge(h, prof.CONFIRMED, h.get("source", "local"), h.get("reason", ""))
        for h in identity.get("candidateHandles") or []:
            _merge(h, prof.CANDIDATE, h.get("source", "local"), h.get("reason", ""))
        for a in saved["accounts"]:
            if a["status"] == prof.CANDIDATE:
                _merge(a, prof.CANDIDATE, a.get("source", "profile"), a.get("reason", ""))
        identity["handles"] = handles_list
        sites = ([extra_website.strip()] if extra_website.strip() else []) + [w["url"] for w in saved["websites"]] \
            + list(identity.get("websites") or [])
        identity["websites"] = list(dict.fromkeys(sites))[:5]

        harvest_summary = {
            "name": identity.get("name"),
            "primaryHandle": identity.get("primaryHandle"),
            "handlesDetected": len(handles_list),
            "accounts": [{k: h[k] for k in ("platform", "handle", "source", "reason")} for h in handles_list],
            "candidates": [{k: h[k] for k in ("platform", "handle", "source", "reason")} for h in candidates],
            "hermesMemoryFiles": len(harvest["hermesMemoryFiles"]),
            "localReposDetected": len(harvest["localRepos"]),
            "resumesDetected": len(harvest["resumes"]),
            "linkedinDocsDetected": len(harvest["linkedinDocs"]),
            "archivesDetected": len(harvest["archives"]),
            "inferredSignals": harvest["inferredSignals"],
        }
        if job_id:
            update_job(job_id, harvest_summary=harvest_summary)

        emit(
            "LOCAL_HARVEST",
            "ok",
            f"Read {len(harvest['hermesMemoryFiles'])} note file(s), "
            f"{len(harvest['localRepos'])} repo(s), {len(harvest['resumes'])} resume(s), "
            f"{len(harvest['archives'])} archive(s) offline",
            18,
            "Step 1: Local Read (Offline)",
        )

        # Hold raw documents strictly inside LocalWorkspace (will be purged in Phase 2)
        mem = _harvest_hermes_memory()
        docs = {
            "Resume": ws.stash("resume", harvest.get("_resumeText") or ""),
            "LinkedIn export": ws.stash("linkedin", harvest.get("_linkedinText") or ""),
            "Hermes memory": ws.stash("memory", mem.get("rawText") or ""),
        }
        self_names = [identity["name"]] if identity.get("name") else []
        seed_handles = list(dict.fromkeys(h["handle"].lower() for h in handles_list if h.get("handle")))
        redactor = PiiRedactor(self_names=self_names, self_handles=seed_handles)

        collected_snippets: List[Dict[str, Any]] = list(harvest.get("_localSnippets") or [])
        for arch in harvest["archives"][:2]:
            try:
                sc = scrub_local_source(
                    arch["path"],
                    self_names=self_names,
                    self_handles=seed_handles,
                    max_archive_mb=DEFAULT_MAX_ARCHIVE_MB,
                    max_archive_files=DEFAULT_MAX_ARCHIVE_FILES,
                    max_outbound_kb=DEFAULT_MAX_OUTBOUND_KB,
                )
                data = sc.to_dict()
                collected_snippets.extend(data["outboundPayload"]["snippets"])
                scrub_telemetry_list.append(data["telemetry"])
                t = data["telemetry"]
                emit(
                    "LOCAL_ARCHIVE",
                    "ok",
                    f"Scrubbed {arch['name']}: {t['filesExtracted']} file(s), "
                    f"{t['dmsDiscardedLocally']} DM(s) dropped, {t['piiRedaction']['totalRedactions']} PII redacted",
                    24,
                    "PHASE 1: LOCAL (NO NETWORK)",
                )
            except Exception as exc:
                emit("LOCAL_ARCHIVE", "warn", f"Skipped {arch['name']}: {exc}", 24, "PHASE 1: LOCAL (NO NETWORK)")

        signals = {**harvest["inferredSignals"], **(signal_overrides or {})}
        primary_lens = target_lenses[0]
        primary_signal = signals.get(primary_lens) or harvest["inferredSignals"]["career"]

        graph = onto.build_local_graph(
            lens=primary_lens,
            intended_signal=primary_signal,
            self_name=identity.get("name"),
            identity=identity,
            documents=docs,
            repos=harvest.get("localRepos") or [],
            snippets=collected_snippets,
        )
        attach_local(graph, harvest)
        try:
            from ..integrations.secrets_ext import scan_git_repo_secrets
            me_local = graph.nodes[onto.nid("Person", "self")]
            for ri, repo in enumerate((harvest.get("localRepos") or [])[:4], 1):
                if repo.get("path"):
                    # One prefix per repo, so finding ids (and the panel's row keys) stay unique.
                    for sf in scan_git_repo_secrets(repo["path"], platform=f"Local Git ({repo.get('name', 'repo')})",
                                                    prefix=f"gitsec{ri}"):
                        onto._attach_finding(graph, me_local, sf, phase=onto.PHASE_LOCAL)
        except Exception:
            pass
        facts = annotate_facts(graph, onto.analyze(graph))
        pub_inv = onto.extract_public_inventory(graph)
        emit(
            "LOCAL_GRAPH",
            "ok",
            f"Mapped local footprint ({len(pub_inv['handles'])} handle(s), {len(pub_inv['websites'])} website(s), {len(pub_inv['links'])} public link(s))",
            32,
            "Step 1: Local Read (Offline)",
        )

        consistency_result: Optional[Dict[str, Any]] = None
        if docs["Resume"].strip() and docs["LinkedIn export"].strip():
            consistency_result = scan_consistency(
                docs["Resume"], docs["LinkedIn export"], doc_a_label="Local Resume", doc_b_label="Local LinkedIn Export"
            )
            emit(
                "LOCAL_CONSISTENCY",
                "ok",
                f"Resume vs LinkedIn consistency {consistency_result['consistencyScore']}/100 "
                f"({consistency_result['mismatchCount']} mismatch(es))",
                36,
                "PHASE 1: LOCAL (NO NETWORK)",
            )

        local_findings = onto.graph_to_findings(graph)
        quick_excerpt = (
            onto.scrub_sensitive_text(redactor.redact(docs["Resume"][:6000]))
            if (not collected_snippets and docs["Resume"].strip())
            else ""
        )
        for lens in target_lenses:
            sig = signals.get(lens) or primary_signal
            out = run_optic_analysis(
                lens=lens,
                region=norm_region,
                intended_signal=sig,
                handle_check=None,
                consistency_scan=consistency_result,
                scrubbed_snippets=collected_snippets,
                quick_text=quick_excerpt,
                use_llm=False,
                findings=local_findings,
                graph_facts=facts,
            )
            rep = out["report"]
            rep["phase"] = "local"
            rep["publicFootprint"] = pub_inv
            ro.apply_to_report(rep, ro.build(lens=lens, intended_signal=sig, findings=local_findings, facts=facts,
                                             coverage=None, external_checked=False, accounts=handles_list,
                                             region=norm_region))
            stamp_report(rep, graph)
            save_report(rep)
            local_reports_by_lens[lens] = rep
            local_report_ids[lens] = rep["scanId"]

        phase_states["local"] = {
            "status": "done",
            "detail": f"Checked {len(harvest['hermesMemoryFiles'])} note(s), {len(harvest['localRepos'])} repo(s), {len(harvest['resumes'])} resume(s) offline",
        }
        if job_id:
            update_job(
                job_id,
                local_report_ids=local_report_ids,
                public_footprint=pub_inv,
                ontology_facts=facts,
                ontology_counts=graph.counts(),
                phase_states=phase_states,
            )
        emit(
            "LOCAL_REPORTS",
            "ok",
            f"Saved {len(local_report_ids)} baseline report(s) offline",
            44,
            "Step 2: Local Cleanup",
        )

    seeds = {
        "handles": [{"platform": h["platform"], "handle": h["handle"]} for h in handles_list],
        "websites": identity.get("websites") or [],
        "links": [l["url"] for l in pub_inv.get("links") or []],
    }
    local_res = LocalResult(
        run_id=run_id,
        lens=primary_lens,
        region=norm_region,
        intended_signal=primary_signal,
        graph=graph,
        facts=facts,
        report=local_reports_by_lens[primary_lens],
        findings=local_findings,
        seeds=seeds,
        self_names=self_names,
        trace=trace,
        workspace=ws,
        telemetry=scrub_telemetry_list[0] if scrub_telemetry_list else None,
    )

    # ══════════════════════════════════════════════════════════════════════
    # PHASE 2: PURGE — overwrite working files, clear sensitive buffers, sign receipt
    # ══════════════════════════════════════════════════════════════════════
    phase_states["purge"] = {"status": "running", "detail": "Clearing temporary local copies before going online"}
    receipt: PurgeReceipt = purge_local_workspace(local_res)
    # Also drop all local-scope raw document/snippet references before Phase 3 begins
    docs.clear()
    mem.clear()
    collected_snippets.clear()
    harvest.pop("_resumeText", None)
    harvest.pop("_linkedinText", None)
    harvest.pop("_localSnippets", None)
    quick_excerpt = ""
    consistency_result = None
    receipt_dict = receipt.to_dict()
    phase_states["purge"] = {
        "status": "done" if receipt.verified else "error",
        "detail": (
            f"Verified · Cleared {receipt.buffers_cleared} temp doc(s); "
            f"kept {receipt.handles_preserved} handle(s), {receipt.websites_preserved} site(s), {receipt.links_preserved} link(s)"
        ),
    }
    if job_id:
        update_job(
            job_id,
            progress=52,
            phase="Step 2: Cleanup Verified",
            trace=trace,
            purge_receipt=receipt_dict,
            phase_states=phase_states,
        )

    if not receipt.verified:
        raise PermissionError("Purge receipt verification failed; refusing Phase 3 external lookups.")

    # ══════════════════════════════════════════════════════════════════════
    # PHASE 3: EXTERNAL LOOKUPS + OPTIONAL HOST LLM + QWEN NEURON STEERING
    # ══════════════════════════════════════════════════════════════════════
    reports_by_lens: Dict[str, Dict[str, Any]] = dict(local_reports_by_lens)
    report_ids: Dict[str, str] = dict(local_report_ids)
    coverage: Optional[Dict[str, Any]] = None
    possible_profiles: List[Dict[str, Any]] = []
    network_stats: Dict[str, Any] = {"requests": 0, "cacheHits": 0, "llmUsed": False}

    if probe_public_urls:
        phase_states["external"] = {"status": "running", "detail": "Checking public web profiles & links"}
        emit(
            "EXTERNAL_START",
            "ok",
            f"Cleanup verified — checking public web for {len(seeds['handles'])} handle(s) & {len(seeds['websites'])} website(s)",
            58,
            "Step 3: Public Web Check",
        )
        active_fetcher = fetcher or make_default_fetcher()
        ext_redactor = PiiRedactor(self_names=self_names, self_handles=[h["handle"] for h in seeds["handles"]])
        ctx = Ctx(active_fetcher, ext_redactor)
        clean_emails = [str(e).strip() for e in (emails or ()) if "@" in str(e)]
        plan = SweepPlan(
            handles=seeds["handles"],
            website_url=(seeds["websites"] or [""])[0],
            emails=clean_emails,
            check_breaches=bool(check_breaches),
            candidate_platforms=["hackernews", "reddit", "bluesky"],
            hibp_password=str(hibp_password or ""),
        )
        results, coverage = run_sources(plan, ctx, deadline_s=45.0)
        plan.hibp_password = ""
        hibp_password = None
        known = {(h["platform"], h["handle"].lower()) for h in handles_list} | rejected
        possible_profiles = [pp for pp in (coverage.get("possibleProfiles") or [])
                             if (prof.norm_platform(str(pp.get("platform", ""))), str(pp.get("target", "")).lstrip("@").lower()) not in known]
        network_stats["requests"] = active_fetcher.stats["requests"]
        network_stats["cacheHits"] = active_fetcher.stats["cache_hits"]

        emit(
            "EXTERNAL_LOOKUP",
            "ok",
            f"{coverage['ok']} public source(s) answered, {coverage['notFound']} not found, "
            f"{coverage['unavailable']} unavailable ({coverage['elapsedSeconds']}s)",
            72,
            "Step 3: Reviewing Findings",
        )

        me = next(iter(graph.of_type("Person")))
        ext_snippets: List[Dict[str, Any]] = []
        timestamps_by_platform: Dict[str, List[Any]] = {}
        for res in results:
            if res.status != "ok" or res.meta.get("candidate"):
                continue
            surf_url = str(res.meta.get("url") or (res.snippets[0].get("sourceFile") if res.snippets else "") or "")
            surf_props: Dict[str, Any] = {"kind": "website" if res.name == "Personal website" else "public-profile"}
            if surf_url.startswith(("http://", "https://")):
                surf_props["url"] = surf_url
            surface = graph.node(
                "Surface",
                f"{res.name} {res.target}",
                key=f"{res.name}:{res.target}",
                props=surf_props,
                source=res.name,
                phase=onto.PHASE_EXTERNAL,
            )
            graph.edge(me, "owns", surface, source=res.name, phase=onto.PHASE_EXTERNAL)
            for f in res.findings:
                onto._attach_finding(graph, surface, f, phase=onto.PHASE_EXTERNAL)
                if f.kind == "archive":
                    a = graph.node("Archive", f.title, key=f"arch:{f.id}", phase=onto.PHASE_EXTERNAL, source="wayback")
                    graph.edge(surface, "archived_in", a, source="wayback", phase=onto.PHASE_EXTERNAL)
            ext_snippets += res.snippets
            for d in res.discovered:
                d_props = dict(d)
                if not d_props.get("url"):
                    purl = onto.profile_url_for(d.get("platform", ""), d.get("handle", ""))
                    if purl:
                        d_props["url"] = purl
                tgt = graph.node(
                    "Identity",
                    f"@{d['handle']} ({d['platform']})",
                    key=f"{d['platform']}:{d['handle']}",
                    props=d_props,
                    source="discovered",
                    phase=onto.PHASE_EXTERNAL,
                    confidence=0.6,
                )
                graph.edge(surface, "links_to", tgt, source="discovered", phase=onto.PHASE_EXTERNAL, confidence=0.6)
            if res.meta.get("websiteCandidate"):
                wc = str(res.meta["websiteCandidate"])
                if not wc.startswith(("http://", "https://")):
                    wc = "https://" + wc
                ws_node = graph.node("Surface", wc, key=wc, props={"kind": "website", "url": wc}, source=res.name, phase=onto.PHASE_EXTERNAL)
                graph.edge(me, "owns", ws_node, source=res.name, phase=onto.PHASE_EXTERNAL)
            for u in (res.meta.get("urls") or [])[:6]:
                if isinstance(u, str) and u.startswith(("http://", "https://")):
                    ln = graph.node("Surface", u, key=u, props={"kind": "link", "url": u}, source=res.name, phase=onto.PHASE_EXTERNAL)
                    graph.edge(surface, "links_to", ln, source=res.name, phase=onto.PHASE_EXTERNAL)
            timestamps_by_platform.setdefault(res.name, []).extend(res.timestamps)
            if res.meta.get("profanity", {}).get("ratio", 0) >= 0.15 and res.meta["profanity"]["items"] >= 10:
                pr = res.meta["profanity"]
                f = det.Finding(
                    id=f"tone-{res.name.lower().replace(' ', '')}",
                    kind="tone",
                    severity="low",
                    platform=res.name,
                    title=f"About {int(pr['ratio'] * 100)}% of your recent public {res.name} items contain strong language",
                    why="Frequent profanity is read differently by different reviewers. Some shrug, others hold it against you.",
                    fix="Nothing to delete urgently. If a reviewer you care about is conservative, archive the sharpest old items gradually.",
                    source_url="",
                    verdict="Gradual Review / Archive",
                )
                onto._attach_finding(graph, surface, f, phase=onto.PHASE_EXTERNAL)
        for platform, ts in timestamps_by_platform.items():
            routine = det.infer_routine(ts)
            if routine:
                f = det.routine_finding(routine, platform=platform, source_url="")
                onto._attach_finding(graph, me, f, phase=onto.PHASE_EXTERNAL)

        attach_external(graph, results)
        facts = annotate_facts(graph, onto.analyze(graph))
        pub_inv = onto.extract_public_inventory(graph)
        all_findings = onto.graph_to_findings(graph)

        client = llm_client if llm_client is not None else (_host_llm() if use_llm else None)
        llm_active = bool(use_llm and client is not None)
        snippets_for_llm = (
            onto.for_external_model(graph, self_name=(self_names or [None])[0], include_public_identity=True)
            if llm_active
            else ext_snippets
        )
        if llm_active:
            network_stats["llmUsed"] = True

        reports_by_lens = {}
        report_ids = {}
        for idx, lens in enumerate(target_lenses):
            pct = 76 + int(((idx + 1) / max(1, len(target_lenses))) * 14)
            sig = signals.get(lens) or primary_signal
            out = run_optic_analysis(
                lens=lens,
                region=norm_region,
                intended_signal=sig,
                handle_check=None,
                consistency_scan=None,
                scrubbed_snippets=snippets_for_llm,
                llm_client=client if llm_active else None,
                use_llm=llm_active,
                findings=all_findings,
                coverage=coverage,
                graph_facts=facts,
            )
            rep = out["report"]
            rep["phase"] = "final"
            rep["localScanId"] = local_report_ids.get(lens)
            rep["publicFootprint"] = pub_inv
            rep["coverage"] = {k: v for k, v in coverage.items() if k != "sources"}
            unconfirmed = possible_profiles + [
                {"platform": c["platform"], "target": f"@{c['handle']}", "url": prof.profile_url(c["platform"], c["handle"]) or "",
                 "reason": c.get("reason", "")} for c in candidates]
            ro.apply_to_report(rep, ro.build(lens=lens, intended_signal=sig, findings=all_findings, facts=facts,
                                             coverage=coverage, possible_profiles=unconfirmed, accounts=handles_list,
                                             region=norm_region))
            stamp_report(rep, graph)
            save_report(rep)
            reports_by_lens[lens] = rep
            report_ids[lens] = rep["scanId"]
            emit(
                f"LENS_{lens.upper()}",
                "ok",
                f"Prepared {lens} report ({len(rep.get('evidenceCards') or [])} finding(s))",
                pct,
                f"Step 3: Preparing {lens.capitalize()} View",
            )

        phase_states["external"] = {
            "status": "done",
            "detail": f"{coverage['ok']}/{coverage['attempted']} public source(s) answered"
            + (f" · {len(possible_profiles)} unconfirmed profile(s)" if possible_profiles else ""),
        }

    # ── First impressions from the local steered model (optional, never blocks the report) ──
    steered_result: Optional[Dict[str, Any]] = None
    if use_steering and steer.steering_status().get("available"):
        emit("PERSPECTIVES_START", "ok", f"Writing first impressions for {len(target_lenses)} audience(s) on this device", 91,
             "Step 3: First Impressions")
        try:
            res: Dict[str, Any] = {"ok": False, "error": "no audiences"}
            merged: Dict[str, Any] = {}
            for lk in target_lenses:  # one sheet per audience: a stranger cares about different facts than a recruiter
                r0 = (reports_by_lens.get(lk) or {}).get("readout") or {}
                sheet = steer.fact_sheet(intended_signal=signals.get(lk) or primary_signal, accounts=handles_list,
                                         facts=facts, fixes=r0.get("fixFirst") or [], working=r0.get("working") or [],
                                         lens=lk, connectable=r0.get("connectable") or [], region=norm_region)
                one = steer.audience_reads(sheet, [lk])
                if not one.get("ok"):
                    res = one
                    break
                merged.update(one.get("reads") or {})
                res = {**one, "reads": merged}
            if res.get("ok"):
                steered_result = {"ok": True, "engine": res.get("engine"), "modelId": res.get("modelId"),
                                  "device": res.get("device"), "perspectives": {}}
                for lk, rd in (res.get("reads") or {}).items():
                    rep = reports_by_lens.get(lk) or reports_by_lens.get("shadow" if lk == "privacy" else lk)
                    if rep is None:
                        continue
                    rep["readout"]["audienceRead"] = rd
                    text = rd.get("skeptical") or rd.get("generous") or ""
                    pdata = {"lens": lk, "audience": rd.get("audience"), "text": text,
                             "generous": rd.get("generous"), "skeptical": rd.get("skeptical")}
                    rep["steeredPerspectives"] = {"modelId": res.get("modelId"), "device": res.get("device"), "perspective": pdata}
                    steered_result["perspectives"][lk] = pdata
                    save_report(rep)
                emit("AUDIENCE_PERSPECTIVES", "ok", f"First impressions ready for {len(steered_result['perspectives'])} audience(s)",
                     99, "Complete")
            else:
                emit("AUDIENCE_PERSPECTIVES", "warn", f"First impressions skipped: {res.get('error', 'unavailable')}"[:200], 99, "Complete")
        except Exception as exc:  # noqa: BLE001
            emit("AUDIENCE_PERSPECTIVES", "warn", f"First impressions skipped ({type(exc).__name__}); report is complete", 99, "Complete")

    # ── Remember what was found so the next run needs no input (public identifiers only) ──
    try:
        remember: List[Dict[str, Any]] = []
        for h in handles_list:
            remember.append({"platform": h["platform"], "handle": h["handle"], "status": prof.CONFIRMED,
                             "source": h.get("source", "local"), "reason": h.get("reason", "")})
        for h in candidates:
            remember.append({"platform": h["platform"], "handle": h["handle"], "status": prof.CANDIDATE,
                             "source": h.get("source", "local"), "reason": h.get("reason", "")})
        for pp in possible_profiles:
            remember.append({"platform": prof.norm_platform(str(pp.get("platform", ""))), "handle": str(pp.get("target", "")),
                             "status": prof.CANDIDATE, "source": "same username",
                             "reason": "Same username as one of your accounts. Optic can't tell if it's you."})
        for hh in (pub_inv.get("handles") or []):
            if hh.get("phase") == onto.PHASE_EXTERNAL:
                remember.append({"platform": hh.get("platform", ""), "handle": hh.get("handle", ""), "status": prof.CONFIRMED,
                                 "source": hh.get("source") or "linked", "reason": "Linked from one of your own profiles or your website."})
        for w in identity.get("websites") or []:
            remember.append({"website": w, "source": "local"})
        for w in pub_inv.get("websites") or []:
            remember.append({"website": w, "source": "linked"})
        prof.merge_discovered(remember)
    except Exception:  # noqa: BLE001 - remembering is a convenience, never a reason to fail an audit
        pass

    session_id = new_id("opt")
    save_session({
        "sessionId": session_id,
        "lens": primary_lens,
        "region": norm_region,
        "intendedSignal": primary_signal,
        "age18Affirmed": True,
        "firstPartyConsent": True,
        "createdAt": now_iso(),
        "ontology": graph.to_dict(),
        "ontologyFacts": facts,
        "publicFootprint": pub_inv,
        "coverage": coverage,
        "possibleProfiles": possible_profiles,
        "purgeReceipt": receipt_dict,
        "steeredPerspectives": steered_result,
        "harvestSummary": harvest_summary,
        "executionTrace": trace,
        "reportIds": report_ids,
        "localReportIds": local_report_ids,
        "lastScanId": report_ids.get(primary_lens),
    })

    if job_id:
        update_job(
            job_id,
            status="completed",
            progress=100,
            phase="COMPLETE",
            trace=trace,
            harvest_summary=harvest_summary,
            report_ids=report_ids,
            local_report_ids=local_report_ids,
            purge_receipt=receipt_dict,
            coverage=coverage,
            ontology_facts=facts,
            ontology_counts=graph.counts(),
            public_footprint=pub_inv,
            possible_profiles=possible_profiles,
            steered_perspectives=steered_result,
            phase_states=phase_states,
        )

    return {
        "jobId": job_id,
        "sessionId": session_id,
        "harvestSummary": harvest_summary,
        "publicFootprint": pub_inv,
        "purgeReceipt": receipt_dict,
        "ontologyFacts": facts,
        "ontologyCounts": graph.counts(),
        "coverage": coverage,
        "possibleProfiles": possible_profiles,
        "steeredPerspectives": steered_result,
        "phaseStates": phase_states,
        "reportIds": report_ids,
        "localReportIds": local_report_ids,
        "reportsByLens": reports_by_lens,
        "executionTrace": trace,
        "scrubTelemetry": scrub_telemetry_list,
        "network": network_stats,
    }


def start_zero_input_job(
    *,
    lenses: Optional[List[str]] = None,
    region: str = "global",
    age_18_affirmed: bool = False,
    first_party_consent: bool = False,
    extra_handles: Any = None,
    extra_website: str = "",
    emails: Optional[Iterable[str]] = None,
    check_breaches: bool = False,
    signal_overrides: Optional[Dict[str, str]] = None,
    probe_public_urls: bool = True,
    use_llm: bool = False,
    use_steering: bool = True,
    steering_alpha: float = 1.15,
    steering_skepticism: float = 0.1,
    steering_top_k: int = 96,
    steering_mode: str = "hybrid",
) -> Dict[str, Any]:
    """Launch a three-phase autonomous sweep in a background worker thread and return the job record."""
    if age_18_affirmed is not True or first_party_consent is not True:
        raise ValueError(
            "Optic requires age_18_affirmed=true and first_party_consent=true (strictly 18+ self-audit only)."
        )
    target_lenses = [normalize_lens(l) for l in (lenses or list(VALID_LENSES))]
    norm_region = normalize_region(region)
    job_id = new_id("job")
    job = create_job(job_id, target_lenses, norm_region)

    def _worker() -> None:
        try:
            execute_zero_input_sweep(
                job_id=job_id,
                lenses=target_lenses,
                region=norm_region,
                age_18_affirmed=True,
                first_party_consent=True,
                extra_handles=extra_handles,
                extra_website=extra_website,
                emails=emails,
                check_breaches=check_breaches,
                signal_overrides=signal_overrides,
                probe_public_urls=probe_public_urls,
                use_llm=use_llm,
                use_steering=use_steering,
                steering_alpha=steering_alpha,
                steering_skepticism=steering_skepticism,
                steering_top_k=steering_top_k,
                steering_mode=steering_mode,
            )
        except Exception as exc:
            update_job(job_id, status="failed", phase="ERROR", error=f"{type(exc).__name__}: {exc}")

    thread = threading.Thread(target=_worker, name=f"optic-job-{job_id}", daemon=True)
    thread.start()
    return job


def hydrate_job_reports(job: Dict[str, Any]) -> Dict[str, Any]:
    """Attach full report objects and Markdown dossiers for every completed lens in a job record."""
    reports_by_lens: Dict[str, Any] = {}
    markdown_by_lens: Dict[str, str] = {}
    for lens, scan_id in (job.get("reportIds") or {}).items():
        rep = load_report(scan_id)
        if rep is not None:
            reports_by_lens[lens] = rep
            markdown_by_lens[lens] = render_markdown_dossier(rep)
    return {**job, "reportsByLens": reports_by_lens, "markdownByLens": markdown_by_lens}


def compute_drift_by_lens(jobs: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Compare the latest completed audit against the previous completed audit per lens."""
    completed = [j for j in jobs if j.get("status") == "completed" and (j.get("reportIds") or j.get("localReportIds"))]
    if len(completed) < 2:
        return {}
    cur_job, prev_job = completed[0], completed[1]
    cur_ids = cur_job.get("reportIds") or cur_job.get("localReportIds") or {}
    prev_ids = prev_job.get("reportIds") or prev_job.get("localReportIds") or {}
    out: Dict[str, Dict[str, Any]] = {}
    for lens in VALID_LENSES:
        cid, pid = cur_ids.get(lens), prev_ids.get(lens)
        if not cid or not pid or cid == pid:
            continue
        cur_rep, prev_rep = load_report(cid), load_report(pid)
        if not cur_rep or not prev_rep:
            continue
        c_scores = cur_rep.get("categoryScores") or {}
        p_scores = prev_rep.get("categoryScores") or {}
        deltas = {
            k: int(c_scores.get(k, 0)) - int(p_scores.get(k, 0))
            for k in ("narrativeClarity", "crossSourceConsistency", "policyRiskExposure", "privacyResidueHygiene")
        }
        cur_fixes = {str(f.get("title") or "").strip() for f in (cur_rep.get("readout") or {}).get("fixFirst") or [] if f.get("title")}
        prev_fixes = {str(f.get("title") or "").strip() for f in (prev_rep.get("readout") or {}).get("fixFirst") or [] if f.get("title")}
        out[lens] = {
            "previousJobId": prev_job.get("jobId"),
            "previousCreatedAt": prev_job.get("createdAt"),
            "scoreDeltas": deltas,
            "newFindings": sorted(cur_fixes - prev_fixes)[:6],
            "resolvedFindings": sorted(prev_fixes - cur_fixes)[:6],
        }
    return out


def simulate_what_if(body: Dict[str, Any]) -> Dict[str, Any]:
    """Instant 'What-If' simulator: test a new intended signal, draft bio/README text, and resolved findings."""
    from .store import list_jobs

    lens = normalize_lens(str(body.get("lens") or "career"))
    region = normalize_region(str(body.get("region") or "global"))
    base_scan_id = str(body.get("base_scan_id") or "").strip()
    base_report = load_report(base_scan_id) if base_scan_id else None
    jobs = list_jobs(limit=5)
    latest_job = jobs[0] if jobs else {}
    if base_report is None and latest_job:
        rid = (latest_job.get("reportIds") or latest_job.get("localReportIds") or {}).get(lens)
        if rid:
            base_report = load_report(rid)

    intended_signal = str(body.get("intended_signal") or (base_report or {}).get("intendedSignal") or "").strip()[:240]
    draft_text = str(body.get("draft_text") or "").strip()[:6000]
    resolved_keys = {str(k).strip().lower() for k in (body.get("resolved_keys") or []) if str(k).strip()}

    draft_check = None
    if draft_text:
        from .draft_check import check_draft

        draft_check = check_draft(
            draft_text,
            goal=intended_signal,
            lens=lens,
            facts=dict(latest_job.get("ontologyFacts") or {}),
            readout=(base_report or {}).get("readout") or {},
            resolved=resolved_keys,
        )

    sim_findings: List[det.Finding] = []
    if base_report:
        base_fixes = (base_report.get("readout") or {}).get("fixFirst") or []
        for idx, fx in enumerate(base_fixes):
            fid = str(fx.get("id") or f"sim-{idx}")
            ftitle = str(fx.get("title") or "")
            key_candidates = {fid.lower(), f"hyg-{fid}".lower(), f"ev-{fid}".lower(), ftitle.lower()}
            if key_candidates & resolved_keys:
                continue
            sev = str(fx.get("priority") or "medium").lower()
            if sev not in ("high", "medium", "low"):
                sev = "medium"
            kind = str(
                fx.get("kind")
                or ("secret" if any(w in ftitle.lower() for w in ("key", "token", "credential")) else "tone")
            )
            sim_findings.append(
                det.Finding(
                    id=fid,
                    kind=kind,
                    severity=sev,
                    platform=str(fx.get("platform") or "Footprint"),
                    title=ftitle,
                    why=str(fx.get("why") or ""),
                    fix=str(fx.get("fix") or ""),
                )
            )

    base_facts = dict(latest_job.get("ontologyFacts") or {})
    if draft_text and len(draft_text) >= 30 and (draft_check or {}).get("backed"):
        sup = dict(base_facts.get("signalSupport") or {})
        sup["independentSources"] = max(2, int(sup.get("independentSources") or 0) + 1)
        base_facts["signalSupport"] = sup
    if resolved_keys and base_facts.get("contradictions"):
        if any(w in k for k in resolved_keys for w in ("disagree", "mismatch", "date", "contradict")):
            base_facts["contradictions"] = []

    redacted_draft = PiiRedactor().redact(draft_text) if draft_text else ""
    out = run_optic_analysis(
        lens=lens,
        region=region,
        intended_signal=intended_signal or "A clear, credible professional footprint",
        quick_text=redacted_draft,
        use_llm=False,
        findings=sim_findings,
        graph_facts=base_facts,
    )
    sim_rep = out["report"]
    accounts = ((base_report or {}).get("publicFootprint") or {}).get("handles") or []
    sim_readout = ro.build(
        lens=lens,
        intended_signal=sim_rep["intendedSignal"],
        findings=sim_findings,
        facts=base_facts,
        coverage=(base_report or {}).get("coverage"),
        accounts=accounts,
        region=region,
    )
    ro.apply_to_report(sim_rep, sim_readout)

    sim_audience_read = None
    if bool(body.get("use_steering", True)) and steer.steering_status().get("available"):
        try:
            extra_working = list(sim_readout.get("working") or [])
            if redacted_draft:
                extra_working = [f"Drafted positioning/bio: {redacted_draft[:140]}"] + extra_working
            sheet = steer.fact_sheet(
                intended_signal=sim_rep["intendedSignal"],
                accounts=accounts,
                facts=base_facts,
                fixes=sim_readout.get("fixFirst") or [],
                working=extra_working,
                lens=lens,
                connectable=sim_readout.get("connectable") or [],
                region=region,
            )
            res = steer.audience_reads(sheet, [lens], timeout=60.0)
            if res.get("ok"):
                sim_audience_read = (res.get("reads") or {}).get(lens)
        except Exception:
            sim_audience_read = None

    base_scores = (base_report or {}).get("categoryScores") or {}
    sim_scores = sim_rep.get("categoryScores") or {}
    deltas = {
        k: int(sim_scores.get(k, 0)) - int(base_scores.get(k, int(sim_scores.get(k, 0))))
        for k in ("narrativeClarity", "crossSourceConsistency", "policyRiskExposure", "privacyResidueHygiene")
    }
    return {
        "ok": True,
        "simulatedReport": sim_rep,
        "scoreDeltas": deltas,
        "audienceRead": sim_audience_read,
        "draftCheck": draft_check,
    }

