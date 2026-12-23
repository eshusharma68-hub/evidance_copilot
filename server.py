#!/usr/bin/env python3
"""Offline-first HTTP + REST API server for Evidence Copilot."""

from __future__ import annotations

import base64
import io
import json
import mimetypes
import os
import re
import sqlite3
import sys
import traceback
import uuid
import zipfile
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from analyzer import (
    DEFAULT_SYNONYM_GROUPS,
    build_fts_query,
    classify_source_type,
    detect_codeword_candidates,
    find_similar_images,
    parse_evidence_bytes,
    run_case_analysis,
)
from db import (
    BASE_DIR,
    append_audit,
    get_conn,
    get_setting,
    index_record_fts,
    init_db,
    save_raw_evidence_file,
    set_setting,
    utc_now_iso,
    verify_audit_chain,
    verify_evidence_files,
)
from seed import CASE_ID as DEFAULT_CASE_ID, seed_demo_case

PUBLIC_DIR = BASE_DIR / "public"
MONTH_LABELS = {
    "01": "Jan", "02": "Feb", "03": "Mar", "04": "Apr",
    "05": "May", "06": "Jun", "07": "Jul", "08": "Aug",
    "09": "Sep", "10": "Oct", "11": "Nov", "12": "Dec",
}


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    for k in list(d.keys()):
        if k.endswith("_json") and isinstance(d[k], str):
            base_key = k[:-5]
            try:
                d[base_key] = json.loads(d[k])
            except Exception:
                d[base_key] = d[k]
    return d


def month_label(mk: str | None) -> str:
    if not mk or "-" not in mk:
        return mk or "Undated"
    yr, mo = mk.split("-", 1)
    return f"{MONTH_LABELS.get(mo, mo)} {yr[-2:]}"


def get_actor(conn: sqlite3.Connection) -> str:
    return get_setting(conn, "reviewer_name", "Insp. A. Deshmukh (Demo)")


def get_dashboard_data(conn: sqlite3.Connection, case_id: str) -> dict[str, Any]:
    case_row = row_to_dict(conn.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone())
    if not case_row:
        raise KeyError(f"Case '{case_id}' not found")

    evd_count = conn.execute("SELECT COUNT(*) FROM evidence_files WHERE case_id = ?", (case_id,)).fetchone()[0]
    rec_count = conn.execute("SELECT COUNT(*) FROM records WHERE case_id = ?", (case_id,)).fetchone()[0]
    cluster_count = conn.execute("SELECT COUNT(*) FROM pattern_clusters WHERE case_id = ?", (case_id,)).fetchone()[0]
    cross_matches = conn.execute(
        "SELECT COALESCE(SUM(cross_source_matches), 0) FROM pattern_clusters WHERE case_id = ?",
        (case_id,),
    ).fetchone()[0]
    conflict_count = conn.execute("SELECT COUNT(*) FROM conflicts WHERE case_id = ?", (case_id,)).fetchone()[0]
    missing_tz_count = conn.execute(
        "SELECT COUNT(*) FROM records WHERE case_id = ? AND missing_tz = 1", (case_id,)
    ).fetchone()[0]
    total_leads = conn.execute("SELECT COUNT(*) FROM leads WHERE case_id = ?", (case_id,)).fetchone()[0]
    pending_leads = conn.execute(
        "SELECT COUNT(*) FROM leads WHERE case_id = ? AND status = 'Pending Review'", (case_id,)
    ).fetchone()[0]
    ontology_entities = conn.execute("SELECT COUNT(*) FROM entities WHERE case_id = ?", (case_id,)).fetchone()[0]
    ontology_edges = conn.execute("SELECT COUNT(*) FROM entity_edges WHERE case_id = ?", (case_id,)).fetchone()[0]

    # Monthly stacked bar chart data
    month_rows = conn.execute(
        """
        SELECT month_key, source_type, COUNT(*) as cnt
        FROM records
        WHERE case_id = ? AND month_key IS NOT NULL
        GROUP BY month_key, source_type
        ORDER BY month_key ASC
        """,
        (case_id,),
    ).fetchall()
    buckets: dict[str, dict[str, Any]] = {}
    for mr in month_rows:
        mk = mr["month_key"]
        if mk not in buckets:
            buckets[mk] = {
                "month_key": mk,
                "label": month_label(mk),
                "Messages": 0,
                "SMS / Tower": 0,
                "Ledger": 0,
                "Email": 0,
                "Media": 0,
            }
        st = mr["source_type"]
        if st in ("Messages", "SMS / Tower", "Ledger", "Email"):
            buckets[mk][st] += mr["cnt"]
        else:
            buckets[mk]["Media"] += mr["cnt"]
    monthly_chart = [buckets[k] for k in sorted(buckets.keys())]

    # Language coverage
    lang_rows = conn.execute(
        "SELECT language, COUNT(*) as cnt FROM records WHERE case_id = ? GROUP BY language ORDER BY cnt DESC",
        (case_id,),
    ).fetchall()
    languages = [
        {
            "language": lr["language"],
            "count": lr["cnt"],
            "percent": round((lr["cnt"] / rec_count) * 100) if rec_count else 0,
        }
        for lr in lang_rows
    ]

    # Prioritized leads
    lead_rows = [
        row_to_dict(r)
        for r in conn.execute(
            """
            SELECT * FROM leads WHERE case_id = ?
            ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, created_at ASC
            LIMIT 6
            """,
            (case_id,),
        ).fetchall()
    ]

    # Recent audit entries
    audit_rows = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM audit_log WHERE case_id = ? ORDER BY seq DESC LIMIT 6",
            (case_id,),
        ).fetchall()
    ]

    chain_status = verify_audit_chain(conn)

    return {
        "case": case_row,
        "kpis": {
            "evidence_files": evd_count,
            "indexed_records": rec_count,
            "pattern_clusters": cluster_count,
            "cross_source_matches": cross_matches,
            "timestamp_conflicts": conflict_count,
            "missing_tz_records": missing_tz_count,
            "leads_pending": pending_leads,
            "leads_total": total_leads,
            "ontology_entities": ontology_entities,
            "ontology_edges": ontology_edges,
        },
        "monthly_distribution": monthly_chart,
        "language_coverage": languages,
        "audit_chain": chain_status,
        "prioritized_leads": lead_rows,
        "recent_audit": audit_rows,
    }


def generate_case_brief_markdown(conn: sqlite3.Connection, case_id: str) -> str:
    dash = get_dashboard_data(conn, case_id)
    case = dash["case"]
    evd_files = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM evidence_files WHERE case_id = ? ORDER BY imported_at ASC", (case_id,)
        ).fetchall()
    ]
    conflicts = [
        row_to_dict(r)
        for r in conn.execute("SELECT * FROM conflicts WHERE case_id = ?", (case_id,)).fetchall()
    ]
    leads = [
        row_to_dict(r)
        for r in conn.execute(
            "SELECT * FROM leads WHERE case_id = ? ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END",
            (case_id,),
        ).fetchall()
    ]
    patterns = [
        row_to_dict(r)
        for r in conn.execute("SELECT * FROM pattern_clusters WHERE case_id = ?", (case_id,)).fetchall()
    ]
    chain = verify_audit_chain(conn)

    lines = [
        f"# Case Brief — {case['id']}: {case['title']}",
        "",
        f"- **Unit:** {case['unit']}",
        f"- **Classification:** {case['classification']}",
        f"- **Status:** {case['status']}",
        f"- **Generated (UTC):** {utc_now_iso()}",
        f"- **Audit Chain Integrity:** {'INTACT' if chain['intact'] else 'BROKEN'} ({chain['total_entries']} entries, head `{chain['head_hash'][:16]}…`)",
        "",
        "> **Demonstration Notice:** All findings distinguish Verified Facts from Hypotheses and require independent human review.",
        "",
        "## 1. Executive Summary",
        case["description"],
        "",
        f"- Preserved Evidence Files: **{dash['kpis']['evidence_files']}**",
        f"- Indexed Source Records: **{dash['kpis']['indexed_records']}**",
        f"- Detected Pattern Clusters: **{dash['kpis']['pattern_clusters']}** ({dash['kpis']['cross_source_matches']} cross-source matches)",
        f"- Timestamp/Location Conflicts: **{dash['kpis']['timestamp_conflicts']}** ({dash['kpis']['missing_tz_records']} records missing timezone offset)",
        f"- Leads: **{dash['kpis']['leads_total']}** ({dash['kpis']['leads_pending']} awaiting human review)",
        "",
        "## 2. Preserved Evidence Inventory (Verified Facts)",
        "| File ID | Filename | Source Type | Records | Size (B) | SHA-256 |",
        "| --- | --- | --- | ---: | ---: | --- |",
    ]
    for f in evd_files:
        lines.append(
            f"| {f['id']} | `{f['filename']}` | {f['source_type']} | {f['record_count']} | {f['size_bytes']} | `{f['sha256']}` |"
        )

    lines.extend(["", "## 3. Detected Pattern Clusters"])
    for p in patterns:
        lines.append(f"### {p['id']} — {p['title']} ({p['severity']} · {p['status']})")
        lines.append(p["summary"])
        lines.append(f"- *Rationale / Caveat:* {p['rationale']}")
        lines.append("")

    lines.extend(["## 4. Spatiotemporal & Metadata Conflicts"])
    for c in conflicts:
        lines.append(f"### {c['id']} — {c['title']} ({c['severity']} · {c['status']})")
        lines.append(c["description"])
        lines.append(f"- *Alternative Explanation:* {c['alternative_explanation']}")
        lines.append("")

    lines.extend(["## 5. Explainable Leads for Human Review"])
    for l in leads:
        lines.append(f"### {l['id']} — {l['title']}")
        lines.append(f"- **Priority:** {l['priority']} | **Status:** {l['status']} | **Label:** {l['epistemic_label']}")
        lines.append(f"- **Rationale:** {l['rationale']}")
        lines.append(f"- **Supporting Records:** {', '.join(l.get('supporting_record_ids', []))}")
        lines.append(f"- **Contradictory / Qualifying Records:** {', '.join(l.get('contradictory_record_ids', []))}")
        lines.append(f"- **Alternative Explanation:** {l['alternative_explanation']}")
        lines.append(f"- **Recommended Action:** {l['recommended_action']}")
        if l.get("reviewer_notes"):
            lines.append(f"- **Reviewer Notes ({l.get('reviewed_by') or 'Reviewer'}):** {l['reviewer_notes']}")
        lines.append("")

    return "\n".join(lines)


class EvidenceHandler(BaseHTTPRequestHandler):
    server_version = "EvidenceCopilot/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Concise server logging
        sys.stderr.write(f"[{utc_now_iso()}] {self.address_string()} - {fmt % args}\n")

    def _send_json(self, payload: Any, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, content_type: str, download_name: str | None = None, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        if download_name:
            safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in download_name)
            self.send_header("Content-Disposition", f'attachment; filename="{safe}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or "0")
        if length <= 0:
            return {}
        if length > 25 * 1024 * 1024:
            raise ValueError("Payload exceeds 25 MB limit")
        raw = self.rfile.read(length)
        data = json.loads(raw.decode("utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")
        return data

    def _handle_api(self, method: str, path: str, qs: dict[str, list[str]]) -> None:
        def qparam(name: str, default: str = "") -> str:
            vals = qs.get(name)
            return vals[0] if vals else default

        with get_conn() as conn:
            # --- HEALTH ---
            if method == "GET" and path == "/api/health":
                chain = verify_audit_chain(conn)
                self._send_json({"ok": True, "mode": "Offline-First", "sqlite_version": sqlite3.sqlite_version, "audit_intact": chain["intact"]})
                return

            # --- CASES ---
            if method == "GET" and path == "/api/cases":
                rows = conn.execute("SELECT * FROM cases ORDER BY created_at ASC").fetchall()
                cases = []
                for r in rows:
                    c = row_to_dict(r)
                    c["evidence_count"] = conn.execute("SELECT COUNT(*) FROM evidence_files WHERE case_id = ?", (c["id"],)).fetchone()[0]
                    c["record_count"] = conn.execute("SELECT COUNT(*) FROM records WHERE case_id = ?", (c["id"],)).fetchone()[0]
                    c["lead_count"] = conn.execute("SELECT COUNT(*) FROM leads WHERE case_id = ?", (c["id"],)).fetchone()[0]
                    cases.append(c)
                self._send_json({"cases": cases})
                return

            if method == "POST" and path == "/api/cases":
                body = self._read_json()
                title = (body.get("title") or "").strip()
                unit = (body.get("unit") or "General Forensics Unit (Demo)").strip()
                desc = (body.get("description") or "").strip()
                if not title:
                    self._send_json({"error": "Case title is required"}, 400)
                    return
                raw_id = (body.get("id") or "").strip().upper()
                if not raw_id:
                    cnt = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
                    raw_id = f"EC-2026-{cnt + 1:03d}"
                if not re.match(r"^[A-Z0-9_-]{3,32}$", raw_id):
                    self._send_json({"error": "Case ID must be 3-32 alphanumeric/hyphen characters"}, 400)
                    return
                if conn.execute("SELECT id FROM cases WHERE id = ?", (raw_id,)).fetchone():
                    self._send_json({"error": f"Case '{raw_id}' already exists"}, 409)
                    return
                now = utc_now_iso()
                conn.execute(
                    """
                    INSERT INTO cases (id, title, unit, status, classification, description, created_at, updated_at)
                    VALUES (?, ?, ?, 'Active Investigation', 'SYNTHETIC DEMONSTRATION DATA', ?, ?, ?)
                    """,
                    (raw_id, title, unit, desc, now, now),
                )
                append_audit(conn, raw_id, "CASE CREATED", get_actor(conn), {"case_id": raw_id, "title": title})
                created = row_to_dict(conn.execute("SELECT * FROM cases WHERE id = ?", (raw_id,)).fetchone())
                self._send_json({"case": created}, 201)
                return

            m = re.match(r"^/api/cases/([^/]+)$", path)
            if m and method == "PATCH":
                cid = unquote(m.group(1))
                body = self._read_json()
                existing = conn.execute("SELECT * FROM cases WHERE id = ?", (cid,)).fetchone()
                if not existing:
                    self._send_json({"error": "Case not found"}, 404)
                    return
                title = (body.get("title") or existing["title"]).strip()
                unit = (body.get("unit") or existing["unit"]).strip()
                status_val = (body.get("status") or existing["status"]).strip()
                desc = existing["description"] if "description" not in body else str(body["description"]).strip()
                now = utc_now_iso()
                conn.execute(
                    "UPDATE cases SET title=?, unit=?, status=?, description=?, updated_at=? WHERE id=?",
                    (title, unit, status_val, desc, now, cid),
                )
                append_audit(conn, cid, "CASE UPDATED", get_actor(conn), {"status": status_val, "title": title})
                self._send_json({"case": row_to_dict(conn.execute("SELECT * FROM cases WHERE id=?", (cid,)).fetchone())})
                return

            # --- DASHBOARD ---
            if method == "GET" and path == "/api/dashboard":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                self._send_json(get_dashboard_data(conn, cid))
                return

            # --- EVIDENCE FILES ---
            if method == "GET" and path == "/api/evidence":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                rows = [
                    row_to_dict(r)
                    for r in conn.execute(
                        "SELECT * FROM evidence_files WHERE case_id = ? ORDER BY imported_at DESC, id ASC",
                        (cid,),
                    ).fetchall()
                ]
                self._send_json({"files": rows})
                return

            m = re.match(r"^/api/evidence/([^/]+)/raw$", path)
            if m and method == "GET":
                fid = unquote(m.group(1))
                f_row = conn.execute("SELECT * FROM evidence_files WHERE id = ?", (fid,)).fetchone()
                if not f_row:
                    self._send_json({"error": "Evidence file not found"}, 404)
                    return
                p = Path(f_row["stored_path"])
                if not p.is_absolute():
                    p = BASE_DIR / p
                if not p.exists():
                    self._send_json({"error": "Preserved file missing on disk"}, 404)
                    return
                raw = p.read_bytes()
                ctype = f_row["mime_type"] or mimetypes.guess_type(f_row["filename"])[0] or "application/octet-stream"
                # Support HTTP byte-range requests so audio/video players scrub smoothly
                range_hdr = self.headers.get("Range")
                if range_hdr and range_hdr.startswith("bytes="):
                    rm = re.match(r"bytes=(\d*)-(\d*)", range_hdr)
                    if rm:
                        total = len(raw)
                        start = int(rm.group(1)) if rm.group(1) else 0
                        end = int(rm.group(2)) if rm.group(2) else total - 1
                        end = min(end, total - 1)
                        if start <= end and start < total:
                            chunk = raw[start:end + 1]
                            self.send_response(206)
                            self.send_header("Content-Type", ctype)
                            self.send_header("Content-Length", str(len(chunk)))
                            self.send_header("Content-Range", f"bytes {start}-{end}/{total}")
                            self.send_header("Accept-Ranges", "bytes")
                            self.send_header("X-Content-Type-Options", "nosniff")
                            self.end_headers()
                            self.wfile.write(chunk)
                            return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(raw)))
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.end_headers()
                self.wfile.write(raw)
                return

            m = re.match(r"^/api/evidence/([^/]+)/records$", path)
            if m and method == "GET":
                fid = unquote(m.group(1))
                f_row = row_to_dict(conn.execute("SELECT * FROM evidence_files WHERE id = ?", (fid,)).fetchone())
                if not f_row:
                    self._send_json({"error": "Evidence file not found"}, 404)
                    return
                recs = [
                    row_to_dict(r)
                    for r in conn.execute(
                        "SELECT * FROM records WHERE evidence_file_id = ? ORDER BY COALESCE(timestamp_utc, '9999') ASC, id ASC",
                        (fid,),
                    ).fetchall()
                ]
                self._send_json({"file": f_row, "records": recs})
                return

            m = re.match(r"^/api/evidence/([^/]+)/verify$", path)
            if m and method == "POST":
                fid = unquote(m.group(1))
                f_row = conn.execute("SELECT * FROM evidence_files WHERE id = ?", (fid,)).fetchone()
                if not f_row:
                    self._send_json({"error": "Evidence file not found"}, 404)
                    return
                report = verify_evidence_files(conn, f_row["case_id"])
                item = next((x for x in report["files"] if x["id"] == fid), None)
                append_audit(conn, f_row["case_id"], "EVIDENCE HASH VERIFIED", get_actor(conn), {"file_id": fid, "verified": bool(item and item["verified"])})
                self._send_json({"file_verification": item})
                return

            if method == "POST" and path == "/api/evidence/verify-all":
                body = self._read_json()
                cid = body.get("case_id") or DEFAULT_CASE_ID
                report = verify_evidence_files(conn, cid)
                append_audit(conn, cid, "ALL EVIDENCE VERIFIED", get_actor(conn), {"all_verified": report["all_verified"], "total_files": report["total_files"]})
                self._send_json(report)
                return

            if method == "POST" and path == "/api/evidence/import":
                body = self._read_json()
                cid = (body.get("case_id") or DEFAULT_CASE_ID).strip()
                if not conn.execute("SELECT id FROM cases WHERE id = ?", (cid,)).fetchone():
                    self._send_json({"error": f"Case '{cid}' not found"}, 404)
                    return
                filename = (body.get("filename") or "imported_evidence.txt").strip()
                requested_type = (body.get("source_type") or "").strip()
                source_type = classify_source_type(filename, requested_type)
                notes = (body.get("notes") or "").strip()
                ocr_note = (body.get("ocr_note") or "").strip()

                if body.get("content_base64"):
                    try:
                        b64_str = str(body["content_base64"])
                        if "," in b64_str and b64_str.startswith("data:"):
                            b64_str = b64_str.split(",", 1)[1]
                        raw_bytes = base64.b64decode(b64_str)
                    except Exception:
                        self._send_json({"error": "Invalid base64 payload"}, 400)
                        return
                elif body.get("content_text") is not None:
                    raw_bytes = str(body["content_text"]).encode("utf-8")
                else:
                    self._send_json({"error": "Provide content_text or content_base64"}, 400)
                    return

                if not raw_bytes:
                    self._send_json({"error": "Evidence file is empty"}, 400)
                    return

                try:
                    parsed_records = parse_evidence_bytes(filename, source_type, raw_bytes, user_note=ocr_note)
                except Exception as exc:
                    self._send_json({"error": f"Failed to parse evidence file: {exc}"}, 400)
                    return

                if not parsed_records:
                    self._send_json({"error": "No records could be extracted from the uploaded file"}, 400)
                    return

                source_type = parsed_records[0]["source_type"]
                fid = f"EVD-{uuid.uuid4().hex[:6].upper()}"
                rel_path, digest = save_raw_evidence_file(cid, fid, filename, raw_bytes)
                mime_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
                now = utc_now_iso()
                actor = get_actor(conn)

                conn.execute(
                    """
                    INSERT INTO evidence_files (
                        id, case_id, filename, stored_path, source_type, mime_type,
                        size_bytes, sha256, record_count, imported_by, imported_at, notes
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (fid, cid, os.path.basename(filename), rel_path, source_type, mime_type, len(raw_bytes), digest, len(parsed_records), actor, now, notes),
                )

                similar_images: list[dict[str, Any]] = []
                for rec in parsed_records:
                    if rec["source_type"] == "Image":
                        try:
                            mm = json.loads(rec.get("media_meta_json") or "{}")
                            if mm.get("dhash"):
                                similar_images.extend(find_similar_images(conn, cid, mm["dhash"], exclude_file_id=fid))
                        except Exception:
                            pass
                    conn.execute(
                        """
                        INSERT INTO records (
                            id, case_id, evidence_file_id, source_type, record_ref,
                            timestamp_raw, timestamp_utc, month_key, missing_tz,
                            sender, receiver, location, lat, lon, language,
                            content, amount_inr, flags_json, media_meta_json, record_hash, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            rec["id"], cid, fid, rec["source_type"], rec["record_ref"],
                            rec["timestamp_raw"], rec["timestamp_utc"], rec["month_key"], rec["missing_tz"],
                            rec["sender"], rec["receiver"], rec["location"], rec["lat"], rec["lon"],
                            rec["language"], rec["content"], rec["amount_inr"], rec["flags_json"],
                            rec.get("media_meta_json", "{}"), rec["record_hash"], rec["created_at"],
                        ),
                    )
                    index_record_fts(conn, {**rec, "case_id": cid})

                analysis = run_case_analysis(conn, cid)
                conn.execute("UPDATE cases SET updated_at = ? WHERE id = ?", (now, cid))
                append_audit(
                    conn,
                    cid,
                    "EVIDENCE IMPORTED",
                    actor,
                    {
                        "file_id": fid,
                        "filename": os.path.basename(filename),
                        "source_type": source_type,
                        "records_indexed": len(parsed_records),
                        "sha256": digest[:16],
                        "similar_images": len(similar_images),
                    },
                )
                file_obj = row_to_dict(conn.execute("SELECT * FROM evidence_files WHERE id = ?", (fid,)).fetchone())
                self._send_json(
                    {
                        "file": file_obj,
                        "records_indexed": len(parsed_records),
                        "similar_images": similar_images,
                        "analysis": analysis,
                    },
                    201,
                )
                return

            # --- FTS5 INTELLIGENCE SEARCH ---
            if method == "GET" and path == "/api/search":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                raw_q = qparam("q", "").strip()
                source_type = qparam("source_type", "").strip()
                language = qparam("language", "").strip()
                missing_tz = qparam("missing_tz", "").strip()
                has_amount = qparam("has_amount", "").strip()
                has_gps = qparam("has_gps", "").strip()
                expand = qparam("expand", "true").lower() != "false"
                log_search = qparam("log", "true").lower() != "false"

                synonyms = get_setting(conn, "synonym_groups", DEFAULT_SYNONYM_GROUPS)
                expanded_terms: list[str] = []
                params: list[Any] = [cid]
                where_clauses = ["r.case_id = ?"]

                if raw_q:
                    fts_query, expanded_terms = build_fts_query(raw_q, expand, synonyms)
                    if fts_query:
                        where_clauses.append("r.id IN (SELECT record_id FROM records_fts WHERE case_id = ? AND records_fts MATCH ?)")
                        params.extend([cid, fts_query])

                if source_type == "Media":
                    where_clauses.append("r.source_type IN ('Image', 'Voice Note', 'Document', 'Video')")
                elif source_type:
                    where_clauses.append("r.source_type = ?")
                    params.append(source_type)
                if language:
                    where_clauses.append("r.language = ?")
                    params.append(language)
                if missing_tz == "1":
                    where_clauses.append("r.missing_tz = 1")
                if has_amount == "1":
                    where_clauses.append("r.amount_inr IS NOT NULL")
                if has_gps == "1":
                    where_clauses.append("r.lat IS NOT NULL AND r.lon IS NOT NULL")

                sql = f"""
                    SELECT r.*, ef.filename as evidence_filename
                    FROM records r
                    JOIN evidence_files ef ON ef.id = r.evidence_file_id
                    WHERE {' AND '.join(where_clauses)}
                    ORDER BY COALESCE(r.timestamp_utc, '9999') ASC, r.id ASC
                    LIMIT 200
                """
                try:
                    rows = [row_to_dict(r) for r in conn.execute(sql, params).fetchall()]
                except sqlite3.OperationalError:
                    # Fallback safe LIKE query if user enters unusual FTS punctuation
                    like_term = f"%{raw_q}%"
                    rows = [
                        row_to_dict(r)
                        for r in conn.execute(
                            """
                            SELECT r.*, ef.filename as evidence_filename
                            FROM records r
                            JOIN evidence_files ef ON ef.id = r.evidence_file_id
                            WHERE r.case_id = ? AND (r.content LIKE ? OR r.sender LIKE ? OR r.location LIKE ?)
                            ORDER BY COALESCE(r.timestamp_utc, '9999') ASC
                            LIMIT 200
                            """,
                            (cid, like_term, like_term, like_term),
                        ).fetchall()
                    ]

                if raw_q and log_search:
                    append_audit(
                        conn,
                        cid,
                        "SEARCH EXECUTED",
                        get_actor(conn),
                        {"query": raw_q, "expanded": expand, "terms": expanded_terms, "hits": len(rows)},
                    )

                self._send_json(
                    {
                        "query": raw_q,
                        "expanded_terms": expanded_terms,
                        "count": len(rows),
                        "results": rows,
                    }
                )
                return

            # --- PATTERN LAB ---
            if method == "GET" and path == "/api/patterns":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                clusters = [
                    row_to_dict(r)
                    for r in conn.execute(
                        """
                        SELECT * FROM pattern_clusters WHERE case_id = ?
                        ORDER BY CASE severity WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, id ASC
                        """,
                        (cid,),
                    ).fetchall()
                ]
                rec_map = {
                    r["id"]: row_to_dict(r)
                    for r in conn.execute("SELECT * FROM records WHERE case_id = ?", (cid,)).fetchall()
                }
                for c in clusters:
                    c["records"] = [rec_map[rid] for rid in c.get("record_ids", []) if rid in rec_map]
                self._send_json({"clusters": clusters})
                return

            if method == "GET" and path == "/api/patterns/codewords":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                try:
                    min_hits = max(2, int(qparam("min_hits", "2")))
                except ValueError:
                    min_hits = 2
                res = detect_codeword_candidates(conn, cid, min_hits=min_hits)
                rec_map = {
                    r["id"]: row_to_dict(r)
                    for r in conn.execute("SELECT * FROM records WHERE case_id = ?", (cid,)).fetchall()
                }
                for cand in res["candidates"]:
                    cand["records"] = [rec_map[rid] for rid in cand["record_ids"] if rid in rec_map]
                self._send_json(res)
                return

            if method == "POST" and path == "/api/patterns/analyze":
                body = self._read_json()
                cid = body.get("case_id") or DEFAULT_CASE_ID
                summary = run_case_analysis(conn, cid)
                append_audit(conn, cid, "PATTERN ANALYSIS RUN", get_actor(conn), summary)
                self._send_json(summary)
                return

            # --- TIMELINE & CONFLICTS ---
            if method == "GET" and path == "/api/timeline":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                only_conflicts = qparam("only_conflicts", "0") == "1"
                only_missing_tz = qparam("only_missing_tz", "0") == "1"
                source_type = qparam("source_type", "").strip()

                clauses = ["r.case_id = ?"]
                params: list[Any] = [cid]
                if source_type:
                    clauses.append("r.source_type = ?")
                    params.append(source_type)
                if only_missing_tz:
                    clauses.append("r.missing_tz = 1")

                conflicts = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM conflicts WHERE case_id = ? ORDER BY created_at ASC", (cid,)).fetchall()
                ]
                conflict_ids = set()
                for c in conflicts:
                    conflict_ids.add(c["record_a_id"])
                    conflict_ids.add(c["record_b_id"])

                recs = [
                    row_to_dict(r)
                    for r in conn.execute(
                        f"""
                        SELECT r.*, ef.filename as evidence_filename
                        FROM records r
                        JOIN evidence_files ef ON ef.id = r.evidence_file_id
                        WHERE {' AND '.join(clauses)}
                        ORDER BY COALESCE(r.timestamp_utc, '9999') ASC, r.id ASC
                        """,
                        params,
                    ).fetchall()
                ]
                for rec in recs:
                    rec["in_conflict"] = rec["id"] in conflict_ids
                if only_conflicts:
                    recs = [r for r in recs if r["in_conflict"]]

                self._send_json({"events": recs, "conflicts": conflicts})
                return

            # --- PALANTIR OMNI-SEARCH (⌘K Command Palette) ---
            if method == "GET" and path == "/api/omni":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                raw_q = qparam("q", "").strip()
                like_q = f"%{raw_q}%"
                # Entities (Ontology Objects)
                ent_rows = conn.execute(
                    "SELECT id, label, entity_type, role, record_ids_json FROM entities WHERE case_id = ? AND (label LIKE ? OR role LIKE ? OR id LIKE ?) LIMIT 8",
                    (cid, like_q, like_q, like_q),
                ).fetchall() if raw_q else conn.execute(
                    "SELECT id, label, entity_type, role, record_ids_json FROM entities WHERE case_id = ? ORDER BY length(record_ids_json) DESC LIMIT 6",
                    (cid,),
                ).fetchall()
                # Leads
                lead_rows = conn.execute(
                    "SELECT id, title, priority, status FROM leads WHERE case_id = ? AND (title LIKE ? OR id LIKE ? OR rationale LIKE ?) LIMIT 6",
                    (cid, like_q, like_q, like_q),
                ).fetchall() if raw_q else conn.execute(
                    "SELECT id, title, priority, status FROM leads WHERE case_id = ? ORDER BY created_at DESC LIMIT 4",
                    (cid,),
                ).fetchall()
                # Evidence Files
                file_rows = conn.execute(
                    "SELECT id, filename, source_type, record_count FROM evidence_files WHERE case_id = ? AND (filename LIKE ? OR source_type LIKE ? OR id LIKE ?) LIMIT 6",
                    (cid, like_q, like_q, like_q),
                ).fetchall() if raw_q else conn.execute(
                    "SELECT id, filename, source_type, record_count FROM evidence_files WHERE case_id = ? ORDER BY imported_at DESC LIMIT 4",
                    (cid,),
                ).fetchall()
                # Pattern Clusters
                pat_rows = conn.execute(
                    "SELECT id, title, severity, status FROM pattern_clusters WHERE case_id = ? AND (title LIKE ? OR summary LIKE ? OR id LIKE ?) LIMIT 5",
                    (cid, like_q, like_q, like_q),
                ).fetchall() if raw_q else []
                # Records (FTS5 + fallback)
                rec_rows: list[dict[str, Any]] = []
                if raw_q:
                    synonyms = get_setting(conn, "synonym_groups", DEFAULT_SYNONYM_GROUPS)
                    fts_q, _ = build_fts_query(raw_q, True, synonyms)
                    try:
                        rec_rows = [
                            row_to_dict(r)
                            for r in conn.execute(
                                """
                                SELECT r.* FROM records r
                                WHERE r.case_id = ? AND r.id IN (SELECT record_id FROM records_fts WHERE case_id = ? AND records_fts MATCH ?)
                                ORDER BY COALESCE(r.timestamp_utc, '9999') DESC LIMIT 8
                                """,
                                (cid, cid, fts_q),
                            ).fetchall()
                        ]
                    except sqlite3.OperationalError:
                        rec_rows = [
                            row_to_dict(r)
                            for r in conn.execute(
                                "SELECT * FROM records WHERE case_id = ? AND (content LIKE ? OR sender LIKE ? OR location LIKE ?) LIMIT 8",
                                (cid, like_q, like_q, like_q),
                            ).fetchall()
                        ]
                self._send_json(
                    {
                        "query": raw_q,
                        "entities": [row_to_dict(r) for r in ent_rows],
                        "leads": [row_to_dict(r) for r in lead_rows],
                        "files": [row_to_dict(r) for r in file_rows],
                        "patterns": [row_to_dict(r) for r in pat_rows],
                        "records": rec_rows,
                    }
                )
                return

            # --- LINK ANALYSIS (Real Persisted Ontology Graph) ---
            if method == "GET" and path == "/api/links":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                entities = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM entities WHERE case_id = ? ORDER BY id ASC", (cid,)).fetchall()
                ]
                edges = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM entity_edges WHERE case_id = ? ORDER BY id ASC", (cid,)).fetchall()
                ]
                rec_map = {
                    r["id"]: row_to_dict(r)
                    for r in conn.execute("SELECT * FROM records WHERE case_id = ?", (cid,)).fetchall()
                }
                for ent in entities:
                    ent["records"] = [rec_map[rid] for rid in ent.get("record_ids", []) if rid in rec_map]
                    ent["degree"] = sum(1 for ed in edges if ed["source_id"] == ent["id"] or ed["target_id"] == ent["id"])
                for edg in edges:
                    edg["records"] = [rec_map[rid] for rid in edg.get("record_ids", []) if rid in rec_map]
                self._send_json({"entities": entities, "edges": edges})
                return

            # --- LEADS ---
            if method == "GET" and path == "/api/leads":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                status_filter = qparam("status", "").strip()
                params: list[Any] = [cid]
                clause = "case_id = ?"
                if status_filter:
                    clause += " AND status = ?"
                    params.append(status_filter)
                leads = [
                    row_to_dict(r)
                    for r in conn.execute(
                        f"""
                        SELECT * FROM leads WHERE {clause}
                        ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END, created_at ASC
                        """,
                        params,
                    ).fetchall()
                ]
                rec_map = {
                    r["id"]: row_to_dict(r)
                    for r in conn.execute("SELECT * FROM records WHERE case_id = ?", (cid,)).fetchall()
                }
                for lead in leads:
                    lead["supporting_records"] = [rec_map[i] for i in lead.get("supporting_record_ids", []) if i in rec_map]
                    lead["contradictory_records"] = [rec_map[i] for i in lead.get("contradictory_record_ids", []) if i in rec_map]
                self._send_json({"leads": leads})
                return

            if method == "POST" and path == "/api/leads":
                body = self._read_json()
                cid = (body.get("case_id") or DEFAULT_CASE_ID).strip()
                title = (body.get("title") or "").strip()
                if not title:
                    self._send_json({"error": "Lead title is required"}, 400)
                    return
                lid = f"LEAD-{uuid.uuid4().hex[:6].upper()}"
                now = utc_now_iso()
                priority = body.get("priority") if body.get("priority") in ("High", "Medium", "Low") else "Medium"
                conn.execute(
                    """
                    INSERT INTO leads (
                        id, case_id, title, priority, status, epistemic_label,
                        rationale, recommended_action, supporting_record_ids_json,
                        contradictory_record_ids_json, alternative_explanation,
                        reviewer_notes, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, 'Pending Review', 'Hypothesis', ?, ?, ?, ?, ?, '', ?, ?)
                    """,
                    (
                        lid, cid, title, priority,
                        (body.get("rationale") or "").strip(),
                        (body.get("recommended_action") or "").strip(),
                        json.dumps(body.get("supporting_record_ids") or []),
                        json.dumps(body.get("contradictory_record_ids") or []),
                        (body.get("alternative_explanation") or "Pending independent verification.").strip(),
                        now, now,
                    ),
                )
                append_audit(conn, cid, "LEAD CREATED", get_actor(conn), {"lead_id": lid, "priority": priority})
                created = row_to_dict(conn.execute("SELECT * FROM leads WHERE id = ?", (lid,)).fetchone())
                self._send_json({"lead": created}, 201)
                return

            m = re.match(r"^/api/leads/([^/]+)$", path)
            if m and method == "PATCH":
                lid = unquote(m.group(1))
                existing = conn.execute("SELECT * FROM leads WHERE id = ?", (lid,)).fetchone()
                if not existing:
                    self._send_json({"error": "Lead not found"}, 404)
                    return
                body = self._read_json()
                valid_statuses = ("Pending Review", "Accepted for Follow-Up", "Needs Verification", "Dismissed")
                new_status = body.get("status", existing["status"])
                if new_status not in valid_statuses:
                    self._send_json({"error": f"Invalid status. Choose from {', '.join(valid_statuses)}"}, 400)
                    return
                notes = existing["reviewer_notes"] if "reviewer_notes" not in body else str(body["reviewer_notes"]).strip()
                priority = body.get("priority", existing["priority"])
                if priority not in ("High", "Medium", "Low"):
                    priority = existing["priority"]
                actor = get_actor(conn)
                now = utc_now_iso()
                conn.execute(
                    """
                    UPDATE leads
                    SET status=?, priority=?, reviewer_notes=?, reviewed_by=?, reviewed_at=?, updated_at=?
                    WHERE id=?
                    """,
                    (new_status, priority, notes, actor, now, now, lid),
                )
                append_audit(conn, existing["case_id"], "LEAD REVIEWED", actor, {"lead_id": lid, "status": new_status, "priority": priority})
                updated = row_to_dict(conn.execute("SELECT * FROM leads WHERE id = ?", (lid,)).fetchone())
                self._send_json({"lead": updated})
                return

            # --- GEO INTELLIGENCE ---
            if method == "GET" and path == "/api/geo":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                recs = [
                    row_to_dict(r)
                    for r in conn.execute(
                        """
                        SELECT r.*, ef.filename as evidence_filename
                        FROM records r
                        JOIN evidence_files ef ON ef.id = r.evidence_file_id
                        WHERE r.case_id = ? AND r.lat IS NOT NULL AND r.lon IS NOT NULL
                        ORDER BY COALESCE(r.timestamp_utc, '9999') ASC
                        """,
                        (cid,),
                    ).fetchall()
                ]
                conflicts = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM conflicts WHERE case_id = ?", (cid,)).fetchall()
                ]
                # Aggregate locations
                loc_map: dict[str, dict[str, Any]] = {}
                for rec in recs:
                    name = rec["location"] or "Unknown"
                    if name not in loc_map:
                        loc_map[name] = {
                            "location": name,
                            "lat": rec["lat"],
                            "lon": rec["lon"],
                            "count": 0,
                            "records": [],
                        }
                    loc_map[name]["count"] += 1
                    loc_map[name]["records"].append(rec)
                self._send_json({"locations": list(loc_map.values()), "events": recs, "conflicts": conflicts})
                return

            # --- CASE BRIEF ---
            if method == "GET" and path == "/api/brief":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                dash = get_dashboard_data(conn, cid)
                md = generate_case_brief_markdown(conn, cid)
                evd_files = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM evidence_files WHERE case_id = ? ORDER BY id ASC", (cid,)).fetchall()
                ]
                conflicts = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM conflicts WHERE case_id = ?", (cid,)).fetchall()
                ]
                leads = [
                    row_to_dict(r)
                    for r in conn.execute(
                        "SELECT * FROM leads WHERE case_id = ? ORDER BY CASE priority WHEN 'High' THEN 1 WHEN 'Medium' THEN 2 ELSE 3 END",
                        (cid,),
                    ).fetchall()
                ]
                patterns = [
                    row_to_dict(r)
                    for r in conn.execute("SELECT * FROM pattern_clusters WHERE case_id = ?", (cid,)).fetchall()
                ]
                self._send_json(
                    {
                        "generated_at": utc_now_iso(),
                        "dashboard": dash,
                        "evidence_files": evd_files,
                        "patterns": patterns,
                        "conflicts": conflicts,
                        "leads": leads,
                        "markdown": md,
                    }
                )
                return

            if method == "GET" and path == "/api/export/brief.md":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                md = generate_case_brief_markdown(conn, cid)
                append_audit(conn, cid, "CASE BRIEF EXPORTED", get_actor(conn), {"format": "markdown"})
                self._send_bytes(md.encode("utf-8"), "text/markdown; charset=utf-8", f"{cid}_case_brief.md")
                return

            # --- JURY DEMO SAMPLE PACK ZIP ---
            if method == "GET" and path == "/api/export/jury-pack":
                jury_dir = BASE_DIR / "jury_demo_dataset"
                if not jury_dir.exists():
                    self._send_json({"error": "Jury demo dataset folder not found"}, 404)
                    return
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for p in sorted(jury_dir.rglob("*")):
                        if p.is_file():
                            zf.write(p, f"jury_demo_dataset/{p.relative_to(jury_dir)}")
                self._send_bytes(buf.getvalue(), "application/zip", "EvidenceCopilot_Jury_Sample_Dataset.zip")
                return

            # --- PROJECT ZIP EXPORT ---
            if method == "GET" and path == "/api/export/zip":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                case_row = row_to_dict(conn.execute("SELECT * FROM cases WHERE id = ?", (cid,)).fetchone())
                if not case_row:
                    self._send_json({"error": "Case not found"}, 404)
                    return
                append_audit(conn, cid, "PROJECT ZIP EXPORTED", get_actor(conn), {"case_id": cid})
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    evd_files = [
                        row_to_dict(r)
                        for r in conn.execute("SELECT * FROM evidence_files WHERE case_id = ?", (cid,)).fetchall()
                    ]
                    records = [
                        row_to_dict(r)
                        for r in conn.execute("SELECT * FROM records WHERE case_id = ?", (cid,)).fetchall()
                    ]
                    leads = [
                        row_to_dict(r)
                        for r in conn.execute("SELECT * FROM leads WHERE case_id = ?", (cid,)).fetchall()
                    ]
                    patterns = [
                        row_to_dict(r)
                        for r in conn.execute("SELECT * FROM pattern_clusters WHERE case_id = ?", (cid,)).fetchall()
                    ]
                    conflicts = [
                        row_to_dict(r)
                        for r in conn.execute("SELECT * FROM conflicts WHERE case_id = ?", (cid,)).fetchall()
                    ]
                    audit_rows = [
                        row_to_dict(r)
                        for r in conn.execute("SELECT * FROM audit_log WHERE case_id = ? ORDER BY seq ASC", (cid,)).fetchall()
                    ]
                    manifest = {
                        "exported_at": utc_now_iso(),
                        "case": case_row,
                        "evidence_count": len(evd_files),
                        "record_count": len(records),
                        "audit_chain": verify_audit_chain(conn),
                    }
                    zf.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                    zf.writestr("CASE_BRIEF.md", generate_case_brief_markdown(conn, cid))
                    zf.writestr("data/evidence_index.json", json.dumps(evd_files, ensure_ascii=False, indent=2))
                    zf.writestr("data/records.json", json.dumps(records, ensure_ascii=False, indent=2))
                    zf.writestr("data/patterns.json", json.dumps(patterns, ensure_ascii=False, indent=2))
                    zf.writestr("data/conflicts.json", json.dumps(conflicts, ensure_ascii=False, indent=2))
                    zf.writestr("data/leads.json", json.dumps(leads, ensure_ascii=False, indent=2))
                    zf.writestr("data/audit_log.json", json.dumps(audit_rows, ensure_ascii=False, indent=2))
                    for ef in evd_files:
                        p = BASE_DIR / ef["stored_path"]
                        if p.exists():
                            zf.write(p, f"evidence_originals/{ef['id']}_{ef['filename']}")
                self._send_bytes(buf.getvalue(), "application/zip", f"EvidenceCopilot_{cid}.zip")
                return

            # --- AUDIT & INTEGRITY ---
            if method == "GET" and path == "/api/audit":
                cid = qparam("case_id", DEFAULT_CASE_ID)
                action_filter = qparam("action", "").strip()
                params: list[Any] = [cid]
                clause = "case_id = ?"
                if action_filter:
                    clause += " AND action = ?"
                    params.append(action_filter)
                entries = [
                    row_to_dict(r)
                    for r in conn.execute(
                        f"SELECT * FROM audit_log WHERE {clause} ORDER BY seq DESC",
                        params,
                    ).fetchall()
                ]
                actions = [
                    r[0]
                    for r in conn.execute(
                        "SELECT DISTINCT action FROM audit_log WHERE case_id = ? ORDER BY action ASC",
                        (cid,),
                    ).fetchall()
                ]
                chain = verify_audit_chain(conn)
                self._send_json({"entries": entries, "actions": actions, "chain": chain})
                return

            if method == "POST" and path == "/api/audit/verify":
                body = self._read_json()
                cid = body.get("case_id") or DEFAULT_CASE_ID
                chain = verify_audit_chain(conn)
                files = verify_evidence_files(conn, cid)
                self._send_json({"chain": chain, "files": files})
                return

            # --- SETTINGS ---
            if method == "GET" and path == "/api/settings":
                self._send_json(
                    {
                        "reviewer_name": get_setting(conn, "reviewer_name", "Insp. A. Deshmukh (Demo)"),
                        "reviewer_badge": get_setting(conn, "reviewer_badge", "SYNTH-001 · demo reviewer"),
                        "display_timezone": get_setting(conn, "display_timezone", "UTC"),
                        "expand_synonyms_default": get_setting(conn, "expand_synonyms_default", True),
                        "synonym_groups": get_setting(conn, "synonym_groups", DEFAULT_SYNONYM_GROUPS),
                    }
                )
                return

            if method == "PATCH" and path == "/api/settings":
                body = self._read_json()
                if "reviewer_name" in body and str(body["reviewer_name"]).strip():
                    set_setting(conn, "reviewer_name", str(body["reviewer_name"]).strip())
                if "reviewer_badge" in body and str(body["reviewer_badge"]).strip():
                    set_setting(conn, "reviewer_badge", str(body["reviewer_badge"]).strip())
                if body.get("display_timezone") in ("UTC", "IST"):
                    set_setting(conn, "display_timezone", body["display_timezone"])
                if "expand_synonyms_default" in body:
                    set_setting(conn, "expand_synonyms_default", bool(body["expand_synonyms_default"]))
                if "synonym_groups" in body and isinstance(body["synonym_groups"], list):
                    set_setting(conn, "synonym_groups", body["synonym_groups"])
                append_audit(conn, DEFAULT_CASE_ID, "SETTINGS UPDATED", get_actor(conn), {"keys": list(body.keys())})
                self._send_json(
                    {
                        "reviewer_name": get_setting(conn, "reviewer_name", "Insp. A. Deshmukh (Demo)"),
                        "reviewer_badge": get_setting(conn, "reviewer_badge", "SYNTH-001 · demo reviewer"),
                        "display_timezone": get_setting(conn, "display_timezone", "UTC"),
                        "expand_synonyms_default": get_setting(conn, "expand_synonyms_default", True),
                        "synonym_groups": get_setting(conn, "synonym_groups", DEFAULT_SYNONYM_GROUPS),
                    }
                )
                return

            if method == "POST" and path == "/api/demo/reset":
                # Release current connection before calling seed_demo_case
                pass
            else:
                self._send_json({"error": f"API endpoint not found: {method} {path}"}, 404)
                return

        if method == "POST" and path == "/api/demo/reset":
            seed_demo_case(force_reset=True)
            self._send_json({"ok": True, "case_id": DEFAULT_CASE_ID, "message": "EC-2026-001 reset to clean synthetic seed."})

    def _serve_static(self, path: str) -> None:
        rel = path.lstrip("/")
        if not rel or rel == "/":
            rel = "index.html"
        target = (PUBLIC_DIR / rel).resolve()
        if not str(target).startswith(str(PUBLIC_DIR.resolve())) or not target.exists() or target.is_dir():
            # SPA fallback to index.html for client-side paths
            target = (PUBLIC_DIR / "index.html").resolve()
        data = target.read_bytes()
        ctype, _ = mimetypes.guess_type(str(target))
        if target.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        elif target.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        elif target.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        elif not ctype:
            ctype = "application/octet-stream"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(data)

    def _dispatch(self, method: str) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        try:
            if path.startswith("/api/"):
                self._handle_api(method, path, qs)
            elif method in ("GET", "HEAD"):
                self._serve_static(path)
            else:
                self._send_json({"error": "Method not allowed"}, 405)
        except KeyError as exc:
            self._send_json({"error": str(exc)}, 404)
        except ValueError as exc:
            self._send_json({"error": str(exc)}, 400)
        except Exception as exc:
            traceback.print_exc()
            self._send_json({"error": f"Internal server error: {exc}"}, 500)

    def do_GET(self) -> None:
        self._dispatch("GET")

    def do_POST(self) -> None:
        self._dispatch("POST")

    def do_PATCH(self) -> None:
        self._dispatch("PATCH")

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PATCH, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()


def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    init_db()
    seeded = seed_demo_case(force_reset=False)
    if seeded:
        print(f"Seeded synthetic demonstration case {DEFAULT_CASE_ID} into SQLite/FTS5.")
    httpd = ThreadingHTTPServer((host, port), EvidenceHandler)
    print(f"Evidence Copilot running at http://{host}:{port} (Offline-First SQLite + FTS5)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Evidence Copilot.")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    port_env = int(os.environ.get("PORT", "8080"))
    host_env = os.environ.get("HOST", "127.0.0.1")
    run_server(host=host_env, port=port_env)
