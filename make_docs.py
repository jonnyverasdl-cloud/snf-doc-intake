"""Generate synthetic skilled nursing facility (SNF) billing documents for M1.

Rule 1: Every document is 100% synthetic, generated deterministically from a fixed seed.
No real patient, facility, payer, or client data is used anywhere in this repository.

Outputs (under ``--output-dir``, default ``data``):
- ``pdfs/<doc_id>.pdf``          Clean synthetic PDF documents (6 claim summaries, 6 remittance advices)
- ``scans/<doc_id>.png``         "Scanned" PNG renderings (slight rotation, noise, lower contrast)
- ``ground_truth/<doc_id>.json`` Exact ground-truth structured data printed on each document
"""

from __future__ import annotations

import argparse
import json
import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.units import inch
from reportlab.pdfgen import canvas

DEFAULT_SEED = 20260101
DEFAULT_OUTPUT_DIR = Path("data")
SCAN_DPI = 200
HARD_SCAN_DPI = 100

# 100% synthetic fictional reference pools
FACILITIES = [
    "Birchwood Skilled Nursing Center",
    "Cedar Creek Care Pavilion",
    "Maple Ridge Rehabilitation & Nursing",
    "Oak Hollow Health & Rehab",
]

PAYERS = [
    "Midwest Mutual Health Plan",
    "Prairie Star Medicare Advantage",
    "Heartland Senior Care Insurance",
    "Great Lakes Benefit Trust",
]

FIRST_NAMES = [
    "Arthur",
    "Beatrice",
    "Clarence",
    "Dorothy",
    "Evelyn",
    "Frederick",
    "Gladys",
    "Harold",
    "Irene",
    "Kenneth",
    "Lillian",
    "Norman",
]

LAST_NAMES = [
    "Aldridge",
    "Bramwell",
    "Caldwell",
    "Davenport",
    "Ellsworth",
    "Fairchild",
    "Granger",
    "Halvorsen",
    "Kensington",
    "Langley",
    "Pendleton",
    "Whitaker",
]

# Standard-style 4-digit SNF revenue codes with typical synthetic per-unit dollar ranges (in cents)
REVENUE_CATALOG: list[tuple[str, str, int, int, int, int]] = [
    # (revenue_code, description, min_units, max_units, min_unit_cents, max_unit_cents)
    ("0191", "Subacute Skilled Nursing Level I", 5, 18, 38500, 46500),
    ("0420", "Physical Therapy - Visit", 3, 12, 14500, 19500),
    ("0430", "Occupational Therapy - Visit", 2, 10, 14000, 18500),
    ("0440", "Speech-Language Pathology", 1, 6, 15500, 21000),
    ("0250", "Pharmacy - General Drugs", 1, 8, 4200, 11500),
    ("0270", "Medical/Surgical Supplies", 1, 6, 2800, 8900),
    ("0300", "Clinical Laboratory Panel", 1, 4, 6500, 13500),
]


@dataclass(frozen=True)
class LineItem:
    revenue_code: str
    description: str
    units: int
    amount: float


@dataclass(frozen=True)
class DocumentSpec:
    doc_id: str
    document_type: str  # "claim_summary" | "remittance_advice"
    reference_number: str  # claim_number or remittance_number
    document_date: str  # statement_date or payment_date (YYYY-MM-DD)
    facility: str
    patient_name: str
    member_id: str
    payer: str
    service_start_date: str
    service_end_date: str
    line_items: list[LineItem]
    total: float
    anomalies: list[str]
    eft_trace_number: str | None = None

    def to_ground_truth_dict(self) -> dict[str, Any]:
        """Serialize to the canonical ground-truth JSON dictionary."""
        data: dict[str, Any] = {
            "doc_id": self.doc_id,
            "document_type": self.document_type,
            "facility": self.facility,
            "patient_name": self.patient_name,
            "member_id": self.member_id,
            "payer": self.payer,
            "service_start_date": self.service_start_date,
            "service_end_date": self.service_end_date,
            "line_items": [asdict(item) for item in self.line_items],
            "total": self.total,
            "anomalies": list(self.anomalies),
        }
        if self.document_type == "claim_summary":
            data["claim_number"] = self.reference_number
            data["statement_date"] = self.document_date
        else:
            data["remittance_number"] = self.reference_number
            data["payment_date"] = self.document_date
            data["eft_trace_number"] = self.eft_trace_number
        return data


def _format_currency(amount: float) -> str:
    return f"${amount:,.2f}"


def _generate_member_id(rng: random.Random) -> str:
    digits = "".join(str(rng.randint(0, 9)) for _ in range(6))
    letters = "".join(rng.choice("ABCDEFGHJKLMNPQRSTUVWXYZ") for _ in range(2))
    return f"SNF-{digits}-{letters}"


def _build_line_items(rng: random.Random, is_remittance: bool) -> tuple[list[LineItem], int]:
    """Generate 3-5 realistic synthetic SNF line items; returns (items, exact_total_cents)."""
    # Always include primary skilled nursing stay + 2 to 4 ancillary services
    stay_code, stay_desc, min_u, max_u, min_c, max_c = REVENUE_CATALOG[0]
    ancillary_count = rng.randint(2, 4)
    chosen = [(stay_code, stay_desc, min_u, max_u, min_c, max_c)] + rng.sample(
        REVENUE_CATALOG[1:], k=ancillary_count
    )

    items: list[LineItem] = []
    total_cents = 0
    for rev_code, desc, min_units, max_units, min_cents, max_cents in chosen:
        units = rng.randint(min_units, max_units)
        unit_rate_cents = rng.randrange(min_cents, max_cents + 1, 25)
        if is_remittance:
            # Paid amounts are typically ~78%-92% of billed charges, rounded to exact cents
            factor_pct = rng.randint(78, 92)
            line_cents = (units * unit_rate_cents * factor_pct) // 100
        else:
            line_cents = units * unit_rate_cents
        total_cents += line_cents
        items.append(
            LineItem(
                revenue_code=rev_code,
                description=desc,
                units=units,
                amount=round(line_cents / 100.0, 2),
            )
        )
    return items, total_cents


def build_document_specs(seed: int = DEFAULT_SEED) -> list[DocumentSpec]:
    """Deterministically build 12 synthetic SNF document specs (6 claims, 6 remittances).

    Nine documents are completely valid. Three documents carry one deliberate
    source-document anomaly each so M2's deterministic checks and M3's
    ``list_needs_review`` tool can be exercised against real printed defects:
    - ``CLM-006``: printed total is $125.00 higher than the sum of line items
    - ``REM-005``: printed service_start_date is after service_end_date
    - ``REM-006``: printed member_id violates the ``SNF-XXXXXX-LL`` format
    """
    rng = random.Random(seed)
    first_pool = FIRST_NAMES.copy()
    last_pool = LAST_NAMES.copy()
    rng.shuffle(first_pool)
    rng.shuffle(last_pool)

    base_date = date(2026, 2, 1)
    specs: list[DocumentSpec] = []

    for idx in range(12):
        is_remittance = idx >= 6
        kind_index = (idx - 6) + 1 if is_remittance else idx + 1
        doc_type = "remittance_advice" if is_remittance else "claim_summary"
        doc_id = f"REM-{kind_index:03d}" if is_remittance else f"CLM-{kind_index:03d}"
        ref_num = (
            f"ERA-2026-{5000 + kind_index}" if is_remittance else f"CLM-2026-{1000 + kind_index}"
        )
        eft_trace = f"EFT-{840000 + kind_index * 137}" if is_remittance else None

        facility = FACILITIES[idx % len(FACILITIES)]
        payer = PAYERS[(idx + (1 if is_remittance else 0)) % len(PAYERS)]
        patient_name = f"{first_pool[idx]} {last_pool[idx]}"
        member_id = _generate_member_id(rng)

        start = base_date + timedelta(days=idx * 17 + rng.randint(0, 6))
        stay_days = rng.randint(5, 18)
        end = start + timedelta(days=stay_days)
        doc_date = end + timedelta(days=rng.randint(7, 21) if is_remittance else rng.randint(2, 6))

        items, total_cents = _build_line_items(rng, is_remittance=is_remittance)
        anomalies: list[str] = []

        if doc_id == "CLM-006":
            total_cents += 12500  # Deliberate +$125.00 printed total discrepancy
            anomalies.append("line_items_total_mismatch")
        elif doc_id == "REM-005":
            start, end = end, start  # Deliberate reversed service dates
            anomalies.append("service_dates_out_of_order")
        elif doc_id == "REM-006":
            member_id = "SNF-9421-X"  # Deliberate malformed member ID
            anomalies.append("invalid_member_id_format")

        specs.append(
            DocumentSpec(
                doc_id=doc_id,
                document_type=doc_type,
                reference_number=ref_num,
                document_date=doc_date.isoformat(),
                facility=facility,
                patient_name=patient_name,
                member_id=member_id,
                payer=payer,
                service_start_date=start.isoformat(),
                service_end_date=end.isoformat(),
                line_items=items,
                total=round(total_cents / 100.0, 2),
                anomalies=anomalies,
                eft_trace_number=eft_trace,
            )
        )

    return specs


def render_pdf(spec: DocumentSpec, pdf_path: Path) -> None:
    """Render a crisp single-page synthetic SNF billing PDF."""
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(pdf_path), pagesize=letter, invariant=1)
    width, height = letter
    margin = 0.75 * inch

    # Header bar
    is_remittance = spec.document_type == "remittance_advice"
    header_bg = colors.HexColor("#1F3A5F") if not is_remittance else colors.HexColor("#234E52")
    c.setFillColor(header_bg)
    c.rect(margin, height - 1.35 * inch, width - 2 * margin, 0.75 * inch, fill=1, stroke=0)

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 15)
    title = (
        "ELECTRONIC REMITTANCE ADVICE (ERA)"
        if is_remittance
        else "SKILLED NURSING FACILITY - CLAIM SUMMARY"
    )
    c.drawString(margin + 14, height - 0.92 * inch, title)

    c.setFont("Helvetica", 9.5)
    subtitle = (
        f"Payer Payment Notice  |  Document ID: {spec.doc_id}"
        if is_remittance
        else f"Institutional Billing Statement  |  Document ID: {spec.doc_id}"
    )
    c.drawString(margin + 14, height - 1.18 * inch, subtitle)

    # Metadata block
    y = height - 1.75 * inch
    c.setFillColor(colors.black)
    left_x = margin
    right_x = margin + 3.65 * inch

    if is_remittance:
        left_fields = [
            ("Payer:", spec.payer),
            ("Payee Facility:", spec.facility),
            ("Patient Name:", spec.patient_name),
            ("Member ID:", spec.member_id),
        ]
        right_fields = [
            ("Remittance Number:", spec.reference_number),
            ("Payment Date:", spec.document_date),
            ("EFT Trace Number:", spec.eft_trace_number or ""),
            ("Service Dates:", f"{spec.service_start_date} to {spec.service_end_date}"),
        ]
    else:
        left_fields = [
            ("Facility:", spec.facility),
            ("Patient Name:", spec.patient_name),
            ("Member ID:", spec.member_id),
            ("Payer:", spec.payer),
        ]
        right_fields = [
            ("Claim Number:", spec.reference_number),
            ("Statement Date:", spec.document_date),
            ("Service Start Date:", spec.service_start_date),
            ("Service End Date:", spec.service_end_date),
        ]

    box_height = 1.45 * inch
    c.setStrokeColor(colors.HexColor("#CBD5E0"))
    c.setFillColor(colors.HexColor("#F8FAFC"))
    c.rect(margin, y - box_height + 0.22 * inch, width - 2 * margin, box_height, fill=1, stroke=1)

    c.setFillColor(colors.black)
    for row_idx in range(len(left_fields)):
        row_y = y - row_idx * 0.30 * inch
        l_label, l_val = left_fields[row_idx]
        r_label, r_val = right_fields[row_idx]

        c.setFont("Helvetica-Bold", 9.0)
        c.drawString(left_x + 10, row_y, l_label)
        c.setFont("Helvetica", 9.0)
        c.drawString(left_x + 86, row_y, l_val)

        c.setFont("Helvetica-Bold", 9.0)
        c.drawString(right_x, row_y, r_label)
        c.setFont("Helvetica", 9.0)
        c.drawString(right_x + 98, row_y, r_val)

    # Line items table
    table_top = y - box_height - 0.15 * inch
    c.setFont("Helvetica-Bold", 11)
    section_title = "Remittance Payment Line Items" if is_remittance else "Billed Service Line Items"
    c.drawString(margin, table_top, section_title)

    col_x = [
        margin,
        margin + 0.95 * inch,
        margin + 4.35 * inch,
        margin + 5.25 * inch,
        width - margin,
    ]
    header_y = table_top - 0.40 * inch
    row_h = 0.30 * inch

    # Table header
    c.setFillColor(colors.HexColor("#E2E8F0"))
    c.setStrokeColor(colors.HexColor("#94A3B8"))
    c.rect(margin, header_y, width - 2 * margin, row_h, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(col_x[0] + 8, header_y + 9, "Rev Code")
    c.drawString(col_x[1] + 8, header_y + 9, "Description")
    c.drawRightString(col_x[3] - 10, header_y + 9, "Units")
    amount_header = "Paid Amount" if is_remittance else "Amount"
    c.drawRightString(col_x[4] - 10, header_y + 9, amount_header)

    # Table rows
    curr_y = header_y - row_h
    c.setFont("Helvetica", 9.5)
    for row_idx, item in enumerate(spec.line_items):
        fill_color = colors.white if row_idx % 2 == 0 else colors.HexColor("#F8FAFC")
        c.setFillColor(fill_color)
        c.setStrokeColor(colors.HexColor("#CBD5E0"))
        c.rect(margin, curr_y, width - 2 * margin, row_h, fill=1, stroke=1)

        c.setFillColor(colors.black)
        c.drawString(col_x[0] + 8, curr_y + 9, item.revenue_code)
        c.drawString(col_x[1] + 8, curr_y + 9, item.description)
        c.drawRightString(col_x[3] - 10, curr_y + 9, str(item.units))
        c.drawRightString(col_x[4] - 10, curr_y + 9, _format_currency(item.amount))
        curr_y -= row_h

    # Total row
    total_y = curr_y - 0.12 * inch
    c.setFillColor(colors.HexColor("#EDF2F7"))
    c.setStrokeColor(colors.HexColor("#4A5568"))
    c.rect(margin + 3.2 * inch, total_y, width - 2 * margin - 3.2 * inch, 0.36 * inch, fill=1, stroke=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10.5)
    total_label = "TOTAL PAID AMOUNT:" if is_remittance else "TOTAL BILLED CHARGES:"
    c.drawString(margin + 3.35 * inch, total_y + 11, total_label)
    c.drawRightString(col_x[4] - 10, total_y + 11, _format_currency(spec.total))

    # Notes & synthetic disclosure footer
    note_y = total_y - 0.55 * inch
    c.setFont("Helvetica", 8.5)
    c.setFillColor(colors.HexColor("#4A5568"))
    if is_remittance:
        c.drawString(
            margin,
            note_y,
            "Payment issued via Electronic Funds Transfer (EFT). Retain this remittance advice for reconciliation.",
        )
    else:
        c.drawString(
            margin,
            note_y,
            "Summary of institutional skilled nursing services rendered during the service dates listed above.",
        )

    c.setStrokeColor(colors.HexColor("#CBD5E0"))
    c.line(margin, 0.85 * inch, width - margin, 0.85 * inch)
    c.setFont("Helvetica-Oblique", 8)
    c.setFillColor(colors.HexColor("#64748B"))
    c.drawString(
        margin,
        0.65 * inch,
        "SYNTHETIC TEST DOCUMENT - Generated for local development only. No real patient, facility, or payer data.",
    )

    c.showPage()
    c.save()


def render_scanned_png(
    pdf_path: Path,
    png_path: Path,
    rng: np.random.Generator,
    dpi: int = SCAN_DPI,
) -> dict[str, float]:
    """Rasterize page 0 of ``pdf_path`` and apply deterministic scan degradation.

    Applies lower contrast, slight brightness reduction, subtle Gaussian noise +
    sparse speckles, slight optical blur, and a small non-zero rotation.
    Returns the scan parameters applied (useful for testing/inspection).
    """
    png_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        page = pdf[0]
        bitmap = page.render(scale=dpi / 72.0)
        image = bitmap.to_pil().convert("RGB")
    finally:
        pdf.close()

    # 1. Lower contrast and slightly darken paper background
    contrast_factor = float(rng.uniform(0.76, 0.86))
    brightness_factor = float(rng.uniform(0.93, 0.97))
    image = ImageEnhance.Contrast(image).enhance(contrast_factor)
    image = ImageEnhance.Brightness(image).enhance(brightness_factor)

    # 2. Slight scanner optical softness
    image = image.filter(ImageFilter.GaussianBlur(radius=0.35))

    # 3. Additive Gaussian sensor noise + sparse dust specks
    noise_sigma = float(rng.uniform(5.5, 9.5))
    arr = np.asarray(image, dtype=np.float32)
    noise = rng.normal(0.0, noise_sigma, size=arr.shape)
    arr = np.clip(arr + noise, 0, 255)

    # Sparse dark dust speckles (~0.015% of pixels)
    speck_mask = rng.random(arr.shape[:2]) < 0.00015
    arr[speck_mask] = rng.uniform(60.0, 140.0)

    noisy_image = Image.fromarray(arr.astype(np.uint8), mode="RGB")

    # 4. Slight non-zero page skew (-1.6 to -0.45 or +0.45 to +1.6 degrees)
    magnitude = float(rng.uniform(0.45, 1.6))
    sign = -1.0 if rng.random() < 0.5 else 1.0
    angle_deg = round(sign * magnitude, 3)

    # Match fillcolor to average paper corner color so edges blend like a real scan
    border_fill = (232, 232, 229)
    scanned = noisy_image.rotate(
        angle_deg,
        resample=Image.Resampling.BICUBIC,
        expand=False,
        fillcolor=border_fill,
    )
    scanned.save(png_path, format="PNG")

    return {
        "angle_deg": angle_deg,
        "contrast_factor": round(contrast_factor, 3),
        "brightness_factor": round(brightness_factor, 3),
        "noise_sigma": round(noise_sigma, 3),
    }


def _draw_fax_stamp(
    image: Image.Image,
    rng: np.random.Generator,
) -> None:
    """Overlay a semi-transparent rotated rubber stamp across part of the line-items table."""
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    stamp_w, stamp_h = int(w * 0.34), int(h * 0.085)
    stamp = Image.new("RGBA", (stamp_w, stamp_h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(stamp)

    stamp_texts = ("RECEIVED - BILLING", "FAX COPY - VERIFY", "POSTED / SNF AR", "AUDIT COPY")
    label = stamp_texts[int(rng.integers(0, len(stamp_texts)))]
    # Semi-transparent ink (grayscale-ish dark red or dark ink so it survives fax desaturation)
    ink = (95, 35, 35, 135) if rng.random() < 0.5 else (45, 55, 110, 140)

    draw.rectangle([3, 3, stamp_w - 4, stamp_h - 4], outline=ink, width=3)
    draw.rectangle([8, 8, stamp_w - 9, stamp_h - 9], outline=ink, width=1)
    try:
        font = ImageFont.truetype("arialbd.ttf", size=max(14, int(stamp_h * 0.30)))
    except OSError:
        font = ImageFont.load_default()
    bbox = draw.textbbox((0, 0), label, font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    draw.text(((stamp_w - tw) // 2, (stamp_h - th) // 2 - 2), label, fill=ink, font=font)

    stamp_angle = float(rng.uniform(-16.0, 16.0))
    rotated = stamp.rotate(stamp_angle, resample=Image.Resampling.BICUBIC, expand=True)

    # Place stamp over the line-items table / total region (y ~ 34%..50%, x ~ 35%..62%)
    pos_x = int(rng.uniform(w * 0.34, w * 0.56))
    pos_y = int(rng.uniform(h * 0.34, h * 0.47))
    overlay.alpha_composite(rotated, dest=(pos_x, pos_y))

    composited = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    image.paste(composited)


def _draw_handwriting_mark(
    image: Image.Image,
    rng: np.random.Generator,
) -> None:
    """Overlay pen-like handwriting marks (circle, checkmark, underline/scribble) across the table."""
    w, h = image.size
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    pen_ink = (30, 45, 115, 175)

    # 1. Hand-drawn jittered oval circling part of a table row / amount column
    cx = float(rng.uniform(w * 0.52, w * 0.78))
    cy = float(rng.uniform(h * 0.37, h * 0.49))
    rx = float(rng.uniform(w * 0.10, w * 0.16))
    ry = float(rng.uniform(h * 0.022, h * 0.036))
    angles = np.linspace(0.0, 2.15 * np.pi, 44)
    pts = [
        (
            cx + rx * float(np.cos(a)) + float(rng.normal(0, 1.5)),
            cy + ry * float(np.sin(a)) + float(rng.normal(0, 1.2)),
        )
        for a in angles
    ]
    draw.line(pts, fill=pen_ink, width=2, joint="curve")

    # 2. Diagonal pen strike/underline crossing the description/units region
    y_line = float(rng.uniform(h * 0.36, h * 0.48))
    x0 = float(rng.uniform(w * 0.14, w * 0.25))
    x1 = float(rng.uniform(w * 0.58, w * 0.74))
    xs = np.linspace(x0, x1, 20)
    underline_pts = [
        (float(x), y_line + float(rng.normal(0, 1.4)) + 0.04 * (float(x) - x0))
        for x in xs
    ]
    draw.line(underline_pts, fill=pen_ink, width=2)

    # 3. Handwritten-style checkmark + rough "OK" loop near the table edge
    ck_x = float(rng.uniform(w * 0.62, w * 0.80))
    ck_y = float(rng.uniform(h * 0.41, h * 0.51))
    check_pts = [
        (ck_x - 14, ck_y - 4),
        (ck_x - 4, ck_y + 10),
        (ck_x + 18, ck_y - 16),
    ]
    draw.line(check_pts, fill=pen_ink, width=3)

    composited = Image.alpha_composite(image.convert("RGBA"), overlay).convert("RGB")
    image.paste(composited)


def render_hard_scanned_png(
    pdf_path: Path,
    png_path: Path,
    rng: np.random.Generator,
    dpi: int = HARD_SCAN_DPI,
) -> dict[str, Any]:
    """Rasterize page 0 of ``pdf_path`` into a fax-like hard scan (~100 DPI).

    Applies:
    - Low resolution (~100 DPI)
    - Stamp or handwriting-style pen mark over part of the line-items table
    - Fax desaturation, uneven scanner lighting gradient, lower contrast, and blur
    - Heavier Gaussian + salt-and-pepper noise + horizontal fax streak lines
    - Stronger page skew (±2.5° to ±4.8°)
    """
    png_path.parent.mkdir(parents=True, exist_ok=True)
    pdf = pdfium.PdfDocument(str(pdf_path))
    try:
        page = pdf[0]
        bitmap = page.render(scale=dpi / 72.0)
        image = bitmap.to_pil().convert("RGB")
    finally:
        pdf.close()

    # 1. Stamp or handwriting-style mark over part of the table (50/50 deterministic)
    mark_kind = "stamp" if rng.random() < 0.5 else "handwriting"
    if mark_kind == "stamp":
        _draw_fax_stamp(image, rng)
    else:
        _draw_handwriting_mark(image, rng)

    # 2. Fax-like desaturation, lower contrast, and darker background
    contrast_factor = float(rng.uniform(0.58, 0.72))
    brightness_factor = float(rng.uniform(0.88, 0.94))
    image = ImageEnhance.Color(image).enhance(0.18)
    image = ImageEnhance.Contrast(image).enhance(contrast_factor)
    image = ImageEnhance.Brightness(image).enhance(brightness_factor)

    # 3. Fax optical softness
    image = image.filter(ImageFilter.GaussianBlur(radius=0.55))

    # 4. Uneven roller shading gradient + heavier Gaussian noise + salt-and-pepper + fax streaks
    arr = np.asarray(image, dtype=np.float32)
    h, w, _ = arr.shape

    # Gentle horizontal + vertical shading drift (-18 to +8 intensity)
    gx = np.linspace(float(rng.uniform(-16, -4)), float(rng.uniform(2, 8)), w, dtype=np.float32)
    gy = np.linspace(float(rng.uniform(-10, 0)), float(rng.uniform(-12, 4)), h, dtype=np.float32)
    shading = (gx[None, :] + gy[:, None])[:, :, None]
    arr = arr + shading

    noise_sigma = float(rng.uniform(14.0, 21.0))
    arr = arr + rng.normal(0.0, noise_sigma, size=arr.shape)

    # Salt-and-pepper fax speckles (~0.25% dark, ~0.12% bright)
    speck_roll = rng.random((h, w))
    arr[speck_roll < 0.0025] = rng.uniform(20.0, 95.0)
    arr[speck_roll > 0.9988] = rng.uniform(230.0, 255.0)

    # 1-2 faint horizontal fax transmission streaks
    streak_count = int(rng.integers(1, 3))
    for _ in range(streak_count):
        sy = int(rng.integers(int(h * 0.15), int(h * 0.65)))
        arr[sy : min(sy + 2, h), :, :] *= float(rng.uniform(0.72, 0.86))

    arr = np.clip(arr, 0, 255)
    degraded = Image.fromarray(arr.astype(np.uint8), mode="RGB")

    # 5. Stronger fax skew (±2.5° to ±4.8°)
    magnitude = float(rng.uniform(2.5, 4.8))
    sign = -1.0 if rng.random() < 0.5 else 1.0
    angle_deg = round(sign * magnitude, 3)

    border_fill = (212, 212, 210)
    scanned = degraded.rotate(
        angle_deg,
        resample=Image.Resampling.BICUBIC,
        expand=False,
        fillcolor=border_fill,
    )
    scanned.save(png_path, format="PNG")

    return {
        "dpi": dpi,
        "mark_kind": mark_kind,
        "angle_deg": angle_deg,
        "contrast_factor": round(contrast_factor, 3),
        "brightness_factor": round(brightness_factor, 3),
        "noise_sigma": round(noise_sigma, 3),
    }


def generate_hard_scans(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    seed: int = DEFAULT_SEED,
    dpi: int = HARD_SCAN_DPI,
) -> list[dict[str, Any]]:
    """Generate fax-like hard PNG scans (``scans_hard/<doc_id>.png``) from existing PDFs.

    Uses the exact same 12 documents and ground truth generated by ``generate_all_documents``.
    """
    pdfs_dir = output_dir / "pdfs"
    hard_dir = output_dir / "scans_hard"
    pdf_files = sorted(pdfs_dir.glob("*.pdf"))
    if not pdf_files:
        generate_all_documents(output_dir=output_dir, seed=seed)
        pdf_files = sorted(pdfs_dir.glob("*.pdf"))

    np_rng = np.random.default_rng(seed + 999)
    metadata: list[dict[str, Any]] = []
    for pdf_path in pdf_files:
        png_path = hard_dir / f"{pdf_path.stem}.png"
        params = render_hard_scanned_png(pdf_path, png_path, rng=np_rng, dpi=dpi)
        params["doc_id"] = pdf_path.stem
        metadata.append(params)
    return metadata


def generate_all_documents(
    output_dir: Path = DEFAULT_OUTPUT_DIR,
    seed: int = DEFAULT_SEED,
) -> list[DocumentSpec]:
    """Generate all 12 synthetic PDFs, scanned PNGs, and ground-truth JSON files."""
    specs = build_document_specs(seed=seed)
    pdfs_dir = output_dir / "pdfs"
    scans_dir = output_dir / "scans"
    gt_dir = output_dir / "ground_truth"
    gt_dir.mkdir(parents=True, exist_ok=True)

    np_rng = np.random.default_rng(seed)

    for spec in specs:
        pdf_path = pdfs_dir / f"{spec.doc_id}.pdf"
        png_path = scans_dir / f"{spec.doc_id}.png"
        gt_path = gt_dir / f"{spec.doc_id}.json"

        render_pdf(spec, pdf_path)
        render_scanned_png(pdf_path, png_path, rng=np_rng)

        gt_payload = spec.to_ground_truth_dict()
        gt_path.write_text(json.dumps(gt_payload, indent=2) + "\n", encoding="utf-8")

    return specs


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate 12 synthetic SNF billing documents (PDF, scanned PNG, ground truth JSON)."
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output root directory (default: {DEFAULT_OUTPUT_DIR})",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=DEFAULT_SEED,
        help=f"Deterministic random seed (default: {DEFAULT_SEED})",
    )
    parser.add_argument(
        "--hard",
        action="store_true",
        help="Also generate fax-like hard scans (~100 DPI, stronger skew/noise, stamp/mark) into scans_hard/.",
    )
    args = parser.parse_args()

    specs = generate_all_documents(output_dir=args.output_dir, seed=args.seed)
    claims = sum(1 for s in specs if s.document_type == "claim_summary")
    remits = sum(1 for s in specs if s.document_type == "remittance_advice")
    anomalous = [s.doc_id for s in specs if s.anomalies]
    print(
        f"Generated {len(specs)} synthetic documents ({claims} claim_summary, {remits} remittance_advice) "
        f"in '{args.output_dir}' (seed={args.seed})."
    )
    print(f"Documents with deliberate billing anomalies: {', '.join(anomalous)}")
    if args.hard:
        hard_meta = generate_hard_scans(output_dir=args.output_dir, seed=args.seed)
        stamps = sum(1 for m in hard_meta if m["mark_kind"] == "stamp")
        marks = sum(1 for m in hard_meta if m["mark_kind"] == "handwriting")
        print(
            f"Generated {len(hard_meta)} hard fax-like scans in '{args.output_dir / 'scans_hard'}' "
            f"({stamps} stamp, {marks} handwriting; ~{HARD_SCAN_DPI} DPI)."
        )


if __name__ == "__main__":
    main()
