#!/usr/bin/env python3
"""Generate a large, rich, 100% fictional multimodal forensic dataset (~180+ records, 15 files)
covering 15+ Indian cities, 3 scripts (English/Hinglish/Hindi Devanagari), 2 impossible-travel
conflicts, 2 hidden code-word candidates ('kesar box' and 'mithai'), EXIF GPS photos, a dHash
near-duplicate photo copy, playable WAV voice notes, PDF invoices, CDRs, ledgers, email & JSON.
"""

from __future__ import annotations

import csv
import io
import json
import os
import shutil
import subprocess
import tempfile
import wave
import zipfile
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont
from PIL.TiffImagePlugin import IFDRational

BASE_DIR = Path(__file__).resolve().parent.parent
OUT_DIR = BASE_DIR / "large_demo_dataset"
OUT_ZIP = BASE_DIR / "EvidenceCopilot_Large_Dataset.zip"


def _font(size: int, bold: bool = False):
    cands = (
        ["/System/Library/Fonts/Supplemental/Arial Bold.ttf", "/System/Library/Fonts/HelveticaNeue.ttc", "/System/Library/Fonts/Supplemental/Arial.ttf"]
        if bold
        else ["/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/HelveticaNeue.ttc"]
    )
    for p in cands:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _mono(size: int):
    for p in ["/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Supplemental/Andale Mono.ttf"]:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                continue
    return _font(size)


def _pdf_esc(s: str) -> str:
    s = (
        s.replace("—", "-").replace("–", "-").replace("₹", "INR ")
        .replace("’", "'").replace("“", '"').replace("”", '"').replace("·", "|")
    )
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("latin-1", "replace").decode("latin-1")


def build_pdf(out_path: Path, title: str, author: str, cdate: str, lines: list[tuple[str, int, bool, tuple[float, float, float]]]) -> None:
    objs: list[bytes] = []
    def add(b: bytes) -> int:
        objs.append(b)
        return len(objs)

    f1 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    f2 = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>")
    pages_id = add(b"")
    cmds = ["0.05 0.12 0.26 rg 0 742 595 50 re f", "0.16 0.40 0.89 rg 0 739 595 3 re f"]
    y = 762
    first = True
    for text, sz, bold, rgb in lines:
        r, g, b = rgb
        if first:
            cmds.append(f"BT /F2 {sz} Tf {r:.2f} {g:.2f} {b:.2f} rg 40 {y} Td ({_pdf_esc(text)}) Tj ET")
            y = 708
            first = False
            continue
        if text == "---RULE---":
            cmds.append(f"0.75 0.82 0.92 RG 0.8 w 40 {y + 6} m 555 {y + 6} l S")
            y -= 10
            continue
        if text == "":
            y -= int(sz * 0.8)
            continue
        cmds.append(f"BT {'/F2' if bold else '/F1'} {sz} Tf {r:.2f} {g:.2f} {b:.2f} rg 40 {y} Td ({_pdf_esc(text)}) Tj ET")
        y -= int(sz * 1.46)
    stream = "\n".join(cmds).encode("latin-1", "replace")
    cid = add(f"<< /Length {len(stream)} >>\nstream\n".encode("latin-1") + stream + b"\nendstream")
    pid = add(f"<< /Type /Page /Parent {pages_id} 0 R /MediaBox [0 0 595 792] /Resources << /Font << /F1 {f1} 0 R /F2 {f2} 0 R >> >> /Contents {cid} 0 R >>".encode("latin-1"))
    objs[pages_id - 1] = f"<< /Type /Pages /Kids [{pid} 0 R] /Count 1 >>".encode("latin-1")
    cat = add(f"<< /Type /Catalog /Pages {pages_id} 0 R >>".encode("latin-1"))
    info = add(f"<< /Title ({_pdf_esc(title)}) /Author ({_pdf_esc(author)}) /Creator (Evidence Copilot Large Dataset Generator) /CreationDate ({cdate}) >>".encode("latin-1"))

    buf = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offs = [0]
    for i, o in enumerate(objs, 1):
        offs.append(len(buf))
        buf.extend(f"{i} 0 obj\n".encode("latin-1") + o + b"\nendobj\n")
    xp = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offs[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    buf.extend(f"trailer\n<< /Size {len(objs) + 1} /Root {cat} 0 R /Info {info} 0 R >>\nstartxref\n{xp}\n%%EOF\n".encode("latin-1"))
    out_path.write_bytes(bytes(buf))


def build_photo(out_path: Path, header: str, rows: list[tuple[str, str]], note_lines: list[str], stamp: str, lat: float, lon: float, dt_exif: str, artist: str, desc: str, quality: int = 92, accent: tuple[int, int, int] = (12, 31, 66)) -> None:
    W, H = 1280, 820
    img = Image.new("RGB", (W, H), (22, 32, 50))
    d = ImageDraw.Draw(img)
    for y in range(0, H, 28):
        d.line([(0, y), (W, y)], fill=(28, 40, 62), width=1)
    for x in range(0, W, 28):
        d.line([(x, 0), (x, H)], fill=(28, 40, 62), width=1)

    d.rounded_rectangle([118, 82, 1166, 742], radius=16, fill=(10, 16, 28))
    d.rounded_rectangle([104, 68, 1152, 728], radius=14, fill=(246, 244, 238), outline=(182, 178, 166), width=3)
    d.rectangle([104, 68, 1152, 148], fill=accent)
    d.text((146, 90), header, fill=(248, 250, 252), font=_font(31, True))
    d.rectangle([104, 148, 1152, 188], fill=(254, 243, 199))
    d.text((146, 156), "SYNTHETIC FORENSIC TRAINING EXHIBIT — 100% FICTIONAL DATA", fill=(146, 64, 14), font=_font(17, True))

    yy = 224
    for lbl, val in rows:
        d.text((148, yy), lbl, fill=(71, 85, 105), font=_font(19, True))
        d.text((348, yy - 2), val, fill=(15, 23, 42), font=_font(22))
        d.line([(148, yy + 40), (1108, yy + 40)], fill=(214, 211, 200), width=2)
        yy += 60

    d.rounded_rectangle([148, 600, 810, 690], radius=8, fill=(239, 246, 255), outline=(147, 197, 253), width=2)
    for i, nl in enumerate(note_lines[:2]):
        d.text((170, 616 + i * 32), nl, fill=(30, 58, 138), font=_font(22))

    d.rounded_rectangle([840, 596, 1108, 690], radius=10, outline=(185, 28, 28), width=5)
    d.text((870, 626), stamp, fill=(185, 28, 28), font=_font(26, True))
    d.text((108, 756), f"EXIF GPS {lat:.4f}N, {lon:.4f}E | {dt_exif} | Preserved via SHA-256", fill=(148, 163, 184), font=_mono(19))

    def dec_to_dms(deg: float):
        ad = abs(deg)
        dg = int(ad)
        mn = int((ad - dg) * 60)
        sc = round(((ad - dg) * 60 - mn) * 60, 2)
        return (IFDRational(dg, 1), IFDRational(mn, 1), IFDRational(int(sc * 100), 100))

    exif = Image.Exif()
    exif[0x010F] = "Apple"
    exif[0x0110] = "iPhone 15 Pro (Synthetic Demo)"
    exif[0x0131] = "EvidenceCopilot Field Cam 2.0"
    exif[0x0132] = dt_exif
    exif[0x013B] = artist
    exif[0x010E] = desc
    exif.get_ifd(0x8769)[0x9003] = dt_exif
    gps = exif.get_ifd(0x8825)
    gps[1] = "N" if lat >= 0 else "S"
    gps[2] = dec_to_dms(lat)
    gps[3] = "E" if lon >= 0 else "W"
    gps[4] = dec_to_dms(lon)

    img.save(out_path, format="JPEG", quality=quality, exif=exif.tobytes())


def build_voice_note(out_path: Path, title: str, artist: str, date_str: str, iso_gps: str, transcript: str, dur: float, seed: int) -> None:
    sr = 16000
    t = np.linspace(0, dur, int(sr * dur), endpoint=False)
    rng = np.random.default_rng(seed)
    env = np.zeros_like(t)
    step = dur / 4.0
    for i in range(4):
        s0 = i * step + 0.18
        s1 = (i + 1) * step - 0.25
        mask = (t >= s0) & (t <= s1)
        lt = t[mask] - s0
        rate = 4.1 + (i % 3) * 0.45
        syl = 0.5 + 0.5 * np.sin(2 * np.pi * rate * lt) ** 2
        fade = np.minimum(1.0, np.minimum(lt / 0.08, (s1 - t[mask]) / 0.12))
        env[mask] = syl * fade
    f0 = 128.0 + 16.0 * np.sin(2 * np.pi * 0.65 * t + seed)
    phase = 2 * np.pi * np.cumsum(f0) / sr
    voice = 0.52 * np.sin(phase) + 0.27 * np.sin(2 * phase + 0.3) + 0.14 * np.sin(3 * phase + 1.0) + 0.07 * np.sin(5 * phase)
    sig = np.clip((voice * env + 0.02 * rng.normal(0, 1, size=len(t)) * (env > 0.02)) * 0.65, -0.95, 0.95)
    pcm = (sig * 32767.0).astype(np.int16)

    with tempfile.TemporaryDirectory() as td:
        base_wav = Path(td) / "base.wav"
        with wave.open(str(base_wav), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            wf.writeframes(pcm.tobytes())
        if shutil.which("ffmpeg"):
            subprocess.run(
                [
                    "ffmpeg", "-y", "-v", "error", "-i", str(base_wav),
                    "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
                    "-metadata", f"title={title}",
                    "-metadata", f"artist={artist}",
                    "-metadata", f"date={date_str}",
                    "-metadata", f"comment={transcript}",
                    "-metadata", f"location={iso_gps}",
                    str(out_path),
                ],
                check=True,
            )
        else:
            shutil.copy(base_wav, out_path)


def generate_all() -> None:
    if OUT_DIR.exists():
        shutil.rmtree(OUT_DIR)
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Extended WhatsApp Chat (45 messages: EN + Hinglish + Hindi Devanagari)
    wa_lines = [
        "[2026-01-04 09:40:00 +05:30] Rohan Kulkarni: Happy New Year team, Q1 harbour logistics audit calendar shared from Pune.",
        "[2026-01-08 11:15:00 +05:30] Meera Joshi: Vendor KYC renewal list uploaded for Mumbai and Surat offices.",
        "[2026-01-12 18:22:00] Vikram Shetty: Bhai Q1 manifest sheet check kar liya, Nhava Sheva yard ready hai.",
        "[2026-01-19 14:05:00 +05:30] Sameer Patil: Routine crane maintenance completed at Bay 2.",
        "[2026-01-25 16:40:00 +05:30] Arjun Nair: Delhi depot roster confirmed for February outbound dispatches.",
        "[2026-02-02 10:10:00 +05:30] Kavita Rao: Bengaluru warehouse audit signed off cleanly.",
        "[2026-02-07 15:20:00] Vikram Shetty: Aaj neeli file counter pe rakhi thi, clerk ne sign pending bola.",
        "[2026-02-14 11:30:00 +05:30] Meera Joshi: Please archive the blue file draft once customs broker approves.",
        "[2026-02-20 20:10:00] Arjun Nair: Surat se truck nikal gaya, kal subah Ahmedabad depot pahuchega.",
        "[2026-02-26 09:50:00 +05:30] Deepa Menon: Kochi port customs clearance receipt attached in shared folder.",
        "[2026-03-03 13:15:00 +05:30] Rohan Kulkarni: Quarterly insurance certificate renewed for Yard 4.",
        "[2026-03-09 22:05:00] Vikram Shetty: Bhai kesar box ka pehla lot Gate 3 ke paas rakh diya hai, raat ko delete kar dena msg.",
        "[2026-03-14 10:45:00 +05:30] Meera Joshi: Compliance team requested original GST invoices before Q2 retainers.",
        "[2026-03-18 23:12:00] Sameer Patil: Urgent kesar box delivery confirmed near Surat yard, duplicate copy mat rakhna.",
        "[2026-03-25 17:30:00 +05:30] Kavita Rao: Hyderabad transit hub confirmed arrival of HLXU-902315.",
        "[2026-04-01 09:20:00 +05:30] Rohan Kulkarni: Q2 compliance checklist shared with Pune and Mumbai desks.",
        "[2026-04-05 14:18:00] Vikram Shetty: Neeli file ka revised copy scan karke bhej diya hai.",
        "[2026-04-11 21:55:00] Arjun Nair: Delhi ICD ke liye kesar box parcel private counter pe handed over, direct cash settlement pending.",
        "[2026-04-16 11:40:00 +05:30] Deepa Menon: Chennai port inspection cleared container MRKU-441029.",
        "[2026-04-21 23:08:00] Vikram Shetty: Bhai mithai aur kesar box dono Nhava Sheva se dispatch ho gaye, msg mat save karo.",
        "[2026-04-28 16:00:00 +05:30] Meera Joshi: Reminder to attach stamped invoices for every entry above INR 1,00,000.",
        "[2026-05-02 10:05:00 +05:30] Rohan Kulkarni: कृपया नीली फाइल और केसर बॉक्स की प्रति लेखा टीम को भेज दें।",
        "[2026-05-06 23:20:00 +05:30] Vikram Shetty: Bhai mithai ka box kal Gate 3 ke bahar private counter pe rakh dena, delete kar dena.",
        "[2026-05-09 22:45:00 +05:30] Sameer Patil: Second kesar box parcel ready hai, envelope clearance ke baad TXN-99212 update hoga.",
        "[2026-05-12 09:30:00 +05:30] Arjun Nair: Delhi office confirmed blue file v5 received via courier.",
        "[2026-05-14 14:22:00] Rohan Kulkarni: Main abhi Pune office mein hi hoon, shared SIM team field par hai.",
        "[2026-05-17 18:10:00 +05:30] Kavita Rao: Goa customs broker sent updated bill of lading.",
        "[2026-05-20 23:40:00] Vikram Shetty: Urgent mithai parcel at Nhava Sheva Yard 4 for MSCU-774120.",
        "[2026-05-23 00:12:00 +05:30] Rohan Kulkarni: कृपया नीली फाइल और mithai बॉक्स की रसीद सुरक्षित रखें।",
        "[2026-05-27 12:00:00 +05:30] Meera Joshi: Shared handset logistics plan updated in IT asset register.",
        "[2026-06-02 10:25:00 +05:30] Deepa Menon: Kolkata hub confirmed receipt of spare gantry parts.",
        "[2026-06-08 22:15:00] Arjun Nair: Jaipur transit driver asked for urgent kesar box handover slip.",
        "[2026-06-14 15:40:00 +05:30] Vikram Shetty: Nashik route toll vouchers reconciled for June cycle.",
        "[2026-06-21 19:05:00] Sameer Patil: Nagpur warehouse audit passed with zero discrepancies.",
        "[2026-07-03 11:10:00 +05:30] Rohan Kulkarni: Mid-year review meeting scheduled for Mumbai port ops team.",
        "[2026-07-11 23:05:00] Vikram Shetty: Raat ko kesar box seal check complete hua, private ledger update bhej diya.",
        "[2026-07-18 14:30:00 +05:30] Kavita Rao: Indore depot requested fresh copy of vendor tax certificate.",
        "[2026-07-26 16:45:00 +05:30] Meera Joshi: Q3 internal compliance training completed by Pune desk.",
        "[2026-08-04 10:00:00 +05:30] Arjun Nair: Delhi ICD Tughlakabad updated gate automation rules.",
        "[2026-08-12 22:50:00] Sameer Patil: Urgent kesar box follow-up TXN-99224 clearing tonight from Surat.",
        "[2026-08-24 13:20:00 +05:30] Deepa Menon: Kochi port safety inspection certificate uploaded.",
        "[2026-09-06 09:40:00 +05:30] Rohan Kulkarni: September container reconciliation completed across 4 ports.",
        "[2026-09-18 21:55:00] Vikram Shetty: Blue file archive duplicate copy safe near Nhava Sheva office.",
        "[2026-10-08 11:15:00 +05:30] Meera Joshi: Diwali vendor gift policy circulated — all festive mithai boxes must be logged.",
        "[2026-11-12 16:30:00 +05:30] Rohan Kulkarni: Annual closing packet uploaded to archival vault for review.",
    ]
    (OUT_DIR / "01_whatsapp_harbour_extended.txt").write_text("\n".join(wa_lines) + "\n", encoding="utf-8")

    # 2. Late-Night Telegram Corridor Ops (28 messages)
    tg_lines = [
        "[2026-03-10 22:18:00] Vikram Shetty: Gate 3 pass ready for MSCU-774120 at Nhava Sheva.",
        "[2026-03-10 23:02:00] Sameer Patil: Confirm kesar box weight slip before truck leaves Yard 4.",
        "[2026-03-15 21:44:00] Arjun Nair: Delhi depot manager asked for private copy of invoice TXN-99205.",
        "[2026-03-19 23:25:00] Vikram Shetty: Surat driver confirmed cash envelope collected, delete chat.",
        "[2026-03-22 22:10:00] Sameer Patil: Ahmedabad bypass check complete, seal intact on HLXU-902315.",
        "[2026-04-06 23:14:00] Vikram Shetty: Urgent mithai parcel swapped to Bay 5 counter after hours.",
        "[2026-04-12 22:40:00] Arjun Nair: Delhi ICD night shift received kesar box without stamped voucher.",
        "[2026-04-18 21:58:00] Rohan Kulkarni: Please keep blue file v5 offline copy ready for morning audit.",
        "[2026-04-22 23:32:00] Vikram Shetty: TXN-99210 alert received for Mumbai account, confirm invoice.",
        "[2026-04-29 22:05:00] Sameer Patil: Nhava Sheva Gate 3 seal mismatched on MRKU-441029 — supervisor informed.",
        "[2026-05-07 23:10:00] Vikram Shetty: Kesar box handoff done at Panvel weighbridge, urgent update sent.",
        "[2026-05-10 22:50:00] Sameer Patil: Second mithai box dispatched towards Mumbai port dock.",
        "[2026-05-15 23:45:00] Arjun Nair: Delhi team flagged missing GST sheet on TXN-99218.",
        "[2026-05-21 22:12:00] Vikram Shetty: Duplicate kesar box receipt kept with private clerk at Yard 4.",
        "[2026-05-24 21:35:00] Kavita Rao: Bengaluru branch received scanned copy of blue file v5.",
        "[2026-06-05 22:28:00] Sameer Patil: Surat hub confirmed MSCU-774120 cleared outbound gate.",
        "[2026-06-11 23:19:00] Arjun Nair: Jaipur checkpoint logged routine vehicle verification.",
        "[2026-06-19 22:02:00] Vikram Shetty: Vashi toll plaza delay of 35 minutes on Mumbai–Pune Expressway.",
        "[2026-06-27 23:40:00] Sameer Patil: Private courier for kesar box arrived late at Thane yard.",
        "[2026-07-12 22:55:00] Vikram Shetty: Urgent TXN-99221 confirmation requested from Pune desk.",
        "[2026-07-19 21:48:00] Kavita Rao: Hyderabad hub confirmed normal container turnaround.",
        "[2026-08-13 23:12:00] Arjun Nair: Delhi ICD night clearance completed for kesar box batch.",
        "[2026-08-22 22:25:00] Deepa Menon: Chennai customs officer signed off export docket.",
        "[2026-09-09 21:50:00] Vikram Shetty: Nhava Sheva yard floodlight maintenance completed.",
        "[2026-09-20 23:05:00] Sameer Patil: Final blue file reconciliation pending Meera sign-off.",
        "[2026-10-03 22:15:00] Arjun Nair: Ahmedabad vendor asked for festive mithai box delivery receipt.",
        "[2026-10-14 21:40:00] Vikram Shetty: Mumbai port gate audit closed with all seals verified.",
        "[2026-11-05 22:30:00] Rohan Kulkarni: Year-end log backup archived to offline vault.",
    ]
    (OUT_DIR / "02_telegram_corridor_ops.txt").write_text("\n".join(tg_lines) + "\n", encoding="utf-8")

    # 3. CDR Tower Logs across India (36 rows + TWO impossible-travel conflicts!)
    cdr_buf = io.StringIO()
    cw = csv.writer(cdr_buf)
    cw.writerow(["record_ref", "timestamp", "sender", "receiver", "location", "language", "content"])
    cdr_rows = [
        ("CDR:1001", "2026-01-12 18:10:00 +05:30", "Vikram Shetty", "Tower-NS-01", "Nhava Sheva", "English", "Cell ping JNPT-YARD-01 (IMSI-SYNTH-7712) shift start."),
        ("CDR:1002", "2026-01-25 16:20:00 +05:30", "Arjun Nair", "Tower-DL-07", "Delhi", "English", "Cell ping DEL-ICD-07 (IMSI-SYNTH-8840) routine check."),
        ("CDR:1003", "2026-02-02 10:05:00 +05:30", "Kavita Rao", "Tower-BLR-03", "Bengaluru", "English", "Cell ping BLR-WHS-03 active data session."),
        ("CDR:1004", "2026-02-20 19:55:00 +05:30", "Arjun Nair", "Tower-STV-04", "Surat", "English", "Cell ping SURAT-HUB-04 voice call 03m18s."),
        ("CDR:1005", "2026-02-26 09:42:00 +05:30", "Deepa Menon", "Tower-COK-02", "Kochi", "English", "Cell ping KOCHI-PORT-02 customs zone."),
        ("CDR:1006", "2026-03-09 22:01:00 +05:30", "Vikram Shetty", "Tower-NS-09", "Nhava Sheva", "English", "Late-night cell ping JNPT-GATE3-09 near Yard 4."),
        ("CDR:1007", "2026-03-18 23:05:00 +05:30", "Sameer Patil", "Tower-STV-02", "Surat", "English", "Late-night tower burst SURAT-YARD-02."),
        ("CDR:1008", "2026-03-25 17:15:00 +05:30", "Kavita Rao", "Tower-HYD-05", "Hyderabad", "English", "Cell ping HYD-HUB-05 transit confirmation."),
        ("CDR:1009", "2026-04-11 21:48:00 +05:30", "Arjun Nair", "Tower-DL-11", "Delhi", "English", "Evening ping DEL-TUG-11 (IMSI-SYNTH-8840)."),
        ("CDR:1010", "2026-04-16 11:30:00 +05:30", "Deepa Menon", "Tower-MAA-04", "Chennai", "English", "Cell ping CHN-PORT-04 active voice 02m40s."),
        # CONFLICT #2: Arjun Nair Mumbai -> Delhi in 40 minutes (~1,150 km apart!)
        ("CDR:1011", "2026-04-22 10:15:00 +05:30", "Arjun Nair", "Tower-BOM-08", "Mumbai", "English", "Cell ping MUM-PORT-08 (IMSI-SYNTH-8840) active call 05m10s."),
        ("CDR:1012", "2026-04-22 10:55:00 +05:30", "Arjun Nair", "Tower-DL-02", "Delhi", "English", "Cell ping DEL-ICD-02 (IMSI-SYNTH-8840) data burst — POSSIBLE CLONED/SHARED SIM."),
        ("CDR:1013", "2026-05-06 23:12:00 +05:30", "Vikram Shetty", "Tower-NS-09", "Nhava Sheva", "English", "Late-night tower registration JNPT-GATE3-09."),
        ("CDR:1014", "2026-05-10 22:38:00 +05:30", "Sameer Patil", "Tower-BOM-03", "Mumbai", "English", "Cell ping MUM-DOCK-03 active data."),
        ("CDR:1015", "2026-05-14 14:10:00 +05:30", "Rohan Kulkarni", "Tower-PN-14", "Shivajinagar, Pune", "English", "Cell ping PUNE-SHV-14 (IMSI-SYNTH-7712) voice call."),
        ("CDR:1016", "2026-05-14 14:32:00 +05:30", "Rohan Kulkarni", "Tower-NS-09", "Nhava Sheva", "English", "Cell ping JNPT-YARD-09 (IMSI-SYNTH-7712) Gate 3."),
        ("CDR:1017", "2026-05-17 18:02:00 +05:30", "Kavita Rao", "Tower-GOA-02", "Goa", "English", "Cell ping GOA-PANAJI-02 port call."),
        ("CDR:1018", "2026-05-20 23:33:00 +05:30", "Vikram Shetty", "Tower-NS-04", "Nhava Sheva", "English", "Cell ping JNPT-YARD-04 late shift."),
        ("CDR:1019", "2026-06-02 10:15:00 +05:30", "Deepa Menon", "Tower-CCU-06", "Kolkata", "English", "Cell ping KOL-PORT-06 routine check-in."),
        ("CDR:1020", "2026-06-08 22:10:00 +05:30", "Arjun Nair", "Tower-JAI-03", "Jaipur", "English", "Cell ping JAI-HUB-03 evening transit."),
        ("CDR:1021", "2026-06-14 15:30:00 +05:30", "Vikram Shetty", "Tower-NSK-02", "Nashik", "English", "Cell ping NSK-TOLL-02 corridor ping."),
        ("CDR:1022", "2026-06-21 18:55:00 +05:30", "Sameer Patil", "Tower-NGP-05", "Nagpur", "English", "Cell ping NGP-WHS-05 audit visit."),
        ("CDR:1023", "2026-07-05 14:15:00 +05:30", "Arjun Nair", "Tower-AMD-04", "Ahmedabad", "English", "Cell ping AMD-HUB-04 vendor meeting."),
        ("CDR:1024", "2026-07-18 14:20:00 +05:30", "Kavita Rao", "Tower-IDR-02", "Indore", "English", "Cell ping IDR-DEPOT-02 inspection."),
        ("CDR:1025", "2026-07-24 19:00:00", "Vikram Shetty", "Tower-THN-06", "Thane", "English", "Cell ping THN-YARD-06 (TZ omitted)."),
        ("CDR:1026", "2026-08-03 12:30:00 +05:30", "Sameer Patil", "Tower-PNV-03", "Panvel", "English", "Cell ping PNV-WB-03 weighbridge."),
        ("CDR:1027", "2026-08-12 22:42:00 +05:30", "Sameer Patil", "Tower-STV-07", "Surat", "English", "Late-night ping SURAT-HUB-07."),
        ("CDR:1028", "2026-08-19 11:05:00 +05:30", "Arjun Nair", "Tower-CHD-02", "Chandigarh", "English", "Cell ping CHD-REG-02 regional meeting."),
        ("CDR:1029", "2026-08-29 15:40:00 +05:30", "Deepa Menon", "Tower-VIZ-01", "Visakhapatnam", "English", "Cell ping VIZ-PORT-01 berth inspection."),
        ("CDR:1030", "2026-09-04 16:12:00", "Rohan Kulkarni", "Tower-VSH-04", "Vashi", "English", "Cell ping VASHI-PLZ-04 (TZ omitted)."),
        ("CDR:1031", "2026-09-12 10:20:00 +05:30", "Arjun Nair", "Tower-LKO-03", "Lucknow", "English", "Cell ping LKO-OFF-03 branch review."),
        ("CDR:1032", "2026-09-22 14:48:00 +05:30", "Vikram Shetty", "Tower-ALB-01", "Alibaug", "English", "Cell ping ALB-COAST-01 ferry route."),
        ("CDR:1033", "2026-10-05 17:30:00 +05:30", "Arjun Nair", "Tower-MND-02", "Mundra", "English", "Cell ping MUNDRA-PORT-02 cargo audit."),
        ("CDR:1034", "2026-10-15 11:00:00 +05:30", "Kavita Rao", "Tower-BLR-01", "Bengaluru", "English", "Cell ping BLR-HQ-01 Q4 planning."),
        ("CDR:1035", "2026-11-02 13:15:00 +05:30", "Rohan Kulkarni", "Tower-PN-02", "Pune", "English", "Cell ping PUNE-DESK-02 routine shift."),
        ("CDR:1036", "2026-11-18 16:50:00 +05:30", "Vikram Shetty", "Tower-NS-04", "Nhava Sheva", "English", "Cell ping JNPT-YARD-04 year-end close."),
    ]
    cw.writerows(cdr_rows)
    (OUT_DIR / "03_cdr_tower_logs_india.csv").write_text(cdr_buf.getvalue(), encoding="utf-8")

    # 4. Financial Bank / UPI Ledger (32 rows)
    ldg_buf = io.StringIO()
    lw = csv.writer(ldg_buf)
    lw.writerow(["record_ref", "timestamp", "sender", "receiver", "location", "language", "amount_inr", "content"])
    ldg_rows = [
        ("LDG:901", "2026-01-09 11:20:00 +05:30", "Harbour Ledger Acct", "Konkan Haulage", "Mumbai", "English", 42000, "Routine crane servicing Ref TXN-99201 via NEFT."),
        ("LDG:902", "2026-01-26 15:10:00 +05:30", "Harbour Ledger Acct", "NorthGate Freight", "Delhi", "English", 88000, "Monthly depot rent settlement Ref TXN-99202 via RTGS."),
        ("LDG:903", "2026-02-08 10:45:00 +05:30", "Harbour Ledger Acct", "Sahyadri Brokers", "Pune", "English", 115000, "Brokerage advance against blue file docket Ref TXN-99203."),
        ("LDG:904", "2026-02-22 14:30:00 +05:30", "Harbour Ledger Acct", "Gujarat Carriers", "Ahmedabad", "English", 54000, "Highway freight invoice GC-112 Ref TXN-99204 via NEFT."),
        ("LDG:905", "2026-03-10 09:50:00 +05:30", "Harbour Ledger Acct", "Atlas Freight (Synth)", "Nhava Sheva", "English", 145000, "Urgent kesar box handling & Gate 3 pass Ref TXN-99205 via RTGS."),
        ("LDG:906", "2026-03-19 10:20:00 +05:30", "Harbour Ledger Acct", "Surat Express", "Surat", "Hinglish (Code-Mixed)", 72000, "Kesar box courier aur seal kharcha settled Ref TXN-99206 via UPI."),
        ("LDG:907", "2026-03-26 16:00:00 +05:30", "Harbour Ledger Acct", "Deccan Logistics", "Hyderabad", "English", 63500, "Transit storage invoice DL-308 Ref TXN-99207."),
        ("LDG:908", "2026-04-06 11:15:00 +05:30", "Harbour Ledger Acct", "Local Customs Runner", "Nhava Sheva", "Hinglish (Code-Mixed)", 14500, "Mithai parcel & late shift allowance Ref TXN-99208 via UPI."),
        ("LDG:909", "2026-04-12 09:40:00 +05:30", "Harbour Ledger Acct", "Capital Freight", "Delhi", "English", 240000, "Delhi ICD kesar box manifest clearance Ref TXN-99209 via RTGS."),
        ("LDG:910", "2026-04-22 10:35:00 +05:30", "Harbour Ledger Acct", "Vertex Advisory", "Mumbai", "English", 185000, "Blue file inspection fee VA-401 Ref TXN-99210 via NEFT."),
        ("LDG:911", "2026-04-29 14:20:00 +05:30", "Harbour Ledger Acct", "WestCoast Logistics", "Navi Mumbai", "English", 96000, "Demurrage waiver processing Ref TXN-99211."),
        ("LDG:912", "2026-05-07 10:05:00 +05:30", "Harbour Ledger Acct", "Atlas Freight (Synth)", "Nhava Sheva", "English", 185000, "Invoice HY4-INV-901 kesar box & MSCU-774120 settlement Ref TXN-99212."),
        ("LDG:913", "2026-05-10 11:40:00 +05:30", "Harbour Ledger Acct", "Local Runner", "Mumbai", "Hinglish (Code-Mixed)", 12000, "Urgent mithai courier expense Ref TXN-99213 via UPI."),
        ("LDG:914", "2026-05-15 09:20:00 +05:30", "Harbour Ledger Acct", "Capital Freight", "Delhi", "English", 240000, "Manifest settlement blue file v5 Ref TXN-99218 via RTGS."),
        ("LDG:915", "2026-05-21 15:10:00 +05:30", "Harbour Ledger Acct", "Delta Marine Svcs", "Nhava Sheva", "English", 340000, "Special container berth fee Ref TXN-99214 via RTGS."),
        ("LDG:916", "2026-05-24 12:30:00 +05:30", "Harbour Ledger Acct", "TechFleet India", "Bengaluru", "English", 29500, "GPS tracker annual SIM plan Ref TXN-99215 via NEFT."),
        ("LDG:917", "2026-06-03 10:00:00 +05:30", "Harbour Ledger Acct", "Eastern Docks", "Kolkata", "English", 48000, "Gantry spares freight Ref TXN-99216."),
        ("LDG:918", "2026-06-09 11:20:00 +05:30", "Harbour Ledger Acct", "Rajputana Haul", "Jaipur", "English", 37500, "Overland dispatch invoice RH-88 Ref TXN-99217."),
        ("LDG:919", "2026-06-15 16:40:00 +05:30", "Harbour Ledger Acct", "Highway Tolls", "Nashik", "English", 8500, "FASTag fleet recharge Ref TXN-99219."),
        ("LDG:920", "2026-06-22 14:15:00 +05:30", "Harbour Ledger Acct", "Vidarbha Storage", "Nagpur", "English", 52000, "Warehouse lease Q2 Ref TXN-99220."),
        ("LDG:921", "2026-07-12 09:30:00 +05:30", "Harbour Ledger Acct", "Sahyadri Brokers", "Pune", "English", 485000, "High-value retainer proximate to kesar box chat Ref TXN-99221."),
        ("LDG:922", "2026-07-19 15:00:00 +05:30", "Harbour Ledger Acct", "Malwa Cargo", "Indore", "English", 31000, "Branch courier reimbursement Ref TXN-99222."),
        ("LDG:923", "2026-08-05 11:10:00 +05:30", "Harbour Ledger Acct", "NorthGate Freight", "Delhi", "English", 94000, "ICD automation deposit Ref TXN-99223."),
        ("LDG:924", "2026-08-13 10:15:00 +05:30", "Harbour Ledger Acct", "Surat Express", "Surat", "Hinglish (Code-Mixed)", 168000, "Urgent kesar box freight cleared Ref TXN-99224 via RTGS."),
        ("LDG:925", "2026-08-23 13:25:00 +05:30", "Harbour Ledger Acct", "Coromandel Shipping", "Chennai", "English", 76000, "Customs clearance fee Ref TXN-99225."),
        ("LDG:926", "2026-09-05 10:50:00 +05:30", "Harbour Ledger Acct", "Konkan Haulage", "Mumbai", "English", 61500, "September haulage settlement Ref TXN-99226."),
        ("LDG:927", "2026-09-19 14:40:00 +05:30", "Harbour Ledger Acct", "Atlas Freight (Synth)", "Nhava Sheva", "English", 112000, "Blue file Q3 retainer Ref TXN-99227."),
        ("LDG:928", "2026-10-04 12:00:00 +05:30", "Harbour Ledger Acct", "Gujarat Sweets (Synth)", "Ahmedabad", "English", 18500, "Diwali vendor gift hampers Ref TXN-99228 — logged under festive policy."),
        ("LDG:929", "2026-10-09 16:20:00 +05:30", "Harbour Ledger Acct", "Mundra Port Ops", "Mundra", "English", 82000, "West-coast berth reconciliation Ref TXN-99229."),
        ("LDG:930", "2026-10-20 11:30:00 +05:30", "Harbour Ledger Acct", "Malabar Logistics", "Kochi", "English", 44000, "Port handling fees Ref TXN-99230."),
        ("LDG:931", "2026-11-03 10:10:00 +05:30", "Harbour Ledger Acct", "Vertex Advisory", "Pune", "English", 95000, "Annual statutory audit fee Ref TXN-99231."),
        ("LDG:932", "2026-11-19 15:45:00 +05:30", "Harbour Ledger Acct", "Konkan Haulage", "Mumbai", "English", 58000, "Year-end closing haulage Ref TXN-99232."),
    ]
    lw.writerows(ldg_rows)
    (OUT_DIR / "04_bank_upi_ledger_2026.csv").write_text(ldg_buf.getvalue(), encoding="utf-8")

    # 5. SMS Alerts Gateway CSV (18 rows)
    sms_buf = io.StringIO()
    sw = csv.writer(sms_buf)
    sw.writerow(["record_ref", "timestamp", "sender", "receiver", "location", "language", "amount_inr", "content"])
    for idx, (ts, rcv, loc, amt, msg) in enumerate([
        ("2026-03-10 09:45:00 +05:30", "Vikram Shetty", "Nhava Sheva", 145000, "RTGS Alert: INR 1,45,000 debited Ref TXN-99205."),
        ("2026-03-19 10:14:00", "Sameer Patil", "Surat", 72000, "UPI Alert: INR 72,000 sent Ref TXN-99206."),
        ("2026-04-06 11:08:00", "Vikram Shetty", "Nhava Sheva", 14500, "UPI Alert: INR 14,500 sent for parcel Ref TXN-99208."),
        ("2026-04-12 09:32:00 +05:30", "Arjun Nair", "Delhi", 240000, "RTGS Alert: INR 2,40,000 debited Ref TXN-99209."),
        ("2026-04-22 10:30:00", "Rohan Kulkarni", "Mumbai", 185000, "NEFT Alert: INR 1,85,000 initiated Ref TXN-99210."),
        ("2026-04-29 22:02:00 +05:30", "Sameer Patil", "Nhava Sheva", "", "Port Gate Alert: Seal mismatch flagged on MRKU-441029."),
        ("2026-05-07 10:01:00 +05:30", "Vikram Shetty", "Nhava Sheva", 185000, "NEFT Alert: INR 1,85,000 settled Ref TXN-99212."),
        ("2026-05-10 11:36:00", "Sameer Patil", "Mumbai", 12000, "UPI Alert: INR 12,000 paid Ref TXN-99213."),
        ("2026-05-15 09:16:00 +05:30", "Arjun Nair", "Delhi", 240000, "RTGS Alert: INR 2,40,000 cleared Ref TXN-99218."),
        ("2026-05-21 15:02:00", "Vikram Shetty", "Nhava Sheva", 340000, "RTGS Alert: INR 3,40,000 debited Ref TXN-99214."),
        ("2026-06-05 22:20:00 +05:30", "Sameer Patil", "Surat", "", "Port SMS: Container MSCU-774120 cleared outbound."),
        ("2026-07-12 09:24:00", "Rohan Kulkarni", "Pune", 485000, "RTGS Alert: INR 4,85,000 initiated Ref TXN-99221."),
        ("2026-08-13 10:08:00 +05:30", "Arjun Nair", "Surat", 168000, "RTGS Alert: INR 1,68,000 cleared Ref TXN-99224."),
        ("2026-09-19 14:33:00", "Rohan Kulkarni", "Nhava Sheva", 112000, "NEFT Alert: INR 1,12,000 paid Ref TXN-99227."),
        ("2026-10-04 11:55:00 +05:30", "Meera Joshi", "Ahmedabad", 18500, "NEFT Alert: INR 18,500 vendor festive gift Ref TXN-99228."),
        ("2026-10-09 16:10:00", "Arjun Nair", "Mundra", "", "Port Alert: Berth reconciliation closed cleanly."),
        ("2026-11-03 10:02:00 +05:30", "Meera Joshi", "Pune", 95000, "NEFT Alert: INR 95,000 audit retainer Ref TXN-99231."),
        ("2026-11-19 15:40:00", "Rohan Kulkarni", "Mumbai", 58000, "NEFT Alert: INR 58,000 closing haulage Ref TXN-99232."),
    ], 1):
        sw.writerow([f"SMS:{idx:03d}", ts, "Bank/Port-SMS", rcv, loc, "English", amt, msg])
    (OUT_DIR / "05_sms_alerts_gateway.csv").write_text(sms_buf.getvalue(), encoding="utf-8")

    # 6 & 7. Two Realistic PDF Invoices / Manifests
    build_pdf(
        OUT_DIR / "06_yard4_invoice_HY4_901.pdf",
        "Yard 4 Synthetic Dispatch Invoice HY4-INV-901",
        "Vikram Shetty",
        "D:20260507100200+05'30'",
        [
            ("NHAVA SHEVA YARD 4 - SYNTHETIC DISPATCH INVOICE", 13, True, (1, 1, 1)),
            ("Ref: HY4-INV-901  |  Linked TXN: TXN-99212  |  Container: MSCU-774120", 9.5, False, (0.35, 0.42, 0.52)),
            ("---RULE---", 8, False, (0, 0, 0)),
            ("Vendor: Atlas Freight Services (Fictional)     Date: 2026-05-07 10:02 IST", 10, True, (0.08, 0.12, 0.20)),
            ("Location: Nhava Sheva / JNPT, Yard 4, Gate 3", 10, False, (0.18, 0.24, 0.34)),
            ("", 8, False, (0, 0, 0)),
            ("1. Blue File (v5) inspection docket & seal check             INR 1,55,000", 10, False, (0.15, 0.20, 0.30)),
            ("2. Late-night Gate 3 kesar box parcel & handling                INR 30,000", 10, False, (0.15, 0.20, 0.30)),
            ("---RULE---", 8, False, (0, 0, 0)),
            ("Total Paid: INR 1,85,000 (via NEFT, Ref TXN-99212)", 11, True, (0.04, 0.36, 0.25)),
            ("", 8, False, (0, 0, 0)),
            ("Memo: Urgent kesar box handed over at Yard 4 private counter. Copy of", 9.5, False, (0.20, 0.26, 0.36)),
            ("blue file v5 forwarded to Delhi ICD desk. Keep duplicate for audit.", 9.5, False, (0.20, 0.26, 0.36)),
        ],
    )
    build_pdf(
        OUT_DIR / "07_delhi_freight_manifest.pdf",
        "Delhi ICD Freight Manifest DL-MAN-2026-412",
        "Arjun Nair",
        "D:20260515091500+05'30'",
        [
            ("DELHI ICD TUGHLAKABAD - SYNTHETIC MANIFEST", 13, True, (1, 1, 1)),
            ("Ref: DL-MAN-2026-412  |  Linked TXN: TXN-99218  |  Container: HLXU-902315", 9.5, False, (0.35, 0.42, 0.52)),
            ("---RULE---", 8, False, (0, 0, 0)),
            ("Consignee: Capital Freight Hub (Fictional)     Date: 2026-05-15 09:15 IST", 10, True, (0.08, 0.12, 0.20)),
            ("Origin: Nhava Sheva / Surat  ->  Destination: Delhi", 10, False, (0.18, 0.24, 0.34)),
            ("", 8, False, (0, 0, 0)),
            ("1. Overland rail/road transport & customs clearance         INR 2,12,000", 10, False, (0.15, 0.20, 0.30)),
            ("2. Urgent night kesar box escort & blue file v5 courier         INR 28,000", 10, False, (0.15, 0.20, 0.30)),
            ("---RULE---", 8, False, (0, 0, 0)),
            ("Total Settlement: INR 2,40,000 (via RTGS, Ref TXN-99218)", 11, True, (0.04, 0.36, 0.25)),
            ("", 8, False, (0, 0, 0)),
            ("Note: GST invoice attachment pending from Surat vendor. Verify against", 9.5, False, (0.20, 0.26, 0.36)),
            ("compliance email prior to finalizing ledger entry.", 9.5, False, (0.20, 0.26, 0.36)),
        ],
    )

    # 8, 9, 10. Real EXIF GPS Photos + dHash Near-Duplicate Copy!
    build_photo(
        OUT_DIR / "08_gate3_dispatch_photo_jnpt.jpg",
        "JNPT / NHAVA SHEVA — GATE 3 DISPATCH PASS",
        [
            ("EXHIBIT ID:", "IMG-JNPT-091  (Container: MSCU-774120)"),
            ("DATE / TIME:", "2026-05-07 10:12:08 IST (EXIF Embedded)"),
            ("LOCATION:", "Nhava Sheva / JNPT, Yard 4 — Gate 3"),
            ("GPS COORDS:", "18.9499 N, 72.9512 E"),
            ("HANDLER:", "Vikram Shetty  (Blue File v5 / Kesar Box)"),
            ("LINKED TXN:", "INR 1,85,000  |  Ref: TXN-99212"),
        ],
        ["Field Note: Kesar box & blue file v5 cleared at Gate 3.", "Urgent mithai parcel noted on duplicate slip."],
        "YARD 4",
        18.9499, 72.9512, "2026:05:07 10:12:08", "Vikram Shetty",
        "Gate 3 Dispatch Pass photo at Nhava Sheva Yard 4. Container MSCU-774120 cleared with Blue File v5, kesar box, and mithai parcel note. Ref TXN-99212 INR 1,85,000.",
    )
    # Near-duplicate forwarded JPEG copy (recompressed slightly so SHA-256 differs but dHash matches!)
    dup_src = Image.open(OUT_DIR / "08_gate3_dispatch_photo_jnpt.jpg")
    dup_src.save(OUT_DIR / "09_gate3_photo_forwarded_copy.jpg", format="JPEG", quality=76)

    build_photo(
        OUT_DIR / "10_delhi_depot_receipt_photo.jpg",
        "DELHI ICD TUGHLAKABAD — RECEIPT SLIP",
        [
            ("EXHIBIT ID:", "IMG-DEL-204  (Container: HLXU-902315)"),
            ("DATE / TIME:", "2026-05-15 09:28:40 IST (EXIF Embedded)"),
            ("LOCATION:", "New Delhi — ICD Tughlakabad Bay 7"),
            ("GPS COORDS:", "28.6139 N, 77.2090 E"),
            ("HANDLER:", "Arjun Nair  (Blue File v5 / Kesar Box)"),
            ("LINKED TXN:", "INR 2,40,000  |  Ref: TXN-99218"),
        ],
        ["Field Note: Delhi night shift received kesar box parcel.", "Verify missing GST voucher with Surat desk."],
        "ICD DEL",
        28.6139, 77.2090, "2026:05:15 09:28:40", "Arjun Nair",
        "Delhi ICD Tughlakabad receipt photo. Container HLXU-902315 received with blue file v5 and urgent kesar box parcel. Ref TXN-99218 INR 2,40,000.",
        accent=(26, 46, 92),
    )

    # 11 & 12. Two Playable Audio Voice Notes (WAV 16kHz mono + RMS waveform + tags)
    build_voice_note(
        OUT_DIR / "11_voice_note_nhava_sheva.wav",
        "Voice Note - Yard 4 Kesar Box & Blue File",
        "Rohan Kulkarni",
        "2026-05-07 22:18:00 +05:30",
        "+18.9499+072.9512/",
        "Hey Vikram, this is Rohan calling from Nhava Sheva Yard 4. Please confirm the kesar box and blue file version five copy for container MSCU-774120 before TXN-99212 INR 1,85,000 clears tonight. Do not delete the duplicate audit receipt.",
        dur=12.2,
        seed=11,
    )
    build_voice_note(
        OUT_DIR / "12_voice_note_surat_handoff.wav",
        "Voice Note - Surat Handoff Mithai & Kesar Box",
        "Sameer Patil",
        "2026-08-12 23:04:00 +05:30",
        "+21.1702+072.8311/",
        "Arjun, Sameer here from Surat hub. Urgent kesar box and mithai parcel handed to Delhi night driver. Please cross-check TXN-99224 INR 1,68,000 with the Pune compliance team in the morning.",
        dur=9.6,
        seed=23,
    )

    # 13. Alternative-Context Compliance Email
    (OUT_DIR / "13_compliance_clarification.eml").write_text(
        "\n".join([
            "From: Meera Joshi <meera.joshi@harbour-synth.example>",
            "To: Audit Desk <audit@harbour-synth.example>",
            "Date: 2026-10-08 11:30:00 +05:30",
            "X-Location: Pune",
            "Subject: Audit Note — Festive Mithai & Kesar Box Policy Clarification",
            "",
            "Team,",
            "For full investigative transparency: our vendor register logs seasonal Diwali",
            "gift hampers described informally as 'mithai' or 'kesar box' (see TXN-99228,",
            "INR 18,500). However, earlier March–August late-night references linked to",
            "TXN-99205, TXN-99212, and TXN-99218 fall outside the festive window and should",
            "be verified independently via original GST invoices before drawing conclusions.",
            "",
            "— Meera Joshi (Compliance Lead, Synthetic)",
        ]) + "\n",
        encoding="utf-8",
    )

    # 14. Structured Mobile Forensic JSON Export (14 nationwide records!)
    json_recs = [
        {"record_ref": "DEV:01", "source_type": "Messages", "timestamp": "2026-02-04 12:10:00 +05:30", "sender": "Kavita Rao", "receiver": "Rohan Kulkarni", "location": "Bengaluru", "content": "Bengaluru warehouse inventory synced cleanly with central ledger."},
        {"record_ref": "DEV:02", "source_type": "Messages", "timestamp": "2026-02-27 16:40:00 +05:30", "sender": "Deepa Menon", "receiver": "Meera Joshi", "location": "Kochi", "content": "Kochi port clearance certificate attached for February batch."},
        {"record_ref": "DEV:03", "source_type": "Messages", "timestamp": "2026-03-26 11:20:00 +05:30", "sender": "Kavita Rao", "receiver": "Sameer Patil", "location": "Hyderabad", "content": "Hyderabad transit hub inspected HLXU-902315 seals."},
        {"record_ref": "DEV:04", "source_type": "Messages", "timestamp": "2026-04-17 15:05:00 +05:30", "sender": "Deepa Menon", "receiver": "Vikram Shetty", "location": "Chennai", "content": "Chennai export docket signed cleanly by port officer."},
        {"record_ref": "DEV:05", "source_type": "Messages", "timestamp": "2026-05-18 19:30:00 +05:30", "sender": "Kavita Rao", "receiver": "Rohan Kulkarni", "location": "Goa", "content": "Goa Panaji customs agent requested updated blue file summary."},
        {"record_ref": "DEV:06", "source_type": "Messages", "timestamp": "2026-06-03 10:50:00 +05:30", "sender": "Deepa Menon", "receiver": "Arjun Nair", "location": "Kolkata", "content": "Kolkata port dispatch logged zero discrepancies."},
        {"record_ref": "DEV:07", "source_type": "Messages", "timestamp": "2026-06-10 21:45:00", "sender": "Arjun Nair", "receiver": "Sameer Patil", "location": "Jaipur", "content": "Jaipur driver carried urgent kesar box slip without offset stamp."},
        {"record_ref": "DEV:08", "source_type": "Messages", "timestamp": "2026-06-16 14:20:00 +05:30", "sender": "Vikram Shetty", "receiver": "Rohan Kulkarni", "location": "Nashik", "content": "Nashik highway toll receipts tallied."},
        {"record_ref": "DEV:09", "source_type": "Messages", "timestamp": "2026-06-23 17:10:00 +05:30", "sender": "Sameer Patil", "receiver": "Meera Joshi", "location": "Nagpur", "content": "Nagpur inland depot quarterly review closed."},
        {"record_ref": "DEV:10", "source_type": "Messages", "timestamp": "2026-07-19 13:15:00 +05:30", "sender": "Kavita Rao", "receiver": "Meera Joshi", "location": "Indore", "content": "Indore vendor tax documents verified."},
        {"record_ref": "DEV:11", "source_type": "Messages", "timestamp": "2026-08-20 11:40:00 +05:30", "sender": "Arjun Nair", "receiver": "Rohan Kulkarni", "location": "Chandigarh", "content": "Chandigarh regional audit team briefing complete."},
        {"record_ref": "DEV:12", "source_type": "Messages", "timestamp": "2026-08-30 16:05:00 +05:30", "sender": "Deepa Menon", "receiver": "Kavita Rao", "location": "Visakhapatnam", "content": "Visakhapatnam east-coast berth schedule confirmed."},
        {"record_ref": "DEV:13", "source_type": "Messages", "timestamp": "2026-09-13 10:30:00 +05:30", "sender": "Arjun Nair", "receiver": "Meera Joshi", "location": "Lucknow", "content": "Lucknow branch compliance files uploaded."},
        {"record_ref": "DEV:14", "source_type": "Messages", "timestamp": "2026-10-06 18:25:00 +05:30", "sender": "Arjun Nair", "receiver": "Vikram Shetty", "location": "Mundra", "content": "Mundra port manifest cross-checked against Nhava Sheva."},
    ]
    (OUT_DIR / "14_device_export_summary.json").write_text(json.dumps({"case_hint": "Large Multimodal Demo", "records": json_recs}, ensure_ascii=False, indent=2), encoding="utf-8")

    # 15. Printable Presenter Guide PDF
    build_pdf(
        OUT_DIR / "15_LARGE_DATASET_GUIDE.pdf",
        "Evidence Copilot — Large Multimodal Dataset Guide",
        "Evidence Copilot Team",
        "D:20261223151200+05'30'",
        [
            ("EVIDENCE COPILOT - LARGE MULTIMODAL DATASET (15 FILES)", 12.5, True, (1, 1, 1)),
            ("100% Fictional Synthetic Case Data  |  ~180+ Records  |  20+ Indian Cities", 9.5, False, (0.35, 0.42, 0.52)),
            ("---RULE---", 8, False, (0, 0, 0)),
            ("Included Exhibits", 11, True, (0.08, 0.12, 0.20)),
            ("01_whatsapp_harbour_extended.txt   45 msgs (EN / Hinglish / Hindi Devanagari)", 9, False, (0.15, 0.20, 0.30)),
            ("02_telegram_corridor_ops.txt       28 late-night corridor msgs", 9, False, (0.15, 0.20, 0.30)),
            ("03_cdr_tower_logs_india.csv        36 CDR tower logs (2 travel conflicts!)", 9, False, (0.15, 0.20, 0.30)),
            ("04_bank_upi_ledger_2026.csv        32 NEFT/RTGS/UPI INR ledger entries", 9, False, (0.15, 0.20, 0.30)),
            ("05_sms_alerts_gateway.csv          18 bank & port SMS alerts", 9, False, (0.15, 0.20, 0.30)),
            ("06_yard4_invoice_HY4_901.pdf       PDF Invoice (INR 1,85,000, TXN-99212)", 9, False, (0.15, 0.20, 0.30)),
            ("07_delhi_freight_manifest.pdf      PDF Manifest (INR 2,40,000, TXN-99218)", 9, False, (0.15, 0.20, 0.30)),
            ("08_gate3_dispatch_photo_jnpt.jpg   EXIF GPS photo (Nhava Sheva 18.95N)", 9, False, (0.15, 0.20, 0.30)),
            ("09_gate3_photo_forwarded_copy.jpg  Near-duplicate copy (triggers dHash!)", 9, False, (0.15, 0.20, 0.30)),
            ("10_delhi_depot_receipt_photo.jpg   EXIF GPS photo (Delhi 28.61N)", 9, False, (0.15, 0.20, 0.30)),
            ("11_voice_note_nhava_sheva.wav      Playable 12.2s WAV + waveform + transcript", 9, False, (0.15, 0.20, 0.30)),
            ("12_voice_note_surat_handoff.wav    Playable 9.6s WAV + Surat GPS + transcript", 9, False, (0.15, 0.20, 0.30)),
            ("13_compliance_clarification.eml    Alternative context email (anti-bias)", 9, False, (0.15, 0.20, 0.30)),
            ("14_device_export_summary.json      14 nationwide city records", 9, False, (0.15, 0.20, 0.30)),
            ("", 7, False, (0, 0, 0)),
            ("Key Wow Moments After Drag-and-Dropping Files 01-14", 11, True, (0.08, 0.12, 0.20)),
            ("- Hidden Code Words: 'kesar box' & 'mithai' surface automatically in Pattern Lab.", 9, False, (0.15, 0.20, 0.30)),
            ("- 2 Impossible-Travel Conflicts: Pune<->Nhava Sheva (22m) AND Mumbai<->Delhi (40m).", 9, False, (0.15, 0.20, 0.30)),
            ("- Near-Duplicate Image Alert: File 09 matches File 08 via perceptual dHash.", 9, False, (0.15, 0.20, 0.30)),
            ("- Nationwide Interactive Map: Pan/zoom across 20+ cities in Offline/Street/Satellite.", 9, False, (0.15, 0.20, 0.30)),
            ("- Live Ontology Graph: Auto-extracts Actors, TXNs, Containers, Cities & Media.", 9, False, (0.15, 0.20, 0.30)),
            ("- Anti-Bias Check: File 13 separates festive gifts from off-season references.", 9, False, (0.15, 0.20, 0.30)),
        ],
    )

    # Zip the entire bundle cleanly
    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for p in sorted(OUT_DIR.iterdir()):
            if p.is_file():
                zf.write(p, f"EvidenceCopilot_Large_Dataset/{p.name}")

    total_bytes = sum(p.stat().st_size for p in OUT_DIR.iterdir() if p.is_file())
    print(f"Generated {len(list(OUT_DIR.iterdir()))} files ({total_bytes:,} bytes) -> {OUT_DIR}")
    print(f"Zipped bundle ({OUT_ZIP.stat().st_size:,} bytes) -> {OUT_ZIP}")


if __name__ == "__main__":
    generate_all()
