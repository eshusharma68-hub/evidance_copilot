"""Offline multimodal evidence extractors: Image (EXIF/GPS/dHash), Audio/Voice Notes (ffprobe/waveform), PDF, and Video."""

from __future__ import annotations

import io
import json
import math
import os
import re
import shutil
import subprocess
import tempfile
import wave
import zlib
from pathlib import Path
from typing import Any

try:
    from PIL import ExifTags, Image, ImageStat
    HAS_PIL = True
except Exception:
    HAS_PIL = False

try:
    import numpy as np
    HAS_NUMPY = True
except Exception:
    HAS_NUMPY = False

IMAGE_EXTS = {"jpg", "jpeg", "png", "webp", "gif", "bmp", "tif", "tiff"}
AUDIO_EXTS = {"wav", "mp3", "m4a", "ogg", "oga", "opus", "flac", "aac", "aiff", "aif"}
VIDEO_EXTS = {"mp4", "mov", "mkv", "webm", "avi", "m4v"}
PDF_EXTS = {"pdf"}

_ISO6709_RE = re.compile(r"([+-]\d{1,2}\.\d+)([+-]\d{1,3}\.\d+)")
_EDIT_SOFTWARE_RE = re.compile(
    r"(photoshop|gimp|canva|snapseed|lightroom|picsart|affinity|figma|paint\.net|pixelmator|capcut|ffmpeg|audacity)",
    re.IGNORECASE,
)


def classify_source_type(filename: str, requested_type: str = "") -> str:
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if ext in IMAGE_EXTS:
        return "Image"
    if ext in AUDIO_EXTS:
        return "Voice Note"
    if ext in VIDEO_EXTS:
        return "Video"
    if ext in PDF_EXTS:
        return "Document"
    if requested_type in ("Messages", "SMS / Tower", "Ledger", "Email", "Image", "Voice Note", "Document", "Video"):
        return requested_type
    if ext == "eml":
        return "Email"
    if ext in ("csv", "tsv"):
        return "Ledger"
    return requested_type or "Messages"


def _dms_to_decimal(dms: Any, ref: str) -> float | None:
    try:
        vals = []
        for part in dms:
            if isinstance(part, tuple) and len(part) == 2:
                vals.append(float(part[0]) / float(part[1] or 1))
            else:
                vals.append(float(part))
        if len(vals) < 3:
            return None
        deg = vals[0] + vals[1] / 60.0 + vals[2] / 3600.0
        if str(ref).upper() in ("S", "W"):
            deg = -deg
        return round(deg, 6)
    except Exception:
        return None


def _compute_dhash(img: Any) -> str:
    """64-bit difference hash (perceptual fingerprint) to spot duplicate/cropped images."""
    try:
        small = img.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
        pixels = list(small.getdata())
        bits = 0
        for row in range(8):
            row_start = row * 9
            for col in range(8):
                bits = (bits << 1) | (1 if pixels[row_start + col] > pixels[row_start + col + 1] else 0)
        return f"{bits:016x}"
    except Exception:
        return ""


def _hamming_hex(h1: str, h2: str) -> int:
    try:
        return bin(int(h1, 16) ^ int(h2, 16)).count("1")
    except Exception:
        return 64


def _decode_user_comment(raw: Any) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        for prefix in (b"UNICODE\x00", b"ASCII\x00\x00\x00", b"UTF-8\x00\x00\x00"):
            if raw.startswith(prefix):
                raw = raw[len(prefix):]
                break
        for enc in ("utf-8", "utf-16-be", "utf-16-le", "latin-1"):
            try:
                txt = raw.decode(enc).strip("\x00 ").strip()
                if txt:
                    return txt
            except Exception:
                continue
        return ""
    return str(raw).strip()


def _try_local_tesseract(raw_bytes: bytes, suffix: str) -> str:
    if not shutil.which("tesseract"):
        return ""
    with tempfile.NamedTemporaryFile(suffix=f".{suffix}", delete=False) as tf:
        tf.write(raw_bytes)
        tmp_path = tf.name
    try:
        # Try English+Hindi if traineddata exists, else English
        for lang in ("eng+hin", "eng"):
            proc = subprocess.run(
                ["tesseract", tmp_path, "stdout", "-l", lang],
                capture_output=True,
                text=True,
                timeout=15,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        return ""
    except Exception:
        return ""
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def extract_image_evidence(filename: str, raw_bytes: bytes, user_note: str = "") -> dict[str, Any]:
    meta: dict[str, Any] = {
        "kind": "image",
        "filename": filename,
        "format": filename.rsplit(".", 1)[-1].upper() if "." in filename else "IMG",
        "width": None,
        "height": None,
        "mode": None,
        "dhash": "",
        "exif": {},
        "gps": None,
        "timestamp_raw": "",
        "software": "",
        "camera": "",
        "forensic_flags": [],
        "embedded_text": "",
        "ocr_engine": "none",
        "brightness": None,
        "contrast": None,
        "dominant_rgb": None,
    }
    embedded_parts: list[str] = []

    if HAS_PIL:
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            meta["format"] = img.format or meta["format"]
            meta["width"], meta["height"] = img.size
            meta["mode"] = img.mode
            meta["dhash"] = _compute_dhash(img)

            # Brightness / contrast / dominant RGB
            rgb = img.convert("RGB")
            stat = ImageStat.Stat(rgb)
            meta["dominant_rgb"] = [int(round(x)) for x in stat.mean[:3]]
            gray_stat = ImageStat.Stat(rgb.convert("L"))
            meta["brightness"] = round(gray_stat.mean[0], 1)
            meta["contrast"] = round(gray_stat.stddev[0], 1)

            # PNG / GIF text info chunks
            for k, v in (img.info or {}).items():
                if k.lower() in ("description", "comment", "ocr", "ocr_text", "transcript", "note", "location", "author", "software", "title"):
                    val = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else str(v)
                    val = val.strip()
                    if val:
                        meta["exif"][k] = val[:400]
                        if k.lower() == "software":
                            meta["software"] = val
                        elif k.lower() in ("description", "comment", "ocr", "ocr_text", "transcript", "note", "title"):
                            embedded_parts.append(val)

            # EXIF extraction
            exif_obj = None
            if hasattr(img, "getexif"):
                exif_obj = img.getexif()
            if exif_obj:
                tag_map = {ExifTags.TAGS.get(k, str(k)): v for k, v in exif_obj.items()}
                # Also pull Exif sub-IFD (34665) and GPS IFD (34853)
                try:
                    sub_ifd = exif_obj.get_ifd(0x8769)
                    for k, v in sub_ifd.items():
                        tag_map[ExifTags.TAGS.get(k, str(k))] = v
                except Exception:
                    pass
                try:
                    gps_ifd = exif_obj.get_ifd(0x8825)
                    if gps_ifd:
                        gps_named = {ExifTags.GPSTAGS.get(k, str(k)): v for k, v in gps_ifd.items()}
                        lat = _dms_to_decimal(gps_named.get("GPSLatitude"), gps_named.get("GPSLatitudeRef", "N"))
                        lon = _dms_to_decimal(gps_named.get("GPSLongitude"), gps_named.get("GPSLongitudeRef", "E"))
                        if lat is not None and lon is not None:
                            meta["gps"] = {"lat": lat, "lon": lon}
                except Exception:
                    pass

                for key in ("Make", "Model", "Software", "DateTimeOriginal", "DateTimeDigitized", "DateTime", "Artist", "ImageDescription", "UserComment", "LensModel"):
                    if key in tag_map and tag_map[key] is not None:
                        val = _decode_user_comment(tag_map[key]) if key == "UserComment" else str(tag_map[key]).strip("\x00 ")
                        if not val:
                            continue
                        meta["exif"][key] = val[:500]
                        if key in ("DateTimeOriginal", "DateTimeDigitized", "DateTime") and not meta["timestamp_raw"]:
                            # Convert EXIF YYYY:MM:DD HH:MM:SS -> YYYY-MM-DD HH:MM:SS
                            meta["timestamp_raw"] = re.sub(r"^(\d{4}):(\d{2}):(\d{2})", r"\1-\2-\3", val)
                        elif key == "Software":
                            meta["software"] = val
                        elif key in ("ImageDescription", "UserComment"):
                            embedded_parts.append(val)

                make = meta["exif"].get("Make", "")
                model = meta["exif"].get("Model", "")
                if make or model:
                    meta["camera"] = f"{make} {model}".strip()
        except Exception as exc:
            meta["forensic_flags"].append(f"Image metadata parse warning: {exc}")

    # Forensic anomaly checks
    if meta["software"] and _EDIT_SOFTWARE_RE.search(meta["software"]):
        meta["forensic_flags"].append(f"Edited/processed with {meta['software']}")
    if not meta["camera"] and meta["format"] in ("JPEG", "JPG", "TIFF"):
        meta["forensic_flags"].append("No camera Make/Model EXIF tags (possible screenshot/re-export/stripped EXIF)")
    if meta["gps"]:
        meta["forensic_flags"].append(f"Embedded EXIF GPS: {meta['gps']['lat']}°N, {meta['gps']['lon']}°E")

    # Optional host Tesseract OCR (strictly offline)
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "png"
    tesseract_txt = _try_local_tesseract(raw_bytes, ext)
    if tesseract_txt:
        meta["ocr_engine"] = "tesseract-offline"
        embedded_parts.append(tesseract_txt)
    elif embedded_parts:
        meta["ocr_engine"] = "embedded-metadata"

    if user_note and user_note.strip():
        embedded_parts.append(user_note.strip())
        if meta["ocr_engine"] == "none":
            meta["ocr_engine"] = "analyst-sidecar"

    # Deduplicate embedded text blocks
    dedup: list[str] = []
    for p in embedded_parts:
        if p and p not in dedup:
            dedup.append(p)
    meta["embedded_text"] = "\n".join(dedup)
    return meta


def _run_ffprobe(path: str) -> dict[str, Any]:
    if not shutil.which("ffprobe"):
        return {}
    try:
        proc = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", "-show_streams", path],
            capture_output=True,
            text=True,
            timeout=15,
        )
        if proc.returncode == 0 and proc.stdout.strip():
            return json.loads(proc.stdout)
    except Exception:
        pass
    return {}


def _extract_waveform_peaks(path: str, num_bars: int = 56) -> tuple[list[float], float]:
    """Return (normalized RMS peaks 0..1, silence_ratio 0..1)."""
    samples = None
    # Direct WAV read if possible
    if path.lower().endswith(".wav"):
        try:
            with wave.open(path, "rb") as wf:
                n_frames = wf.getnframes()
                sampwidth = wf.getsampwidth()
                n_ch = wf.getnchannels()
                raw = wf.readframes(min(n_frames, wf.getframerate() * 180))
                if HAS_NUMPY and sampwidth == 2 and raw:
                    arr = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
                    if n_ch > 1:
                        arr = arr.reshape(-1, n_ch).mean(axis=1)
                    samples = arr
        except Exception:
            samples = None

    # Fallback: decode to 8kHz mono s16le via ffmpeg (offline)
    if samples is None and shutil.which("ffmpeg") and HAS_NUMPY:
        try:
            proc = subprocess.run(
                ["ffmpeg", "-v", "error", "-i", path, "-t", "180", "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                capture_output=True,
                timeout=20,
            )
            if proc.returncode == 0 and proc.stdout:
                samples = np.frombuffer(proc.stdout, dtype=np.int16).astype(np.float32) / 32768.0
        except Exception:
            samples = None

    if samples is None or len(samples) == 0:
        return [], 0.0

    chunks = np.array_split(samples, num_bars)
    rms = np.array([float(np.sqrt(np.mean(np.square(c)))) if len(c) else 0.0 for c in chunks])
    peak = float(np.max(rms)) if len(rms) else 0.0
    norm = [round(float(v / peak), 3) for v in rms] if peak > 1e-6 else [0.05] * len(rms)
    # Silence ratio = fraction of samples under 2% amplitude
    silence = float(np.mean(np.abs(samples) < 0.02))
    return norm, round(silence, 3)


def _try_cached_whisper(path: str) -> str:
    """Strictly offline Whisper attempt ONLY if a local model file is already cached on disk."""
    cache_dir = Path.home() / ".cache" / "whisper"
    if not cache_dir.exists():
        return ""
    pt_files = list(cache_dir.glob("*.pt"))
    if not pt_files:
        return ""
    try:
        import whisper  # type: ignore
        model_name = pt_files[0].stem
        model = whisper.load_model(model_name, download_root=str(cache_dir))
        out = model.transcribe(path, fp16=False)
        return (out.get("text") or "").strip()
    except Exception:
        return ""


def extract_audio_evidence(filename: str, raw_bytes: bytes, user_note: str = "") -> dict[str, Any]:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "wav"
    meta: dict[str, Any] = {
        "kind": "audio",
        "filename": filename,
        "format": ext.upper(),
        "duration_sec": 0.0,
        "sample_rate": None,
        "channels": None,
        "codec": "",
        "bitrate": None,
        "waveform": [],
        "silence_ratio": 0.0,
        "tags": {},
        "timestamp_raw": "",
        "sender": "",
        "location": "",
        "gps": None,
        "transcript": "",
        "transcript_engine": "none",
        "forensic_flags": [],
    }
    with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tf:
        tf.write(raw_bytes)
        tmp_path = tf.name

    try:
        probe = _run_ffprobe(tmp_path)
        fmt = probe.get("format") or {}
        if fmt.get("duration"):
            meta["duration_sec"] = round(float(fmt["duration"]), 2)
        if fmt.get("bit_rate"):
            meta["bitrate"] = int(fmt["bit_rate"])
        tags = {k.lower(): str(v).strip() for k, v in (fmt.get("tags") or {}).items() if v}
        for s in probe.get("streams") or []:
            if s.get("codec_type") == "audio":
                meta["codec"] = s.get("codec_name") or meta["codec"]
                meta["sample_rate"] = int(s["sample_rate"]) if s.get("sample_rate") else meta["sample_rate"]
                meta["channels"] = int(s["channels"]) if s.get("channels") else meta["channels"]
                for k, v in (s.get("tags") or {}).items():
                    if k.lower() not in tags and v:
                        tags[k.lower()] = str(v).strip()
                break

        # Fallback wave header read
        if not meta["duration_sec"] and ext == "wav":
            try:
                with wave.open(tmp_path, "rb") as wf:
                    meta["sample_rate"] = wf.getframerate()
                    meta["channels"] = wf.getnchannels()
                    meta["duration_sec"] = round(wf.getnframes() / float(wf.getframerate() or 1), 2)
                    meta["codec"] = "pcm"
            except Exception:
                pass

        meta["tags"] = {k: v[:600] for k, v in tags.items()}
        meta["timestamp_raw"] = tags.get("creation_time") or tags.get("date") or ""
        meta["sender"] = tags.get("artist") or tags.get("author") or ""
        loc_tag = tags.get("location") or tags.get("location-eng") or ""
        if loc_tag:
            m_gps = _ISO6709_RE.search(loc_tag)
            if m_gps:
                meta["gps"] = {"lat": float(m_gps.group(1)), "lon": float(m_gps.group(2))}
            else:
                meta["location"] = loc_tag

        meta["waveform"], meta["silence_ratio"] = _extract_waveform_peaks(tmp_path)

        # Check embedded transcript tags first, then cached local Whisper, then user sidecar note
        embedded_tx = (
            tags.get("comment")
            or tags.get("lyrics")
            or tags.get("description")
            or tags.get("transcript")
            or ""
        )
        parts: list[str] = []
        if embedded_tx:
            parts.append(embedded_tx)
            meta["transcript_engine"] = "embedded-metadata"
        else:
            wh_txt = _try_cached_whisper(tmp_path)
            if wh_txt:
                parts.append(wh_txt)
                meta["transcript_engine"] = "whisper-offline"
        if user_note and user_note.strip():
            parts.append(user_note.strip())
            if meta["transcript_engine"] == "none":
                meta["transcript_engine"] = "analyst-sidecar"

        meta["transcript"] = "\n".join(parts)
        if meta["duration_sec"] > 0:
            speech_pct = round((1.0 - meta["silence_ratio"]) * 100)
            meta["forensic_flags"].append(f"Audio duration {meta['duration_sec']}s · ~{speech_pct}% active signal")
        if meta["transcript_engine"] == "none":
            meta["forensic_flags"].append("No local Whisper model cached — attach verified transcript or metadata to index spoken words")
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    return meta


def extract_video_evidence(filename: str, raw_bytes: bytes, user_note: str = "") -> dict[str, Any]:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else "mp4"
    meta: dict[str, Any] = {
        "kind": "video",
        "filename": filename,
        "format": ext.upper(),
        "duration_sec": 0.0,
        "width": None,
        "height": None,
        "fps": None,
        "codec": "",
        "has_audio": False,
        "timestamp_raw": "",
        "location": "",
        "gps": None,
        "tags": {},
        "transcript": user_note.strip(),
        "forensic_flags": [],
    }
    with tempfile.NamedTemporaryFile(suffix=f".{ext}", delete=False) as tf:
        tf.write(raw_bytes)
        tmp_path = tf.name
    try:
        probe = _run_ffprobe(tmp_path)
        fmt = probe.get("format") or {}
        if fmt.get("duration"):
            meta["duration_sec"] = round(float(fmt["duration"]), 2)
        tags = {k.lower(): str(v).strip() for k, v in (fmt.get("tags") or {}).items() if v}
        meta["tags"] = {k: v[:400] for k, v in tags.items()}
        meta["timestamp_raw"] = tags.get("creation_time") or tags.get("date") or ""
        loc_tag = tags.get("location") or tags.get("com.apple.quicktime.location.iso6709") or ""
        if loc_tag:
            m_gps = _ISO6709_RE.search(loc_tag)
            if m_gps:
                meta["gps"] = {"lat": float(m_gps.group(1)), "lon": float(m_gps.group(2))}
            else:
                meta["location"] = loc_tag
        for s in probe.get("streams") or []:
            if s.get("codec_type") == "video" and not meta["width"]:
                meta["width"] = s.get("width")
                meta["height"] = s.get("height")
                meta["codec"] = s.get("codec_name") or ""
                rfr = str(s.get("r_frame_rate") or "")
                if "/" in rfr:
                    num, den = rfr.split("/", 1)
                    try:
                        meta["fps"] = round(float(num) / max(1.0, float(den)), 2)
                    except Exception:
                        pass
            elif s.get("codec_type") == "audio":
                meta["has_audio"] = True
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
    return meta


def _pdf_unescape(s: str) -> str:
    s = s.replace(r"\(", "(").replace(r"\)", ")").replace(r"\\", "\\")
    s = s.replace(r"\n", "\n").replace(r"\r", " ").replace(r"\t", " ")
    return s


def extract_pdf_evidence(filename: str, raw_bytes: bytes, user_note: str = "") -> dict[str, Any]:
    """Pure-Python offline PDF metadata + text extraction (handles FlateDecode & uncompressed text streams)."""
    meta: dict[str, Any] = {
        "kind": "pdf",
        "filename": filename,
        "pages": 0,
        "info": {},
        "timestamp_raw": "",
        "author": "",
        "title": "",
        "text": "",
        "forensic_flags": [],
    }
    raw_latin = raw_bytes.decode("latin-1", errors="ignore")
    # Count pages roughly
    page_matches = re.findall(r"/Type\s*/Page\b(?!s)", raw_latin)
    meta["pages"] = max(1, len(page_matches))

    # Extract standard /Info metadata strings
    for key in ("Title", "Author", "Subject", "Creator", "Producer", "CreationDate", "ModDate"):
        m = re.search(rf"/{key}\s*\(([^)]*)\)", raw_latin)
        if m:
            val = _pdf_unescape(m.group(1)).strip()
            if val:
                meta["info"][key] = val[:300]
    meta["title"] = meta["info"].get("Title", "")
    meta["author"] = meta["info"].get("Author", "")
    cdate = meta["info"].get("CreationDate", "")
    dm = re.search(r"D:(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})?(Z|[+-]\d{2}'?\d{2}'?)?", cdate)
    if dm:
        yr, mo, dy, hr, mi, sc, tz = dm.groups()
        sc = sc or "00"
        tz_str = ""
        if tz:
            tz_str = "Z" if tz == "Z" else tz.replace("'", "")
            if len(tz_str) == 5 and tz_str[0] in "+-":
                tz_str = tz_str[:3] + ":" + tz_str[3:]
        meta["timestamp_raw"] = f"{yr}-{mo}-{dy} {hr}:{mi}:{sc}{' ' + tz_str if tz_str else ''}"

    # Extract text from content streams
    chunks: list[str] = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw_bytes, re.DOTALL):
        blob = m.group(1)
        decoded = blob
        try:
            decoded = zlib.decompress(blob)
        except Exception:
            pass
        txt = decoded.decode("latin-1", errors="ignore")
        if "BT" not in txt or ("Tj" not in txt and "TJ" not in txt):
            continue
        # Handle Tj literal strings
        lines: list[str] = []
        for lm in re.finditer(r"\(((?:\\.|[^\\)])*)\)\s*Tj|\[(.*?)\]\s*TJ", txt, re.DOTALL):
            if lm.group(1) is not None:
                s = _pdf_unescape(lm.group(1)).strip()
                if s:
                    lines.append(s)
            elif lm.group(2) is not None:
                parts = [_pdf_unescape(pm) for pm in re.findall(r"\(((?:\\.|[^\\)])*)\)", lm.group(2))]
                joined = "".join(parts).strip()
                if joined:
                    lines.append(joined)
        if lines:
            chunks.append("\n".join(lines))

    extracted = "\n\n".join(chunks).strip()
    if user_note and user_note.strip():
        extracted = (extracted + "\n\n" + user_note.strip()).strip()
    meta["text"] = extracted
    if not extracted:
        meta["forensic_flags"].append("No embedded PDF text layer found (possibly scanned image-only PDF)")
    return meta


def find_similar_images(conn: Any, case_id: str, dhash: str, exclude_file_id: str = "", max_dist: int = 8) -> list[dict[str, Any]]:
    """Find near-duplicate images already preserved in the case via 64-bit dHash Hamming distance."""
    if not dhash:
        return []
    rows = conn.execute(
        "SELECT id, evidence_file_id, record_ref, media_meta_json FROM records WHERE case_id = ? AND source_type = 'Image' AND media_meta_json != '{}'",
        (case_id,),
    ).fetchall()
    matches = []
    for r in rows:
        if exclude_file_id and r["evidence_file_id"] == exclude_file_id:
            continue
        try:
            mm = json.loads(r["media_meta_json"])
        except Exception:
            continue
        other_hash = mm.get("dhash", "")
        if not other_hash:
            continue
        dist = _hamming_hex(dhash, other_hash)
        if dist <= max_dist:
            matches.append({"record_id": r["id"], "file_id": r["evidence_file_id"], "ref": r["record_ref"], "hamming_distance": dist})
    return matches
