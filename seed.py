"""Deterministic synthetic seed dataset for EC-2026-001 (Operation Harbour Ledger).

All people, organizations, phones, accounts, logs, and amounts are 100% fictional.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from analyzer import DEFAULT_SYNONYM_GROUPS, normalize_timestamp
from db import (
    BASE_DIR,
    EVIDENCE_FILES_DIR,
    append_audit,
    get_conn,
    index_record_fts,
    save_raw_evidence_file,
    set_setting,
    sha256_text,
)

CASE_ID = "EC-2026-001"


# 6 evidence files (real UTF-8 files saved to data/evidence_files/EC-2026-001/)
EVIDENCE_FILES_META = [
    {
        "id": "EVD-001",
        "filename": "whatsapp_harbour_ops_synth.txt",
        "source_type": "Messages",
        "mime_type": "text/plain",
        "notes": "Synthetic chat export between logistics coordinator and yard agent (Jan–Jun 2026).",
    },
    {
        "id": "EVD-002",
        "filename": "telegram_clearance_desk_synth.txt",
        "source_type": "Messages",
        "mime_type": "text/plain",
        "notes": "Synthetic messaging thread referencing container manifest review and 'neeli file'.",
    },
    {
        "id": "EVD-003",
        "filename": "sms_gateway_export_synth.csv",
        "source_type": "SMS / Tower",
        "mime_type": "text/csv",
        "notes": "Synthetic SMS alerts & cell-tower handover summary (note: partial TZ omission).",
    },
    {
        "id": "EVD-004",
        "filename": "tower_cdr_nhava_pune_synth.csv",
        "source_type": "SMS / Tower",
        "mime_type": "text/csv",
        "notes": "Synthetic CDR tower ping log showing Pune vs Nhava Sheva spatiotemporal overlap.",
    },
    {
        "id": "EVD-005",
        "filename": "harbour_petty_ledger_2026_synth.csv",
        "source_type": "Ledger",
        "mime_type": "text/csv",
        "notes": "Synthetic warehouse & brokerage disbursement ledger in INR.",
    },
    {
        "id": "EVD-006",
        "filename": "mail_bluefile_revision_synth.eml",
        "source_type": "Email",
        "mime_type": "message/rfc822",
        "notes": "Synthetic email memo attaching revised inspection sheet for Blue File folder.",
    },
]

# Exactly 43 records:
#   Language counts: English=22 (51%), Hinglish (Code-Mixed)=19 (44%), Hindi (Devanagari)=2 (5%)
#   missing_tz=1 count: exactly 18
#   Monthly distribution (Jan-Jun 2026):
#     Jan 26: 4 Messages
#     Feb 26: 3 Messages, 1 Ledger = 4
#     Mar 26: 3 Messages, 1 Ledger = 4
#     Apr 26: 5 Messages, 1 SMS/Tower, 1 Ledger = 7
#     May 26: 10 Messages, 4 SMS/Tower, 3 Ledger, 1 Email = 18  (Wait let's match Jan4 Feb4 Mar4 Apr7 May18 Jun6 = 43)
#     Jun 26: 4 Messages, 1 SMS/Tower, 1 Ledger = 6
#   Source totals: Messages=29, SMS/Tower=6, Ledger=7, Email=1 -> 43!
RAW_RECORDS = [
    # --- JAN 2026 (4 Messages) ---
    ("REC-0101", "EVD-001", "Messages", "WA:L01", "2026-01-09 10:15:00 +05:30", "Rohan Kulkarni", "Meera Joshi", "Pune", 18.5204, 73.8567, "English", "Quarterly container audit schedule uploaded to shared portal for Q1 review.", None),
    ("REC-0102", "EVD-001", "Messages", "WA:L02", "2026-01-14 14:22:00", "Rohan Kulkarni", "Vikram Shetty", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Bhai Q1 manifest sheet check kar liya, kal subah update bhej dunga.", None),
    ("REC-0103", "EVD-001", "Messages", "WA:L03", "2026-01-21 16:40:00 +05:30", "Meera Joshi", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "English", "Confirming warehouse insurance renewal for Bay 3 completed cleanly.", None),
    ("REC-0104", "EVD-002", "Messages", "TG:L01", "2026-01-28 19:05:00", "Vikram Shetty", "Sameer Patil", "Navi Mumbai", 19.0330, 73.0297, "Hinglish (Code-Mixed)", "Yard 4 ka roster aur gate pass list raat tak final karna hai.", None),

    # --- FEB 2026 (3 Messages, 1 Ledger = 4) ---
    ("REC-0201", "EVD-001", "Messages", "WA:L04", "2026-02-05 09:30:00 +05:30", "Meera Joshi", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "English", "Please archive the blue file draft once customs broker signs off.", None),
    ("REC-0202", "EVD-001", "Messages", "WA:L05", "2026-02-12 11:48:00", "Vikram Shetty", "Rohan Kulkarni", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Aaj subah neeli file counter pe rakhi thi, clerk ne sign pending bola.", None),
    ("REC-0203", "EVD-002", "Messages", "TG:L02", "2026-02-19 21:15:00", "Sameer Patil", "Vikram Shetty", "Panvel", 18.9894, 73.1175, "Hinglish (Code-Mixed)", "Kal inspection team aane wali hai, sab paperwork theek rakho.", None),
    ("REC-0204", "EVD-005", "Ledger", "LDG:002", "2026-02-23 15:00:00 +05:30", "Harbour Ledger Acct", "Konkan Haulage (Synth)", "Mumbai", 19.0760, 72.8777, "English", "Invoice KH-204 settlement for routine crane maintenance — INR 48,500 via NEFT.", 48500.0),

    # --- MAR 2026 (3 Messages, 1 Ledger = 4) ---
    ("REC-0301", "EVD-001", "Messages", "WA:L06", "2026-03-04 10:05:00 +05:30", "Rohan Kulkarni", "Meera Joshi", "Pune", 18.5204, 73.8567, "English", "Port authority requested updated bill of lading copies before Friday noon.", None),
    ("REC-0302", "EVD-002", "Messages", "TG:L03", "2026-03-11 20:42:00", "Vikram Shetty", "Sameer Patil", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Yaar blue file wali entry alag folder mein mat daalo, seedha main sheet mein likho.", None),
    ("REC-0303", "EVD-001", "Messages", "WA:L07", "2026-03-18 13:20:00", "Sameer Patil", "Rohan Kulkarni", "Mumbai", 19.0760, 72.8777, "Hinglish (Code-Mixed)", "Mumbai office se driver nikal gaya hai, chaabi guard room mein de dega.", None),
    ("REC-0304", "EVD-005", "Ledger", "LDG:003", "2026-03-27 17:10:00 +05:30", "Harbour Ledger Acct", "Sahyadri Brokers (Synth)", "Pune", 18.5204, 73.8567, "English", "Brokerage advance recorded against March docket — INR 1,25,000 via RTGS.", 125000.0),

    # --- APR 2026 (5 Messages, 1 SMS/Tower, 1 Ledger = 7) ---
    ("REC-0401", "EVD-001", "Messages", "WA:L08", "2026-04-02 11:00:00 +05:30", "Meera Joshi", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "Hinglish (Code-Mixed)", "Compliance team ne Q2 retainers approve karne se pehle original vendor KYC documents maange hain.", None),
    ("REC-0402", "EVD-001", "Messages", "WA:L09", "2026-04-08 16:30:00", "Rohan Kulkarni", "Vikram Shetty", "Pune", 18.5204, 73.8567, "Hinglish (Code-Mixed)", "Neeli file ka revised summary aaj shaam tak scan karke bhejo.", None),
    ("REC-0403", "EVD-002", "Messages", "TG:L04", "2026-04-14 22:18:00", "Vikram Shetty", "Sameer Patil", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Gate 3 par container seal number match nahi hua, supervisor se baat karna hai.", None),
    ("REC-0404", "EVD-003", "SMS / Tower", "SMS:001", "2026-04-18 19:02:00 +05:30", "Alert-SMS", "Rohan Kulkarni", "Vashi", 19.0771, 72.9986, "English", "OTP alert: Portal document repository sign-in requested from unrecognized browser.", None),
    ("REC-0405", "EVD-001", "Messages", "WA:L10", "2026-04-21 12:10:00 +05:30", "Rohan Kulkarni", "Meera Joshi", "Pune", 18.5204, 73.8567, "English", "Shared the updated vendor tax certificate and cancelled cheque for file completion.", None),
    ("REC-0406", "EVD-002", "Messages", "TG:L05", "2026-04-25 23:04:00", "Sameer Patil", "Vikram Shetty", "Thane", 19.2183, 72.9781, "Hinglish (Code-Mixed)", "Bhai kal wala hisaab clear kar dena, accounts se reminder aaya hai.", None),
    ("REC-0407", "EVD-005", "Ledger", "LDG:004", "2026-04-28 14:40:00 +05:30", "Harbour Ledger Acct", "WestCoast Logistics (Synth)", "Navi Mumbai", 19.0330, 73.0297, "English", "Disbursement memo WC-09 for express demurrage clearance — INR 2,10,000 via NEFT.", 210000.0),

    # --- MAY 2026 (10 Messages, 4 SMS/Tower, 3 Ledger, 1 Email = 18) ---
    ("REC-0501", "EVD-001", "Messages", "WA:L11", "2026-05-03 08:45:00 +05:30", "Vikram Shetty", "Rohan Kulkarni", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Subah yard open hua, neeli file wali container list security ko de di.", None),
    ("REC-0502", "EVD-001", "Messages", "WA:L12", "2026-05-06 11:20:00", "Rohan Kulkarni", "Vikram Shetty", "Pune", 18.5204, 73.8567, "Hindi (Devanagari)", "कृपया नीली फाइल की जांच रिपोर्ट आज शाम तक भेज दें ताकि लेखा टीम मिलान कर सके।", None),
    ("REC-0503", "EVD-005", "Ledger", "LDG:005", "2026-05-06 16:05:00 +05:30", "Harbour Ledger Acct", "Delta Marine Svcs (Synth)", "Nhava Sheva", 18.9499, 72.9512, "English", "Reference transfer proximate to file revision memo — INR 3,40,000 via RTGS.", 340000.0),
    ("REC-0504", "EVD-006", "Email", "EML:001", "2026-05-07 10:12:00 +05:30", "Rohan Kulkarni", "Audit Desk (Synth)", "Pune", 18.5204, 73.8567, "English", "Subject: Blue File Revision v3 — Attached updated inspection sheet with handwritten tare-weight correction noted at Yard 4.", None),
    ("REC-0505", "EVD-002", "Messages", "TG:L06", "2026-05-09 22:55:00", "Sameer Patil", "Vikram Shetty", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Abhi raat ko payment confirmation mat bhejo, subah bank khulne ke baad dekhenge.", None),
    ("REC-0506", "EVD-003", "SMS / Tower", "SMS:002", "2026-05-10 09:14:00 +05:30", "Bank-Alert (Synth)", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "English", "Synthetic Bank Alert: INR 1,85,000 transfer initiated. Ref TXN-88421.", 185000.0),
    ("REC-0507", "EVD-005", "Ledger", "LDG:006", "2026-05-10 09:42:00 +05:30", "Harbour Ledger Acct", "Vertex Advisory (Synth)", "Mumbai", 19.0760, 72.8777, "English", "Consulting & inspection invoice VA-312 settled — INR 1,85,000 via NEFT (Ref TXN-88421).", 185000.0),
    ("REC-0508", "EVD-001", "Messages", "WA:L13", "2026-05-11 13:18:00 +05:30", "Meera Joshi", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "English", "Reminder: attach original stamped invoice copies for every entry above INR 1,00,000.", None),
    # Spatiotemporal conflict pair: REC-0509 (Pune 14:10 IST) vs REC-0510 (Nhava Sheva 14:32 IST) — ~105 km in 22 min!
    ("REC-0509", "EVD-004", "SMS / Tower", "CDR:401", "2026-05-14 14:10:00 +05:30", "Rohan Kulkarni", "Tower-PN-14", "Shivajinagar, Pune", 18.5308, 73.8475, "English", "Cell tower registration PUNE-SHV-14 (IMSI-SYNTH-7712). Active voice session logged 04m12s.", None),
    ("REC-0510", "EVD-004", "SMS / Tower", "CDR:402", "2026-05-14 14:32:00 +05:30", "Rohan Kulkarni", "Tower-NS-09", "Nhava Sheva / JNPT", 18.9499, 72.9512, "English", "Cell tower registration JNPT-YARD-09 (IMSI-SYNTH-7712). Data packet burst recorded near Gate 3.", None),
    ("REC-0511", "EVD-001", "Messages", "WA:L14", "2026-05-14 14:25:00", "Rohan Kulkarni", "Meera Joshi", "Pune", 18.5204, 73.8567, "Hinglish (Code-Mixed)", "Main abhi Pune office mein hi hoon, thodi der mein call karta hoon.", None),
    ("REC-0512", "EVD-002", "Messages", "TG:L07", "2026-05-15 21:40:00", "Vikram Shetty", "Sameer Patil", "Nhava Sheva", 18.9499, 72.9512, "Hinglish (Code-Mixed)", "Neeli file wala duplicate printout destroy nahi karna hai, audit copy rakhna zaroori hai.", None),
    ("REC-0513", "EVD-001", "Messages", "WA:L15", "2026-05-18 10:50:00", "Vikram Shetty", "Rohan Kulkarni", "Nhava Sheva", 18.9499, 72.9512, "Hindi (Devanagari)", "गेट 3 पर सील मिलान पूरा हो गया है और नीली फाइल की प्रति कार्यालय में सुरक्षित है।", None),
    ("REC-0514", "EVD-003", "SMS / Tower", "SMS:003", "2026-05-19 18:11:00 +05:30", "Port-Alert (Synth)", "Vikram Shetty", "Nhava Sheva", 18.9499, 72.9512, "English", "Synthetic Port SMS: Container MRKU-441029 cleared Gate 3 outbound exit.", None),
    ("REC-0515", "EVD-002", "Messages", "TG:L08", "2026-05-22 23:20:00", "Sameer Patil", "Vikram Shetty", "Alibaug", 18.6414, 72.8722, "Hinglish (Code-Mixed)", "Bhai raat ko driver ka bill settle karna hai, 12000 wala khata dekh lo.", None),
    ("REC-0516", "EVD-005", "Ledger", "LDG:007", "2026-05-23 11:05:00 +05:30", "Harbour Ledger Acct", "Local Transport (Synth)", "Panvel", 18.9894, 73.1175, "English", "Petty transport reimbursement — INR 12,000 paid via UPI.", 12000.0),
    ("REC-0517", "EVD-001", "Messages", "WA:L16", "2026-05-26 15:30:00 +05:30", "Meera Joshi", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "English", "Note: Secondary handset for field team is registered under the same shared logistics plan.", None),
    ("REC-0518", "EVD-002", "Messages", "TG:L09", "2026-05-29 19:50:00", "Vikram Shetty", "Rohan Kulkarni", "Navi Mumbai", 19.0330, 73.0297, "Hinglish (Code-Mixed)", "Blue file mein teen pages missing lag rahe the, scanner log check karna padega.", None),

    # --- JUN 2026 (4 Messages, 1 SMS/Tower, 1 Ledger = 6) ---
    ("REC-0601", "EVD-001", "Messages", "WA:L17", "2026-06-03 10:15:00 +05:30", "Rohan Kulkarni", "Meera Joshi", "Pune", 18.5204, 73.8567, "Hinglish (Code-Mixed)", "Confirmed hai, IT logs ke hisaab se shared SIM Pune dispatch desk ko issued tha.", None),
    ("REC-0602", "EVD-004", "SMS / Tower", "CDR:403", "2026-06-06 12:08:00 +05:30", "Vikram Shetty", "Tower-NS-04", "Nhava Sheva", 18.9499, 72.9512, "English", "Routine cell ping JNPT-YARD-04 matching scheduled shift roster.", None),
    ("REC-0603", "EVD-002", "Messages", "TG:L10", "2026-06-10 17:40:00", "Sameer Patil", "Vikram Shetty", "Mumbai", 19.0760, 72.8777, "Hinglish (Code-Mixed)", "Kal audit review meeting hai, sab blue file aur ledger printouts leke aao.", None),
    ("REC-0604", "EVD-005", "Ledger", "LDG:008", "2026-06-14 14:25:00 +05:30", "Harbour Ledger Acct", "Konkan Haulage (Synth)", "Mumbai", 19.0760, 72.8777, "English", "Monthly container haulage reconciliation invoice KH-288 — INR 64,000 via NEFT.", 64000.0),
    ("REC-0605", "EVD-001", "Messages", "WA:L18", "2026-06-18 11:05:00 +05:30", "Meera Joshi", "Rohan Kulkarni", "Pune", 18.5204, 73.8567, "English", "All Q2 compliance checklists signed by operations manager; archive pending final KYC.", None),
    ("REC-0606", "EVD-001", "Messages", "WA:L19", "2026-06-21 16:45:00", "Rohan Kulkarni", "Sameer Patil", "Pune", 18.5204, 73.8567, "Hinglish (Code-Mixed)", "Theek hai, final closing packet Monday morning submit kar denge.", None),
]

PATTERN_CLUSTERS = [
    {
        "id": "PAT-BLUE-FILE",
        "title": "Multilingual Phrase Shift: 'neeli file / blue file / नीली फाइल'",
        "pattern_type": "Phrase Shift",
        "severity": "High",
        "cross_source_matches": 3,
        "summary": "Recurring reference to a colour-coded folder shifts between English ('blue file'), Hinglish ('neeli file'), and Hindi Devanagari ('नीली फाइल') across WhatsApp, Telegram, and Email.",
        "rationale": "Cross-script references cluster tightly around May 2026 inspection edits and ledger disbursements; however, routine office filing uses the same label.",
        "terms": ["neeli file", "blue file", "नीली फाइल"],
        "record_ids": ["REC-0201", "REC-0202", "REC-0302", "REC-0402", "REC-0501", "REC-0502", "REC-0504", "REC-0512", "REC-0513", "REC-0518", "REC-0603"],
        "status": "Hypothesis",
    },
    {
        "id": "PAT-SPATIOTEMP",
        "title": "Impossible Travel Overlap: Pune vs Nhava Sheva",
        "pattern_type": "Timestamp Conflict",
        "severity": "High",
        "cross_source_matches": 2,
        "summary": "CDR logs place IMSI-SYNTH-7712 in Shivajinagar, Pune at 14:10 IST and at Nhava Sheva / JNPT (~105 km away) at 14:32 IST — a 22-minute gap.",
        "rationale": "Physical transit between Pune and JNPT normally requires 130–180 minutes. Requires verification of shared handset/SIM assignment.",
        "terms": ["Shivajinagar, Pune", "Nhava Sheva", "IMSI-SYNTH-7712"],
        "record_ids": ["REC-0509", "REC-0510", "REC-0511", "REC-0517", "REC-0601"],
        "status": "Needs Verification",
    },
    {
        "id": "PAT-FIN-PROX",
        "title": "Proximate INR Transfer & Memo Clustering",
        "pattern_type": "Financial Proximity",
        "severity": "Medium",
        "cross_source_matches": 2,
        "summary": "High-value NEFT/RTGS ledger entries (₹1.85L and ₹3.40L) occur within 24 hours of Blue File revision messages and SMS bank alerts.",
        "rationale": "Temporal proximity warrants checking original vendor KYC and GST invoices; does not by itself imply irregularity.",
        "terms": ["TXN-88421", "INR 1,85,000", "INR 3,40,000"],
        "record_ids": ["REC-0502", "REC-0503", "REC-0504", "REC-0506", "REC-0507"],
        "status": "Hypothesis",
    },
    {
        "id": "PAT-TZ-OMIT",
        "title": "Timezone Offset Omissions Across Chat & SMS Exports",
        "pattern_type": "Metadata Gap",
        "severity": "Low",
        "cross_source_matches": 1,
        "summary": "18 of 43 source records lack explicit UTC/IST offset markers in raw exports, creating ±5.5-hour ordering ambiguity if mixed with UTC logs.",
        "rationale": "Raw WhatsApp/Telegram exports frequently store local device time without offset headers.",
        "terms": ["missing_tz", "UTC", "IST"],
        "record_ids": ["REC-0102", "REC-0104", "REC-0202", "REC-0404", "REC-0502", "REC-0505", "REC-0511"],
        "status": "Verified Fact",
    },
    {
        "id": "PAT-LATE-BURST",
        "title": "Late-Evening Messaging Burst (21:00–23:30)",
        "pattern_type": "Temporal Burst",
        "severity": "Medium",
        "cross_source_matches": 1,
        "summary": "Five operational coordination messages occur between 21:00 and 23:30 local time, coinciding with yard handovers and settlement reminders.",
        "rationale": "Port logistics runs 24/7 shifts; evening messaging is common for outbound truck scheduling.",
        "terms": ["Gate 3", "raat", "payment confirmation"],
        "record_ids": ["REC-0203", "REC-0403", "REC-0406", "REC-0505", "REC-0515"],
        "status": "Hypothesis",
    },
    {
        "id": "PAT-PORT-SEAL",
        "title": "Container Seal & Yard 4 Discrepancy Follow-up",
        "pattern_type": "Cross-Source Link",
        "severity": "Low",
        "cross_source_matches": 1,
        "summary": "Initial Gate 3 seal mismatch reported in Telegram (Apr 14) later resolved in Hindi WhatsApp note (May 18) before outbound clearance SMS (May 19).",
        "rationale": "Appears to be a documented operational exception resolved through normal supervisor escalation.",
        "terms": ["Gate 3", "seal", "MRKU-441029"],
        "record_ids": ["REC-0403", "REC-0513", "REC-0514"],
        "status": "Verified Fact",
    },
]

LEADS_DATA = [
    {
        "id": "LEAD-1D2B4A",
        "title": 'Review contextual shift in "neeli file / blue file / नीली फाइल" alongside adjacent ledger records',
        "priority": "High",
        "status": "Pending Review",
        "epistemic_label": "Hypothesis",
        "rationale": "The phrase appears 11 times across English, Hinglish, and Hindi Devanagari in WhatsApp, Telegram, and Email. Three instances occur within 24 hours of INR ledger disbursements.",
        "recommended_action": "Obtain the physical/scanned Blue File revision log (v1–v3) and cross-check invoice attachments for Delta Marine and Vertex Advisory.",
        "supporting_ids": ["REC-0202", "REC-0302", "REC-0502", "REC-0503", "REC-0504", "REC-0518"],
        "contradictory_ids": ["REC-0201", "REC-0512", "REC-0513"],
        "alternative_explanation": "Color-coded physical folders ('blue file') are standard port brokerage practice. One message explicitly warns NOT to destroy audit copies.",
    },
    {
        "id": "LEAD-54F53E",
        "title": "Reconcile cross-source timestamp and location conflict between Pune and Nhava Sheva logs",
        "priority": "High",
        "status": "Pending Review",
        "epistemic_label": "Hypothesis",
        "rationale": "CDR entries place IMSI-SYNTH-7712 in Shivajinagar, Pune at 14:10 IST and Nhava Sheva / JNPT at 14:32 IST (~104.7 km apart in 22 minutes).",
        "recommended_action": "Subpoena/request carrier SIM-issuance logs, IMEI device pairing records, and Pune office badge-swipe timestamps for 2026-05-14.",
        "supporting_ids": ["REC-0509", "REC-0510"],
        "contradictory_ids": ["REC-0511", "REC-0517", "REC-0601"],
        "alternative_explanation": "Two internal messages explicitly note a secondary field handset shared under the same logistics plan, which could explain simultaneous registrations.",
    },
    {
        "id": "LEAD-5209D6",
        "title": "Obtain bank KYC and original invoices for proximate INR transfer references",
        "priority": "Medium",
        "status": "Pending Review",
        "epistemic_label": "Hypothesis",
        "rationale": "Multiple NEFT/RTGS disbursements (INR 1,25,000 to INR 3,40,000) appear in the petty ledger with matching bank SMS TXN-88421.",
        "recommended_action": "Verify GST invoices, bank KYC, and payment authorization signatures for Delta Marine Svcs, Vertex Advisory, and WestCoast Logistics.",
        "supporting_ids": ["REC-0304", "REC-0407", "REC-0503", "REC-0506", "REC-0507"],
        "contradictory_ids": ["REC-0401", "REC-0405", "REC-0508"],
        "alternative_explanation": "Compliance messages show proactive requests for vendor KYC and cancelled cheques, consistent with standard corporate accounting.",
    },
    {
        "id": "LEAD-D70E1E",
        "title": "Verify raw source timezones for records lacking explicit offset metadata",
        "priority": "Low",
        "status": "Pending Review",
        "epistemic_label": "Hypothesis",
        "rationale": "18 of 43 records lack explicit UTC/IST timezone suffixes in their exported timestamps, potentially shifting event sequence by up to 5.5 hours.",
        "recommended_action": "Inspect original device OS timezone settings and server header offsets for EVD-001, EVD-002, and EVD-003 before court filing.",
        "supporting_ids": ["REC-0102", "REC-0104", "REC-0404", "REC-0502", "REC-0505"],
        "contradictory_ids": ["REC-0509", "REC-0510"],
        "alternative_explanation": "Local Indian mobile exports commonly omit +05:30 while actually storing IST device time.",
    },
]

ENTITIES = [
    ("ENT-ROHAN", "Rohan Kulkarni", "Person", "Logistics Coordinator (Synth)", ["REC-0101", "REC-0502", "REC-0504", "REC-0509", "REC-0510"]),
    ("ENT-VIKRAM", "Vikram Shetty", "Person", "Yard Agent (Synth)", ["REC-0104", "REC-0202", "REC-0501", "REC-0513", "REC-0602"]),
    ("ENT-MEERA", "Meera Joshi", "Person", "Compliance Lead (Synth)", ["REC-0103", "REC-0201", "REC-0401", "REC-0508", "REC-0605"]),
    ("ENT-SAMEER", "Sameer Patil", "Person", "Field Supervisor (Synth)", ["REC-0104", "REC-0203", "REC-0406", "REC-0505", "REC-0515"]),
    ("ENT-BLUEFILE", "Blue File / नीली फाइल", "Phrase", "Tracked Multilingual Cluster", ["REC-0201", "REC-0202", "REC-0302", "REC-0502", "REC-0504", "REC-0513"]),
    ("ENT-PUNE", "Pune Office", "Location", "18.5204°N, 73.8567°E", ["REC-0101", "REC-0504", "REC-0509", "REC-0511"]),
    ("ENT-JNPT", "Nhava Sheva / JNPT", "Location", "18.9499°N, 72.9512°E", ["REC-0102", "REC-0501", "REC-0510", "REC-0514"]),
    ("ENT-SIM", "IMSI-SYNTH-7712", "Device", "Shared Logistics Plan SIM", ["REC-0509", "REC-0510", "REC-0517", "REC-0601"]),
    ("ENT-TXN", "TXN-88421 (₹1.85L)", "Account", "NEFT Settlement Ref", ["REC-0506", "REC-0507"]),
    ("ENT-DELTA", "Delta Marine (₹3.40L)", "Account", "RTGS Vendor Account (Synth)", ["REC-0503"]),
]

EDGES = [
    ("EDG-01", "ENT-ROHAN", "ENT-VIKRAM", "12 msgs", 5, ["REC-0102", "REC-0202", "REC-0501", "REC-0502", "REC-0513"]),
    ("EDG-02", "ENT-ROHAN", "ENT-MEERA", "9 msgs", 4, ["REC-0101", "REC-0103", "REC-0201", "REC-0401", "REC-0508"]),
    ("EDG-03", "ENT-VIKRAM", "ENT-SAMEER", "8 msgs", 4, ["REC-0104", "REC-0203", "REC-0403", "REC-0505", "REC-0515"]),
    ("EDG-04", "ENT-ROHAN", "ENT-BLUEFILE", "references", 4, ["REC-0402", "REC-0502", "REC-0504"]),
    ("EDG-05", "ENT-VIKRAM", "ENT-BLUEFILE", "references", 4, ["REC-0202", "REC-0302", "REC-0501", "REC-0512", "REC-0513"]),
    ("EDG-06", "ENT-ROHAN", "ENT-SIM", "assigned", 3, ["REC-0509", "REC-0510", "REC-0601"]),
    ("EDG-07", "ENT-SIM", "ENT-PUNE", "14:10 IST", 3, ["REC-0509"]),
    ("EDG-08", "ENT-SIM", "ENT-JNPT", "14:32 IST (CONFLICT)", 3, ["REC-0510"]),
    ("EDG-09", "ENT-ROHAN", "ENT-TXN", "SMS + Ledger", 2, ["REC-0506", "REC-0507"]),
    ("EDG-10", "ENT-BLUEFILE", "ENT-DELTA", "24h proximity", 2, ["REC-0502", "REC-0503", "REC-0504"]),
]


def _render_file_bytes(file_meta: dict[str, str], recs: list[tuple]) -> bytes:
    fid = file_meta["id"]
    matching = [r for r in recs if r[1] == fid]
    if file_meta["filename"].endswith(".csv"):
        lines = ["record_ref,timestamp,sender,receiver,location,language,amount_inr,content"]
        for r in matching:
            amt = "" if r[12] is None else str(r[12])
            escaped = r[11].replace('"', '""')
            lines.append(f'{r[3]},"{r[4]}","{r[5]}","{r[6]}","{r[7]}","{r[10]}",{amt},"{escaped}"')
        return ("\n".join(lines) + "\n").encode("utf-8")
    if file_meta["filename"].endswith(".eml"):
        r = matching[0]
        body = (
            f"From: {r[5]} <rohan.k@harbour-synth.example>\n"
            f"To: {r[6]} <audit@harbour-synth.example>\n"
            f"Date: {r[4]}\n"
            f"X-Location: {r[7]}\n"
            f"Subject: Blue File Revision v3\n\n"
            f"Attached updated inspection sheet with handwritten tare-weight correction noted at Yard 4.\n"
            f"Please correlate against ledger entries prior to Q2 filing.\n"
        )
        return body.encode("utf-8")
    lines = [f"[{r[4]}] {r[5]} -> {r[6]} ({r[7]}): {r[11]}" for r in matching]
    return ("\n".join(lines) + "\n").encode("utf-8")


def seed_demo_case(force_reset: bool = False) -> bool:
    """Seed EC-2026-001 if missing, or reset it when force_reset=True."""
    with get_conn() as conn:
        exists = conn.execute("SELECT id FROM cases WHERE id = ?", (CASE_ID,)).fetchone()
        if exists and not force_reset:
            return False

        if force_reset:
            # Clear existing demo case records & files
            conn.execute("DELETE FROM records_fts WHERE case_id = ?", (CASE_ID,))
            conn.execute("DELETE FROM cases WHERE id = ?", (CASE_ID,))
            other_cases = conn.execute("SELECT COUNT(*) FROM cases").fetchone()[0]
            if other_cases == 0:
                conn.execute("DELETE FROM audit_log")
            else:
                # Preserve unbroken global hash chain when other cases exist
                append_audit(
                    conn,
                    CASE_ID,
                    "DEMO CASE RESET",
                    "System Seeder",
                    {"case_id": CASE_ID, "reason": "Clean synthetic re-seed"},
                )
            case_dir = EVIDENCE_FILES_DIR / CASE_ID
            if case_dir.exists():
                for p in case_dir.glob("*"):
                    if p.is_file():
                        p.unlink()

        base_ts = "2026-12-22 10:09:47 UTC"
        conn.execute(
            """
            INSERT INTO cases (id, title, unit, status, classification, description, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                CASE_ID,
                "Operation Harbour Ledger — Synthetic Case 001",
                "Maharashtra Maritime & Economic Forensics (Synthetic)",
                "Active Investigation",
                "SYNTHETIC DEMONSTRATION DATA",
                'Fictional training case demonstrating cross-source correlation, Hindi/English/Hinglish phrase shift detection ("neeli file / blue file / नीली फाइल"), timestamp/location conflict flagging (Pune vs Nhava Sheva), and explainable lead generation with supporting and contradictory evidence.',
                base_ts,
                base_ts,
            ),
        )

        # Save real synthetic evidence files & hash them
        rec_counts: dict[str, int] = {}
        for r in RAW_RECORDS:
            rec_counts[r[1]] = rec_counts.get(r[1], 0) + 1

        for meta in EVIDENCE_FILES_META:
            raw_bytes = _render_file_bytes(meta, RAW_RECORDS)
            rel_path, digest = save_raw_evidence_file(CASE_ID, meta["id"], meta["filename"], raw_bytes)
            conn.execute(
                """
                INSERT INTO evidence_files (
                    id, case_id, filename, stored_path, source_type, mime_type,
                    size_bytes, sha256, record_count, imported_by, imported_at, notes
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    meta["id"],
                    CASE_ID,
                    meta["filename"],
                    rel_path,
                    meta["source_type"],
                    meta["mime_type"],
                    len(raw_bytes),
                    digest,
                    rec_counts.get(meta["id"], 0),
                    "System Seeder",
                    base_ts,
                    meta["notes"],
                ),
            )
            append_audit(
                conn,
                CASE_ID,
                "EVIDENCE IMPORTED",
                "System Seeder",
                {"file_id": meta["id"], "filename": meta["filename"], "sha256": digest[:16]},
                timestamp_utc=base_ts,
            )

        # Insert 43 records & index into FTS5
        for r in RAW_RECORDS:
            (
                rid, fid, src_type, ref, ts_raw, sender, receiver,
                location, lat, lon, language, content, amount_inr,
            ) = r
            ts_utc, month_key, missing_tz = normalize_timestamp(ts_raw)
            flags = []
            if missing_tz:
                flags.append("missing_tz")
            if amount_inr is not None:
                flags.append("inr_ref")
            if any(t in content.lower() for t in ("neeli file", "blue file", "नीली फाइल")):
                flags.append("phrase_shift")
            if rid in ("REC-0509", "REC-0510"):
                flags.append("conflict_pair")
            rhash = sha256_text(f"{ref}|{ts_raw}|{content}")
            conn.execute(
                """
                INSERT INTO records (
                    id, case_id, evidence_file_id, source_type, record_ref,
                    timestamp_raw, timestamp_utc, month_key, missing_tz,
                    sender, receiver, location, lat, lon, language,
                    content, amount_inr, flags_json, record_hash, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    rid, CASE_ID, fid, src_type, ref,
                    ts_raw, ts_utc, month_key, missing_tz,
                    sender, receiver, location, lat, lon, language,
                    content, amount_inr, json.dumps(flags), rhash, base_ts,
                ),
            )
            index_record_fts(
                conn,
                {
                    "id": rid,
                    "case_id": CASE_ID,
                    "source_type": src_type,
                    "sender": sender,
                    "receiver": receiver,
                    "location": location,
                    "language": language,
                    "content": content,
                },
            )

        # Pattern clusters (6 clusters, 10 cross-source matches)
        for p in PATTERN_CLUSTERS:
            conn.execute(
                """
                INSERT INTO pattern_clusters (
                    id, case_id, title, pattern_type, severity, cross_source_matches,
                    summary, rationale, terms_json, record_ids_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    p["id"], CASE_ID, p["title"], p["pattern_type"], p["severity"],
                    p["cross_source_matches"], p["summary"], p["rationale"],
                    json.dumps(p["terms"], ensure_ascii=False),
                    json.dumps(p["record_ids"]),
                    p["status"], base_ts,
                ),
            )

        # Timestamp / location conflict (Pune vs Nhava Sheva)
        conn.execute(
            """
            INSERT INTO conflicts (
                id, case_id, title, conflict_type, severity,
                record_a_id, record_b_id, distance_km, time_delta_minutes,
                description, alternative_explanation, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'Open', ?)
            """,
            (
                "CNF-PUNE-JNPT",
                CASE_ID,
                "Pune vs Nhava Sheva Impossible Travel Overlap",
                "Spatiotemporal",
                "High",
                "REC-0509",
                "REC-0510",
                104.7,
                22.0,
                "IMSI-SYNTH-7712 registers at Shivajinagar, Pune (14:10 IST) and Nhava Sheva / JNPT (14:32 IST) — 104.7 km apart within 22 minutes (~285 km/h implied ground speed).",
                "Messages REC-0517 and REC-0601 report a secondary field handset issued on the same shared logistics plan.",
                base_ts,
            ),
        )

        # Leads (4 total, all Pending Review)
        for lead in LEADS_DATA:
            conn.execute(
                """
                INSERT INTO leads (
                    id, case_id, title, priority, status, epistemic_label,
                    rationale, recommended_action, supporting_record_ids_json,
                    contradictory_record_ids_json, alternative_explanation,
                    reviewer_notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '', ?, ?)
                """,
                (
                    lead["id"], CASE_ID, lead["title"], lead["priority"],
                    lead["status"], lead["epistemic_label"], lead["rationale"],
                    lead["recommended_action"],
                    json.dumps(lead["supporting_ids"]),
                    json.dumps(lead["contradictory_ids"]),
                    lead["alternative_explanation"], base_ts, base_ts,
                ),
            )

        # Entities & link graph edges
        for eid, label, etype, role, rids in ENTITIES:
            conn.execute(
                "INSERT INTO entities (id, case_id, label, entity_type, role, record_ids_json) VALUES (?, ?, ?, ?, ?, ?)",
                (eid, CASE_ID, label, etype, role, json.dumps(rids)),
            )
        for gid, src, dst, rel, weight, rids in EDGES:
            conn.execute(
                "INSERT INTO entity_edges (id, case_id, source_id, target_id, relation, weight, record_ids_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (gid, CASE_ID, src, dst, rel, weight, json.dumps(rids)),
            )

        # Default settings
        set_setting(conn, "reviewer_name", "Insp. A. Deshmukh (Demo)")
        set_setting(conn, "reviewer_badge", "SYNTH-001 · demo reviewer")
        set_setting(conn, "display_timezone", "UTC")
        set_setting(conn, "synonym_groups", DEFAULT_SYNONYM_GROUPS)
        set_setting(conn, "expand_synonyms_default", True)

        # Seed matching recent audit entries for demo continuity
        append_audit(
            conn,
            CASE_ID,
            "SEARCH EXECUTED",
            "Insp. A. Deshmukh (Demo)",
            {"query": "neeli file", "expanded": True, "hits": 11},
            timestamp_utc="2026-12-22 10:13:37 UTC",
        )
        append_audit(
            conn,
            CASE_ID,
            "CASE INITIALIZED",
            "Insp. A. Deshmukh (Demo)",
            {"case_id": CASE_ID, "records": len(RAW_RECORDS), "mode": "Offline-First"},
            timestamp_utc="2026-12-22 10:17:12 UTC",
        )

    return True
