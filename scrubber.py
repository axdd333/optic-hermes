"""Stage-3 Zero-Knowledge Local Archive Parser & PII Scrubber.

Runs 100% locally on the user's machine with zero external network calls:
- Enforces hard safety caps (default 500 MB archive / 5,000 files / 150 KB outbound).
- Discards private DMs, chat logs, and raw media (video/audio/images) locally.
- Parses Instagram JSON, X/Twitter ``tweets.js`` / ``profile.js``, LinkedIn CSVs,
  Reddit CSVs, and plain JSON/CSV/TXT/MD exports.
- Redacts PII into deterministic reversible tokens (``[SELF]``, ``[SELF_HANDLE]``,
  ``[PERSON_N]``, ``[EMAIL_N]``, ``[PHONE_N]``, ``[ID_N]``, ``[URL_TOKEN]``).
- Pre-filters obvious low-signal benign noise while preserving risk/positioning
  candidates and emitting an "Inspect Outbound Payload" preview + telemetry.
"""

from __future__ import annotations

import csv
import io
import json
import os
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

DEFAULT_MAX_ARCHIVE_MB = 500
DEFAULT_MAX_ARCHIVE_FILES = 5000
DEFAULT_MAX_OUTBOUND_KB = 150

# Private/DM path segments dropped unconditionally before reading content.
_DM_PATH_PATTERNS = (
    "messages/inbox",
    "messages/archived_threads",
    "messages/filtered_threads",
    "messages/message_requests",
    "direct-messages",
    "direct_messages",
    "dm_history",
    "chat_history",
    "private_messages",
    "/messages.csv",
    "\\messages.csv",
    "messages.csv",
)

# Binary / media extensions skipped locally (never read or uploaded).
_MEDIA_EXTENSIONS = frozenset({
    ".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v", ".3gp",
    ".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus", ".flac",
    ".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".tiff", ".svg",
    ".pdf", ".zip", ".gz", ".tar", ".7z", ".exe", ".bin", ".db", ".sqlite",
})

_TEXT_EXTENSIONS = frozenset({".json", ".js", ".csv", ".txt", ".md", ".html", ".htm"})

# PII patterns
_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(
    r"(?<!\w)(?:\+?\d{1,3}[\s.-]?)?(?:\(?\d{3}\)?[\s.-]?\d{3}[\s.-]?\d{4}|\d{5}[\s.-]?\d{5})(?!\w)"
)
_SSN_RE = re.compile(r"\b\d{3}-\d{2}-\d{4}\b")
_AADHAAR_RE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_COORDS_RE = re.compile(r"\b-?\d{1,2}\.\d{4,},\s*-?\d{1,3}\.\d{4,}\b")
_HANDLE_RE = re.compile(r"(?<![A-Za-z0-9_])@([A-Za-z0-9_]{2,30})\b")
_IPV4_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")

# Signal / risk keywords used for deterministic local triage when archives are large.
_SIGNAL_KEYWORDS = (
    "hiring", "fired", "quit", "resign", "boss", "manager", "company", "employer", "nda",
    "confidential", "salary", "visa", "h1b", "h-1b", "f1", "f-1", "ds-160", "ds160",
    "opt", "cpt", "uscis", "embassy", "consulate", "immigration", "founder", "co-founder",
    "startup", "raised", "investor", "pivot", "launched", "shipped", "built", "engineer",
    "arrest", "lawsuit", "sue", "hate", "scam", "fraud", "crypto", "leak", "secret",
    "address", "phone", "email", "passport", "license", "hate my job", "worst company",
    "freelance", "side hustle", "under the table", "unauthorized", "bio", "resume",
)

# Cultural banter markers so triage notes benign slang instead of dropping context blindly.
_CULTURAL_MARKERS = (
    "ipl", "csk", "rcb", "mi", "kohli", "dhoni", "bhai", "yaar", "bro", "hostel",
    "bollywood", "meme", "jk", "lol", "lmao", "/s", "sarcasm", "shitpost", "kidding",
)


class PiiRedactor:
    """Deterministic, reversible local PII scrubber.

    Replaces self identifiers with ``[SELF]`` / ``[SELF_HANDLE]`` and third-party
    identifiers with stable numbered placeholders (``[PERSON_1]``, ``[EMAIL_1]``, ...).
    The reverse map stays strictly in local memory and is never included in outbound payloads.
    """

    def __init__(self, self_names: Iterable[str] = (), self_handles: Iterable[str] = ()) -> None:
        self._self_names = [n.strip() for n in self_names if n and len(n.strip()) >= 2]
        self._self_handles = {
            h.strip().lstrip("@").lower() for h in self_handles if h and h.strip().lstrip("@")
        }
        self._token_maps: Dict[str, Dict[str, str]] = {
            "PERSON": {},
            "EMAIL": {},
            "PHONE": {},
            "ID": {},
            "LOCATION": {},
            "IP": {},
        }
        self.redactions_count = 0

    def _get_token(self, category: str, value: str) -> str:
        key = value.strip().lower()
        bucket = self._token_maps[category]
        if key not in bucket:
            bucket[key] = f"[{category}_{len(bucket) + 1}]"
        self.redactions_count += 1
        return bucket[key]

    def redact(self, text: str) -> str:
        if not text:
            return ""
        out = text

        # 1. Explicit self names (longest first so full names replace before first names)
        for name in sorted(self._self_names, key=len, reverse=True):
            pattern = re.compile(r"\b" + re.escape(name) + r"\b", re.IGNORECASE)
            new_out, n = pattern.subn("[SELF]", out)
            if n:
                self.redactions_count += n
                out = new_out

        # 2. Emails
        out = _EMAIL_RE.sub(lambda m: self._get_token("EMAIL", m.group(0)), out)

        # 3. High-sensitivity government IDs (SSN, Aadhaar, PAN)
        out = _SSN_RE.sub(lambda m: self._get_token("ID", m.group(0)), out)
        out = _AADHAAR_RE.sub(lambda m: self._get_token("ID", m.group(0)), out)
        out = _PAN_RE.sub(lambda m: self._get_token("ID", m.group(0)), out)

        # 4. GPS coordinates & IPv4 addresses
        out = _COORDS_RE.sub(lambda m: self._get_token("LOCATION", m.group(0)), out)
        out = _IPV4_RE.sub(lambda m: self._get_token("IP", m.group(0)), out)

        # 5. Phone numbers
        out = _PHONE_RE.sub(lambda m: self._get_token("PHONE", m.group(0)), out)

        # 6. @handles -> [SELF_HANDLE] or [PERSON_N]
        def _replace_handle(match: re.Match[str]) -> str:
            raw_handle = match.group(1)
            if raw_handle.lower() in self._self_handles:
                self.redactions_count += 1
                return "[SELF_HANDLE]"
            return self._get_token("PERSON", "@" + raw_handle)

        out = _HANDLE_RE.sub(_replace_handle, out)

        # 7. Optional Microsoft Presidio (MIT) pass when installed
        try:
            from . import adapters as _adapters

            presidio_out = _adapters.presidio_redact(out)
            if presidio_out is not None and presidio_out != out:
                self.redactions_count += 1
                out = presidio_out
        except Exception:
            pass
        return out

    def stats(self) -> Dict[str, int]:
        return {
            "totalRedactions": self.redactions_count,
            "uniqueEmails": len(self._token_maps["EMAIL"]),
            "uniquePhones": len(self._token_maps["PHONE"]),
            "uniqueThirdPartyHandles": len(self._token_maps["PERSON"]),
            "uniqueSensitiveIds": len(self._token_maps["ID"]),
            "uniqueLocations": len(self._token_maps["LOCATION"]),
            "uniqueIps": len(self._token_maps["IP"]),
        }


@dataclass
class ScrubbedSnippet:
    id: str
    platform: str
    source_file: str
    date: Optional[str]
    text: str
    triage_score: int
    cultural_hint: bool = False
    pii_present_originally: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "platform": self.platform,
            "sourceFile": self.source_file,
            "date": self.date,
            "text": self.text,
            "triageScore": self.triage_score,
            "culturalHint": self.cultural_hint,
            "piiPresentOriginally": self.pii_present_originally,
        }


@dataclass
class ScrubResult:
    telemetry: Dict[str, Any]
    outbound_payload: Dict[str, Any]
    warnings: List[str] = field(default_factory=list)
    exif_findings: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "telemetry": self.telemetry,
            "outboundPayload": self.outbound_payload,
            "warnings": self.warnings,
            "exifFindings": self.exif_findings,
        }


def _is_dm_path(rel_path: str) -> bool:
    low = rel_path.lower().replace("\\", "/")
    return any(p in low for p in _DM_PATH_PATTERNS)


def _detect_platform(rel_path: str, content_hint: str = "") -> str:
    low = rel_path.lower().replace("\\", "/")
    if "tweets.js" in low or "window.ytd." in content_hint[:120].lower() or "twitter" in low:
        return "X (Twitter)"
    if "instagram" in low or "content/posts_" in low or "comments/post_comments" in low:
        return "Instagram"
    if any(k in low for k in ("positions.csv", "shares.csv", "profile.csv", "linkedin")):
        return "LinkedIn"
    if any(k in low for k in ("comments.csv", "posts.csv", "reddit")):
        return "Reddit"
    if "facebook" in low:
        return "Facebook"
    return "Local Document"


def _strip_twitter_js_prefix(text: str) -> str:
    """Convert X/Twitter ``window.YTD.tweets.part0 = [...]`` into valid JSON."""
    idx = text.find("=")
    if idx != -1 and text[:idx].strip().startswith("window.YTD"):
        return text[idx + 1 :].strip().rstrip(";")
    return text


def _extract_items_from_json(raw_text: str, rel_path: str) -> List[Tuple[Optional[str], str]]:
    cleaned = _strip_twitter_js_prefix(raw_text)
    try:
        data = json.loads(cleaned)
    except Exception:
        return []

    items: List[Tuple[Optional[str], str]] = []

    def _walk(node: Any, depth: int = 0) -> None:
        if depth > 6 or len(items) >= 2000:
            return
        if isinstance(node, list):
            for child in node:
                _walk(child, depth + 1)
        elif isinstance(node, dict):
            # X/Twitter tweet object
            if "tweet" in node and isinstance(node["tweet"], dict):
                tw = node["tweet"]
                txt = tw.get("full_text") or tw.get("text") or ""
                if isinstance(txt, str) and txt.strip():
                    items.append((tw.get("created_at"), txt.strip()))
                    return
            # Instagram string_map_data or title/caption
            text_val = (
                node.get("full_text")
                or node.get("text")
                or node.get("title")
                or node.get("caption")
                or node.get("comment")
                or node.get("body")
                or node.get("content")
            )
            if isinstance(text_val, str) and len(text_val.strip()) >= 8:
                date_val = (
                    node.get("created_at")
                    or node.get("timestamp")
                    or node.get("creation_timestamp")
                    or node.get("date")
                )
                items.append((str(date_val) if date_val is not None else None, text_val.strip()))
            elif "string_map_data" in node and isinstance(node["string_map_data"], dict):
                smd = node["string_map_data"]
                val = None
                ts = None
                for k, v in smd.items():
                    if isinstance(v, dict):
                        if "value" in v and isinstance(v["value"], str) and len(v["value"].strip()) >= 6:
                            val = v["value"].strip()
                        if "timestamp" in v:
                            ts = str(v["timestamp"])
                if val:
                    items.append((ts, val))
                return
            for v in node.values():
                if isinstance(v, (dict, list)):
                    _walk(v, depth + 1)

    _walk(data)
    return items


def _extract_items_from_csv(raw_text: str) -> List[Tuple[Optional[str], str]]:
    items: List[Tuple[Optional[str], str]] = []
    try:
        reader = csv.DictReader(io.StringIO(raw_text))
    except Exception:
        return []
    text_cols = (
        "body", "comment", "sharecommentary", "text", "content", "title",
        "headline", "summary", "description", "company name", "position",
    )
    date_cols = ("date", "created", "started on", "finished on", "timestamp", "time")
    for row in reader:
        if not isinstance(row, dict):
            continue
        low_map = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        parts = [low_map[c] for c in text_cols if low_map.get(c)]
        if not parts:
            # Join non-empty short fields (e.g. LinkedIn Positions.csv)
            joined = " | ".join(f"{k}: {v}" for k, v in row.items() if k and v and len(v) < 300)
            if len(joined) >= 10:
                parts = [joined]
        if not parts:
            continue
        date_val = next((low_map[c] for c in date_cols if low_map.get(c)), None)
        items.append((date_val, " — ".join(parts)))
        if len(items) >= 2000:
            break
    return items


def _extract_items_from_plain(raw_text: str) -> List[Tuple[Optional[str], str]]:
    # Strip basic HTML tags if needed
    if "<html" in raw_text[:400].lower() or "<body" in raw_text[:800].lower():
        raw_text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_text, flags=re.S | re.I)
        raw_text = re.sub(r"<[^>]+>", "\n", raw_text)
    chunks = [c.strip() for c in re.split(r"\n{2,}", raw_text) if len(c.strip()) >= 12]
    return [(None, chunk[:1200]) for chunk in chunks[:500]]


def _score_snippet(original_text: str, redacted_text: str) -> Tuple[int, bool, bool]:
    low = redacted_text.lower()
    score = 10
    for kw in _SIGNAL_KEYWORDS:
        if kw in low:
            score += 18
    pii_present = original_text != redacted_text
    if pii_present:
        score += 15
    if len(redacted_text) >= 80:
        score += 5
    cultural_hint = any(m in low for m in _CULTURAL_MARKERS)
    return min(score, 100), cultural_hint, pii_present


def scrub_local_source(
    path: str,
    *,
    self_names: Iterable[str] = (),
    self_handles: Iterable[str] = (),
    max_archive_mb: int = DEFAULT_MAX_ARCHIVE_MB,
    max_archive_files: int = DEFAULT_MAX_ARCHIVE_FILES,
    max_outbound_kb: int = DEFAULT_MAX_OUTBOUND_KB,
    include_all_under_cap: bool = True,
) -> ScrubResult:
    """Parse a local ZIP archive, folder, or text/JSON file and scrub PII locally."""
    target = Path(path).expanduser().resolve()
    if not target.exists():
        raise FileNotFoundError(f"Path not found: {target}")

    max_bytes = max(1, int(max_archive_mb)) * 1024 * 1024
    max_outbound_bytes = max(4, int(max_outbound_kb)) * 1024

    redactor = PiiRedactor(self_names=self_names, self_handles=self_handles)
    warnings: List[str] = []
    files_extracted = 0
    dms_discarded = 0
    media_skipped = 0
    raw_items_seen = 0
    benign_filtered = 0
    candidates: List[ScrubbedSnippet] = []
    exif_findings: List[Dict[str, Any]] = []
    exif_images_checked = 0
    _IMAGE_EXIF_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}

    def _inspect_image_exif(rel_name: str, img_bytes: bytes) -> None:
        nonlocal exif_images_checked
        if exif_images_checked >= 80 or len(exif_findings) >= 10:
            return
        exif_images_checked += 1
        try:
            from . import detectors as _det
            plat = _detect_platform(rel_name)
            for f in _det.detect_exif_gps_bytes(img_bytes, rel_path=rel_name, platform=plat):
                exif_findings.append(f.to_dict())
        except Exception:
            pass

    def _process_text_entry(rel_name: str, raw_bytes: bytes) -> None:
        nonlocal files_extracted, raw_items_seen, benign_filtered
        files_extracted += 1
        text = raw_bytes.decode("utf-8", errors="replace")
        platform = _detect_platform(rel_name, text[:200])
        ext = Path(rel_name).suffix.lower()

        if ext in (".json", ".js"):
            extracted = _extract_items_from_json(text, rel_name)
        elif ext == ".csv":
            extracted = _extract_items_from_csv(text)
        else:
            extracted = _extract_items_from_plain(text)

        for date_val, raw_item in extracted:
            raw_items_seen += 1
            cleaned = re.sub(r"\s+", " ", raw_item).strip()
            if len(cleaned) < 8:
                benign_filtered += 1
                continue
            redacted = redactor.redact(cleaned)
            score, cultural_hint, pii_orig = _score_snippet(cleaned, redacted)
            # Keep high-signal items always; keep smaller benign samples if archive is small
            if score < 15 and not include_all_under_cap:
                benign_filtered += 1
                continue
            candidates.append(
                ScrubbedSnippet(
                    id=f"snip-{len(candidates) + 1:04d}",
                    platform=platform,
                    source_file=rel_name,
                    date=date_val,
                    text=redacted[:800],
                    triage_score=score,
                    cultural_hint=cultural_hint,
                    pii_present_originally=pii_orig,
                )
            )

    if target.is_file() and target.suffix.lower() == ".zip":
        size = target.stat().st_size
        if size > max_bytes:
            raise ValueError(
                f"Archive exceeds {max_archive_mb} MB cap ({size / (1024 * 1024):.1f} MB). "
                "Re-export with 'Low Media Quality' or pass only the text/activity JSON subfolder."
            )
        with zipfile.ZipFile(target, "r") as zf:
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if len(infos) > max_archive_files:
                warnings.append(
                    f"Archive contains {len(infos)} files; capped at {max_archive_files} files."
                )
                infos = infos[:max_archive_files]
            total_uncompressed = 0
            for info in infos:
                rel = info.filename
                if _is_dm_path(rel):
                    dms_discarded += 1
                    continue
                ext = Path(rel).suffix.lower()
                if ext in _MEDIA_EXTENSIONS or ext not in _TEXT_EXTENSIONS:
                    if ext in _IMAGE_EXIF_EXTS and info.file_size <= 15 * 1024 * 1024:
                        try:
                            _inspect_image_exif(rel, zf.read(info))
                        except Exception:
                            pass
                    media_skipped += 1
                    continue
                if info.file_size > 25 * 1024 * 1024:
                    warnings.append(f"Skipped oversized text entry (>25 MB): {rel}")
                    continue
                total_uncompressed += info.file_size
                if total_uncompressed > max_bytes:
                    warnings.append(f"Stopped extraction at {max_archive_mb} MB uncompressed cap.")
                    break
                _process_text_entry(rel, zf.read(info))
    elif target.is_dir():
        seen_files = 0
        total_size = 0
        for root, _dirs, filenames in os.walk(target):
            for fname in sorted(filenames):
                if seen_files >= max_archive_files:
                    warnings.append(f"Stopped directory walk at {max_archive_files}-file cap.")
                    break
                full = Path(root) / fname
                rel = full.relative_to(target).as_posix()
                seen_files += 1
                if _is_dm_path(rel):
                    dms_discarded += 1
                    continue
                ext = full.suffix.lower()
                if ext in _MEDIA_EXTENSIONS or ext not in _TEXT_EXTENSIONS:
                    media_skipped += 1
                    continue
                fsize = full.stat().st_size
                total_size += fsize
                if total_size > max_bytes:
                    warnings.append(f"Stopped directory walk at {max_archive_mb} MB cap.")
                    break
                _process_text_entry(rel, full.read_bytes())
    else:
        size = target.stat().st_size
        if size > max_bytes:
            raise ValueError(f"File exceeds {max_archive_mb} MB cap.")
        if _is_dm_path(target.name):
            dms_discarded += 1
            warnings.append("File name looks like a private DM export and was discarded locally.")
        else:
            _process_text_entry(target.name, target.read_bytes())

    # Sort highest triage score first and enforce outbound KB cap strictly
    candidates.sort(key=lambda s: (-s.triage_score, s.id))
    selected: List[Dict[str, Any]] = []
    running_bytes = 256  # JSON envelope overhead
    dropped_for_cap = 0
    for snip in candidates:
        entry = snip.to_dict()
        entry_bytes = len(json.dumps(entry, ensure_ascii=False).encode("utf-8")) + 2
        if running_bytes + entry_bytes > max_outbound_bytes:
            dropped_for_cap += 1
            continue
        selected.append(entry)
        running_bytes += entry_bytes

    if dropped_for_cap:
        benign_filtered += dropped_for_cap
        warnings.append(
            f"Capped outbound payload at {max_outbound_kb} KB; omitted {dropped_for_cap} lower-priority items."
        )

    pii_stats = redactor.stats()
    outbound_payload = {
        "schema": "optic-redacted-payload-v1",
        "zeroRawArchiveGuaranteed": True,
        "dmsDiscardedLocally": dms_discarded,
        "snippetCount": len(selected),
        "outboundBytes": running_bytes,
        "snippets": selected,
    }
    telemetry = {
        "sourcePath": str(target),
        "filesExtracted": files_extracted,
        "dmsDiscardedLocally": dms_discarded,
        "mediaFilesSkipped": media_skipped,
        "exifGpsLeaksDetected": len(exif_findings),
        "rawItemsScanned": raw_items_seen,
        "benignItemsFiltered": benign_filtered,
        "candidateSnippetsReady": len(selected),
        "outboundBytes": running_bytes,
        "outboundCapBytes": max_outbound_bytes,
        "piiRedaction": pii_stats,
    }
    return ScrubResult(
        telemetry=telemetry,
        outbound_payload=outbound_payload,
        warnings=warnings,
        exif_findings=exif_findings,
    )
