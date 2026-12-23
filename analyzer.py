"""Forensic parsing, multilingual detection, timestamp normalization, and pattern analysis."""

from __future__ import annotations

import csv
import io
import json
import math
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from db import sha256_text, utc_now_iso
from multimodal import (
    AUDIO_EXTS,
    IMAGE_EXTS,
    PDF_EXTS,
    VIDEO_EXTS,
    classify_source_type,
    extract_audio_evidence,
    extract_image_evidence,
    extract_pdf_evidence,
    extract_video_evidence,
    find_similar_images,
)

# Known Indian logistics corridor & major city coordinates (offline lookup, zero API calls)
KNOWN_LOCATIONS: dict[str, tuple[float, float]] = {
    "pune": (18.5204, 73.8567),
    "shivajinagar, pune": (18.5308, 73.8475),
    "hinjewadi, pune": (18.5913, 73.7389),
    "nhava sheva": (18.9499, 72.9512),
    "nhava sheva / jnpt": (18.9499, 72.9512),
    "jnpt": (18.9499, 72.9512),
    "mumbai": (19.0760, 72.8777),
    "mumbai port": (18.9488, 72.8453),
    "navi mumbai": (19.0330, 73.0297),
    "vashi": (19.0771, 72.9986),
    "panvel": (18.9894, 73.1175),
    "thane": (19.2183, 72.9781),
    "alibaug": (18.6414, 72.8722),
    "lonavala": (18.7546, 73.4062),
    "nashik": (19.9975, 73.7898),
    "nagpur": (21.1458, 79.0882),
    "aurangabad": (19.8762, 75.3433),
    "kolhapur": (16.7050, 74.2433),
    "ratnagiri": (16.9902, 73.3120),
    "delhi": (28.6139, 77.2090),
    "new delhi": (28.6139, 77.2090),
    "noida": (28.5355, 77.3910),
    "gurugram": (28.4595, 77.0266),
    "gurgaon": (28.4595, 77.0266),
    "ahmedabad": (23.0225, 72.5714),
    "surat": (21.1702, 72.8311),
    "vadodara": (22.3072, 73.1812),
    "mundra": (22.8395, 69.7213),
    "kandla": (23.0333, 70.2167),
    "goa": (15.2993, 74.1240),
    "panaji": (15.4909, 73.8278),
    "bengaluru": (12.9716, 77.5946),
    "bangalore": (12.9716, 77.5946),
    "hyderabad": (17.3850, 78.4867),
    "chennai": (13.0827, 80.2707),
    "kolkata": (22.5726, 88.3639),
    "kochi": (9.9312, 76.2673),
    "visakhapatnam": (17.6868, 83.2185),
    "vizag": (17.6868, 83.2185),
    "jaipur": (26.9124, 75.7873),
    "indore": (22.7196, 75.8577),
    "chandigarh": (30.7333, 76.7794),
    "lucknow": (26.8467, 80.9462),
}

# Common Hinglish lexical cues (used only when Devanagari is absent)
HINGLISH_MARKERS = {
    "neeli", "peeli", "kal", "aaj", "bhai", "yaar", "karna", "kardo", "bhej", "bhejo",
    "bheja", "paise", "paisa", "mil", "milte", "gaadi", "maal", "kaam", "ho", "gaya",
    "hai", "nahi", "abhi", "raat", "subah", "wala", "wali", "thik", "theek", "ruko",
    "mat", "seedha", "pahunch", "pohoch", "de", "dena", "karo", "lekin", "aur", "kyunki",
    "sirf", "baad", "pehle", "wahi", "yahan", "wahan", "ghar", "khata", "bill", "chaabi",
    "saaman", "cheez", "likh", "bata", "batao", "sun", "kuch", "sab", "kitna", "hua",
    "rakho", "rakhna", "dekho", "haan", "ji", "samajh", "jaao", "aao", "nikal",
}

DEFAULT_SYNONYM_GROUPS = [
    {
        "id": "SYN-BLUE-FILE",
        "label": "Blue File Phrase Cluster",
        "terms": ["neeli file", "blue file", "नीली फाइल", "blue folder", "neela folder"],
    },
    {
        "id": "SYN-LEDGER",
        "label": "Ledger / Settlement Terms",
        "terms": ["hisab", "hisaab", "ledger", "khata", "हिसाब", "खाता", "settlement", "invoice"],
    },
    {
        "id": "SYN-PORT",
        "label": "Port / Yard References",
        "terms": ["nhava sheva", "jnpt", "yard 4", "berth", "gate 3", "dock", "container"],
    },
    {
        "id": "SYN-CASH",
        "label": "Transfer / Payment Terms",
        "terms": ["neft", "rtgs", "upi", "inr", "transfer", "paise", "payment", "रोकड़", "₹"],
    },
]

DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
AMOUNT_RE = re.compile(r"(?:₹|INR|Rs\.?)\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.IGNORECASE)
ISO_TZ_RE = re.compile(r"(?:Z|[+-]\d{2}:?\d{2}|UTC|IST)\s*$", re.IGNORECASE)
WHATSAPP_LINE_RE = re.compile(
    r"^\[?(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?(?:\s*(?:Z|UTC|IST|[+-]\d{2}:?\d{2}))?)\]?\s*[-–]?\s*([^:]{1,48}):\s*(.+)$"
)


def detect_language(text: str) -> str:
    """Classify text into 'Hindi (Devanagari)', 'Hinglish (Code-Mixed)', or 'English'."""
    if not text:
        return "English"
    dev_chars = len(DEVANAGARI_RE.findall(text))
    latin_words = re.findall(r"[A-Za-z]+", text.lower())
    if dev_chars >= 4:
        # Predominantly Devanagari or strong Hindi presence
        if len(latin_words) <= 6 or dev_chars >= len("".join(latin_words)) * 0.45:
            return "Hindi (Devanagari)"
        return "Hinglish (Code-Mixed)"
    if dev_chars > 0:
        return "Hinglish (Code-Mixed)"
    hits = sum(1 for w in latin_words if w in HINGLISH_MARKERS)
    if hits >= 2 or (hits == 1 and any(w in {"neeli", "hisaab", "hisab", "bhejo", "kardo", "paise"} for w in latin_words)):
        return "Hinglish (Code-Mixed)"
    return "English"


def extract_amount_inr(text: str) -> float | None:
    m = AMOUNT_RE.search(text or "")
    if not m:
        return None
    try:
        return float(m.group(1).replace(",", ""))
    except ValueError:
        return None


def resolve_coords(location: str) -> tuple[float | None, float | None]:
    if not location:
        return None, None
    key = location.strip().lower()
    if key in KNOWN_LOCATIONS:
        return KNOWN_LOCATIONS[key]
    for name, coords in KNOWN_LOCATIONS.items():
        if name in key:
            return coords
    return None, None


def resolve_nearest_location(lat: float, lon: float) -> str:
    best_name = f"{lat:.4f}°N, {lon:.4f}°E"
    best_dist = 9999.0
    for name, (la, lo) in KNOWN_LOCATIONS.items():
        d = haversine_km(lat, lon, la, lo)
        if d < best_dist:
            best_dist = d
            best_name = name.title()
    return best_name if best_dist <= 35 else f"{lat:.4f}°N, {lon:.4f}°E"


def normalize_timestamp(ts_raw: str) -> tuple[str | None, str | None, int]:
    """Return (timestamp_utc, month_key, missing_tz)."""
    raw = (ts_raw or "").strip()
    if not raw:
        return None, None, 1
    has_tz = bool(ISO_TZ_RE.search(raw))
    missing_tz = 0 if has_tz else 1
    cleaned = raw.replace("T", " ").replace("UTC", "+00:00").replace("IST", "+05:30").replace("Z", "+00:00")
    cleaned = re.sub(r"\s+\+", "+", cleaned)
    cleaned = re.sub(r"\s+-", "-", cleaned)

    dt: datetime | None = None
    for fmt in (
        "%Y-%m-%d %H:%M:%S%z",
        "%Y-%m-%d %H:%M%z",
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%d %H:%M",
        "%Y-%m-%d",
        "%d/%m/%Y %H:%M:%S",
        "%d/%m/%Y %H:%M",
    ):
        try:
            dt = datetime.strptime(cleaned, fmt)
            break
        except ValueError:
            continue

    if dt is None:
        try:
            dt = datetime.fromisoformat(cleaned)
        except ValueError:
            return None, None, 1

    if dt.tzinfo is None:
        # Preserve ambiguity: flag missing_tz=1, assume UTC only for chronological sorting
        dt_utc = dt.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt.astimezone(timezone.utc)

    return dt_utc.strftime("%Y-%m-%d %H:%M:%S UTC"), dt_utc.strftime("%Y-%m"), missing_tz


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return r * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def parse_evidence_bytes(
    filename: str,
    source_type: str,
    raw_bytes: bytes,
    user_note: str = "",
) -> list[dict[str, Any]]:
    """Parse TXT/chat, CSV, JSON, EML, PDF, Image, Audio/Voice Note, or Video into normalized records."""
    if not raw_bytes:
        return []
    ext = filename.lower().rsplit(".", 1)[-1] if "." in filename else "txt"
    source_type = classify_source_type(filename, source_type)
    parsed: list[dict[str, Any]] = []

    if ext in IMAGE_EXTS:
        meta = extract_image_evidence(filename, raw_bytes, user_note=user_note)
        lat = meta["gps"]["lat"] if meta.get("gps") else None
        lon = meta["gps"]["lon"] if meta.get("gps") else None
        loc = resolve_nearest_location(lat, lon) if (lat is not None and lon is not None) else ""
        if not loc and meta.get("embedded_text"):
            for loc_key in ("nhava sheva", "pune", "mumbai", "thane", "panvel", "vashi", "alibaug", "jnpt"):
                if loc_key in meta["embedded_text"].lower():
                    loc = loc_key.title()
                    lat, lon = resolve_coords(loc)
                    break
        summary_lines = [f"Image evidence ({meta['format']}, {meta['width'] or '?'}×{meta['height'] or '?'} px)"]
        if meta.get("camera"):
            summary_lines.append(f"Camera: {meta['camera']}")
        if meta.get("software"):
            summary_lines.append(f"Software: {meta['software']}")
        if meta.get("embedded_text"):
            summary_lines.append(meta["embedded_text"])
        else:
            summary_lines.append("No embedded OCR/caption text found. Add verified transcript notes if needed.")
        content = " | ".join(summary_lines)
        parsed.append(
            {
                "source_type": "Image",
                "record_ref": f"{filename}#IMG",
                "timestamp_raw": meta.get("timestamp_raw", ""),
                "sender": meta["exif"].get("Artist", "") or meta.get("camera", ""),
                "receiver": "",
                "location": loc,
                "lat": lat,
                "lon": lon,
                "amount_inr": extract_amount_inr(content),
                "content": content,
                "language": detect_language(meta.get("embedded_text") or content),
                "media_meta": meta,
            }
        )
    elif ext in AUDIO_EXTS:
        meta = extract_audio_evidence(filename, raw_bytes, user_note=user_note)
        lat = meta["gps"]["lat"] if meta.get("gps") else None
        lon = meta["gps"]["lon"] if meta.get("gps") else None
        loc = meta.get("location") or (resolve_nearest_location(lat, lon) if (lat is not None and lon is not None) else "")
        if not loc and meta.get("transcript"):
            for loc_key in ("nhava sheva", "pune", "mumbai", "thane", "panvel", "vashi", "alibaug", "jnpt"):
                if loc_key in meta["transcript"].lower():
                    loc = loc_key.title()
                    lat, lon = resolve_coords(loc)
                    break
        if loc and lat is None:
            lat, lon = resolve_coords(loc)
        tx = meta.get("transcript", "").strip()
        header = f"Voice Note ({meta['format']}, {meta['duration_sec']}s, {meta.get('sample_rate') or '?'} Hz)"
        content = f"{header} — Transcript: {tx}" if tx else f"{header} — Acoustic waveform indexed (no transcript attached)."
        parsed.append(
            {
                "source_type": "Voice Note",
                "record_ref": f"{filename}#AUD",
                "timestamp_raw": meta.get("timestamp_raw", ""),
                "sender": meta.get("sender", ""),
                "receiver": "",
                "location": loc,
                "lat": lat,
                "lon": lon,
                "amount_inr": extract_amount_inr(tx or content),
                "content": content,
                "language": detect_language(tx or content),
                "media_meta": meta,
            }
        )
    elif ext in VIDEO_EXTS:
        meta = extract_video_evidence(filename, raw_bytes, user_note=user_note)
        lat = meta["gps"]["lat"] if meta.get("gps") else None
        lon = meta["gps"]["lon"] if meta.get("gps") else None
        loc = meta.get("location") or (resolve_nearest_location(lat, lon) if (lat is not None and lon is not None) else "")
        tx = meta.get("transcript", "").strip()
        header = f"Video ({meta['format']}, {meta['duration_sec']}s, {meta.get('width') or '?'}×{meta.get('height') or '?'}, {meta.get('fps') or '?'} fps)"
        content = f"{header} — Notes: {tx}" if tx else header
        parsed.append(
            {
                "source_type": "Video",
                "record_ref": f"{filename}#VID",
                "timestamp_raw": meta.get("timestamp_raw", ""),
                "sender": meta["tags"].get("artist", ""),
                "receiver": "",
                "location": loc,
                "lat": lat,
                "lon": lon,
                "amount_inr": extract_amount_inr(content),
                "content": content,
                "language": detect_language(content),
                "media_meta": meta,
            }
        )
    elif ext in PDF_EXTS:
        meta = extract_pdf_evidence(filename, raw_bytes, user_note=user_note)
        body = meta.get("text", "").strip()
        if not body:
            content = f"PDF document ({meta['pages']} page(s)) — {meta.get('title') or filename}. No extractable text layer found."
            parsed.append(
                {
                    "source_type": "Document",
                    "record_ref": f"{filename}#P1",
                    "timestamp_raw": meta.get("timestamp_raw", ""),
                    "sender": meta.get("author", ""),
                    "receiver": "",
                    "location": "",
                    "lat": None,
                    "lon": None,
                    "amount_inr": None,
                    "content": content,
                    "language": "English",
                    "media_meta": meta,
                }
            )
        else:
            # Split multi-line PDF into meaningful indexed paragraphs / lines
            blocks = [b.strip() for b in re.split(r"\n{2,}", body) if b.strip()]
            if len(blocks) == 1:
                blocks = [body]
            for idx, blk in enumerate(blocks[:40], start=1):
                loc = ""
                for loc_key in ("nhava sheva", "pune", "mumbai", "thane", "panvel", "vashi", "alibaug", "jnpt"):
                    if loc_key in blk.lower():
                        loc = loc_key.title()
                        break
                lat, lon = resolve_coords(loc)
                parsed.append(
                    {
                        "source_type": "Document",
                        "record_ref": f"{filename}#S{idx}",
                        "timestamp_raw": meta.get("timestamp_raw", ""),
                        "sender": meta.get("author", ""),
                        "receiver": "",
                        "location": loc,
                        "lat": lat,
                        "lon": lon,
                        "amount_inr": extract_amount_inr(blk),
                        "content": blk,
                        "language": detect_language(blk),
                        "media_meta": meta if idx == 1 else {"kind": "pdf", "pages": meta["pages"], "title": meta["title"], "author": meta["author"]},
                    }
                )
    else:
        text = raw_bytes.decode("utf-8", errors="replace").strip()
        if not text:
            return []
        if ext == "json":
            obj = json.loads(text)
            items = obj if isinstance(obj, list) else obj.get("records", [obj])
            for idx, item in enumerate(items, start=1):
                if not isinstance(item, dict):
                    continue
                content = str(item.get("content") or item.get("message") or item.get("body") or json.dumps(item, ensure_ascii=False))
                ts_raw = str(item.get("timestamp") or item.get("timestamp_raw") or item.get("date") or "")
                location = str(item.get("location") or "")
                lat, lon = item.get("lat"), item.get("lon")
                if lat is None or lon is None:
                    lat, lon = resolve_coords(location)
                parsed.append(
                    {
                        "source_type": str(item.get("source_type") or source_type),
                        "record_ref": str(item.get("record_ref") or f"{filename}#{idx}"),
                        "timestamp_raw": ts_raw,
                        "sender": str(item.get("sender") or item.get("from") or ""),
                        "receiver": str(item.get("receiver") or item.get("to") or ""),
                        "location": location,
                        "lat": lat,
                        "lon": lon,
                        "amount_inr": item.get("amount_inr") or extract_amount_inr(content),
                        "content": content,
                        "language": str(item.get("language") or detect_language(content)),
                    }
                )
        elif ext in ("csv", "tsv"):
            delim = "\t" if ext == "tsv" else ","
            reader = csv.DictReader(io.StringIO(text), delimiter=delim)
            for idx, row in enumerate(reader, start=1):
                lower = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
                content = (
                    lower.get("content")
                    or lower.get("message")
                    or lower.get("description")
                    or lower.get("narration")
                    or " | ".join(f"{k}: {v}" for k, v in lower.items() if v)
                )
                ts_raw = lower.get("timestamp") or lower.get("date") or lower.get("time") or ""
                location = lower.get("location") or lower.get("city") or lower.get("tower") or ""
                lat, lon = resolve_coords(location)
                amt_str = lower.get("amount_inr") or lower.get("amount") or ""
                amt = None
                if amt_str:
                    try:
                        amt = float(re.sub(r"[^0-9.]", "", amt_str))
                    except ValueError:
                        amt = None
                parsed.append(
                    {
                        "source_type": lower.get("source_type") or source_type,
                        "record_ref": lower.get("record_ref") or f"{filename}:L{idx + 1}",
                        "timestamp_raw": ts_raw,
                        "sender": lower.get("sender") or lower.get("from") or lower.get("account") or "",
                        "receiver": lower.get("receiver") or lower.get("to") or lower.get("counterparty") or "",
                        "location": location,
                        "lat": lat,
                        "lon": lon,
                        "amount_inr": amt if amt is not None else extract_amount_inr(content),
                        "content": content,
                        "language": lower.get("language") or detect_language(content),
                    }
                )
        else:
            lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
            if ext == "eml" or (len(lines) >= 3 and any(ln.lower().startswith("subject:") for ln in lines[:10])):
                headers: dict[str, str] = {}
                body_lines: list[str] = []
                in_body = False
                for ln in text.splitlines():
                    if not in_body and ln.strip() == "":
                        in_body = True
                        continue
                    if not in_body and ":" in ln:
                        k, v = ln.split(":", 1)
                        headers[k.strip().lower()] = v.strip()
                    else:
                        body_lines.append(ln)
                body = "\n".join(body_lines).strip()
                subj = headers.get("subject", "")
                content = f"Subject: {subj}\n{body}" if subj else body
                loc = headers.get("x-location", "")
                lat, lon = resolve_coords(loc)
                parsed.append(
                    {
                        "source_type": "Email",
                        "record_ref": f"{filename}#1",
                        "timestamp_raw": headers.get("date", ""),
                        "sender": headers.get("from", ""),
                        "receiver": headers.get("to", ""),
                        "location": loc,
                        "lat": lat,
                        "lon": lon,
                        "amount_inr": extract_amount_inr(content),
                        "content": content,
                        "language": detect_language(content),
                    }
                )
            else:
                for idx, ln in enumerate(lines, start=1):
                    m = WHATSAPP_LINE_RE.match(ln)
                    if m:
                        ts_raw, sender, body = m.group(1), m.group(2).strip(), m.group(3).strip()
                    else:
                        ts_raw, sender, body = "", "", ln
                    loc = _scan_location_in_text(body)
                    lat, lon = resolve_coords(loc)
                    parsed.append(
                        {
                            "source_type": source_type,
                            "record_ref": f"{filename}:L{idx}",
                            "timestamp_raw": ts_raw,
                            "sender": sender,
                            "receiver": "",
                            "location": loc,
                            "lat": lat,
                            "lon": lon,
                            "amount_inr": extract_amount_inr(body),
                            "content": body,
                            "language": detect_language(body),
                        }
                    )

    now = utc_now_iso()
    normalized = []
    for item in parsed:
        ts_utc, month_key, missing_tz = normalize_timestamp(item.get("timestamp_raw", ""))
        flags = []
        if missing_tz:
            flags.append("missing_tz")
        if item.get("amount_inr"):
            flags.append("inr_ref")
        content_lower = (item.get("content") or "").lower()
        if any(t in content_lower for t in ("neeli file", "blue file", "नीली फाइल")):
            flags.append("phrase_shift")
        mm = item.get("media_meta") or {}
        if mm.get("kind") in ("image", "audio", "video", "pdf"):
            flags.append(f"media_{mm['kind']}")
        if mm.get("gps"):
            flags.append("exif_gps")
        rec_id = f"REC-{uuid.uuid4().hex[:8].upper()}"
        rec_hash = sha256_text(f"{item['record_ref']}|{item['timestamp_raw']}|{item['content']}")
        normalized.append(
            {
                "id": rec_id,
                "source_type": item["source_type"],
                "record_ref": item["record_ref"],
                "timestamp_raw": item["timestamp_raw"],
                "timestamp_utc": ts_utc,
                "month_key": month_key,
                "missing_tz": missing_tz,
                "sender": item["sender"],
                "receiver": item["receiver"],
                "location": item["location"],
                "lat": item["lat"],
                "lon": item["lon"],
                "language": item["language"],
                "content": item["content"],
                "amount_inr": item["amount_inr"],
                "flags_json": json.dumps(flags),
                "media_meta_json": json.dumps(mm, ensure_ascii=False),
                "record_hash": rec_hash,
                "created_at": now,
            }
        )
    return normalized


def _scan_location_in_text(text: str) -> str:
    low = (text or "").lower()
    for loc_key in sorted(KNOWN_LOCATIONS.keys(), key=len, reverse=True):
        if re.search(rf"\b{re.escape(loc_key)}\b", low):
            return loc_key.title()
    return ""


def build_fts_query(raw_query: str, expand_synonyms: bool, synonym_groups: list[dict[str, Any]]) -> tuple[str, list[str]]:
    """Build a safe SQLite FTS5 MATCH query, optionally expanding multilingual synonyms."""
    q = (raw_query or "").strip()
    if not q:
        return "", []
    # Escape embedded quotes for FTS5 safety
    safe_q = q.replace('"', ' ').strip()
    expanded_terms: list[str] = [safe_q]
    if expand_synonyms:
        q_low = safe_q.lower()
        for grp in synonym_groups:
            terms = [t.strip() for t in grp.get("terms", []) if t.strip()]
            if any(t.lower() in q_low or q_low in t.lower() for t in terms):
                for t in terms:
                    if t.lower() != q_low and t not in expanded_terms:
                        expanded_terms.append(t)

    parts = []
    for term in expanded_terms:
        tokens = [tok for tok in re.split(r"\s+", term.strip()) if tok]
        if not tokens:
            continue
        if len(tokens) == 1:
            parts.append(f'"{tokens[0]}"*')
        else:
            phrase = " ".join(tokens)
            parts.append(f'"{phrase}"')
    if not parts:
        return "", []
    return " OR ".join(parts), expanded_terms


def run_case_analysis(conn: Any, case_id: str) -> dict[str, Any]:
    """Re-scan records for cross-source conflicts & refresh conflict counts cleanly."""
    rows = conn.execute(
        "SELECT * FROM records WHERE case_id = ? AND timestamp_utc IS NOT NULL AND lat IS NOT NULL AND lon IS NOT NULL ORDER BY timestamp_utc ASC",
        (case_id,),
    ).fetchall()

    existing_pairs = {
        tuple(sorted([r["record_a_id"], r["record_b_id"]]))
        for r in conn.execute("SELECT record_a_id, record_b_id FROM conflicts WHERE case_id = ?", (case_id,)).fetchall()
    }

    new_conflicts = 0
    now = utc_now_iso()
    for i in range(len(rows)):
        a = rows[i]
        try:
            dt_a = datetime.strptime(a["timestamp_utc"], "%Y-%m-%d %H:%M:%S UTC")
        except ValueError:
            continue
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if a["sender"] and b["sender"] and a["sender"].lower() != b["sender"].lower():
                continue
            try:
                dt_b = datetime.strptime(b["timestamp_utc"], "%Y-%m-%d %H:%M:%S UTC")
            except ValueError:
                continue
            delta_min = abs((dt_b - dt_a).total_seconds()) / 60.0
            if delta_min > 90:
                break
            dist_km = haversine_km(a["lat"], a["lon"], b["lat"], b["lon"])
            if dist_km >= 75:
                pair = tuple(sorted([a["id"], b["id"]]))
                if pair in existing_pairs:
                    continue
                existing_pairs.add(pair)
                cid = f"CNF-{uuid.uuid4().hex[:6].upper()}"
                conn.execute(
                    """
                    INSERT INTO conflicts (
                        id, case_id, title, conflict_type, severity,
                        record_a_id, record_b_id, distance_km, time_delta_minutes,
                        description, alternative_explanation, status, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?)
                    """,
                    (
                        cid,
                        case_id,
                        f"Timestamp / Location Conflict: {a['location']} vs {b['location']}",
                        "Spatiotemporal",
                        "High",
                        a["id"],
                        b["id"],
                        round(dist_km, 1),
                        round(delta_min, 1),
                        (
                            f"Two records linked to {a['sender'] or 'same entity'} place activity "
                            f"{round(dist_km, 1)} km apart within {round(delta_min, 1)} minutes."
                        ),
                        "Possible shared handset, VPN/cell-tower handover artifact, or missing timezone offset.",
                        now,
                    ),
                )
                new_conflicts += 1

    # Backfill missing location/coords on imported text lines if they mention known cities
    all_recs = [dict(r) for r in conn.execute("SELECT * FROM records WHERE case_id = ?", (case_id,)).fetchall()]
    for rec in all_recs:
        if (rec["lat"] is None or rec["lon"] is None) and not rec.get("location"):
            found_loc = _scan_location_in_text(rec.get("content", ""))
            if found_loc:
                la, lo = resolve_coords(found_loc)
                if la is not None and lo is not None:
                    conn.execute(
                        "UPDATE records SET location = ?, lat = ?, lon = ? WHERE id = ?",
                        (found_loc, la, lo, rec["id"]),
                    )
                    rec["location"], rec["lat"], rec["lon"] = found_loc, la, lo

    # 1. Refresh all seeded Pattern Clusters so new evidence immediately appears in Pattern Lab
    def _upsert_cluster(cid: str, title: str, ptype: str, sev: str, rids: list[str], summary: str, rationale: str, terms: list[str], status: str = "Hypothesis") -> int:
        if not rids:
            return 0
        src_types = {r["source_type"] for r in all_recs if r["id"] in set(rids)}
        cross = max(1, len(src_types))
        ex = conn.execute("SELECT id FROM pattern_clusters WHERE id = ? AND case_id = ?", (cid, case_id)).fetchone()
        if ex:
            conn.execute(
                """
                UPDATE pattern_clusters
                SET record_ids_json = ?, cross_source_matches = MAX(cross_source_matches, ?), summary = ?
                WHERE id = ? AND case_id = ?
                """,
                (json.dumps(sorted(set(rids))), cross, summary, cid, case_id),
            )
            return 0
        conn.execute(
            """
            INSERT INTO pattern_clusters (
                id, case_id, title, pattern_type, severity, cross_source_matches,
                summary, rationale, terms_json, record_ids_json, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                cid, case_id, title, ptype, sev, cross,
                summary, rationale, json.dumps(terms, ensure_ascii=False),
                json.dumps(sorted(set(rids))), status, now,
            ),
        )
        return 1

    new_clusters = 0
    phrase_rows = [
        r for r in all_recs
        if any(t in (r["content"] or "").lower() for t in ("neeli file", "blue file", "नीली फाइल"))
    ]
    if phrase_rows:
        p_srcs = sorted({r["source_type"] for r in phrase_rows})
        new_clusters += _upsert_cluster(
            "PAT-BLUE-FILE",
            "Multilingual Phrase Shift: 'neeli file / blue file / नीली फाइल'",
            "Phrase Shift",
            "High",
            [r["id"] for r in phrase_rows],
            f"{len(phrase_rows)} matching references across {len(p_srcs)} source type(s): {', '.join(p_srcs)}.",
            "Cross-script references cluster tightly around inspection edits and disbursements; verify whether routine office filing explains usage.",
            ["neeli file", "blue file", "नीली फाइल"],
        )

    fin_rows = [r for r in all_recs if r.get("amount_inr") or re.search(r"\b(txn-\w+|neft|rtgs|upi)\b", (r["content"] or "").lower())]
    if len(fin_rows) >= 2:
        f_srcs = sorted({r["source_type"] for r in fin_rows})
        conn.execute(
            "UPDATE pattern_clusters SET record_ids_json = ?, cross_source_matches = MAX(cross_source_matches, ?) WHERE case_id = ? AND id = 'PAT-FIN-PROX'",
            (json.dumps([r["id"] for r in fin_rows]), max(1, len(f_srcs)), case_id),
        )

    tz_rows = [r for r in all_recs if r.get("missing_tz") == 1]
    if tz_rows:
        conn.execute(
            "UPDATE pattern_clusters SET record_ids_json = ?, summary = ? WHERE case_id = ? AND id = 'PAT-TZ-OMIT'",
            (
                json.dumps([r["id"] for r in tz_rows]),
                f"{len(tz_rows)} of {len(all_recs)} source records lack explicit UTC/IST offset markers in raw exports, creating ±5.5-hour ordering ambiguity if mixed with UTC logs.",
                case_id,
            ),
        )

    late_rows = [r for r in all_recs if _is_late_night(r.get("timestamp_raw") or "", r.get("timestamp_utc"))]
    if late_rows:
        l_srcs = sorted({r["source_type"] for r in late_rows})
        conn.execute(
            "UPDATE pattern_clusters SET record_ids_json = ?, cross_source_matches = MAX(cross_source_matches, ?), summary = ? WHERE case_id = ? AND id = 'PAT-LATE-BURST'",
            (
                json.dumps([r["id"] for r in late_rows]),
                max(1, len(l_srcs)),
                f"{len(late_rows)} operational records occur between 21:00 and 04:59 local time across {', '.join(l_srcs)}.",
                case_id,
            ),
        )

    port_rows = [r for r in all_recs if re.search(r"\b(gate\s*3|seal|mrku-\d+|container)\b", (r["content"] or "").lower())]
    if port_rows:
        conn.execute(
            "UPDATE pattern_clusters SET record_ids_json = ?, cross_source_matches = MAX(cross_source_matches, ?) WHERE case_id = ? AND id = 'PAT-PORT-SEAL'",
            (json.dumps([r["id"] for r in port_rows]), len({r["source_type"] for r in port_rows}), case_id),
        )

    # Auto-cluster multimodal exhibits (Image / Voice Note / Document / Video)
    media_rows = [r for r in all_recs if r["source_type"] in ("Image", "Voice Note", "Document", "Video")]
    if media_rows:
        m_srcs = sorted({r["source_type"] for r in media_rows})
        new_clusters += _upsert_cluster(
            "PAT-AUTO-MEDIA",
            "Multimodal Exhibits Indexed (Photo / Voice / PDF / Video)",
            "Multimodal Correlation",
            "Medium",
            [r["id"] for r in media_rows],
            f"{len(media_rows)} multimedia exhibit(s) preserved and cross-indexed across {', '.join(m_srcs)} with EXIF/metadata/transcript correlation.",
            "Binary exhibits require human inspection of originals and verified transcripts alongside structured logs.",
            m_srcs,
            status="Verified Fact",
        )

    # Auto-cluster perceptual duplicate images (dHash Hamming <= 8)
    img_hashes: list[tuple[str, str, str]] = []
    for r in all_recs:
        if r["source_type"] == "Image":
            try:
                mm = json.loads(r.get("media_meta_json") or "{}")
                if mm.get("dhash"):
                    img_hashes.append((r["id"], r["record_ref"], mm["dhash"]))
            except Exception:
                pass
    dup_ids: set[str] = set()
    for i in range(len(img_hashes)):
        for j in range(i + 1, len(img_hashes)):
            if bin(int(img_hashes[i][2], 16) ^ int(img_hashes[j][2], 16)).count("1") <= 8:
                dup_ids.add(img_hashes[i][0])
                dup_ids.add(img_hashes[j][0])
    if dup_ids:
        new_clusters += _upsert_cluster(
            "PAT-AUTO-DUP-IMG",
            "Near-Duplicate Image Exhibits Detected (Perceptual dHash)",
            "Media Integrity",
            "Medium",
            sorted(dup_ids),
            f"{len(dup_ids)} image exhibits share near-identical perceptual 64-bit dHash fingerprints across separate imports.",
            "Could indicate innocent forwarding/re-saving across chats OR deliberate re-submission of the same exhibit.",
            ["dHash"],
            status="Needs Verification",
        )

    # 2. Refresh Leads with newly matched records + auto-draft Hypothesis Leads for strong discoveries
    new_leads = 0

    def _merge_lead_records(lead_id: str, extra_ids: list[str]) -> None:
        if not extra_ids:
            return
        lrow = conn.execute("SELECT supporting_record_ids_json FROM leads WHERE id = ? AND case_id = ?", (lead_id, case_id)).fetchone()
        if not lrow:
            return
        cur = json.loads(lrow["supporting_record_ids_json"] or "[]")
        merged = list(dict.fromkeys(cur + extra_ids))
        if len(merged) != len(cur):
            conn.execute(
                "UPDATE leads SET supporting_record_ids_json = ?, updated_at = ? WHERE id = ? AND case_id = ?",
                (json.dumps(merged), now, lead_id, case_id),
            )

    def _ensure_auto_lead(lid: str, title: str, priority: str, rationale: str, action: str, supp_ids: list[str], alt: str) -> None:
        nonlocal new_leads
        ex = conn.execute("SELECT id FROM leads WHERE id = ? AND case_id = ?", (lid, case_id)).fetchone()
        if ex:
            _merge_lead_records(lid, supp_ids)
            return
        conn.execute(
            """
            INSERT INTO leads (
                id, case_id, title, priority, status, epistemic_label,
                rationale, recommended_action, supporting_record_ids_json,
                contradictory_record_ids_json, alternative_explanation,
                reviewer_notes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'Pending Review', 'Hypothesis', ?, ?, ?, '[]', ?, '', ?, ?)
            """,
            (lid, case_id, title, priority, rationale, action, json.dumps(sorted(set(supp_ids))), alt, now, now),
        )
        new_leads += 1

    _merge_lead_records("LEAD-1D2B4A", [r["id"] for r in phrase_rows])
    _merge_lead_records("LEAD-5209D6", [r["id"] for r in fin_rows if r["source_type"] in ("Ledger", "Document", "Image")])
    _merge_lead_records("LEAD-D70E1E", [r["id"] for r in tz_rows[:25]])

    if dup_ids:
        _ensure_auto_lead(
            "LEAD-DUP-IMG",
            "Verify near-duplicate image exhibits sharing perceptual dHash fingerprint",
            "Medium",
            f"Perceptual hashing flagged {len(dup_ids)} image records as visually identical or near-identical across separate evidence imports.",
            "Compare raw SHA-256 hashes, EXIF metadata, and custody sources to confirm whether images were forwarded or duplicated.",
            sorted(dup_ids),
            "Legitimate forwarding between WhatsApp/email threads or backup re-export commonly produces identical visual hashes.",
        )

    # Auto-create pattern cluster + lead for the top strong untracked code-word discovery (score >= 70, 2+ sources)
    cw_scan = detect_codeword_candidates(conn, case_id, min_hits=2, max_results=6)
    top_untracked = [c for c in cw_scan["candidates"] if not c["already_tracked"] and c["score"] >= 70 and c["source_spread"] >= 2]
    for cand in top_untracked[:1]:
        slug = re.sub(r"[^A-Z0-9]+", "", cand["term"].upper())[:10] or "TERM"
        pat_id = f"PAT-CW-{slug}"
        new_clusters += _upsert_cluster(
            pat_id,
            f"Auto-Discovered Phrase Anomaly: '{cand['term']}'",
            "Code-Word Candidate",
            cand["risk_band"],
            cand["record_ids"],
            f"Statistical anomaly score {cand['score']}/100 across {cand['source_spread']} sources ({', '.join(cand['sources'])}). {cand['rationale']}.",
            cand["alternative_explanation"],
            cand["variants"],
            status="Hypothesis",
        )
        _ensure_auto_lead(
            f"LEAD-CW-{slug}",
            f"Review auto-discovered phrase \"{cand['term']}\" (score {cand['score']}/100 across {cand['source_spread']} sources)",
            cand["risk_band"],
            f"Unsupervised offline analysis flagged \"{cand['term']}\" without any hardcoded keyword list: {cand['rationale']}.",
            f"Inspect all {cand['hits']} linked records in full context and evaluate benign operational explanations before taking action.",
            cand["record_ids"],
            cand["alternative_explanation"],
        )

    # 3. Dynamic Ontology Graph Sync (persisted to SQLite entities & entity_edges — Palantir-style!)
    ont_stats = _sync_ontology_graph(conn, case_id, all_recs, top_untracked[:2])

    total_clusters = conn.execute(
        "SELECT COUNT(*) FROM pattern_clusters WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    total_conflicts = conn.execute(
        "SELECT COUNT(*) FROM conflicts WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    total_leads = conn.execute(
        "SELECT COUNT(*) FROM leads WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    missing_tz_count = conn.execute(
        "SELECT COUNT(*) FROM records WHERE case_id = ? AND missing_tz = 1", (case_id,)
    ).fetchone()[0]
    return {
        "new_conflicts_detected": new_conflicts,
        "new_clusters_created": new_clusters,
        "new_leads_created": new_leads,
        "ontology_entities": ont_stats["entities"],
        "ontology_edges": ont_stats["edges"],
        "new_entities": ont_stats["new_entities"],
        "new_edges": ont_stats["new_edges"],
        "total_clusters": total_clusters,
        "total_conflicts": total_conflicts,
        "total_leads": total_leads,
        "missing_tz_records": missing_tz_count,
    }


def _sync_ontology_graph(
    conn: Any,
    case_id: str,
    all_recs: list[dict[str, Any]],
    top_candidates: list[dict[str, Any]],
) -> dict[str, int]:
    """Extract and persist real Ontology Objects + Relationships from ALL case records."""
    existing_ents = {
        r["id"]: dict(r)
        for r in conn.execute("SELECT * FROM entities WHERE case_id = ?", (case_id,)).fetchall()
    }
    label_to_id = {e["label"].strip().lower(): eid for eid, e in existing_ents.items()}
    # Aliases so seeded entities merge seamlessly with newly imported records
    aliases: dict[str, str] = {}
    for eid, e in existing_ents.items():
        low = e["label"].lower()
        first_tok = low.split()[0]
        if e["entity_type"] == "Person" and len(first_tok) >= 4:
            aliases[first_tok] = eid
        if "blue file" in low:
            aliases["blue file"] = eid
            aliases["neeli file"] = eid
            aliases["नीली फाइल"] = eid
        if "nhava sheva" in low or "jnpt" in low:
            aliases["nhava sheva"] = eid
            aliases["nhava sheva / jnpt"] = eid
            aliases["jnpt"] = eid
        if "pune" in low:
            aliases["pune"] = eid
            aliases["shivajinagar, pune"] = eid

    ent_records: dict[str, set[str]] = {
        eid: set(json.loads(e.get("record_ids_json") or "[]"))
        for eid, e in existing_ents.items()
    }
    new_entities = 0

    def ensure_entity(label: str, etype: str, role: str, rid: str, force_id: str = "") -> str:
        nonlocal new_entities
        clean = label.strip()[:36]
        key = clean.lower()
        if force_id and force_id in existing_ents:
            eid = force_id
        elif key in label_to_id:
            eid = label_to_id[key]
        elif key in aliases:
            eid = aliases[key]
        else:
            first_word = key.split()[0] if etype == "Person" else ""
            if first_word in aliases:
                eid = aliases[first_word]
            else:
                slug = re.sub(r"[^A-Z0-9]+", "", clean.upper())[:10] or uuid.uuid4().hex[:6].upper()
                prefix = {"Person": "P", "Location": "L", "Account": "A", "Device": "D", "Media": "M", "Phrase": "C"}.get(etype, "X")
                eid = force_id or f"ENT-{prefix}-{slug}"
                if eid in existing_ents:
                    eid = f"{eid}-{uuid.uuid4().hex[:3].upper()}"
                conn.execute(
                    "INSERT INTO entities (id, case_id, label, entity_type, role, record_ids_json) VALUES (?, ?, ?, ?, ?, ?)",
                    (eid, case_id, clean, etype, role, json.dumps([rid])),
                )
                existing_ents[eid] = {"id": eid, "label": clean, "entity_type": etype, "role": role}
                label_to_id[key] = eid
                ent_records[eid] = set()
                new_entities += 1
        ent_records.setdefault(eid, set()).add(rid)
        return eid

    pair_records: dict[tuple[str, str], tuple[str, set[str]]] = {}

    def link(a: str, b: str, rel: str, rid: str) -> None:
        if not a or not b or a == b:
            return
        k = (a, b) if a < b else (b, a)
        if k not in pair_records:
            pair_records[k] = (rel, set())
        pair_records[k][1].add(rid)

    txn_re = re.compile(r"\b(TXN-\d{4,10})\b", re.IGNORECASE)
    cont_re = re.compile(r"\b(IMSI-[A-Z0-9-]+|[A-Z]{4}-\d{6})\b")

    for rec in all_recs:
        rid = rec["id"]
        txt = rec.get("content") or ""
        linked_in_rec: list[str] = []

        sender = (rec.get("sender") or "").strip()
        if sender and len(sender) >= 3 and not re.match(r"^(alert-sms|tower-|bank-alert|port-alert|harbour ledger)", sender, re.I):
            sid = ensure_entity(sender.split("<")[0].strip(), "Person", "Extracted Actor", rid)
            linked_in_rec.append(sid)

        loc = (rec.get("location") or "").strip()
        if loc:
            lid = ensure_entity(loc, "Location", "Extracted Location", rid)
            linked_in_rec.append(lid)

        if rec["source_type"] in ("Image", "Voice Note", "Document", "Video"):
            fname = rec["record_ref"].split("#")[0]
            mid = ensure_entity(fname[:28], "Media", f"{rec['source_type']} exhibit", rid)
            linked_in_rec.append(mid)

        for tm in txn_re.findall(txt):
            tid = ensure_entity(tm.upper(), "Account", "Transaction Ref", rid)
            linked_in_rec.append(tid)

        for cm in cont_re.findall(txt):
            did = ensure_entity(cm.upper(), "Device", "Device / Container ID", rid)
            linked_in_rec.append(did)

        if any(t in txt.lower() for t in ("neeli file", "blue file", "नीली फाइल")):
            bid = ensure_entity("Blue File / नीली फाइल", "Phrase", "Tracked Phrase Cluster", rid)
            linked_in_rec.append(bid)

        # Link any discovered candidate phrase nodes mentioned in this record
        for cand in top_candidates:
            if rid in cand.get("record_ids", []):
                cid_ent = ensure_entity(
                    f"Candidate: '{cand['term']}'",
                    "Phrase",
                    f"Auto-discovered (score {cand['score']})",
                    rid,
                    force_id=f"ENT-CW-{re.sub(r'[^A-Z0-9]+', '', cand['term'].upper())[:8]}",
                )
                linked_in_rec.append(cid_ent)

        # Connect actor to every other object in the same record
        uniq = list(dict.fromkeys(linked_in_rec))
        if len(uniq) >= 2:
            hub = uniq[0]
            for other in uniq[1:]:
                rel = rec["source_type"].lower() if rec["source_type"] in ("Image", "Voice Note", "Document", "Video") else "co-occurs"
                link(hub, other, rel, rid)

    # Persist updated record_ids_json on all entities
    for eid, rset in ent_records.items():
        conn.execute(
            "UPDATE entities SET record_ids_json = ? WHERE id = ? AND case_id = ?",
            (json.dumps(sorted(rset)), eid, case_id),
        )

    # Merge new edges into entity_edges without duplicating existing seeded edges
    existing_edges = {}
    for er in conn.execute("SELECT * FROM entity_edges WHERE case_id = ?", (case_id,)).fetchall():
        k = (er["source_id"], er["target_id"]) if er["source_id"] < er["target_id"] else (er["target_id"], er["source_id"])
        existing_edges[k] = dict(er)

    new_edges = 0
    for (a, b), (rel, rset) in pair_records.items():
        if (a, b) in existing_edges:
            cur_rids = set(json.loads(existing_edges[(a, b)]["record_ids_json"] or "[]"))
            merged = sorted(cur_rids | rset)
            if len(merged) != len(cur_rids):
                conn.execute(
                    "UPDATE entity_edges SET record_ids_json = ?, weight = MAX(weight, ?) WHERE id = ?",
                    (json.dumps(merged), min(6, len(merged)), existing_edges[(a, b)]["id"]),
                )
        else:
            gid = f"EDG-A-{uuid.uuid4().hex[:6].upper()}"
            conn.execute(
                "INSERT INTO entity_edges (id, case_id, source_id, target_id, relation, weight, record_ids_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (gid, case_id, a, b, f"{len(rset)}× {rel}" if len(rset) > 1 else rel, min(6, 1 + len(rset)), json.dumps(sorted(rset))),
            )
            new_edges += 1

    total_ents = conn.execute("SELECT COUNT(*) FROM entities WHERE case_id = ?", (case_id,)).fetchone()[0]
    total_edges = conn.execute("SELECT COUNT(*) FROM entity_edges WHERE case_id = ?", (case_id,)).fetchone()[0]
    return {"entities": total_ents, "edges": total_edges, "new_entities": new_entities, "new_edges": new_edges}


# ---------------------------------------------------------------------------
# Offline Statistical Candidate Code-Word / Euphemism Detector
# ---------------------------------------------------------------------------

# Functional stopwords (English + Hinglish + Hindi Devanagari) — NO domain nouns removed
_STOPWORDS = {
    # English
    "the", "and", "for", "that", "this", "with", "from", "have", "has", "had",
    "will", "would", "could", "should", "been", "being", "were", "was", "are",
    "not", "but", "into", "onto", "over", "under", "about", "after", "before",
    "once", "until", "than", "then", "also", "just", "only", "same", "more",
    "some", "such", "all", "any", "each", "both", "very", "here", "there",
    "when", "where", "while", "what", "which", "who", "your", "our", "their",
    "its", "his", "her", "you", "they", "them", "she", "him", "via", "per",
    "can", "may", "might", "must", "need", "needs", "note", "please", "team",
    "check", "sent", "send", "shared", "asked", "logged", "noted", "recorded",
    "synthetic", "demo", "alert", "ref", "subject", "attached", "updated",
    "completed", "confirmed", "confirming", "reminder", "requested", "before",
    "every", "above", "below", "between", "against", "under", "routine",
    "monthly", "quarterly", "final", "pending", "matching", "cleanly", "local",
    "days", "morning", "evening", "afternoon", "today", "tomorrow", "friday",
    "monday", "tuesday", "wednesday", "thursday", "saturday", "sunday",
    "march", "april", "june", "jan", "feb", "may", "jul", "aug", "sep", "oct",
    "nov", "dec", "inr", "neft", "rtgs", "upi", "msg", "sms", "txn",
    "near", "around", "inside", "outside", "ready", "next", "back", "open",
    "main", "done", "second", "first", "third", "copy", "copies", "sheet",
    # Hinglish
    "hai", "hain", "tha", "thi", "the", "ho", "hua", "hue", "hui", "kar", "karo",
    "karna", "kardo", "karke", "liya", "liye", "diya", "dunga", "dena", "dega",
    "bhej", "bhejo", "bheja", "aaj", "kal", "abhi", "mein", "me", "par", "pe",
    "se", "ka", "ki", "ke", "ko", "aur", "ya", "bhi", "to", "hi", "nahi", "mat",
    "bhai", "yaar", "sir", "ji", "sab", "kuch", "wala", "wali", "wale", "theek",
    "thik", "haan", "lekin", "kyunki", "baad", "pehle", "wahi", "yahan", "wahan",
    "dekh", "dekho", "likho", "bata", "batao", "rakho", "rakhna", "padega",
    "lag", "rahe", "raha", "rahi", "gaya", "gayi", "gaye", "hoon", "main",
    "thodi", "der", "karta", "aane", "aaya", "aao", "jaao", "nikal", "apna",
    "apne", "apni", "usne", "iska", "uska", "hisaab", "hisab", "paisa", "paise",
    "subah", "shaam", "raat", "leke", "sath", "saath", "hona", "denge", "di",
    "de", "lo", "kar", "gayi", "tha", "hua", "bol", "bola", "kaha",
    # Hindi Devanagari
    "है", "हैं", "था", "थी", "थे", "का", "की", "के", "को", "में", "पर", "से",
    "और", "या", "भी", "तो", "ही", "नहीं", "यह", "वह", "एक", "लिए", "साथ",
    "कर", "करें", "किया", "गया", "गई", "हो", "हुआ", "हुई", "तक", "कि", "ताकि",
    "कृपया", "आज", "कल", "शाम", "सुबह", "भेज", "दें", "सके", "रहे", "रहा",
    "पूरा", "गया", "सकता", "मिलान", "जोड़", "प्रति",
}

_SECRECY_CUES = {
    "delete", "destroy", "alag", "duplicate", "missing", "unrecognized",
    "handwritten", "cash", "secret", "quiet", "night", "raat", "urgent",
    "mat", "without", "override", "private", "burn", "dispose", "hold",
    "late", "clear", "offbook", "direct", "seedha", "packet", "envelope",
    "token", "code", "box", "parcel",
}

_TOKEN_RE = re.compile(r"[\u0900-\u097F]+|[A-Za-z][A-Za-z0-9_-]*")


def _extract_tokens(text: str) -> list[str]:
    """Tokenize Unicode Devanagari + Latin words, keeping real nouns intact."""
    raw_tokens = _TOKEN_RE.findall((text or "").lower())
    out: list[str] = []
    for tok in raw_tokens:
        # Ignore pure IDs/refs like mrku-441029, va-312, kh-204, imsi-synth-7712, or 1-char Latin
        if re.match(r"^[a-z0-9_-]*\d+[a-z0-9_-]*$", tok) and tok not in {"gate"}:
            continue
        if len(tok) < 2:
            continue
        if re.match(r"^[a-z]+$", tok) and len(tok) < 3:
            continue
        out.append(tok)
    return out


def _translit_skeleton(term: str) -> str:
    """Conservative phonetic skeleton for grouping minor Hinglish spelling variants (e.g. saaman/saman)."""
    if DEVANAGARI_RE.search(term):
        return term
    parts = []
    for w in term.split():
        w = re.sub(r"aa+", "a", w)
        w = re.sub(r"ee+", "i", w)
        w = re.sub(r"oo+", "u", w)
        w = re.sub(r"(.)\1+", r"\1", w)
        parts.append(w)
    return " ".join(parts)


def _is_late_night(ts_raw: str, ts_utc: str | None) -> bool:
    """Check if record timestamp falls in 21:00–04:59 local time."""
    if ts_raw:
        m = re.search(r"\b(\d{2}):(\d{2})(?::\d{2})?", ts_raw)
        if m:
            hr = int(m.group(1))
            # If raw explicitly says UTC/Z, shift +5:30 to IST for local-night heuristic
            if re.search(r"(?:UTC|Z)\s*$", ts_raw, re.IGNORECASE):
                hr = (hr + 5) % 24
            return hr >= 21 or hr < 5
    if ts_utc:
        m = re.search(r"\b(\d{2}):(\d{2}):\d{2}\s+UTC", ts_utc)
        if m:
            hr = (int(m.group(1)) + 5) % 24
            return hr >= 21 or hr < 5
    return False


def detect_codeword_candidates(
    conn: Any,
    case_id: str,
    min_hits: int = 2,
    max_results: int = 12,
) -> dict[str, Any]:
    """Discover potential unknown code words / euphemisms purely via offline statistics.

    Uses NO hardcoded code-word list: ranks recurring unigrams/bigrams by:
      - ±24h proximity to INR ledger disbursements / financial references (lift vs baseline)
      - Cross-source spread (Messages, SMS / Tower, Ledger, Email)
      - Late-night activity concentration (21:00–04:59 local)
      - Co-occurrence with secrecy / urgency cues
      - Closed speaker-group concentration
    """
    rows = conn.execute(
        """
        SELECT id, source_type, timestamp_raw, timestamp_utc, sender, receiver,
               location, language, content, amount_inr
        FROM records
        WHERE case_id = ?
        ORDER BY COALESCE(timestamp_utc, '9999') ASC, id ASC
        """,
        (case_id,),
    ).fetchall()

    if not rows:
        return {"candidates": [], "total_records_scanned": 0, "baseline_inr_rate": 0.0, "method": "Offline Statistical Co-Occurrence & Burst Scoring"}

    # Parse timestamps for ±24h financial proximity lookup
    ledger_times: list[datetime] = []
    rec_info: list[dict[str, Any]] = []
    for r in rows:
        dt = None
        if r["timestamp_utc"]:
            try:
                dt = datetime.strptime(r["timestamp_utc"], "%Y-%m-%d %H:%M:%S UTC")
            except ValueError:
                dt = None
        if (r["source_type"] == "Ledger" or (r["amount_inr"] or 0) > 0) and dt is not None:
            ledger_times.append(dt)
        rec_info.append({**dict(r), "dt": dt})

    # Determine per-record contextual flags
    inr_prox_total = 0
    for info in rec_info:
        txt_low = (info["content"] or "").lower()
        direct_fin = bool(
            info["amount_inr"]
            or info["source_type"] == "Ledger"
            or re.search(r"\b(inr|neft|rtgs|upi|payment|settlement|transfer|amount|txn|₹)\b", txt_low)
        )
        near_ledger = False
        if not direct_fin and info["dt"] is not None:
            for lt in ledger_times:
                if abs((info["dt"] - lt).total_seconds()) <= 86400:
                    near_ledger = True
                    break
        info["is_inr_prox"] = direct_fin or near_ledger
        if info["is_inr_prox"]:
            inr_prox_total += 1

        info["is_late"] = _is_late_night(info["timestamp_raw"] or "", info["timestamp_utc"])
        raw_toks = _TOKEN_RE.findall(txt_low)
        info["has_cue"] = any(t in _SECRECY_CUES for t in raw_toks)
        info["tokens"] = _extract_tokens(info["content"] or "")

    baseline_inr_rate = max(0.05, inr_prox_total / max(1, len(rec_info)))
    baseline_late_rate = max(0.04, sum(1 for x in rec_info if x["is_late"]) / max(1, len(rec_info)))

    # Accumulate stats grouped by conservative transliteration skeleton
    stats: dict[str, dict[str, Any]] = {}

    def register(surface: str, info: dict[str, Any], is_bigram: bool) -> None:
        skel = _translit_skeleton(surface)
        if skel not in stats:
            stats[skel] = {
                "skeleton": skel,
                "variants": {},
                "record_ids": set(),
                "sources": set(),
                "senders": set(),
                "languages": set(),
                "is_bigram": is_bigram,
                "inr_hits": 0,
                "late_hits": 0,
                "cue_hits": 0,
            }
        entry = stats[skel]
        entry["variants"][surface] = entry["variants"].get(surface, 0) + 1
        if info["id"] in entry["record_ids"]:
            return
        entry["record_ids"].add(info["id"])
        entry["sources"].add(info["source_type"])
        if info["sender"]:
            entry["senders"].add(info["sender"])
        entry["languages"].add(info["language"])
        if info["is_inr_prox"]:
            entry["inr_hits"] += 1
        if info["is_late"]:
            entry["late_hits"] += 1
        if info["has_cue"]:
            entry["cue_hits"] += 1

    for info in rec_info:
        toks = info["tokens"]
        # Unigrams (exclude stopwords)
        for t in toks:
            if t not in _STOPWORDS:
                register(t, info, is_bigram=False)
        # Bigrams (at least both non-stopword, or color/adj + noun)
        for i in range(len(toks) - 1):
            a, b = toks[i], toks[i + 1]
            if a in _STOPWORDS or b in _STOPWORDS:
                continue
            if a == b:
                continue
            register(f"{a} {b}", info, is_bigram=True)

    # Check which terms are ALREADY in user-configured synonym clusters (still show, labeled!)
    known_terms: set[str] = set()
    try:
        syn_row = conn.execute("SELECT value_json FROM settings WHERE key = 'synonym_groups'").fetchone()
        syn_groups = json.loads(syn_row["value_json"]) if syn_row else DEFAULT_SYNONYM_GROUPS
        for grp in syn_groups:
            for t in grp.get("terms", []):
                known_terms.add(t.strip().lower())
                known_terms.add(_translit_skeleton(t.strip().lower()))
    except Exception:
        pass

    total_senders = max(1, len({x["sender"] for x in rec_info if x["sender"]}))
    raw_candidates: list[dict[str, Any]] = []

    for skel, e in stats.items():
        hits = len(e["record_ids"])
        if hits < min_hits:
            continue
        # Ignore overly ubiquitous boilerplate (>45% of all records)
        if len(rec_info) >= 10 and hits / len(rec_info) > 0.45:
            continue

        src_spread = len(e["sources"])
        sender_cnt = len(e["senders"])
        inr_rate = e["inr_hits"] / hits
        late_rate = e["late_hits"] / hits
        cue_rate = e["cue_hits"] / hits

        inr_lift = round(inr_rate / baseline_inr_rate, 2)
        late_lift = round(late_rate / baseline_late_rate, 2)

        # Transparent 0–100 anomaly score components
        s_fin = min(30.0, inr_rate * 22.0 + max(0.0, min(8.0, (inr_lift - 1.0) * 8.0)))
        s_src = min(22.0, max(0.0, (src_spread - 1) * 11.0) + (4.0 if src_spread == 1 and hits >= 3 else 0.0))
        s_late = min(18.0, late_rate * 22.0)
        s_cue = min(15.0, cue_rate * 22.0)
        s_conc = 15.0 if 1 <= sender_cnt <= 2 else (10.0 if sender_cnt == 3 else 5.0)
        # Small boost for bigrams and multi-hit evidence stability
        bigram_bonus = 6.0 if e["is_bigram"] else 0.0
        freq_weight = min(1.0, 0.72 + hits * 0.07)
        score = round(min(99.0, (s_fin + s_src + s_late + s_cue + s_conc + bigram_bonus) * freq_weight), 1)

        if score < 28:
            continue

        # Sort surface variants by frequency
        ordered_vars = [k for k, _ in sorted(e["variants"].items(), key=lambda kv: (-kv[1], kv[0]))]
        display_term = ordered_vars[0]
        is_tracked = display_term.lower() in known_terms or skel in known_terms

        reasons = []
        if e["inr_hits"] > 0:
            reasons.append(f"{e['inr_hits']}/{hits} occurrences within ±24h of INR/ledger activity ({inr_lift}× baseline)")
        if src_spread >= 2:
            reasons.append(f"appears across {src_spread} source types ({', '.join(sorted(e['sources']))})")
        if e["late_hits"] > 0:
            reasons.append(f"{e['late_hits']} sent late-night (21:00–04:59)")
        if e["cue_hits"] > 0:
            reasons.append(f"{e['cue_hits']} co-occur with secrecy/urgency cues")
        if len(e["languages"]) >= 2:
            reasons.append(f"cross-language usage ({', '.join(sorted(e['languages']))})")

        raw_candidates.append(
            {
                "term": display_term,
                "variants": ordered_vars,
                "is_bigram": e["is_bigram"],
                "already_tracked": is_tracked,
                "score": score,
                "risk_band": "High" if score >= 62 else ("Medium" if score >= 45 else "Low"),
                "hits": hits,
                "source_spread": src_spread,
                "sources": sorted(e["sources"]),
                "senders": sorted(e["senders"]),
                "languages": sorted(e["languages"]),
                "inr_proximity_hits": e["inr_hits"],
                "inr_lift": inr_lift,
                "late_night_hits": e["late_hits"],
                "late_lift": late_lift,
                "cue_hits": e["cue_hits"],
                "score_breakdown": {
                    "financial_proximity": round(s_fin, 1),
                    "source_spread": round(s_src, 1),
                    "late_night_ratio": round(s_late, 1),
                    "cue_cooccurrence": round(s_cue, 1),
                    "group_concentration": round(s_conc, 1),
                },
                "rationale": "; ".join(reasons) if reasons else "Recurring term concentrated in a narrow set of records.",
                "alternative_explanation": (
                    "May be a legitimate operational term, routine folder/item name, or benign workplace shorthand. "
                    "Requires human review of full conversation context before drawing any conclusion."
                ),
                "record_ids": sorted(e["record_ids"]),
            }
        )

    # Sort descending by score, then bigram preference, then hits
    raw_candidates.sort(key=lambda c: (-c["score"], -int(c["is_bigram"]), -c["hits"]))

    # Suppress redundant unigrams fully covered by a higher-scoring bigram
    selected: list[dict[str, Any]] = []
    covered_tokens: list[tuple[str, set[str]]] = []
    for cand in raw_candidates:
        if not cand["is_bigram"]:
            tok = cand["term"]
            rids = set(cand["record_ids"])
            redundant = any(
                tok in bt.split() and len(rids - brids) == 0
                for bt, brids in covered_tokens
            )
            if redundant:
                continue
        selected.append(cand)
        if cand["is_bigram"]:
            covered_tokens.append((cand["term"], set(cand["record_ids"])))
        if len(selected) >= max_results:
            break

    return {
        "candidates": selected,
        "total_records_scanned": len(rec_info),
        "baseline_inr_rate": round(baseline_inr_rate * 100, 1),
        "baseline_late_rate": round(baseline_late_rate * 100, 1),
        "total_senders": total_senders,
        "method": "Offline Statistical Co-Occurrence, ±24h Ledger Lift, Late-Night & Cue Scoring (Zero Hardcoded Code Words)",
    }
