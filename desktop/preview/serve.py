"""Preview the Optic desktop panel in a browser, wired to the real Optic backend.

    /usr/bin/python3 desktop/preview/serve.py [--port 8796]

Serves the panel at http://127.0.0.1:<port>/ and the real API at /api/plugins/optic on the
same origin, so there is no fake persona and no CORS. The bundle is rebuilt with esbuild
whenever desktop/plugin.js or the preview files change.

This reads your real local files and writes to your real Optic data folder, exactly like
Optic inside Hermes. Needs fastapi + uvicorn, and esbuild + react + react-dom from a
node_modules folder (set OPTIC_PREVIEW_NODE_MODULES, or it looks in ./node_modules).
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import subprocess
import sys
import threading
from pathlib import Path

HERE = Path(__file__).resolve().parent
DESKTOP = HERE.parent
PLUGIN_DIR = DESKTOP.parent
OUT = HERE / ".build" / "bundle.js"
WATCH = [DESKTOP / "plugin.js", HERE / "main.js", HERE / "sdk-shim.js"]


def _node_modules() -> Path:
    env = os.environ.get("OPTIC_PREVIEW_NODE_MODULES")
    candidates = [Path(env)] if env else []
    candidates += [PLUGIN_DIR / "node_modules", HERE / "node_modules"]
    for c in candidates:
        if (c / "esbuild").is_dir() and (c / "react-dom").is_dir():
            return c
    sys.exit("esbuild and react-dom not found. Set OPTIC_PREVIEW_NODE_MODULES to a node_modules folder that has them.")


_lock = threading.Lock()
_built_at = 0.0
_build_error = ""


def build(force: bool = False) -> str:
    """Rebuild if a source changed. Returns an error message, or '' on success."""
    global _built_at, _build_error
    with _lock:
        newest = max(p.stat().st_mtime for p in WATCH)
        if not force and OUT.exists() and newest <= _built_at:
            return _build_error
        nm = _node_modules()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(nm / "esbuild" / "bin" / "esbuild"),
            str(HERE / "main.js"),
            "--bundle",
            "--format=esm",
            "--jsx=automatic",
            "--define:process.env.NODE_ENV=\"development\"",
            f"--alias:@hermes/plugin-sdk={HERE / 'sdk-shim.js'}",
            f"--outfile={OUT}",
            "--log-level=warning",
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "NODE_PATH": str(nm)})
        _built_at = newest
        _build_error = "" if res.returncode == 0 else (res.stderr or res.stdout or "esbuild failed").strip()
        if _build_error:
            print(_build_error, file=sys.stderr)
        return _build_error


def _load_backend():
    name = "optic_preview_pkg"
    spec = importlib.util.spec_from_file_location(
        name, str(PLUGIN_DIR / "__init__.py"), submodule_search_locations=[str(PLUGIN_DIR)]
    )
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    from importlib import import_module

    return import_module(f"{name}.backend.api")


def make_app():
    from fastapi.responses import FileResponse, PlainTextResponse, Response

    api = _load_backend()
    app = api.create_app()

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(HERE / "index.html", headers={"Cache-Control": "no-store"})

    @app.get("/bundle.js", include_in_schema=False)
    def bundle():
        err = build()
        if err:
            msg = "Optic preview build failed:\n\n" + err
            js = f"document.body.innerHTML = '<pre style=\"color:#f88;padding:16px;white-space:pre-wrap\"></pre>';" \
                 f"document.querySelector('pre').textContent = {msg!r};"
            return Response(js, media_type="text/javascript", headers={"Cache-Control": "no-store"})
        return FileResponse(OUT, media_type="text/javascript", headers={"Cache-Control": "no-store"})

    @app.get("/__build", include_in_schema=False)
    def build_status():
        return PlainTextResponse(build() or "ok")

    return app


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8796)
    ap.add_argument("--build-only", action="store_true", help="build the bundle and exit")
    args = ap.parse_args()
    err = build(force=True)
    if args.build_only:
        sys.exit(1 if err else 0)
    import uvicorn

    print(f"Optic preview (real backend): http://{args.host}:{args.port}/")
    uvicorn.run(make_app(), host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
