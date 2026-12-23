# Evidence Copilot — Investigative Intelligence Platform (Working Prototype)

Offline-first digital forensics and investigative intelligence workbench rebuilt as a **zero-dependency, full-stack prototype** (Python 3.12 + SQLite FTS5 backend, dark-slate SPA frontend matching the saved Evidence Copilot dashboard).

> **Demonstration Notice:** Seeded case `EC-2026-001` (*Operation Harbour Ledger*) contains entirely fictional synthetic records. Outputs distinguish **Verified Facts** from **Hypotheses** and require independent human review.

## Quick Start

```bash
cd evidence-copilot
./start.sh
# or: PORT=8080 python3 server.py
```

Open `http://127.0.0.1:8080` in your browser. No `npm install`, `pip install`, or internet connection is required.

## Key Capabilities

- **SQLite + FTS5 Multilingual Search**: Indexes English, Hinglish (code-mixed), and Hindi (Devanagari `नीली फाइल`) using `unicode61` tokenizer with configurable synonym cluster expansion (`neeli file` ↔ `blue file` ↔ `नीली फाइल`).
- **SHA-256 Evidence Preservation**: Every imported file (`.txt`, `.csv`, `.json`, `.eml`) is written unmodified to `data/evidence_files/<case_id>/`, hashed with SHA-256, parsed into normalized records, and indexed into FTS5.
- **Tamper-Evident Audit Chain**: Every import, search, lead review, pattern run, export, and settings change appends an immutable SHA-256 hash-chained row (`prev_hash → entry_hash`). Use **Audit & Integrity → Verify Chain** at any time.
- **Spatiotemporal Conflict Detection**: Automatically flags impossible-travel pairs across cell-tower/CDR logs (e.g., Shivajinagar, Pune 14:10 IST vs Nhava Sheva / JNPT 14:32 IST — ~104.7 km in 22 min) with alternative explanations.
- **All 12 Views**: Dashboard, Case Workspace, Evidence Vault, Intelligence Search, Pattern Lab, Timeline, Link Analysis, Leads, Geo Intelligence, Case Brief, Audit & Integrity, and Settings.
- **Exports**: Download full case **Project ZIP** (manifest, originals, JSON datasets, audit chain, brief) or **Case Brief Markdown**, or print/save PDF from Case Brief view.

## Sample Files for Testing Import

Ready-to-import synthetic files are included in `sample_imports/`:
- `sample_imports/additional_chat.txt` — multilingual WhatsApp-style log with Hindi Devanagari, Hinglish, and English.
- `sample_imports/extra_ledger.csv` — additional INR ledger entries referencing `neeli file` and `blue file`.
