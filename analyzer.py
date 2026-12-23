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

# Known Maharashtra corridor coordinates (synthetic / approximate city centers)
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
                    loc = ""
                    for loc_key in ("nhava sheva", "pune", "mumbai", "thane", "panvel", "vashi", "alibaug", "jnpt"):
                        if loc_key in body.lower():
                            loc = loc_key.title()
                            break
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

    # Also update phrase-shift cluster record matches
    phrase_rows = conn.execute(
        """
        SELECT id, source_type FROM records
        WHERE case_id = ? AND (
            lower(content) LIKE '%neeli file%'
            OR lower(content) LIKE '%blue file%'
            OR content LIKE '%नीली फाइल%'
        )
        """,
        (case_id,),
    ).fetchall()
    if phrase_rows:
        ids = [r["id"] for r in phrase_rows]
        distinct_sources = len({r["source_type"] for r in phrase_rows})
        conn.execute(
            """
            UPDATE pattern_clusters
            SET record_ids_json = ?, cross_source_matches = MAX(cross_source_matches, ?)
            WHERE case_id = ? AND id = 'PAT-BLUE-FILE'
            """,
            (json.dumps(ids), distinct_sources, case_id),
        )

    total_clusters = conn.execute(
        "SELECT COUNT(*) FROM pattern_clusters WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    total_conflicts = conn.execute(
        "SELECT COUNT(*) FROM conflicts WHERE case_id = ?", (case_id,)
    ).fetchone()[0]
    missing_tz_count = conn.execute(
        "SELECT COUNT(*) FROM records WHERE case_id = ? AND missing_tz = 1", (case_id,)
    ).fetchone()[0]
    return {
        "new_conflicts_detected": new_conflicts,
        "total_clusters": total_clusters,
        "total_conflicts": total_conflicts,
        "missing_tz_records": missing_tz_count,
    }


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
