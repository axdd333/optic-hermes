"""Local archive extras: photo GPS, perceptual hashes, X archive text, Google Takeout locations.

Images are opened in memory. GPS coordinates are counted and then dropped; they
are not written into findings. Perceptual hashes (imagehash, or a no-op when
Pillow is missing) stay local so Optic can say two photos match without keeping
the pictures. X/Twitter archive text follows the tweet.js shape documented by
twitter-archive-parser; Optic does not write a second unpacked archive.
"""

from __future__ import annotations

import io
import json
import re
import zipfile
from pathlib import Path
from typing import Any, Dict, List

from .. import detectors as det

_EMAIL_RX = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
_DM_HINTS = ("messages/inbox", "direct-messages", "direct_messages", "dm_history")


def _is_dm(name: str) -> bool:
    low = name.lower().replace("\\", "/")
    return any(h in low for h in _DM_HINTS)


def _has_gps(data: bytes) -> bool:
    try:
        from PIL import Image
        from PIL.ExifTags import IFD

        img = Image.open(io.BytesIO(data))
        gps = img.getexif().get_ifd(IFD.GPSInfo)
        return bool(gps)
    except Exception:
        return False


def _phash(data: bytes) -> str:
    try:
        import imagehash
        from PIL import Image

        img = Image.open(io.BytesIO(data))
        return str(imagehash.phash(img))
    except Exception:
        return ""


def _tweet_text(raw: bytes) -> str:
    text = raw.decode("utf-8", errors="replace").strip()
    text = re.sub(r"^window\.[^=]*=\s*", "", text).rstrip().rstrip(";")
    try:
        data = json.loads(text)
    except ValueError:
        return ""
    items = data if isinstance(data, list) else []
    lines: List[str] = []
    for item in items[:80]:
        tweet = item.get("tweet") if isinstance(item, dict) else None
        if not isinstance(tweet, dict):
            tweet = item if isinstance(item, dict) else {}
        line = str(tweet.get("full_text") or tweet.get("text") or "")
        if line:
            lines.append(line)
    blob = "\n".join(lines)
    return _EMAIL_RX.sub("[email]", blob)


def inspect_archives(archives: List[Dict[str, Any]]) -> Dict[str, Any]:
    findings: List[det.Finding] = []
    samples: List[Dict[str, str]] = []
    for arch in (archives or [])[:3]:
        path = Path(str(arch.get("path") or ""))
        if not path.is_file() or path.suffix.lower() != ".zip":
            continue
        try:
            part = _inspect_zip(path, label=str(arch.get("name") or path.name))
        except Exception:
            continue
        findings.extend(part["findings"])
        samples.extend(part["samples"])
    return {"findings": findings, "samples": samples}


def _inspect_zip(path: Path, *, label: str) -> Dict[str, Any]:
    geotagged = 0
    hashes: List[str] = []
    takeout_points = 0
    samples: List[Dict[str, str]] = []
    findings: List[det.Finding] = []
    with zipfile.ZipFile(path) as zf:
        images = 0
        for info in zf.infolist():
            if info.is_dir() or _is_dm(info.filename):
                continue
            ext = Path(info.filename).suffix.lower()
            low = info.filename.replace("\\", "/").lower()
            if ext in _IMAGE_EXT and info.file_size <= 8_000_000 and images < 40:
                images += 1
                data = zf.read(info)
                if _has_gps(data):
                    geotagged += 1
                digest = _phash(data)
                if digest:
                    hashes.append(digest)
            if low.endswith("tweet.js") or low.endswith("tweets.js") or low.endswith("tweets-part0.js"):
                sample = _tweet_text(zf.read(info)[:2_000_000])
                if sample.strip():
                    samples.append({"platform": "X archive", "text": sample[:8000]})
            if "location history" in low and low.endswith(".json"):
                raw = zf.read(info)[:2_000_000]
                takeout_points += raw.count(b"latitudeE7")
    if geotagged:
        findings.append(det.Finding(
            id=f"gps-{label[:12]}",
            kind="location",
            severity="medium",
            platform=label,
            title=f"{geotagged} photo{'s' if geotagged != 1 else ''} in {label} still carry GPS metadata",
            why="Camera GPS is embedded in the file, not just in the caption. Sharing the photo shares where it was taken.",
            fix="Export a copy with location removed before you post it. Optic did not keep the coordinates.",
            excerpt="",
            source_url=label,
        ))
    dupes = len(hashes) - len(set(hashes))
    if dupes > 0:
        findings.append(det.Finding(
            id=f"phash-{label[:12]}",
            kind="identity_link",
            severity="low",
            platform=label,
            title=f"{dupes} photo{'s' if dupes != 1 else ''} in {label} match another photo in the same archive",
            why="A perceptual hash matches the picture, not the filename. The same photo in two places is one trail.",
            fix="Nothing is uploaded. If a photo should stay in one archive, drop the extra copy.",
            excerpt="",
            source_url=label,
        ))
    if takeout_points:
        findings.append(det.Finding(
            id=f"takeout-{label[:12]}",
            kind="location",
            severity="medium",
            platform=label,
            title=f"Google Takeout location history is inside {label} ({takeout_points} point{'s' if takeout_points != 1 else ''})",
            why="Location History is a precise trail. It does not belong in a folder you might zip and send.",
            fix="Keep the Takeout offline, and delete the location export if you do not need it. Coordinates were not copied into this report.",
            excerpt="",
            source_url=label,
        ))
    return {"findings": findings, "samples": samples}
