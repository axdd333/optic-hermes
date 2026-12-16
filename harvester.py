"""Hermes-Scope Zero-Input Local Harvester for Optic.

Reads allowed local context within the same scope as Hermes Agent — strictly
read-only, strictly first-party, and hard-blocked from secrets/credentials/DMs:

1. Hermes Agent memory & user profile (`$HERMES_HOME/memories/USER.md`,
   `MEMORY.md`, `SOUL.md`) -> infers real name, handles, projects, goals,
   and per-lens intended signals with zero manual typing.
2. Non-secret developer identity (`git config`, `~/.config/gh/hosts.yml`
   username ONLY — never tokens, local git repo remotes + README excerpts).
3. Allowed local documents (`resume*`, `cv*`, `bio*`, `linkedin*` in `.txt`,
   `.md`, `.docx`, `.pdf`) and official social export `.zip` archives across
   Hermes-scoped directories.
"""

from __future__ import annotations

import os
import re
import subprocess
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from . import identity as _prof
from .scrubber import PiiRedactor

# Hard-blocked paths & filenames — NEVER read under any circumstances.
_FORBIDDEN_DIR_NAMES = frozenset({
    ".ssh", ".aws", ".gnupg", ".gpg", ".kube", ".docker", ".npm", ".pypirc",
    "node_modules", ".git", ".venv", "venv", "__pycache__", ".next", "dist",
    "build", "target", ".cache", "Library", "Keychains", "Cookies",
})
_FORBIDDEN_FILE_PATTERNS = (
    ".env", "auth.json", "credentials", "secret", "token", "id_rsa", "id_ed25519",
    ".pem", ".key", ".p12", ".kdbx", "password", "cookie", "wallet", "seed",
)

_ARCHIVE_HINTS = ("twitter", "x-archive", "instagram", "facebook", "linkedin", "reddit", "takeout")
_RESUME_TOKENS = frozenset({"resume", "cv", "curriculum", "bio", "biography", "about"})
_RESUME_PHRASES = ("curriculum_vitae", "curriculum-vitae", "about_me", "about-me")
_LINKEDIN_HINTS = ("linkedin", "li_profile", "li-profile")


def _looks_like_resume(stem: str) -> bool:
    low = (stem or "").lower()
    if any(p in low for p in _RESUME_PHRASES):
        return True
    tokens = set(re.split(r"[^a-z0-9]+", low))
    return bool(tokens & _RESUME_TOKENS)

_URL_HANDLE_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("GitHub", re.compile(r"github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?)", re.I)),
    ("X", re.compile(r"(?:twitter\.com|x\.com)/([A-Za-z0-9_]{2,20})", re.I)),
    ("LinkedIn", re.compile(r"linkedin\.com/in/([A-Za-z0-9_-]{2,60})", re.I)),
    ("Reddit", re.compile(r"reddit\.com/(?:u|user)/([A-Za-z0-9_-]{2,30})", re.I)),
    ("Instagram", re.compile(r"instagram\.com/([A-Za-z0-9_.]{2,30})", re.I)),
    ("YouTube", re.compile(r"youtube\.com/@([A-Za-z0-9_.-]{2,40})", re.I)),
    ("Medium", re.compile(r"medium\.com/@([A-Za-z0-9_.-]{2,40})", re.I)),
    ("Substack", re.compile(r"([A-Za-z0-9_-]{2,40})\.substack\.com", re.I)),
    ("Bluesky", re.compile(r"bsky\.app/profile/([A-Za-z0-9_.-]{2,60})", re.I)),
)

_IGNORED_URL_SLUGS = frozenset({
    "home", "explore", "search", "settings", "login", "signup", "about", "privacy",
    "terms", "help", "intent", "share", "status", "i", "topics", "features", "orgs",
    "nousresearch", "optic", "anthropics", "openai", "google", "vercel", "nextjs",
})

_WEBSITE_RE = re.compile(r"https?://([A-Za-z0-9.-]+\.[A-Za-z]{2,})(?:/[^\s)\"'>]*)?", re.I)
_SKIP_DOMAINS = (
    "github.com", "githubusercontent.com", "twitter.com", "x.com", "linkedin.com", "reddit.com",
    "instagram.com", "facebook.com", "youtube.com", "youtu.be", "medium.com", "substack.com",
    "bsky.app", "mastodon.social", "hachyderm.io", "threads.net", "tiktok.com", "pinterest.com",
    "snapchat.com", "whatsapp.com", "telegram.org", "t.me", "discord.com", "discord.gg", "slack.com",
    "localhost", "127.0.0.1", "example.com", "google.com", "apple.com", "microsoft.com", "amazon.com",
    "amazonaws.com", "azure.com", "cloudflare.com", "vercel.com", "netlify.com", "heroku.com",
    "w3.org", "schemas.openxmlformats.org", "nousresearch.com", "img.shields.io", "ietf.org",
    "jstor.org", "arxiv.org", "doi.org", "wikipedia.org", "wikimedia.org", "mozilla.org",
    "stackoverflow.com", "stackexchange.com", "news.ycombinator.com", "ycombinator.com",
    "npmjs.com", "pypi.org", "huggingface.co", "openai.com", "anthropic.com", "claude.ai",
    "notion.so", "figma.com", "zoom.us", "stripe.com", "react95.io", "readthedocs.io",
    "docs.python.org", "archive.org", "gravatar.com", "xposedornot.com", "rdap.org",
    "nytimes.com", "bbc.com", "reuters.com", "techcrunch.com", "bloomberg.com", "wsj.com",
    "forbes.com", "producthunt.com", "crunchbase.com", "glassdoor.com", "indeed.com",
    "angel.co", "wellfound.com", "bit.ly", "t.co", "tinyurl.com", "goo.gl", "linktr.ee",
)


def _get_hermes_home_path() -> Path:
    env_home = os.environ.get("HERMES_HOME")
    if env_home:
        return Path(env_home).expanduser()
    try:
        from hermes_constants import get_hermes_home
        return Path(get_hermes_home())
    except Exception:
        return Path.home() / ".hermes"


def default_allowed_roots() -> List[Dict[str, Any]]:
    """Return the default Hermes-scoped directories Optic is allowed to inspect."""
    home = Path.home()
    hermes_home = _get_hermes_home_path()
    candidates = [
        ("Hermes Memory & Profile", hermes_home / "memories", "memory"),
        ("Antigravity Scratch Workspace", home / ".gemini" / "antigravity" / "scratch", "workspace"),
        ("Projects", home / "Projects", "workspace"),
        ("Developer", home / "Developer", "workspace"),
        ("Code", home / "code", "workspace"),
        ("Workspace", home / "workspace", "workspace"),
        ("Documents", home / "Documents", "docs"),
        ("Desktop", home / "Desktop", "docs"),
        ("Downloads", home / "Downloads", "downloads"),
    ]
    roots: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for label, path, kind in candidates:
        try:
            if not path.is_dir():
                continue
            resolved = str(path.resolve())
        except OSError:
            continue
        if resolved in seen:
            continue
        seen.add(resolved)
        roots.append({"label": label, "path": resolved, "kind": kind, "enabled": True})
    return roots


def _is_forbidden_file(path: Path) -> bool:
    low = path.name.lower()
    if any(p in low for p in _FORBIDDEN_FILE_PATTERNS):
        return True
    for part in path.parts:
        if part in _FORBIDDEN_DIR_NAMES:
            return True
    return False


def _read_docx_text(path: Path) -> str:
    try:
        from .integrations.documents import extract_docx_text
        text = extract_docx_text(path)
        if text.strip():
            return text[:15000]
    except Exception:
        pass
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "word/document.xml" not in zf.namelist():
                return ""
            xml_bytes = zf.read("word/document.xml")
        root = ET.fromstring(xml_bytes)
        texts = [el.text for el in root.iter() if el.text and el.tag.endswith("}t")]
        return " ".join(texts)[:15000]
    except Exception:
        return ""


def _read_pdf_text(path: Path) -> str:
    """Best-effort local PDF text extraction (pdfplumber/pypdf/pymupdf if available, else raw text fallback)."""
    try:
        from .integrations.documents import extract_pdf_text
        text = extract_pdf_text(path)
        if text.strip():
            return text[:15000]
    except Exception:
        pass
    for mod_name in ("pypdf", "PyPDF2"):
        try:
            mod = __import__(mod_name)
            reader = mod.PdfReader(str(path))
            chunks = []
            for page in reader.pages[:8]:
                t = page.extract_text() or ""
                if t.strip():
                    chunks.append(t.strip())
            if chunks:
                return "\n\n".join(chunks)[:15000]
        except Exception:
            pass
    try:
        import fitz  # type: ignore
        doc = fitz.open(str(path))
        chunks = [page.get_text("text") for page in list(doc)[:8]]
        doc.close()
        text = "\n\n".join(c.strip() for c in chunks if c.strip())
        if text:
            return text[:15000]
    except Exception:
        pass
    # Pure-stdlib fallback: extract readable ASCII strings inside PDF text parentheses
    try:
        raw = path.read_bytes()[:2_000_000].decode("latin-1", errors="ignore")
        pieces = re.findall(r"\(([A-Za-z0-9 ,.;:/@+#&'\"_-]{4,140})\)", raw)
        joined = " ".join(pieces)
        return re.sub(r"\s+", " ", joined).strip()[:8000]
    except Exception:
        return ""


def read_allowed_document(path: Path) -> str:
    if _is_forbidden_file(path):
        return ""
    ext = path.suffix.lower()
    try:
        if path.stat().st_size > 15 * 1024 * 1024:
            return ""
        if ext in (".txt", ".md", ".markdown", ".rst", ".csv"):
            return path.read_text(encoding="utf-8", errors="replace")[:15000]
        if ext == ".docx":
            return _read_docx_text(path)
        if ext == ".pdf":
            return _read_pdf_text(path)
    except OSError:
        return ""
    return ""


def _extract_handles_from_text(text: str) -> List[Dict[str, str]]:
    found: List[Dict[str, str]] = []
    seen: Set[Tuple[str, str]] = set()
    for plat, pat in _URL_HANDLE_PATTERNS:
        for m in pat.finditer(text or ""):
            slug = m.group(1).strip().rstrip(".,;:/")
            if not slug or slug.lower() in _IGNORED_URL_SLUGS or len(slug) < 2:
                continue
            key = (plat.lower(), slug.lower())
            if key not in seen:
                seen.add(key)
                found.append({"platform": plat, "handle": slug, "status": "active"})
    return found


def _extract_personal_websites(text: str) -> List[str]:
    urls: List[str] = []
    seen: Set[str] = set()
    for m in _WEBSITE_RE.finditer(text or ""):
        domain = m.group(1).lower()
        if any(domain == d or domain.endswith("." + d) for d in _SKIP_DOMAINS):
            continue
        url = f"https://{domain}"
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls[:5]


def _harvest_git_and_gh() -> Dict[str, Any]:
    name = ""
    email = ""
    gh_user = ""
    try:
        name = subprocess.check_output(
            ["git", "config", "--global", "user.name"], text=True, timeout=2, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        pass
    try:
        email = subprocess.check_output(
            ["git", "config", "--global", "user.email"], text=True, timeout=2, stderr=subprocess.DEVNULL
        ).strip()
    except Exception:
        pass

    # Read ONLY the username line from ~/.config/gh/hosts.yml — NEVER oauth_token
    gh_hosts = Path.home() / ".config" / "gh" / "hosts.yml"
    try:
        if gh_hosts.is_file():
            for line in gh_hosts.read_text(encoding="utf-8", errors="ignore").splitlines():
                m = re.match(r"^\s*user:\s*([A-Za-z0-9_-]+)\s*$", line)
                if m:
                    gh_user = m.group(1)
                    break
    except OSError:
        pass

    inferred_handle = gh_user
    if not inferred_handle and email:
        m = re.match(r"^(?:\d+\+)?([A-Za-z0-9_-]+)@users\.noreply\.github\.com$", email, re.I)
        if m:
            inferred_handle = m.group(1)
        elif "@" in email:
            local = email.split("@", 1)[0]
            if re.fullmatch(r"[A-Za-z0-9_.-]{2,30}", local):
                inferred_handle = local

    return {
        "name": name or None,
        "emailDomain": email.split("@", 1)[1] if "@" in email else None,
        "ghUser": gh_user or None,
        "inferredHandle": inferred_handle or None,
        "inferredFromNoreply": bool(gh_user) or bool(re.search(r"@users\.noreply\.github\.com$", email, re.I)),
        "_email": email,
    }


def _harvest_hermes_memory() -> Dict[str, Any]:
    """Read Hermes Agent's own USER.md / MEMORY.md / SOUL.md (non-secret identity context)."""
    hermes_home = _get_hermes_home_path()
    mem_dir = hermes_home / "memories"
    files_read: List[str] = []
    combined_chunks: List[str] = []
    own_handles: List[Dict[str, str]] = []
    other_handles: List[Dict[str, str]] = []

    for candidate in (mem_dir / "USER.md", mem_dir / "MEMORY.md", hermes_home / "SOUL.md"):
        try:
            if candidate.is_file() and candidate.stat().st_size > 0:
                txt = candidate.read_text(encoding="utf-8", errors="replace").strip()
                if txt:
                    files_read.append(str(candidate))
                    combined_chunks.append(txt[:5000])
                    # USER.md describes you; MEMORY.md / SOUL.md can mention other people.
                    (own_handles if candidate.name == "USER.md" else other_handles).extend(_prof.handles_from_text(txt[:5000]))
        except OSError:
            continue

    combined = "\n\n".join(combined_chunks)
    return {
        "filesRead": files_read,
        "rawText": combined,
        "handlesFound": own_handles,
        "otherHandles": other_handles,
        "websitesFound": _extract_personal_websites(combined),
        "name": _prof.name_from_text(combined),
    }


def _harvest_workspace_repos(
    roots: List[Dict[str, Any]],
    *,
    user_email: str = "",
    known_handles: Iterable[str] = (),
) -> Dict[str, Any]:
    """Inspect top-level git repos in allowed workspace roots for real shipped proof.

    Only records a repo's GitHub owner as a first-party handle if it matches a known
    self handle or the user authored commits in that repo (prevents accidentally
    picking up third-party cloned repositories).
    """
    repos: List[Dict[str, Any]] = []
    handles: List[Dict[str, str]] = []
    seen_handles: Set[Tuple[str, str]] = set()
    known_lower = {h.strip().lower() for h in known_handles if h and h.strip()}
    user_email_low = (user_email or "").strip().lower()
    owner_counts: Dict[str, int] = {}

    for r in roots:
        if not r.get("enabled") or r.get("kind") != "workspace":
            continue
        root_path = Path(r["path"])
        try:
            children = sorted(root_path.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            continue
        for child in children[:30]:
            try:
                if not child.is_dir() or child.name.startswith("."):
                    continue
                git_cfg = child / ".git" / "config"
                if not git_cfg.is_file():
                    continue
                cfg_text = git_cfg.read_text(encoding="utf-8", errors="ignore")
                remote_m = re.search(
                    r"url\s*=\s*(?:https?://github\.com/|git@github\.com:)([A-Za-z0-9_-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?\s*$",
                    cfg_text,
                    flags=re.M | re.I,
                )
                owner = remote_m.group(1) if remote_m else None
                repo_name = remote_m.group(2) if remote_m else child.name
                is_self_owner = bool(owner and owner.lower() in known_lower)
                authored = _authored_share(child, user_email_low) if (owner and user_email_low) else 0.0
                if owner and not is_self_owner and authored >= 0.5:
                    is_self_owner = True  # you wrote most of the commits in a repo you own on GitHub
                if owner and owner.lower() not in _IGNORED_URL_SLUGS:
                    owner_counts[owner] = owner_counts.get(owner, 0) + 1
                if owner and is_self_owner and owner.lower() not in _IGNORED_URL_SLUGS:
                    key = ("github", owner.lower())
                    if key not in seen_handles:
                        seen_handles.add(key)
                        handles.append({"platform": "github", "handle": owner, "status": "confirmed",
                                        "source": "local repos",
                                        "reason": f"You own and wrote commits in {repo_name} on this machine."})

                readme_excerpt = ""
                for rn in ("README.md", "readme.md"):
                    rp = child / rn
                    if rp.is_file():
                        txt = rp.read_text(encoding="utf-8", errors="ignore")
                        # Strip HTML/markdown badges to get clean description lines
                        lines = [
                            ln.strip("# >-`*")
                            for ln in txt.splitlines()
                            if ln.strip() and not ln.strip().startswith(("<", "![", "[![", "---", "```"))
                        ]
                        readme_excerpt = " ".join(lines[:3])[:220]
                        break

                repos.append({
                    "name": repo_name,
                    "owner": owner,
                    "path": str(child),
                    "summary": readme_excerpt,
                })
                if len(repos) >= 12:
                    break
            except OSError:
                continue
    # An owner behind several of your local clones is probably you, but it could be your employer:
    # offer it for confirmation instead of assuming.
    for owner, n in sorted(owner_counts.items(), key=lambda kv: -kv[1]):
        if n >= 2 and ("github", owner.lower()) not in seen_handles:
            handles.append({"platform": "github", "handle": owner, "status": "candidate", "source": "local repos",
                            "reason": f"Owns {n} of the repos cloned on this machine."})
            seen_handles.add(("github", owner.lower()))
    return {"repos": repos, "handlesFound": handles}


def _authored_share(repo: Path, email: str) -> float:
    """Share of the last 40 commits in a local repo authored with your git email (read-only, offline)."""
    try:
        out = subprocess.check_output(["git", "-C", str(repo), "log", "-n", "40", "--format=%ae"],
                                      text=True, timeout=3, stderr=subprocess.DEVNULL)
    except Exception:
        return 0.0
    lines = [l.strip().lower() for l in out.splitlines() if l.strip()]
    return (sum(1 for l in lines if l == email) / len(lines)) if lines else 0.0


def _harvest_allowed_documents(roots: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Find first-party resumes, LinkedIn exports, and social archives across allowed roots."""
    resumes: List[Dict[str, Any]] = []
    linkedin_docs: List[Dict[str, Any]] = []
    archives: List[Dict[str, Any]] = []
    seen_paths: Set[str] = set()

    for r in roots:
        if not r.get("enabled") or r.get("kind") not in ("docs", "downloads", "workspace"):
            continue
        root_path = Path(r["path"])
        try:
            entries = sorted(root_path.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            continue
        for p in entries[:150]:
            try:
                if not p.is_file() or _is_forbidden_file(p):
                    continue
                resolved = str(p.resolve())
                if resolved in seen_paths:
                    continue
                low = p.name.lower()
                ext = p.suffix.lower()

                if ext == ".zip" and any(h in low for h in _ARCHIVE_HINTS):
                    seen_paths.add(resolved)
                    archives.append({
                        "name": p.name,
                        "path": resolved,
                        "sizeMb": round(p.stat().st_size / (1024 * 1024), 2),
                    })
                elif ext in (".txt", ".md", ".pdf", ".docx"):
                    if any(h in low for h in _LINKEDIN_HINTS):
                        text = read_allowed_document(p)
                        if len(text.strip()) >= 40:
                            seen_paths.add(resolved)
                            linkedin_docs.append({
                                "name": p.name,
                                "path": resolved,
                                "chars": len(text),
                                "text": text,
                            })
                    elif _looks_like_resume(p.stem):
                        text = read_allowed_document(p)
                        if len(text.strip()) >= 40:
                            seen_paths.add(resolved)
                            resumes.append({
                                "name": p.name,
                                "path": resolved,
                                "chars": len(text),
                                "text": text,
                            })
            except OSError:
                continue

    return {
        "resumes": resumes[:5],
        "linkedinDocs": linkedin_docs[:5],
        "archives": archives[:8],
    }


_TOPIC_WORDS = (
    ("Rust", r"\brust\b"), ("Go", r"\bgolang\b"), ("Python", r"\bpython\b"), ("TypeScript", r"\btypescript\b|\bnext\.js\b|\breact\b"),
    ("distributed systems", r"\bdistributed\b|\bconsensus\b|\braft\b|\bkubernetes\b"),
    ("AI agents", r"\bagents?\b|\bagentic\b|\bllms?\b"), ("machine learning", r"\bmachine learning\b|\bpytorch\b|\bdeep learning\b"),
    ("security and privacy", r"\bsecurity\b|\bprivacy\b|\bcryptograph\w*"), ("data engineering", r"\betl\b|\bspark\b|\bdata pipelines?\b"),
    ("trading systems", r"\btrading\b|\bbacktest\w*|\bquant\b"), ("design", r"\bfigma\b|\bui design\b|\bdesign systems?\b"),
)
_GOAL_RX = re.compile(
    r"\b(?:looking for|seeking|targeting|aiming for|applying (?:for|to)|want(?:ing)? (?:to be seen as|to come across as)|goal(?: is)?:?)\s+"
    r"(?:a |an |the )?([^.\n;]{4,90})", re.I)
_FOUNDER_RX = re.compile(r"\b(?:founder|co-?founder|my startup|founding|raising (?:a )?(?:pre-?seed|seed))\b", re.I)
_STUDENT_RX = re.compile(r"\b(?:i'?m a student|i am a student|current(?:ly)? (?:a )?student|undergrad(?:uate)? student|grad(?:uate)? student|on (?:an )?f-?1|stem opt)\b", re.I)


def _goal_phrase(text: str) -> Optional[str]:
    m = _GOAL_RX.search(text or "")
    if not m:
        return None
    g = re.sub(r"\s+(?:in|by|for|at|starting)\s+(?:19|20)\d\d.*$", "", m.group(1).strip(), flags=re.I)
    g = re.sub(r"\s+(?:in|by)\s+(?:the )?(?:next|this|coming)\b.*$", "", g, flags=re.I)
    return g.strip(" ,:-") or None


def _topics(text: str) -> List[str]:
    low = (text or "").lower()
    return [label for label, rx in _TOPIC_WORDS if re.search(rx, low)]


def infer_intended_signals(
    *,
    name: Optional[str],
    memory_text: str,
    resume_text: str,
    repos: List[Dict[str, Any]],
) -> Dict[str, str]:
    """A plain one-line "how I want to come across" per lens, from your own words where possible.

    Priority: a goal you wrote down yourself ("looking for a staff distributed-systems role"),
    then what your local repos actually show, then a neutral default.
    """
    goal = _goal_phrase(memory_text) or _goal_phrase(resume_text)
    repo_text = " ".join(f"{r.get('name', '')} {r.get('summary', '')}" for r in repos[:8])
    shown = _topics(repo_text)
    said = _topics(f"{memory_text} {resume_text}")
    topics = list(dict.fromkeys(shown + said))[:2]
    topic_str = " and ".join(topics) if topics else "the work I ship"

    if goal:
        career = f"A strong fit for a {goal}, with shipped work to back it up."
    else:
        career = f"A builder with real, shipped work in {topic_str}."
    if _FOUNDER_RX.search(f"{memory_text} {resume_text}"):
        founder = f"A focused founder who ships in {topic_str} and tells one clear story."
    else:
        founder = f"A credible builder who ships in {topic_str}."
    if _STUDENT_RX.search(memory_text or ""):
        visa = "A student whose school, work dates and public accounts all line up."
    else:
        visa = "Someone whose work history, dates and public accounts all line up."
    shadow = "Someone whose personal life stays separate from their public work."
    return {"career": career[:280], "founder": founder[:280], "visa": visa[:280], "shadow": shadow[:280]}


def harvest_hermes_scope(extra_roots: Optional[List[str]] = None) -> Dict[str, Any]:
    """Run a complete read-only harvest across Hermes Agent's allowed local scope."""
    roots = default_allowed_roots()
    existing = {r["path"] for r in roots}
    for raw in extra_roots or []:
        try:
            p = Path(str(raw)).expanduser().resolve()
            if p.is_dir() and str(p) not in existing:
                roots.append({"label": p.name, "path": str(p), "kind": "workspace", "enabled": True})
                existing.add(str(p))
        except OSError:
            continue

    git_info = _harvest_git_and_gh()
    memory_info = _harvest_hermes_memory()
    doc_info = _harvest_allowed_documents(roots)
    resume_text = doc_info["resumes"][0]["text"] if doc_info["resumes"] else ""
    linkedin_text = doc_info["linkedinDocs"][0]["text"] if doc_info["linkedinDocs"] else ""

    # Every account carries a status: confirmed (unambiguous) or candidate (ask the user).
    handles: List[Dict[str, Any]] = []
    seen: Dict[Tuple[str, str], Dict[str, Any]] = {}

    def _add(plat: str, h: str, status: str, source: str, reason: str) -> None:
        p = _prof.norm_platform(plat)
        hc = _prof.norm_handle(p, h)
        if not hc or hc.lower() in _IGNORED_URL_SLUGS:
            return
        key = (p, hc.lower())
        cur = seen.get(key)
        if cur is None:
            cur = {"platform": p, "handle": hc, "status": status, "source": source, "reason": reason}
            seen[key] = cur
            handles.append(cur)
        elif cur["status"] == "candidate" and status == "confirmed":
            cur.update(status=status, source=source, reason=reason)

    if git_info.get("ghUser"):
        _add("github", git_info["ghUser"], "confirmed", "gh login", "You're signed in to the GitHub CLI as this user.")
    elif git_info.get("inferredHandle"):
        if git_info.get("inferredFromNoreply"):
            _add("github", git_info["inferredHandle"], "confirmed", "git config", "Your git email is this GitHub account's no-reply address.")
        else:
            _add("github", git_info["inferredHandle"], "candidate", "git config", "Guessed from the start of your git email address.")
    for item in memory_info["handlesFound"]:
        _add(item["platform"], item["handle"], "confirmed", "Hermes profile", "Written in your Hermes USER.md.")
    for item in memory_info.get("otherHandles") or []:
        _add(item["platform"], item["handle"], "candidate", "Hermes memory", "Mentioned in your Hermes memory; could be someone else.")
    for item in _prof.handles_from_text(resume_text + "\n" + linkedin_text):
        _add(item["platform"], item["handle"], "confirmed", "resume", "Listed on your resume or LinkedIn export.")

    known = [h["handle"] for h in handles if h["status"] == "confirmed"]
    repo_info = _harvest_workspace_repos(roots, user_email=git_info.get("_email") or "", known_handles=known)
    for item in repo_info["handlesFound"]:
        _add(item["platform"], item["handle"], item.get("status", "candidate"), item.get("source", "local repos"), item.get("reason", ""))

    websites = list(dict.fromkeys(
        memory_info["websitesFound"] + _extract_personal_websites(resume_text + "\n" + linkedin_text)
    ))[:5]
    if not git_info.get("name") and memory_info.get("name"):
        git_info["name"] = memory_info["name"]

    self_names = [n for n in (git_info.get("name"),) if n and len(n) >= 2]
    inferred_signals = infer_intended_signals(
        name=git_info.get("name"),
        memory_text=memory_info["rawText"],
        resume_text=resume_text,
        repos=repo_info["repos"],
    )

    # Redact local memory/workspace snippets so nothing unredacted leaks
    redactor = PiiRedactor(self_names=self_names, self_handles=[h["handle"] for h in handles if h["status"] == "confirmed"])
    local_context_snippets: List[Dict[str, Any]] = []
    if memory_info["rawText"]:
        local_context_snippets.append({
            "id": "hermes-memory-ctx",
            "platform": "Hermes Memory (Local)",
            "sourceFile": ", ".join(Path(f).name for f in memory_info["filesRead"]),
            "date": None,
            "text": redactor.redact(memory_info["rawText"][:1200]),
            "triageScore": 70,
            "culturalHint": False,
            "piiPresentOriginally": False,
        })
    for idx, repo in enumerate(repo_info["repos"][:6], start=1):
        if repo.get("summary"):
            local_context_snippets.append({
                "id": f"local-repo-{idx}",
                "platform": "Local Git Workspace",
                "sourceFile": repo["name"],
                "date": None,
                "text": redactor.redact(f"Local repo '{repo['name']}': {repo['summary']}"),
                "triageScore": 65,
                "culturalHint": False,
                "piiPresentOriginally": False,
            })

    return {
        "allowedRoots": roots,
        "identity": {
            "name": git_info.get("name"),
            "emailDomain": git_info.get("emailDomain"),
            "primaryHandle": next((h["handle"] for h in handles if h["status"] == "confirmed"), None),
            "handles": [h for h in handles if h["status"] == "confirmed"],
            "candidateHandles": [h for h in handles if h["status"] == "candidate"],
            "websites": websites,
        },
        "hermesMemoryFiles": memory_info["filesRead"],
        "localRepos": repo_info["repos"],
        "resumes": [{"name": r["name"], "path": r["path"], "chars": r["chars"]} for r in doc_info["resumes"]],
        "linkedinDocs": [{"name": d["name"], "path": d["path"], "chars": d["chars"]} for d in doc_info["linkedinDocs"]],
        "archives": doc_info["archives"],
        "inferredSignals": inferred_signals,
        "_resumeText": resume_text,
        "_linkedinText": linkedin_text,
        "_localSnippets": local_context_snippets,
        "piiRedactionStats": redactor.stats(),
    }
