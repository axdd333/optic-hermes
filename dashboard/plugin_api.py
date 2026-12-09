"""Thin Hermes dashboard mount forwarding directly to Optic's unique backend router."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_PLUGIN_ROOT = Path(__file__).resolve().parent.parent
if str(_PLUGIN_ROOT.parent) not in sys.path:
    sys.path.insert(0, str(_PLUGIN_ROOT.parent))

try:
    from optic.backend.api import router  # type: ignore
except Exception:  # pragma: no cover — fallback when directory name is optic-hermes
    pkg_name = "_optic_backend_mount"
    if pkg_name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            pkg_name,
            str(_PLUGIN_ROOT / "__init__.py"),
            submodule_search_locations=[str(_PLUGIN_ROOT)],
        )
        pkg = importlib.util.module_from_spec(spec)
        pkg.__path__ = [str(_PLUGIN_ROOT)]
        sys.modules[pkg_name] = pkg

    def _load(sub: str, file_path: Path, is_pkg: bool = False):
        full = f"{pkg_name}.{sub}"
        if full not in sys.modules:
            spec = importlib.util.spec_from_file_location(
                full,
                str(file_path),
                submodule_search_locations=[str(file_path.parent)] if is_pkg else None,
            )
            mod = importlib.util.module_from_spec(spec)
            if is_pkg:
                mod.__path__ = [str(file_path.parent)]
            sys.modules[full] = mod
            spec.loader.exec_module(mod)
        return sys.modules[full]

    for name in (
        "lenses",
        "schemas",
        "storage",
        "scrubber",
        "consistency",
        "handles",
        "netutil",
        "detectors",
        "sources",
        "ontology",
        "steering",
        "analyzer",
        "autonomous",
        "harvester",
        "pipeline",
    ):
        _load(name, _PLUGIN_ROOT / f"{name}.py")
    _load("backend", _PLUGIN_ROOT / "backend" / "__init__.py", is_pkg=True)
    _load("backend.store", _PLUGIN_ROOT / "backend" / "store.py")
    _load("backend.runner", _PLUGIN_ROOT / "backend" / "runner.py")
    api_mod = _load("backend.api", _PLUGIN_ROOT / "backend" / "api.py")
    router = api_mod.router
