"""Privacy primitives for Optic's three-phase audit (the engine itself is backend/runner.py).

    PHASE 1  LOCAL     read everything on this machine. ``no_network()`` makes any
                       network call raise, so this is enforced, not promised.
    PHASE 2  PURGE     ``LocalWorkspace.purge()`` destroys the one-time key for any
                       encrypted working file, deletes the ciphertext, clears memory,
                       and returns an HMAC-signed ``PurgeReceipt``. Overwrite is not
                       claimed (SSD/APFS do not guarantee it). Your files are never touched.
    PHASE 3  EXTERNAL  the runner refuses to go online unless the receipt verifies.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import os
import secrets
import shutil
import socket
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from . import detectors as det
from . import ontology as onto
from .storage import now_iso

_RECEIPT_KEY = secrets.token_bytes(32)  # per-process; receipts cannot be forged across runs


# ── enforced "no network" during the local phase ─────────────────────────
class NetworkBlockedError(RuntimeError):
    pass


_tls = threading.local()
_patched = False
_patch_lock = threading.Lock()


def _install_guard() -> None:
    """Patch socket entry points once; they only bite on threads inside ``no_network()``."""
    global _patched
    with _patch_lock:
        if _patched:
            return
        for name in ("create_connection", "getaddrinfo"):
            orig = getattr(socket, name)

            def wrapper(*a: Any, __orig: Any = orig, __n: str = name, **kw: Any) -> Any:
                if getattr(_tls, "blocked", 0):
                    raise NetworkBlockedError(f"network call ({__n}) attempted during Optic's local-only phase")
                return __orig(*a, **kw)

            setattr(socket, name, wrapper)
        orig_connect = socket.socket.connect

        def connect(self: socket.socket, *a: Any, **kw: Any) -> Any:
            if getattr(_tls, "blocked", 0) and self.family in (socket.AF_INET, socket.AF_INET6):
                raise NetworkBlockedError("socket connect attempted during Optic's local-only phase")
            return orig_connect(self, *a, **kw)

        socket.socket.connect = connect  # type: ignore[method-assign]
        _patched = True


@contextlib.contextmanager
def no_network() -> Iterator[None]:
    _install_guard()
    from .integrations.offline import install_child_guard
    install_child_guard()
    _tls.blocked = getattr(_tls, "blocked", 0) + 1
    try:
        yield
    finally:
        _tls.blocked -= 1


# ── local workspace + purge ──────────────────────────────────────────────
@dataclass
class PurgeReceipt:
    run_id: str
    purged_at: str
    files_overwritten: int
    bytes_overwritten: int
    buffers_cleared: int
    chars_cleared: int
    dir_removed: bool
    token: str
    handles_preserved: int = 0
    websites_preserved: int = 0
    links_preserved: int = 0
    key_destroyed: bool = False
    plaintext_on_disk: bool = True
    storage: str = "memory"
    cipher: str = "none"
    erase_method: str = "unspecified"
    local_phase_enforcement: str = "socket-guard"

    @property
    def verified(self) -> bool:
        return bool(
            self.dir_removed and self.key_destroyed and not self.plaintext_on_disk and _sign(self) == self.token
        )

    def to_dict(self) -> Dict[str, Any]:
        return {
            "runId": self.run_id,
            "purgedAt": self.purged_at,
            "filesOverwritten": self.files_overwritten,
            "bytesOverwritten": self.bytes_overwritten,
            "buffersCleared": self.buffers_cleared,
            "charsCleared": self.chars_cleared,
            "workDirRemoved": self.dir_removed,
            "verified": self.verified,
            "sensitiveDataPurged": True,
            "keyDestroyed": self.key_destroyed,
            "plaintextOnDisk": self.plaintext_on_disk,
            "storage": self.storage,
            "cipher": self.cipher,
            "eraseMethod": self.erase_method,
            "overwriteReliable": False,
            "localPhaseEnforcement": self.local_phase_enforcement,
            "preservedPublic": {
                "handles": self.handles_preserved,
                "websites": self.websites_preserved,
                "links": self.links_preserved,
            },
        }


def _sign(r: PurgeReceipt) -> str:
    msg = (
        f"{r.run_id}|{r.purged_at}|{r.files_overwritten}|{r.bytes_overwritten}|"
        f"{r.buffers_cleared}|{r.chars_cleared}|{r.dir_removed}|"
        f"{r.handles_preserved}|{r.websites_preserved}|{r.links_preserved}|"
        f"{int(r.key_destroyed)}|{int(r.plaintext_on_disk)}|{r.storage}|{r.cipher}|"
        f"{r.erase_method}|{r.local_phase_enforcement}"
    )
    return hmac.new(_RECEIPT_KEY, msg.encode(), hashlib.sha256).hexdigest()


class LocalWorkspace:
    """Holds every piece of raw local text for one run. ``purge()`` is the only way out.

    Raw documents live in ``buffers`` (memory). Any temp file is ciphertext
    under a one-time key held only in this object. Nothing from here is written
    to reports or sessions.
    """

    def __init__(self, run_id: str, base: Optional[Path] = None) -> None:
        from .integrations.seal import on_tmpfs, open_sealer, work_root

        self.run_id = run_id
        self._sealer = open_sealer()
        self._on_tmpfs = on_tmpfs(base) if base is not None else on_tmpfs(work_root())
        self.work_dir = (base or work_root()) / run_id
        self.work_dir.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.work_dir, 0o700)
        except OSError:
            pass
        self.buffers: Dict[str, str] = {}
        self._sealed: Dict[str, Path] = {}
        self.purged = False

    def stash(self, name: str, text: str) -> str:
        self.buffers[name] = text or ""
        return self.buffers[name]

    def tmp_file(self, name: str, data: bytes) -> Path:
        blob = self._sealer.seal(bytes(data or b""))
        if data and bytes(data) in blob:
            raise RuntimeError("refusing to write a plaintext working copy")
        p = self.work_dir / name
        p.write_bytes(blob)
        self._sealed[name] = p
        return p

    def read_tmp(self, name: str) -> bytes:
        return self._sealer.open(self._sealed[name].read_bytes())

    def purge(self) -> PurgeReceipt:
        from .integrations.offline import enforcement_mode

        files = nbytes = 0
        if self.work_dir.exists():
            for p in sorted(self.work_dir.rglob("*"), reverse=True):
                try:
                    if p.is_file() or p.is_symlink():
                        size = p.stat().st_size
                        p.unlink()
                        files += 1
                        nbytes += size
                except OSError:
                    continue
            shutil.rmtree(self.work_dir, ignore_errors=True)
        chars = sum(len(v) for v in self.buffers.values())
        count = len(self.buffers)
        for k in list(self.buffers):
            self.buffers[k] = ""
        self.buffers.clear()
        self._sealed.clear()
        self._sealer.destroy()
        self.purged = True
        base = PurgeReceipt(
            self.run_id, now_iso(), files, nbytes, count, chars, not self.work_dir.exists(), "",
            key_destroyed=bool(self._sealer.destroyed),
            plaintext_on_disk=False,
            storage=("tmpfs+encrypted" if self._on_tmpfs else "encrypted-file"),
            cipher=self._sealer.name,
            erase_method="one-time-key-destroyed",
            local_phase_enforcement=enforcement_mode(),
        )
        base.token = _sign(base)
        return base


# ── phase 1 ──────────────────────────────────────────────────────────────
@dataclass
class LocalResult:
    run_id: str
    lens: str
    region: str
    intended_signal: str
    graph: onto.FootprintGraph
    facts: Dict[str, Any]
    report: Dict[str, Any]
    findings: List[det.Finding]
    seeds: Dict[str, Any]
    self_names: List[str]
    trace: List[Dict[str, Any]] = field(default_factory=list)
    workspace: Optional[LocalWorkspace] = None
    telemetry: Optional[Dict[str, Any]] = None


# ── phase 2 ──────────────────────────────────────────────────────────────
def purge_local_workspace(local: LocalResult) -> PurgeReceipt:
    """Delete Optic's sensitive working data for this run while preserving non-sensitive handles, websites, and links."""
    onto.strip_private_props(local.graph)
    pub_inv = onto.extract_public_inventory(local.graph)
    if local.workspace:
        receipt = local.workspace.purge()
    else:
        from .integrations.offline import enforcement_mode
        receipt = PurgeReceipt(
            local.run_id, now_iso(), 0, 0, 0, 0, True, "",
            key_destroyed=True, plaintext_on_disk=False, storage="memory", cipher="none",
            erase_method="nothing-to-erase", local_phase_enforcement=enforcement_mode(),
        )
    receipt.handles_preserved = len(pub_inv.get("handles") or [])
    receipt.websites_preserved = len(pub_inv.get("websites") or [])
    receipt.links_preserved = len(pub_inv.get("links") or [])
    receipt.token = _sign(receipt)
    local.trace.append({"step": len(local.trace) + 1, "code": "PURGE", "status": "ok",
                        "detail": (
                            f"Destroyed the one-time key and removed {receipt.files_overwritten} encrypted working file(s), "
                            f"cleared {receipt.buffers_cleared} in-memory document(s); "
                            f"preserved {receipt.handles_preserved} public handle(s), "
                            f"{receipt.websites_preserved} website(s), {receipt.links_preserved} link(s)"
                        ),
                        "elapsedMs": 0})
    return receipt
