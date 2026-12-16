"""Optic for Hermes: see how your public footprint reads to a recruiter, investor,
background check or stranger, and what to fix first.

One engine (``backend/runner.py``), four agent tools, one slash command, one CLI:

    optic_audit    run an audit: local read (offline) → cleanup → public check → first impressions
    optic_report   show the latest readout for an audience
    optic_profile  view / confirm / reject your saved accounts and websites
    optic_forget   delete everything Optic has stored

    /optic [career|founder|visa|privacy]          latest readout in chat
    hermes optic [run|report|profile|forget|setup|serve|export-guide]
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any, Dict, List

from . import identity as prof
from . import steering as steer
from .analyzer import render_markdown_dossier
from .backend.runner import execute_zero_input_sweep
from .lenses import EXPORT_GUIDES
from .schemas import COMPLIANCE_NOTICE, normalize_lens
from .storage import list_reports, load_report, wipe_all_data

_PLUGIN_DIR = Path(__file__).resolve().parent
_TOOLSET = "optic"
_ALL_LENSES = ["career", "founder", "visa", "shadow"]


def _ok(payload: Dict[str, Any]) -> str:
    return json.dumps({"ok": True, **payload}, ensure_ascii=False)


def _err(message: str, **extra: Any) -> str:
    return json.dumps({"ok": False, "error": message, **extra}, ensure_ascii=False)


def _lenses(raw: Any, default: List[str]) -> List[str]:
    if not raw:
        return default
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    return [normalize_lens(str(x).strip()) for x in items if str(x).strip()]


def latest_reports() -> Dict[str, Dict[str, Any]]:
    """Newest saved report per audience, preferring final (after the public check) over local-only."""
    best: Dict[str, Dict[str, Any]] = {}
    for summary in list_reports(limit=40):
        lens = summary.get("lens")
        if not lens or lens in best and best[lens].get("phase") == "final":
            continue
        rep = load_report(summary["scanId"])
        if rep and (lens not in best or rep.get("phase") == "final"):
            best[lens] = rep
    return best


def compact(result: Dict[str, Any]) -> Dict[str, Any]:
    """What the agent needs to answer the user, without the raw graph or traces."""
    reads = {}
    for lens, rep in (result.get("reportsByLens") or {}).items():
        r = rep.get("readout") or {}
        reads[lens] = {k: r.get(k) for k in ("audience", "headline", "fixFirst", "working", "connectable", "improve",
                                              "unchecked", "audienceRead", "accountsToList", "knownFor", "remediation")}
    hs = result.get("harvestSummary") or {}
    pr = result.get("purgeReceipt") or {}
    cov = result.get("coverage") or {}
    return {
        "readouts": reads,
        "accountsChecked": hs.get("accounts") or [],
        "isThisYou": [*(hs.get("candidates") or []), *(result.get("possibleProfiles") or [])][:8],
        "localCleanup": {
            "verified": pr.get("verified"),
            "documentsCleared": pr.get("buffersCleared"),
            "keyDestroyed": pr.get("keyDestroyed"),
            "plaintextOnDisk": pr.get("plaintextOnDisk"),
            "eraseMethod": pr.get("eraseMethod"),
        },
        "publicCheck": {k: cov.get(k) for k in ("attempted", "ok", "notFound", "unavailable")} if cov else None,
        "network": result.get("network"),
        "note": COMPLIANCE_NOTICE,
    }


def _format_export_guide(platform: str = "") -> str:
    p = (platform or "").strip().lower()
    p = "x" if p in ("twitter", "x (twitter)") else p
    lines = ["Download your archive so Optic can read your old posts (on this device only):"]
    for key in ([p] if p in EXPORT_GUIDES else list(EXPORT_GUIDES)):
        g = EXPORT_GUIDES[key]
        lines += [f"\n{g['platform']} (ready in {g['estimated_wait']}): {g['deep_link']}"]
        lines += [f"  {i}. {s}" for i, s in enumerate(g["steps"], 1)]
    lines.append("\nSave the ZIP in Downloads; the next `hermes optic run` picks it up.")
    return "\n".join(lines)


def register(ctx) -> None:
    default_region = str(ctx.get_config("default_region", "global") or "global")
    model = str(ctx.get_config("steering_model", "") or "").strip()
    if model:
        steer.DEFAULT_STEERING_MODEL = model

    def _llm():
        try:
            return getattr(ctx, "llm", None)
        except Exception:
            return None

    def run(args: Dict[str, Any]) -> Dict[str, Any]:
        use_llm = bool(args.get("use_llm", False))
        return execute_zero_input_sweep(
            lenses=_lenses(args.get("lenses"), _ALL_LENSES),
            region=args.get("region") or default_region,
            age_18_affirmed=bool(args.get("age_18_affirmed", False)),
            first_party_consent=bool(args.get("first_party_consent", False)),
            extra_handles=args.get("handles"),
            extra_website=str(args.get("website") or ""),
            emails=args.get("emails") or [],
            check_breaches=bool(args.get("check_breaches", False)),
            probe_public_urls=not bool(args.get("offline", False)),
            use_llm=use_llm,
            llm_client=_llm() if use_llm else None,
            use_steering=bool(args.get("first_impressions", True)),
        )

    # ── optic_audit ──────────────────────────────────────────────────────
    def handle_audit(args: Dict[str, Any]) -> str:
        try:
            return _ok(compact(run(args)))
        except ValueError as exc:
            return _err(str(exc), complianceNotice=COMPLIANCE_NOTICE)
        except Exception as exc:  # noqa: BLE001
            return _err(f"Audit failed: {type(exc).__name__}: {exc}")

    ctx.register_tool(
        name="optic_audit",
        toolset=_TOOLSET,
        description=(
            "Audit the user's OWN public footprint and report how it reads to a recruiter, investor, background check "
            "and stranger, with the few things to fix first. Reads local context with no network, clears its working "
            "copies, then checks the user's public accounts on free open sources. Needs no input beyond the two "
            "confirmations; it finds the user's accounts itself."
        ),
        handler=handle_audit,
        schema={
            "name": "optic_audit",
            "description": "Run an Optic footprint audit of the user themselves.",
            "parameters": {
                "type": "object",
                "properties": {
                    "age_18_affirmed": {"type": "boolean", "description": "User confirmed they are 18 or older."},
                    "first_party_consent": {"type": "boolean", "description": "User confirmed they are auditing only themselves."},
                    "lenses": {"type": "array", "items": {"type": "string", "enum": ["career", "founder", "visa", "privacy"]},
                               "description": "Audiences to check. Default: all four."},
                    "handles": {"type": "string", "description": "Optional extra accounts, e.g. 'github:octocat, bluesky:me.bsky.social'."},
                    "website": {"type": "string", "description": "Optional personal website."},
                    "emails": {"type": "array", "items": {"type": "string"},
                               "description": "Only if the user offers them: their own emails, for linked-account checks."},
                    "check_breaches": {"type": "boolean", "description": "Only if the user agrees: check those emails against a public breach index."},
                    "offline": {"type": "boolean", "description": "True = never use the network; local files only."},
                    "use_llm": {"type": "boolean", "description": "Only if the user agrees: let the host model see public handles and a redacted summary."},
                },
                "required": ["age_18_affirmed", "first_party_consent"],
            },
        },
    )

    # ── optic_report ─────────────────────────────────────────────────────
    def handle_report(args: Dict[str, Any]) -> str:
        reps = latest_reports()
        if not reps:
            return _err("No audit yet. Run optic_audit first.")
        lens = normalize_lens(args.get("lens") or "career")
        rep = reps.get(lens) or next(iter(reps.values()))
        return _ok({"lens": rep.get("lens"), "generatedAt": rep.get("generatedAt"), "phase": rep.get("phase"),
                    "markdown": render_markdown_dossier(rep), "available": sorted(reps)})

    ctx.register_tool(
        name="optic_report",
        toolset=_TOOLSET,
        description="Show the user's latest Optic readout for one audience (career, founder, visa, privacy) as markdown.",
        handler=handle_report,
        schema={"name": "optic_report", "description": "Latest Optic readout.",
                "parameters": {"type": "object", "properties": {
                    "lens": {"type": "string", "enum": ["career", "founder", "visa", "privacy"]}}}},
    )

    # ── optic_profile ────────────────────────────────────────────────────
    def handle_profile(args: Dict[str, Any]) -> str:
        action = str(args.get("action") or "show").lower()
        plat, handle = str(args.get("platform") or ""), str(args.get("handle") or "")
        if action in ("confirm", "reject", "add"):
            if not (plat and handle) or prof.decide(plat, handle, mine=action != "reject") is None:
                return _err("Give a platform and a valid handle, e.g. platform='bluesky', handle='me.bsky.social'.")
        elif action == "add_website":
            if not prof.add_website(str(args.get("website") or ""), source="you"):
                return _err("That doesn't look like a website address.")
        elif action == "remove_website":
            prof.remove_website(str(args.get("website") or ""))
        return _ok({"profile": prof.load()})

    ctx.register_tool(
        name="optic_profile",
        toolset=_TOOLSET,
        description=(
            "The user's saved public accounts and websites (no sensitive data). Use 'confirm' or 'reject' when the user "
            "answers whether an account Optic found is theirs; Optic remembers and never checks rejected ones again."
        ),
        handler=handle_profile,
        schema={"name": "optic_profile", "description": "View or edit the user's saved accounts.",
                "parameters": {"type": "object", "properties": {
                    "action": {"type": "string", "enum": ["show", "confirm", "reject", "add", "add_website", "remove_website"]},
                    "platform": {"type": "string"}, "handle": {"type": "string"}, "website": {"type": "string"}}}},
    )

    # ── optic_forget ─────────────────────────────────────────────────────
    def handle_forget(args: Dict[str, Any]) -> str:
        if args.get("confirm") is not True:
            return _err("Ask the user to confirm, then call again with confirm=true. This deletes all Optic reports and the saved profile.")
        return _ok(wipe_all_data())

    ctx.register_tool(
        name="optic_forget",
        toolset=_TOOLSET,
        description="Delete everything Optic has stored: reports, history and the saved profile. Requires confirm=true after asking the user.",
        handler=handle_forget,
        schema={"name": "optic_forget", "description": "Delete all Optic data.",
                "parameters": {"type": "object", "properties": {"confirm": {"type": "boolean"}}, "required": ["confirm"]}},
    )

    # ── /optic ───────────────────────────────────────────────────────────
    def handle_slash(raw_args: str) -> str:
        arg = (raw_args or "").strip().lower()
        if arg in ("help", "?"):
            return "/optic [career|founder|visa|privacy] shows your latest readout. Ask Hermes to “run an Optic audit” to refresh it."
        reps = latest_reports()
        if not reps:
            return "No Optic audit yet. Ask Hermes: “run an Optic audit on me”, or run `hermes optic run` in a terminal."
        lens = normalize_lens(arg) if arg in ("career", "founder", "visa", "privacy", "shadow") else "career"
        return render_markdown_dossier(reps.get(lens) or next(iter(reps.values())))

    ctx.register_command("optic", handle_slash, description="Your latest Optic readout",
                         args_hint="[career|founder|visa|privacy]")

    # ── hermes optic … ───────────────────────────────────────────────────
    def handle_cli(args) -> None:
        action = getattr(args, "optic_action", None) or "run"
        if action == "run":
            if not (args.yes or _confirm_cli()):
                print("Optic is for adults auditing only themselves. Nothing was run.")
                return
            from .cli_scene import with_scene

            res = with_scene("Reading your footprint", lambda: run({
                "age_18_affirmed": True, "first_party_consent": True, "lenses": args.lens or None,
                "handles": args.handles, "website": args.website, "emails": args.email,
                "check_breaches": args.breaches, "offline": args.offline,
                "first_impressions": not args.no_impressions}), enabled=not args.json)
            if args.json:
                print(json.dumps(compact(res), indent=2, ensure_ascii=False))
                return
            for rep in (res.get("reportsByLens") or {}).values():
                print(render_markdown_dossier(rep))
                print("─" * 72)
            pr = res.get("purgeReceipt") or {}
            print(f"Local working copies cleared before going online: {'yes' if pr.get('verified') else 'NO'}."
                  f" Network requests: {(res.get('network') or {}).get('requests', 0)}.")
        elif action == "report":
            reps = latest_reports()
            if not reps:
                print("No audit yet. Run: hermes optic run")
                return
            for lens in (_lenses(args.lens, list(reps)) if args.lens else list(reps)):
                if lens in reps:
                    print(render_markdown_dossier(reps[lens]))
        elif action == "profile":
            verb, target = (args.verb or "show"), (args.target or "")
            if verb in ("yes", "no", "add"):
                hs = prof.parse_handles(target)
                if not hs:
                    print("Use platform:handle, e.g. hermes optic profile yes bluesky:me.bsky.social")
                    return
                for h in hs:
                    prof.decide(h["platform"], h["handle"], mine=verb != "no")
            elif verb == "site":
                print("Saved." if prof.add_website(target) else "That doesn't look like a website.")
            p = prof.load()
            for status, label in ((prof.CONFIRMED, "Yours"), (prof.CANDIDATE, "Is this you?"), (prof.REJECTED, "Not you")):
                rows = [a for a in p["accounts"] if a["status"] == status]
                if rows:
                    print(f"\n{label}:")
                    for a in rows:
                        print(f"  {a['platform']}:{a['handle']}  {a.get('url') or ''}  ({a.get('reason') or a.get('source')})")
            if p["websites"]:
                print("\nWebsites:\n" + "\n".join(f"  {w['url']}" for w in p["websites"]))
            print("\nAnswer with: hermes optic profile yes|no platform:handle")
        elif action == "forget":
            if args.yes or input("Delete all Optic reports and your saved profile? [y/N] ").strip().lower() == "y":
                r = wipe_all_data()
                print(f"Deleted {r['reportsRemoved']} report(s) and your saved profile.")
        elif action == "setup":
            from .cli_scene import run_setup

            run_setup(steer, args.model or None)
        elif action == "serve":
            import uvicorn
            from .backend.api import create_app
            uvicorn.run(create_app(), host=args.host, port=int(args.port))
        elif action == "export-guide":
            print(_format_export_guide(args.platform))

    def setup_cli(parser) -> None:
        sub = parser.add_subparsers(dest="optic_action")
        r = sub.add_parser("run", help="Run an audit (default)")
        r.add_argument("--lens", default="", help="career,founder,visa,privacy (default: all)")
        r.add_argument("--handles", default="", help="Extra accounts, e.g. 'github:me, bluesky:me.bsky.social'")
        r.add_argument("--website", default="")
        r.add_argument("--email", action="append", default=[], help="Your own email, for linked-account checks")
        r.add_argument("--breaches", action="store_true", help="Also check those emails against a public breach index")
        r.add_argument("--offline", action="store_true", help="Local files only; no network")
        r.add_argument("--no-impressions", action="store_true", help="Skip the local model's first impressions")
        r.add_argument("--yes", "-y", action="store_true", help="I'm 18+ and auditing only myself")
        r.add_argument("--json", action="store_true")
        r.set_defaults(func=handle_cli)
        rp = sub.add_parser("report", help="Show the latest readout")
        rp.add_argument("--lens", default="")
        rp.set_defaults(func=handle_cli)
        pf = sub.add_parser("profile", help="Your saved accounts: show | yes|no|add platform:handle | site URL")
        pf.add_argument("verb", nargs="?", default="show")
        pf.add_argument("target", nargs="?", default="")
        pf.set_defaults(func=handle_cli)
        fg = sub.add_parser("forget", help="Delete all Optic data")
        fg.add_argument("--yes", "-y", action="store_true")
        fg.set_defaults(func=handle_cli)
        st = sub.add_parser("setup", help="One-time: install the local first-impressions model")
        st.add_argument("--model", default="")
        st.set_defaults(func=handle_cli)
        sv = sub.add_parser("serve", help="Run the backend for the desktop window")
        sv.add_argument("--host", default="127.0.0.1")
        sv.add_argument("--port", type=int, default=8787)
        sv.set_defaults(func=handle_cli)
        eg = sub.add_parser("export-guide", help="How to download your social media archive")
        eg.add_argument("platform", nargs="?", default="")
        eg.set_defaults(func=handle_cli)
        parser.set_defaults(func=handle_cli)

    ctx.register_cli_command("optic", "Optic: how your public footprint reads, and what to fix first", setup_cli, handle_cli)

    skill_path = _PLUGIN_DIR / "skills" / "optic" / "SKILL.md"
    if skill_path.is_file():
        ctx.register_skill("optic", skill_path, description="Audit the user's own public footprint with Optic.")

    ctx.register_system_prompt_section(
        "optic",
        ("Optic is installed. When the user asks how they come across online, what a recruiter/investor would find, or to "
         "check their footprint: confirm once that they're 18+ and asking about themselves, then call `optic_audit`. "
         "Don't ask for handles first; Optic finds them. Never run it on another person."),
        position="after_memory",
        max_chars=400,
    )


def _confirm_cli() -> bool:
    if not os.isatty(0):
        return False
    ans = input("Optic audits only you, and is for adults. Are you 18+ and checking yourself? [y/N] ")
    return ans.strip().lower() in ("y", "yes")
