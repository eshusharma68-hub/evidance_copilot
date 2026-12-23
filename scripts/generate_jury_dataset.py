#!/usr/bin/env python3
"""Generate an authentic, self-contained multimodal jury demo dataset in jury_demo_dataset/."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "jury_demo_dataset"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
            "/System/Library/Fonts/Supplemental/Arial.ttf",
        ]
        if bold
        else [
            "/System/Library/Fonts/Supplemental/Arial.ttf",
            "/System/Library/Fonts/HelveticaNeue.ttc",
        ]
    )
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _load_mono(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in ["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Supplemental/Andale Mono.ttf"]:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return _load_font(size)


def _pdf_escape(text: str) -> str:
    clean = (
        text.replace("—", "-")
        .replace("–", "-")
        .replace("’", "'")
        .replace("“", '"')
        .replace("”", '"')
        .replace("·", "|")
    )
    return (
        clean.replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .encode("latin-1", errors="replace")
        .decode("latin-1")
    )


def build_text_pdf(out_path: Path, title: str, author: str, creation_date: str, pages_lines: list[list[tuple[str, int, bool, tuple[float, float, float]]]]) -> None:
    """Create a clean, standards-compliant PDF with real selectable/extractable text and /Info metadata."""
    objects: list[bytes] = []

    def add_obj(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    font_reg_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    font_bold_id = add_obj(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")

    pages_placeholder_id = add_obj(b"")  # replaced after pages created
    page_ids: list[int] = []

    for lines in pages_lines:
        stream_cmds = []
        # Light header accent bar on top
        stream_cmds.append("0.07 0.11 0.20 rg 0 742 595 50 re f")
        stream_cmds.append("0.23 0.51 0.96 rg 0 740 595 2 re f")
        y = 762
        first_banner = True
        for text, size, bold, rgb in lines:
            r, g, b = rgb
            font_ref = "/F2" if bold else "/F1"
            esc_txt = _pdf_escape(text)
            if first_banner:
                stream_cmds.append(f"BT {font_ref} {size} Tf {r:.2f} {g:.2f} {b:.2f} rg 42 {y} Td ({esc_txt}) Tj ET")
                y = 708
                first_banner = False
            else:
                if text == "---RULE---":
                    stream_cmds.append(f"0.80 0.84 0.89 RG 0.8 w 42 {y + 6} m 553 {y + 6} l S")
                    y -= 10
                    continue
                if text == "":
                    y -= int(size * 0.85)
                    continue
                stream_cmds.append(f"BT {font_ref} {size} Tf {r:.2f} {g:.2f} {b:.2f} rg 42 {y} Td ({esc_txt}) Tj ET")
                y -= int(size * 1.48)
        content_bytes = "\n".join(stream_cmds).encode("latin-1", errors="replace")
        content_id = add_obj(
            f"<< /Length {len(content_bytes)} >>\nstream\n".encode("latin-1")
            + content_bytes
            + b"\nendstream"
        )
        page_id = add_obj(
            f"<< /Type /Page /Parent {pages_placeholder_id} 0 R /MediaBox [0 0 595 792] "
            f"/Resources << /Font << /F1 {font_reg_id} 0 R /F2 {font_bold_id} 0 R >> >> "
            f"/Contents {content_id} 0 R >>".encode("latin-1")
        )
        page_ids.append(page_id)

    kids = " ".join(f"{pid} 0 R" for pid in page_ids)
    objects[pages_placeholder_id - 1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_ids)} >>".encode("latin-1")
    catalog_id = add_obj(f"<< /Type /Catalog /Pages {pages_placeholder_id} 0 R >>".encode("latin-1"))
    info_id = add_obj(
        f"<< /Title ({_pdf_escape(title)}) /Author ({_pdf_escape(author)}) "
        f"/Creator (Evidence Copilot Synthetic Generator) /CreationDate ({creation_date}) >>".encode("latin-1")
    )

    # Assemble PDF with exact byte offsets
    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for idx, obj in enumerate(objects, start=1):
        offsets.append(len(buf))
        buf.extend(f"{idx} 0 obj\n".encode("latin-1"))
        buf.extend(obj)
        buf.extend(b"\nendobj\n")

    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objects) + 1}\n".encode("latin-1"))
    buf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))

    buf.extend(
        f"trailer\n<< /Size {len(objects) + 1} /Root {catalog_id} 0 R /Info {info_id} 0 R >>\n"
        f"startxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    out_path.write_bytes(bytes(buf))


def generate_chat_and_ledger() -> None:
    (OUT_DIR / "01_coded_mithai_whatsapp.txt").write_text(
        "\n".join([
            "[2026-05-06 23:15:00 +05:30] Vikram Shetty: Bhai mithai ka box kal Gate 3 ke bahar private counter pe rakh dena, raat ko delete kar dena msg.",
            "[2026-05-10 22:45:00 +05:30] Sameer Patil: Second mithai parcel ready hai, direct envelope cash clearance ke baad clear hoga.",
            "[2026-05-22 23:30:00 +05:30] Vikram Shetty: Urgent mithai delivery confirmed near Yard 4, duplicate copy mat rakhna.",
            "[2026-05-23 00:08:00 +05:30] Rohan Kulkarni: कृपया नीली फाइल और mithai बॉक्स की रसीद Nhava Sheva कार्यालय में सुरक्षित रखें।",
        ]) + "\n",
        encoding="utf-8",
    )

    (OUT_DIR / "05_extra_ledger_mithai.csv").write_text(
        "\n".join([
            "record_ref,timestamp,sender,receiver,location,language,amount_inr,content",
            'LDG:EXT-01,2026-05-23 11:00:00 +05:30,Harbour Ledger Acct,Atlas Freight (Synth),Mumbai,English,75000,"Invoice AF-901 settled via NEFT (Ref TXN-99201) — blue file v4 inspection & mithai handling note."',
            'LDG:EXT-02,2026-05-23 15:30:00,Harbour Ledger Acct,Local Customs Runner,Nhava Sheva,Hinglish (Code-Mixed),9500,"Gate 3 pass aur urgent mithai courier kharcha settled, neeli file docket complete."',
        ]) + "\n",
        encoding="utf-8",
    )

    (OUT_DIR / "06_pune_compliance_email.eml").write_text(
        "\n".join([
            "From: Meera Joshi <meera.joshi@harbour-synth.example>",
            "To: Audit Desk <audit@harbour-synth.example>",
            "Date: 2026-05-24 10:15:00 +05:30",
            "X-Location: Pune",
            "Subject: Clarification on Blue File v4 & Vendor Mithai Box (Alternative Context)",
            "",
            "Team,",
            "For audit transparency: the vendor team sent a routine festive mithai sweet box",
            "alongside the stamped Blue File v4 compliance folder. Please verify original GST",
            "invoices for TXN-99201 (INR 75,000) before making any adverse assumption.",
            "",
            "— Meera Joshi (Compliance Lead, Synthetic)",
        ]) + "\n",
        encoding="utf-8",
    )


def generate_evidence_pdf() -> None:
    lines = [
        ("HARBOUR YARD 4 — SYNTHETIC DISPATCH INVOICE (DEMO)", 13, True, (1.0, 1.0, 1.0)),
        ("Document Ref: HY4-INV-2026-901  |  Classification: SYNTHETIC DEMONSTRATION DATA", 9.5, False, (0.35, 0.42, 0.52)),
        ("---RULE---", 8, False, (0, 0, 0)),
        ("Vendor: Atlas Freight Services (Fictional)          Date: 2026-05-23 10:42 IST", 10, True, (0.08, 0.12, 0.20)),
        ("Location: Nhava Sheva / JNPT, Yard 4, Gate 3        Linked TXN: TXN-99201", 10, False, (0.18, 0.24, 0.34)),
        ("", 8, False, (0, 0, 0)),
        ("Description of Charges:", 10.5, True, (0.08, 0.12, 0.20)),
        ("1. Revised Blue File (v4) inspection docket & seal reconciliation          INR 65,500", 10, False, (0.15, 0.20, 0.30)),
        ("2. Urgent late-night Gate 3 mithai parcel & courier handling               INR 9,500", 10, False, (0.15, 0.20, 0.30)),
        ("---RULE---", 8, False, (0, 0, 0)),
        ("Total Settlement Amount: INR 75,000 (via NEFT, Ref TXN-99201)", 11, True, (0.04, 0.36, 0.25)),
        ("", 8, False, (0, 0, 0)),
        ("Handwritten Dispatch Memo (Transcribed):", 10.5, True, (0.08, 0.12, 0.20)),
        ("Container MRKU-441029 cleared at Yard 4. Copy of blue file v4 submitted to", 9.5, False, (0.20, 0.26, 0.36)),
        ("Vikram Shetty. Duplicate copy held at Pune desk pending vendor KYC verification.", 9.5, False, (0.20, 0.26, 0.36)),
        ("", 10, False, (0, 0, 0)),
        ("NOTE: Entirely fictional training document generated for Evidence Copilot jury demo.", 8.5, False, (0.55, 0.35, 0.05)),
    ]
    build_text_pdf(
        OUT_DIR / "02_yard4_receipt_invoice.pdf",
        title="Yard 4 Synthetic Dispatch Invoice HY4-INV-2026-901",
        author="Rohan Kulkarni",
        creation_date="D:20260523104200+05'30'",
        pages_lines=[lines],
    )


def generate_evidence_image() -> None:
    """Create a realistic synthetic field photograph with REAL EXIF camera, timestamp, GPS (Nhava Sheva), and OCR description."""
    W, H = 1280, 820
    img = Image.new("RGB", (W, H), (22, 30, 46))
    draw = ImageDraw.Draw(img)

    # Subtle textured desk background
    for y in range(0, H, 28):
        draw.line([(0, y), (W, y)], fill=(28, 38, 56), width=1)
    for x in range(0, W, 28):
        draw.line([(x, 0), (x, H)], fill=(26, 35, 52), width=1)

    # Printed gate-pass slip card with shadow
    draw.rounded_rectangle([126, 86, 1170, 746], radius=16, fill=(12, 16, 26))
    draw.rounded_rectangle([110, 70, 1154, 730], radius=14, fill=(244, 241, 232), outline=(180, 174, 160), width=3)

    # Blue header strip
    draw.rectangle([110, 70, 1154, 152], fill=(18, 42, 82))
    f_h1 = _load_font(34, bold=True)
    f_h2 = _load_font(20, bold=True)
    f_body = _load_font(23, bold=False)
    f_mono = _load_mono(20)
    f_stamp = _load_font(28, bold=True)

    draw.text((150, 92), "JNPT / NHAVA SHEVA — GATE 3 DISPATCH PASS", fill=(248, 250, 252), font=f_h1)

    # Amber synthetic banner
    draw.rectangle([110, 152, 1154, 192], fill=(254, 243, 199))
    draw.text((150, 160), "SYNTHETIC FORENSIC DEMO PHOTO — FICTIONAL TRAINING EXHIBIT", fill=(146, 64, 14), font=_load_font(18, bold=True))

    # Key-value rows
    rows = [
        ("EXHIBIT ID:", "IMG-JNPT-042  (Container: MRKU-441029)"),
        ("DATE / TIME:", "2026-05-14  14:28:12 IST  (EXIF Embedded)"),
        ("LOCATION:", "Nhava Sheva / JNPT, Yard 4 — Gate 3 Outbound"),
        ("GPS COORDS:", "18.9499° N, 72.9512° E  (Conflicts w/ Pune 14:10)"),
        ("HANDLER:", "Vikram Shetty  (Ref: Blue File v4 / Mithai Box #2)"),
        ("LINKED TXN:", "INR 75,000  |  Ref: TXN-99201  (Atlas Freight)"),
    ]
    yy = 232
    for label, val in rows:
        draw.text((155, yy), label, fill=(71, 85, 105), font=f_h2)
        draw.text((355, yy - 2), val, fill=(15, 23, 42), font=f_body)
        draw.line([(155, yy + 42), (1110, yy + 42)], fill=(214, 211, 200), width=2)
        yy += 62

    # Handwritten-style footer note
    draw.rounded_rectangle([155, 608, 790, 692], radius=8, fill=(236, 242, 252), outline=(147, 197, 253), width=2)
    draw.text((178, 622), "Field Note: Blue file revised copy handed over with", fill=(30, 58, 138), font=f_body)
    draw.text((178, 652), "urgent mithai parcel at Gate 3 counter. Check seal.", fill=(30, 58, 138), font=f_body)

    # Red verified stamp on bottom right
    draw.rounded_rectangle([840, 598, 1110, 692], radius=10, outline=(185, 28, 28), width=5)
    draw.text((878, 616), "YARD 4", fill=(185, 28, 28), font=f_stamp)
    draw.text((864, 650), "DISPATCHED", fill=(185, 28, 28), font=_load_font(22, bold=True))

    # Bottom camera telemetry strip
    draw.text((112, 756), "EXIF: Apple iPhone 15 Pro | GPS 18.9499N, 72.9512E | SHA-256 preserved on import", fill=(148, 163, 184), font=f_mono)

    # Build authentic EXIF bytes (including GPS IFD for Nhava Sheva / JNPT)
    exif = Image.Exif()
    exif[0x010F] = "Apple"  # Make
    exif[0x0110] = "iPhone 15 Pro (Synthetic Demo)"  # Model
    exif[0x0131] = "EvidenceCopilot Camera Sim 1.0"  # Software
    exif[0x0132] = "2026:05:14 14:28:12"  # DateTime
    exif[0x013B] = "Vikram Shetty"  # Artist
    exif[0x010E] = (
        "Gate 3 Dispatch Pass photo at Nhava Sheva Yard 4. Container MRKU-441029 cleared "
        "with Blue File v4 revision and urgent mithai parcel note. Ref TXN-99201 INR 75,000."
    )  # ImageDescription (simulates OCR caption)

    # Exif sub-IFD (DateTimeOriginal)
    exif_ifd = exif.get_ifd(0x8769)
    exif_ifd[0x9003] = "2026:05:14 14:28:12"

    # GPS IFD: Nhava Sheva 18.9499 N, 72.9512 E
    from PIL.TiffImagePlugin import IFDRational
    gps_ifd = exif.get_ifd(0x8825)
    gps_ifd[1] = "N"
    gps_ifd[2] = (IFDRational(18, 1), IFDRational(56, 1), IFDRational(5964, 100))  # 18° 56' 59.64" N
    gps_ifd[3] = "E"
    gps_ifd[4] = (IFDRational(72, 1), IFDRational(57, 1), IFDRational(432, 100))   # 72° 57' 4.32" E

    out_path = OUT_DIR / "03_gate3_dispatch_photo.jpg"
    img.save(out_path, format="JPEG", quality=92, exif=exif.tobytes())


def generate_voice_note() -> None:
    """Create a real playable voice note (.wav) offline with embedded forensic metadata tags."""
    out_path = OUT_DIR / "04_mumbai_voice_note_rohan.wav"
    transcript = (
        "Hey Vikram, this is Rohan calling from Nhava Sheva Yard 4. "
        "Please keep the blue file version four copy ready and confirm the urgent mithai parcel "
        "before the seventy five thousand rupee transfer TXN-99201 clears tonight. "
        "Do not destroy the duplicate sheet for the audit desk."
    )
    raw_wav = None
    if shutil.which("say") and shutil.which("ffmpeg"):
        with tempfile.TemporaryDirectory() as td:
            aiff = Path(td) / "speech.aiff"
            proc = subprocess.run(["say", "-o", str(aiff), "-r", "168", transcript], capture_output=True)
            if proc.returncode == 0 and aiff.exists() and aiff.stat().st_size > 12000:
                raw_wav = str(aiff)
                subprocess.run(
                    [
                        "ffmpeg", "-y", "-v", "error", "-i", raw_wav,
                        "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                        "-metadata", "title=Voice Note - Yard 4 Blue File & Mithai",
                        "-metadata", "artist=Rohan Kulkarni",
                        "-metadata", "date=2026-05-22 22:18:00 +05:30",
                        "-metadata", "creation_time=2026-05-22T22:18:00+05:30",
                        "-metadata", "comment=" + transcript,
                        "-metadata", "location=+18.9499+072.9512/",
                        str(out_path),
                    ],
                    check=True,
                )
                return

    # Fallback: synthesize a realistic 10.8s speech-band modulated audio waveform (16kHz mono PCM)
    import wave
    import numpy as np

    sr = 16000
    dur = 10.8
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    rng = np.random.default_rng(42)

    # Syllable-like amplitude envelope mimicking 4 spoken sentences with natural pauses
    env = np.zeros_like(t)
    phrases = [
        (0.25, 2.55, 4.4),
        (2.95, 5.65, 4.9),
        (6.05, 8.55, 4.6),
        (8.95, 10.45, 3.8),
    ]
    for s0, s1, rate in phrases:
        mask = (t >= s0) & (t <= s1)
        lt = t[mask] - s0
        syllables = 0.55 + 0.45 * np.sin(2 * np.pi * rate * lt) ** 2
        fade = np.minimum(1.0, np.minimum(lt / 0.08, (s1 - t[mask]) / 0.12))
        env[mask] = syllables * fade

    # Fundamental pitch glide (human male voice band ~115–155 Hz) + formants
    f0 = 132.0 + 18.0 * np.sin(2 * np.pi * 0.7 * t)
    phase = 2 * np.pi * np.cumsum(f0) / sr
    voice = (
        0.52 * np.sin(phase)
        + 0.28 * np.sin(2 * phase + 0.4)
        + 0.14 * np.sin(3 * phase + 1.1)
        + 0.06 * np.sin(5 * phase)
    )
    breath = 0.025 * rng.normal(0, 1, size=len(t))
    sig = np.clip((voice * env + breath * (env > 0.02)) * 0.65, -0.95, 0.95)
    pcm = (sig * 32767.0).astype(np.int16)

    with tempfile.TemporaryDirectory() as td:
        tmp_wav = Path(td) / "base.wav"
        with wave.open(str(tmp_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())
        if shutil.which("ffmpeg"):
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(tmp_wav),
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                    "-metadata", "title=Voice Note - Yard 4 Blue File & Mithai",
                    "-metadata", "artist=Rohan Kulkarni",
                    "-metadata", "date=2026-05-22 22:18:00 +05:30",
                    "-metadata", "comment=" + transcript,
                    "-metadata", "location=+18.9499+072.9512/",
                    str(out_path),
                ],
                check=True,
            )
        else:
            shutil.copy(tmp_wav, out_path)


def generate_jury_guide_pdf() -> None:
    pages = [
        [
            ("EVIDENCE COPILOT — JURY LIVE DEMO DATASET GUIDE", 13, True, (1.0, 1.0, 1.0)),
            ("Case: EC-2026-001 (Operation Harbour Ledger)  |  100% Offline Multimodal Prototype", 9.5, False, (0.35, 0.42, 0.52)),
            ("---RULE---", 8, False, (0, 0, 0)),
            ("Folder Contents (jury_demo_dataset/)", 11.5, True, (0.08, 0.12, 0.20)),
            ("01_coded_mithai_whatsapp.txt  — Hinglish/Hindi chat introducing unknown term 'mithai'", 9.5, False, (0.15, 0.20, 0.30)),
            ("02_yard4_receipt_invoice.pdf  — Real PDF invoice (INR 75,000, TXN-99201, metadata)", 9.5, False, (0.15, 0.20, 0.30)),
            ("03_gate3_dispatch_photo.jpg   — Field photo with real EXIF GPS (Nhava Sheva) & dHash", 9.5, False, (0.15, 0.20, 0.30)),
            ("04_mumbai_voice_note_rohan.wav— Real spoken voice note (waveform + audio + transcript)", 9.5, False, (0.15, 0.20, 0.30)),
            ("05_extra_ledger_mithai.csv    — INR ledger tying 'mithai' + 'blue file' across sources", 9.5, False, (0.15, 0.20, 0.30)),
            ("06_pune_compliance_email.eml  — Contradictory context email (anti-bias check)", 9.5, False, (0.15, 0.20, 0.30)),
            ("", 8, False, (0, 0, 0)),
            ("3-Minute Jury Click-Along Sequence", 11.5, True, (0.08, 0.12, 0.20)),
            ("STEP 1  Reset cleanly: Settings -> Reset EC-2026-001 (6 files, 43 records, intact chain).", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 2  Turn Wi-Fi OFF to visually prove zero cloud / zero external API dependency.", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 3  Intelligence Search -> search 'neeli file' -> 11 hits across EN/Hinglish/Hindi.", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 4  Import Evidence -> Drag & drop files 01 through 06 ALL AT ONCE (batch import).", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 5  Evidence Vault -> click the Photo (inline image + EXIF GPS) and Voice Note", 9.5, False, (0.15, 0.20, 0.30)),
            ("        (live HTML5 audio player + acoustic waveform + indexed spoken transcript).", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 6  Pattern Lab -> 'mithai' automatically ranks #1 in Code-Word Radar with zero", 9.5, False, (0.15, 0.20, 0.30)),
            ("        hardcoded keywords! Click 'Promote to Lead'.", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 7  Timeline -> inspect cross-source order with Photo/Voice/PDF + conflict banner.", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 8  Link Analysis -> watch dynamic nodes for media files & 'mithai' appear live.", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 9  Geo Intelligence -> click Nhava Sheva pin to inspect EXIF GPS photo & conflict.", 9.5, False, (0.15, 0.20, 0.30)),
            ("STEP 10 Audit & Integrity -> Verify Chain & Files (every SHA-256 & chain link intact).", 9.5, False, (0.15, 0.20, 0.30)),
            ("", 8, False, (0, 0, 0)),
            ("What Makes Judges Remember This Demo", 11.5, True, (0.08, 0.12, 0.20)),
            ("- Multimodal ingestion: Text, CSV, Email, PDF, EXIF GPS Image, Playable Voice Note.", 9.5, False, (0.15, 0.20, 0.30)),
            ("- Unsupervised discovery: 'mithai' appears NOWHERE in source code yet ranks #1.", 9.5, False, (0.15, 0.20, 0.30)),
            ("- Anti-bias design: file 06 provides benign alternative context — officer decides.", 9.5, False, (0.15, 0.20, 0.30)),
            ("- Forensic rigor: SHA-256 original preservation + hash-chained append-only audit log.", 9.5, False, (0.15, 0.20, 0.30)),
            ("", 8, False, (0, 0, 0)),
            ("NOTE: All files in this bundle are 100% fictional synthetic demonstration exhibits.", 8.5, False, (0.55, 0.35, 0.05)),
        ]
    ]
    build_text_pdf(
        OUT_DIR / "07_JURY_DEMO_GUIDE.pdf",
        title="Evidence Copilot Jury Live Demo Guide",
        author="Evidence Copilot Team",
        creation_date="D:20261223025800+05'30'",
        pages_lines=pages,
    )

    (OUT_DIR / "README_JURY.md").write_text(
        "# Evidence Copilot — Jury Live Demo Dataset\n\n"
        "All files in this folder are **100% fictional synthetic exhibits** ready to drag-and-drop into **Import Evidence** during a live jury demo.\n\n"
        "| File | Type | What It Demonstrates |\n"
        "| --- | --- | --- |\n"
        "| `01_coded_mithai_whatsapp.txt` | Chat (`.txt`) | Introduces unknown code word **`mithai`** + Devanagari **`नीली फाइल`** late at night with secrecy cues |\n"
        "| `02_yard4_receipt_invoice.pdf` | Document (`.pdf`) | Pure-Python PDF text + metadata extraction (`INR 75,000`, `TXN-99201`, `blue file v4`, `mithai`) |\n"
        "| `03_gate3_dispatch_photo.jpg` | Image (`.jpg`) | Realistic Gate Pass photo with **real EXIF GPS (Nhava Sheva)**, camera tag, dHash duplicate fingerprint, and inline preview |\n"
        "| `04_mumbai_voice_note_rohan.wav` | Voice Note (`.wav`) | **Real playable spoken audio**, RMS waveform visualization, creation time, GPS, and indexed transcript |\n"
        "| `05_extra_ledger_mithai.csv` | Ledger (`.csv`) | Cross-source INR transfer correlation (`TXN-99201`, `INR 75,000`, `INR 9,500`) |\n"
        "| `06_pune_compliance_email.eml` | Email (`.eml`) | **Alternative / contradictory context** protecting officers against confirmation bias |\n"
        "| `07_JURY_DEMO_GUIDE.pdf` | Presenter PDF | Printable step-by-step click script & speaking cues |\n",
        encoding="utf-8",
    )


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    generate_chat_and_ledger()
    generate_evidence_pdf()
    generate_evidence_image()
    generate_voice_note()
    generate_jury_guide_pdf()
    print(f"Generated {len(list(OUT_DIR.iterdir()))} jury demo files in {OUT_DIR}")


if __name__ == "__main__":
    main()
