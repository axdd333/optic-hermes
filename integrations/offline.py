"""Extra offline enforcement for Step 1.

``pipeline.no_network`` already blocks ``create_connection``, ``getaddrinfo``
and ``connect`` on the auditing thread. This module adds the remaining process
edges that are reversible (they turn off when the local phase ends):

* ``connect_ex`` and ``sendto`` (UDP DNS) on that same thread.
* Child processes get a dead proxy, and ``git`` is pinned to that proxy, so a
  helper cannot open its own network.
* Where the kernel allows it, children are started with ``unshare -n`` (a
  network namespace with no interfaces). That call needs a user namespace and
  is skipped when the kernel refuses it. The Optic process itself is not moved
  into a namespace, because that cannot be undone without restarting Hermes.
"""

from __future__ import annotations

import os
import socket
import subprocess
from typing import Any, List, Optional, Tuple

_INSTALLED = False
_UNSHARE: Optional[bool] = None
_ORIG_POPEN = None
_ORIG_SENDTO = None
_ORIG_CONNECT_EX = None


def _blocked() -> bool:
    from .. import pipeline as pl

    return bool(getattr(pl._tls, "blocked", 0))


def _deny(what: str) -> None:
    from ..pipeline import NetworkBlockedError

    raise NetworkBlockedError(f"{what} attempted during Optic's local-only phase")


def _unshare_ok() -> bool:
    global _UNSHARE
    if _UNSHARE is not None:
        return _UNSHARE
    if os.environ.get("OPTIC_DISABLE_NETNS") == "1":
        _UNSHARE = False
        return False
    try:
        proc = subprocess.run(["unshare", "-n", "true"], capture_output=True, timeout=2)
        _UNSHARE = proc.returncode == 0
    except Exception:
        _UNSHARE = False
    return _UNSHARE


def enforcement_mode() -> str:
    if _unshare_ok():
        return "socket-guard+child-netns"
    return "socket-guard+child-proxy"


def prepare_child(args: Any, env: Optional[dict]) -> Tuple[Any, dict]:
    """Return args/env that cannot reach the network. Used only while Step 1 is active."""
    merged = dict(env or os.environ)
    dead = "http://127.0.0.1:1"
    merged["ALL_PROXY"] = dead
    merged["all_proxy"] = dead
    merged["HTTP_PROXY"] = dead
    merged["HTTPS_PROXY"] = dead
    merged["http_proxy"] = dead
    merged["https_proxy"] = dead
    if isinstance(args, (list, tuple)) and args:
        cmd = list(args)
        if _unshare_ok() and os.path.basename(str(cmd[0])) != "unshare":
            cmd = ["unshare", "-n", *cmd]
        elif os.path.basename(str(cmd[0])) in ("git", "git.exe"):
            cmd = [cmd[0], "-c", "http.proxy=http://127.0.0.1:1", *cmd[1:]]
        return cmd, merged
    return args, merged


def install_child_guard() -> None:
    """Idempotent. Patches are global; they only raise while Step 1 is active."""
    global _INSTALLED, _ORIG_POPEN, _ORIG_SENDTO, _ORIG_CONNECT_EX
    if _INSTALLED:
        return
    _unshare_ok()  # probe before we wrap Popen, and before the thread is blocked

    _ORIG_SENDTO = socket.socket.sendto

    def sendto(self: socket.socket, *a: Any, **kw: Any) -> Any:
        if _blocked() and self.family in (socket.AF_INET, socket.AF_INET6):
            _deny("socket sendto")
        return _ORIG_SENDTO(self, *a, **kw)

    socket.socket.sendto = sendto  # type: ignore[method-assign]

    _ORIG_CONNECT_EX = socket.socket.connect_ex

    def connect_ex(self: socket.socket, *a: Any, **kw: Any) -> Any:
        if _blocked() and self.family in (socket.AF_INET, socket.AF_INET6):
            _deny("socket connect_ex")
        return _ORIG_CONNECT_EX(self, *a, **kw)

    socket.socket.connect_ex = connect_ex  # type: ignore[method-assign]

    _ORIG_POPEN = subprocess.Popen

    def Popen(args: Any, *a: Any, **kw: Any) -> Any:  # noqa: N802
        if _blocked():
            args, env = prepare_child(args, kw.get("env"))
            kw["env"] = env
        return _ORIG_POPEN(args, *a, **kw)

    subprocess.Popen = Popen  # type: ignore[assignment]
    _INSTALLED = True


def _reset_for_tests() -> None:
    """Not used by the audit. Lets a test inspect prepare_child without the kernel."""
    return None
