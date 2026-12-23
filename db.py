"""SQLite + FTS5 persistence, SHA-256 evidence integrity, and hash-chained audit log."""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
EVIDENCE_FILES_DIR = DATA_DIR / "evidence_files"
DB_PATH = DATA_DIR / "evidence.db"

GENESIS_HASH = "0" * 64


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    EVIDENCE_FILES_DIR.mkdir(parents=True, exist_ok=True)


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    ensure_dirs()
    conn = sqlite3.connect(str(DB_PATH), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS cases (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    unit TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Active Investigation',
    classification TEXT NOT NULL DEFAULT 'SYNTHETIC DEMONSTRATION DATA',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evidence_files (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    source_type TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    record_count INTEGER NOT NULL DEFAULT 0,
    imported_by TEXT NOT NULL,
    imported_at TEXT NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS records (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    evidence_file_id TEXT NOT NULL REFERENCES evidence_files(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    record_ref TEXT NOT NULL,
    timestamp_raw TEXT NOT NULL,
    timestamp_utc TEXT,
    month_key TEXT,
    missing_tz INTEGER NOT NULL DEFAULT 0,
    sender TEXT NOT NULL DEFAULT '',
    receiver TEXT NOT NULL DEFAULT '',
    location TEXT NOT NULL DEFAULT '',
    lat REAL,
    lon REAL,
    language TEXT NOT NULL DEFAULT 'English',
    content TEXT NOT NULL,
    amount_inr REAL,
    flags_json TEXT NOT NULL DEFAULT '[]',
    media_meta_json TEXT NOT NULL DEFAULT '{}',
    record_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS records_fts USING fts5(
    record_id UNINDEXED,
    case_id UNINDEXED,
    source_type,
    sender,
    receiver,
    location,
    language,
    content,
    tokenize='unicode61 remove_diacritics 0'
);

CREATE TABLE IF NOT EXISTS pattern_clusters (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    pattern_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    cross_source_matches INTEGER NOT NULL DEFAULT 0,
    summary TEXT NOT NULL,
    rationale TEXT NOT NULL,
    terms_json TEXT NOT NULL DEFAULT '[]',
    record_ids_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL DEFAULT 'Hypothesis',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conflicts (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    conflict_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    record_a_id TEXT NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    record_b_id TEXT NOT NULL REFERENCES records(id) ON DELETE CASCADE,
    distance_km REAL,
    time_delta_minutes REAL,
    description TEXT NOT NULL,
    alternative_explanation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Open',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    priority TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'Pending Review',
    epistemic_label TEXT NOT NULL DEFAULT 'Hypothesis',
    rationale TEXT NOT NULL,
    recommended_action TEXT NOT NULL,
    supporting_record_ids_json TEXT NOT NULL DEFAULT '[]',
    contradictory_record_ids_json TEXT NOT NULL DEFAULT '[]',
    alternative_explanation TEXT NOT NULL DEFAULT '',
    reviewer_notes TEXT NOT NULL DEFAULT '',
    reviewed_by TEXT,
    reviewed_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS entities (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    label TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT '',
    record_ids_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS entity_edges (
    id TEXT PRIMARY KEY,
    case_id TEXT NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    source_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    target_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
    relation TEXT NOT NULL,
    weight INTEGER NOT NULL DEFAULT 1,
    record_ids_json TEXT NOT NULL DEFAULT '[]'
);

CREATE TABLE IF NOT EXISTS audit_log (
    seq INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    timestamp_utc TEXT NOT NULL,
    prev_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_records_case ON records(case_id);
CREATE INDEX IF NOT EXISTS idx_records_file ON records(evidence_file_id);
CREATE INDEX IF NOT EXISTS idx_records_month ON records(case_id, month_key);
CREATE INDEX IF NOT EXISTS idx_audit_case ON audit_log(case_id, seq);
"""


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(SCHEMA_SQL)
        # Safe in-place migration for existing databases created before multimodal support
        cols = {row[1] for row in conn.execute("PRAGMA table_info(records)").fetchall()}
        if "media_meta_json" not in cols:
            conn.execute("ALTER TABLE records ADD COLUMN media_meta_json TEXT NOT NULL DEFAULT '{}'")


def compute_audit_hash(
    case_id: str,
    action: str,
    actor: str,
    details_canonical: str,
    timestamp_utc: str,
    prev_hash: str,
) -> str:
    payload = "|".join([case_id, action, actor, details_canonical, timestamp_utc, prev_hash])
    return sha256_text(payload)


def append_audit(
    conn: sqlite3.Connection,
    case_id: str,
    action: str,
    actor: str,
    details: dict[str, Any] | None = None,
    timestamp_utc: str | None = None,
) -> dict[str, Any]:
    ts = timestamp_utc or utc_now_iso()
    details_obj = details or {}
    details_canonical = json.dumps(details_obj, ensure_ascii=False, sort_keys=True)
    row = conn.execute(
        "SELECT entry_hash FROM audit_log ORDER BY seq DESC LIMIT 1"
    ).fetchone()
    prev_hash = row["entry_hash"] if row else GENESIS_HASH
    entry_hash = compute_audit_hash(case_id, action, actor, details_canonical, ts, prev_hash)
    cur = conn.execute(
        """
        INSERT INTO audit_log (case_id, action, actor, details_json, timestamp_utc, prev_hash, entry_hash)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (case_id, action, actor, details_canonical, ts, prev_hash, entry_hash),
    )
    return {
        "seq": cur.lastrowid,
        "case_id": case_id,
        "action": action,
        "actor": actor,
        "details": details_obj,
        "timestamp_utc": ts,
        "prev_hash": prev_hash,
        "entry_hash": entry_hash,
    }


def verify_audit_chain(conn: sqlite3.Connection) -> dict[str, Any]:
    rows = conn.execute("SELECT * FROM audit_log ORDER BY seq ASC").fetchall()
    expected_prev = GENESIS_HASH
    broken_at = None
    reason = None
    for row in rows:
        if row["prev_hash"] != expected_prev:
            broken_at = row["seq"]
            reason = f"prev_hash mismatch at seq {row['seq']}"
            break
        recomputed = compute_audit_hash(
            row["case_id"],
            row["action"],
            row["actor"],
            row["details_json"],
            row["timestamp_utc"],
            row["prev_hash"],
        )
        if recomputed != row["entry_hash"]:
            broken_at = row["seq"]
            reason = f"entry_hash mismatch at seq {row['seq']}"
            break
        expected_prev = row["entry_hash"]
    return {
        "intact": broken_at is None,
        "total_entries": len(rows),
        "head_hash": expected_prev,
        "broken_at_seq": broken_at,
        "reason": reason,
        "verified_at": utc_now_iso(),
    }


def verify_evidence_files(conn: sqlite3.Connection, case_id: str | None = None) -> dict[str, Any]:
    if case_id:
        rows = conn.execute(
            "SELECT * FROM evidence_files WHERE case_id = ? ORDER BY imported_at ASC",
            (case_id,),
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM evidence_files ORDER BY imported_at ASC").fetchall()

    results = []
    all_ok = True
    for row in rows:
        p = Path(row["stored_path"])
        if not p.is_absolute():
            p = BASE_DIR / p
        exists = p.exists()
        actual_hash = sha256_bytes(p.read_bytes()) if exists else None
        matched = exists and (actual_hash == row["sha256"])
        if not matched:
            all_ok = False
        results.append(
            {
                "id": row["id"],
                "filename": row["filename"],
                "expected_sha256": row["sha256"],
                "actual_sha256": actual_hash,
                "exists": exists,
                "verified": matched,
                "size_bytes": p.stat().st_size if exists else 0,
            }
        )
    return {
        "all_verified": all_ok,
        "total_files": len(results),
        "files": results,
        "verified_at": utc_now_iso(),
    }


def index_record_fts(conn: sqlite3.Connection, rec: dict[str, Any]) -> None:
    conn.execute("DELETE FROM records_fts WHERE record_id = ?", (rec["id"],))
    conn.execute(
        """
        INSERT INTO records_fts (record_id, case_id, source_type, sender, receiver, location, language, content)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            rec["id"],
            rec["case_id"],
            rec["source_type"],
            rec.get("sender", ""),
            rec.get("receiver", ""),
            rec.get("location", ""),
            rec.get("language", "English"),
            rec.get("content", ""),
        ),
    )


def save_raw_evidence_file(case_id: str, file_id: str, filename: str, raw_bytes: bytes) -> tuple[str, str]:
    ensure_dirs()
    safe_name = "".join(c if c.isalnum() or c in "._-" else "_" for c in os.path.basename(filename))
    if not safe_name:
        safe_name = "evidence.bin"
    case_dir = EVIDENCE_FILES_DIR / case_id
    case_dir.mkdir(parents=True, exist_ok=True)
    target = case_dir / f"{file_id}_{safe_name}"
    target.write_bytes(raw_bytes)
    rel_path = str(target.relative_to(BASE_DIR))
    return rel_path, sha256_bytes(raw_bytes)


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value_json FROM settings WHERE key = ?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value_json"])
    except Exception:
        return default


def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    now = utc_now_iso()
    conn.execute(
        """
        INSERT INTO settings (key, value_json, updated_at)
        VALUES (?, ?, ?)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = excluded.updated_at
        """,
        (key, json.dumps(value, ensure_ascii=False), now),
    )
