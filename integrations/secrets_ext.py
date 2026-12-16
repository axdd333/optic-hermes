"""Extra secret patterns: vendored gitleaks rules, plus Yelp detect-secrets when installed.

Returns (label, raw value) pairs. Callers mask the value before it reaches a
report. detect-secrets is limited to known credential plugins so its high-entropy
heuristic does not flag ordinary prose.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import List, Pattern, Tuple

_RULES = Path(__file__).resolve().parent.parent / "third_party" / "gitleaks" / "rules.json"

_DETECT_PLUGINS = (
    "AWSKeyDetector",
    "GitHubTokenDetector",
    "PrivateKeyDetector",
    "SlackDetector",
    "StripeDetector",
    "JwtTokenDetector",
    "NpmDetector",
    "BasicAuthDetector",
)


@lru_cache(maxsize=1)
def extra_regexes() -> Tuple[Tuple[str, Pattern[str]], ...]:
    try:
        data = json.loads(_RULES.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ()
    out: List[Tuple[str, Pattern[str]]] = []
    for rule in data.get("rules") or []:
        title = str(rule.get("title") or rule.get("id") or "credential")
        try:
            out.append((title, re.compile(rule["regex"])))
        except re.error:
            continue
    return tuple(out)


def library_hits(text: str) -> List[Tuple[str, str]]:
    """Yelp detect-secrets, if the package imports. Raw values are cleared on the hit objects."""
    try:
        from detect_secrets.core.scan import scan_line
        from detect_secrets.settings import transient_settings
    except Exception:
        return []
    cfg = {"plugins_used": [{"name": name} for name in _DETECT_PLUGINS]}
    found: List[Tuple[str, str]] = []
    try:
        with transient_settings(cfg):
            for line in (text or "").splitlines() or [""]:
                for hit in scan_line(line):
                    val = getattr(hit, "secret_value", None) or ""
                    if val:
                        found.append((str(getattr(hit, "type", None) or "credential"), val))
                    try:
                        hit.secret_value = None
                    except Exception:
                        pass
    except Exception:
        return found
    return found


def scan_git_repo_secrets(repo_path: str, *, platform: str = "Local Git Repo", prefix: str = "gitsec",
                          timeout_s: float = 10.0):
    """Scan local git commit history offline with the `gitleaks` CLI (MIT) when installed."""
    import shutil
    import subprocess
    from .. import detectors as det

    rp = Path(repo_path)
    gitleaks_bin = shutil.which("gitleaks")
    if not rp.is_dir() or not gitleaks_bin:
        return []
    findings = []
    seen = set()
    repo_name = rp.name
    try:
        proc = subprocess.run(
            [gitleaks_bin, "detect", "--source", str(rp), "--no-banner", "--redact",
             "--report-format", "json", "--report-path", "-", "--exit-code", "0"],
            capture_output=True, text=True, timeout=timeout_s, check=False,
        )
        raw_out = (proc.stdout or "").strip()
        if raw_out.startswith("["):
            for item in json.loads(raw_out)[:15]:
                rule = str(item.get("Description") or item.get("RuleID") or "Secret")
                fpath = str(item.get("File") or "")
                commit = str(item.get("Commit") or "")[:8]
                key = (rule, fpath, commit)
                if key in seen:
                    continue
                seen.add(key)
                loc = f"{repo_name}/{fpath}" + (f" (commit {commit})" if commit else "")
                findings.append(det.Finding(
                    id=f"{prefix}-{len(findings) + 1}",
                    kind="secret",
                    severity="high",
                    platform=platform,
                    title=f"{rule} found in git history of {repo_name}",
                    why="Credentials committed to git history stay recoverable even after deleting the file.",
                    fix="Revoke and rotate the credential first, then scrub git history (e.g. git filter-repo) before pushing.",
                    excerpt=f"[REDACTED] in {loc[:120]}",
                    source_url=loc,
                    verdict="Gradual Review / Archive",
                ))
    except Exception:
        return []
    return findings

