"""Resume and export text plus file metadata.

pdfplumber, pypdf and python-docx are used when they import. A small stdlib
fallback covers the PDF Info dictionary and DOCX core.xml so metadata findings
still run without those packages. Author emails are masked by the caller.
"""

from __future__ import annotations

import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

from .. import detectors as det

_AUTHOR_RX = re.compile(r"/Author\s*\(([^)]{0,200})\)")
_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def extract_pdf_text(path: Path) -> str:
    try:
        import pdfplumber

        with pdfplumber.open(str(path)) as pdf:
            chunks = [(page.extract_text() or "").strip() for page in pdf.pages[:8]]
        text = "\n\n".join(c for c in chunks if c)
        if text.strip():
            return text[:15000]
    except Exception:
        pass
    try:
        import pypdf

        reader = pypdf.PdfReader(str(path))
        chunks = []
        for page in reader.pages[:8]:
            t = page.extract_text() or ""
            if t.strip():
                chunks.append(t.strip())
        if chunks:
            return "\n\n".join(chunks)[:15000]
    except Exception:
        pass
    return ""


def extract_docx_text(path: Path) -> str:
    try:
        import docx

        document = docx.Document(str(path))
        text = "\n".join(p.text for p in document.paragraphs if p.text)
        if text.strip():
            return text[:15000]
    except Exception:
        pass
    return ""


def read_metadata(path: Path) -> Dict[str, str]:
    """Author / creator / created. Values may contain an email; callers mask before storing."""
    ext = path.suffix.lower()
    meta: Dict[str, str] = {}
    try:
        if ext == ".pdf":
            meta.update(_pdf_meta(path))
        elif ext == ".docx":
            meta.update(_docx_meta(path))
    except Exception:
        return {}
    return {k: v for k, v in meta.items() if v}


def _pdf_meta(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    try:
        import pypdf

        reader = pypdf.PdfReader(str(path))
        info = reader.metadata
        if info is not None:
            for key, attr in (("author", "author"), ("creator", "creator"), ("producer", "producer")):
                val = getattr(info, attr, None)
                if val:
                    out[key] = str(val)[:200]
            if out:
                return out
    except Exception:
        pass
    try:
        raw = path.read_bytes()[:400_000].decode("latin-1", errors="ignore")
    except OSError:
        return out
    m = _AUTHOR_RX.search(raw)
    if m:
        out["author"] = m.group(1)[:200]
    return out


def _docx_meta(path: Path) -> Dict[str, str]:
    out: Dict[str, str] = {}
    try:
        import docx

        core = docx.Document(str(path)).core_properties
        if core.author:
            out["author"] = str(core.author)[:200]
        if core.last_modified_by:
            out["last_modified_by"] = str(core.last_modified_by)[:200]
        return out
    except Exception:
        pass
    try:
        with zipfile.ZipFile(path) as zf:
            if "docProps/core.xml" not in zf.namelist():
                return out
            root = ET.fromstring(zf.read("docProps/core.xml"))
    except Exception:
        return out
    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag in ("creator", "lastModifiedBy") and el.text:
            out["author" if tag == "creator" else "last_modified_by"] = el.text[:200]
    return out


def metadata_findings(harvest: Dict[str, Any]) -> List[det.Finding]:
    findings: List[det.Finding] = []
    groups = (
        ("resumes", "Resume"),
        ("linkedinDocs", "LinkedIn export"),
    )
    for key, label in groups:
        for doc in (harvest.get(key) or [])[:4]:
            path = Path(str(doc.get("path") or ""))
            if not path.is_file():
                continue
            meta = read_metadata(path)
            author = meta.get("author") or meta.get("last_modified_by") or ""
            emails = _EMAIL_RX.findall(author)
            if not emails:
                continue
            masked = ", ".join(det.email_mask(e) for e in emails[:2])
            findings.append(det.Finding(
                id=f"docmeta-{label[:3].lower()}-{len(findings) + 1}",
                kind="email_exposure",
                severity="medium",
                platform=label,
                title=f"The {label.lower()} file's metadata still contains an email address",
                why="PDF and Word files keep an author field even when the page itself looks clean. "
                    "That address is readable by anyone you send the file to.",
                fix="Clear the author field (Word: File → Info → Check for Issues; PDF: your editor's metadata panel) "
                    "and use a copy that does not name your inbox.",
                excerpt=masked,
                source_url=path.name,
            ))
    return findings
