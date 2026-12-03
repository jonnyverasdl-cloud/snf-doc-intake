"""Deterministic post-extraction validation checks.

Brief Rule 4: Derived is not invented. When a check fails, the document is marked
``needs_review`` with human-readable reasons. This module never mutates or fixes
any extracted value to make a check pass.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

from schemas import ClaimSummary, ExtractedDocument

Severity = Literal["critical", "minor"]

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MEMBER_ID_RE = re.compile(r"^SNF-\d{6}-[A-Z]{2}$")

# Single source of truth for check severities (see docs/BRIEF_M5_M6.md).
# Minor is descriptive text only; everything else (amounts, totals, units,
# member ID, dates, reference numbers, revenue codes, missing fields,
# unreadable scans, extraction errors) is critical.
CHECK_CODE_SEVERITY: dict[str, Severity] = {
    "missing_required_field": "critical",
    "missing_line_items": "critical",
    "line_items_total_mismatch": "critical",
    "invalid_service_date": "critical",
    "service_dates_out_of_order": "critical",
    "invalid_document_date": "critical",
    "invalid_member_id_format": "critical",
    "invalid_revenue_code_format": "critical",
    "invalid_line_item_units": "critical",
    "invalid_line_item_amount": "critical",
    "invalid_total_amount": "critical",
    "scan_not_readable": "critical",
    "extraction_error": "critical",
    "cross_path_disagreement": "critical",  # refined per-field via FIELD_SEVERITY
}

FIELD_SEVERITY: dict[str, Severity] = {
    # Descriptive text fields -> minor
    "facility": "minor",
    "patient_name": "minor",
    "payer": "minor",
    "description": "minor",
    # Critical billing/identity/numeric/date fields -> critical
    "document_type": "critical",
    "claim_number": "critical",
    "statement_date": "critical",
    "remittance_number": "critical",
    "payment_date": "critical",
    "eft_trace_number": "critical",
    "member_id": "critical",
    "service_start_date": "critical",
    "service_end_date": "critical",
    "total": "critical",
    "line_items_count": "critical",
    "revenue_code": "critical",
    "units": "critical",
    "amount": "critical",
}


def severity_for_check(code: str, field: str | None = None) -> Severity:
    """Return ``'critical'`` or ``'minor'`` for a check code (and optional field name)."""
    if code not in CHECK_CODE_SEVERITY:
        raise KeyError(f"Unknown check code without severity mapping: {code!r}")
    if code == "cross_path_disagreement" and field is not None:
        return FIELD_SEVERITY.get(field, "critical")
    return CHECK_CODE_SEVERITY[code]


def severity_for_reason(code: str, reason: str, field: str | None = None) -> Severity:
    """Resolve severity from a check code and reason string (used when reading stored rows)."""
    if field is not None:
        return severity_for_check(code, field)
    if code == "cross_path_disagreement":
        prefix = reason.split(":", 1)[0].strip()
        field_key = prefix.split(" on line ", 1)[0].strip()
        return severity_for_check(code, field_key)
    return severity_for_check(code)
REVENUE_CODE_RE = re.compile(r"^\d{4}$")

_CLAIM_REQUIRED_FIELDS = (
    "claim_number",
    "statement_date",
    "facility",
    "patient_name",
    "member_id",
    "payer",
    "service_start_date",
    "service_end_date",
    "total",
)

_REMITTANCE_REQUIRED_FIELDS = (
    "remittance_number",
    "payment_date",
    "eft_trace_number",
    "facility",
    "patient_name",
    "member_id",
    "payer",
    "service_start_date",
    "service_end_date",
    "total",
)

_LINE_ITEM_REQUIRED_FIELDS = ("revenue_code", "description", "units", "amount")


@dataclass(frozen=True)
class CheckFailure:
    code: str
    reason: str
    field: str | None = None
    severity: Severity | None = None

    def __post_init__(self) -> None:
        if self.severity is None:
            resolved = severity_for_reason(self.code, self.reason, self.field)
            object.__setattr__(self, "severity", resolved)


@dataclass(frozen=True)
class CheckResult:
    needs_review: bool
    failures: list[CheckFailure]

    @property
    def codes(self) -> list[str]:
        return [f.code for f in self.failures]

    @property
    def reasons(self) -> list[str]:
        return [f.reason for f in self.failures]


def _parse_iso_date(raw_value: str) -> date | None:
    if not ISO_DATE_RE.match(raw_value):
        return None
    try:
        return date.fromisoformat(raw_value)
    except ValueError:
        return None


def _to_cents(amount: float) -> int:
    return round(amount * 100)


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, str) and not value.strip():
        return True
    return False


def run_checks(doc: ExtractedDocument) -> CheckResult:
    """Run deterministic billing checks on an extracted document without mutating it."""
    failures: list[CheckFailure] = []

    # 0. Required fields must not be null / blank
    required_fields = (
        _CLAIM_REQUIRED_FIELDS if isinstance(doc, ClaimSummary) else _REMITTANCE_REQUIRED_FIELDS
    )
    for field_name in required_fields:
        if _is_missing(getattr(doc, field_name)):
            failures.append(
                CheckFailure(
                    code="missing_required_field",
                    reason=f"Required field '{field_name}' is missing (null/not readable).",
                )
            )

    for idx, item in enumerate(doc.line_items):
        for item_field in _LINE_ITEM_REQUIRED_FIELDS:
            if _is_missing(getattr(item, item_field)):
                failures.append(
                    CheckFailure(
                        code="missing_required_field",
                        reason=f"Required field 'line_items[{idx}].{item_field}' is missing (null/not readable).",
                    )
                )

    # 1. Line items add up to printed total
    if not doc.line_items:
        failures.append(
            CheckFailure(
                code="missing_line_items",
                reason="No line items were extracted from the document.",
            )
        )
    elif (
        doc.total is not None
        and math.isfinite(doc.total)
        and all(item.amount is not None and math.isfinite(item.amount) for item in doc.line_items)
    ):
        line_sum_cents = sum(_to_cents(item.amount) for item in doc.line_items if item.amount is not None)
        total_cents = _to_cents(doc.total)
        if line_sum_cents != total_cents:
            diff_cents = total_cents - line_sum_cents
            failures.append(
                CheckFailure(
                    code="line_items_total_mismatch",
                    reason=(
                        f"Line items sum to ${line_sum_cents / 100:,.2f}, which does not match "
                        f"printed total ${total_cents / 100:,.2f} "
                        f"(difference ${diff_cents / 100:+,.2f})."
                    ),
                )
            )

    # 2. Service dates are real calendar dates and in chronological order
    start_date = (
        _parse_iso_date(doc.service_start_date) if not _is_missing(doc.service_start_date) else None
    )
    end_date = (
        _parse_iso_date(doc.service_end_date) if not _is_missing(doc.service_end_date) else None
    )

    if not _is_missing(doc.service_start_date) and start_date is None:
        failures.append(
            CheckFailure(
                code="invalid_service_date",
                reason=f"Service start date '{doc.service_start_date}' is not a valid YYYY-MM-DD calendar date.",
            )
        )
    if not _is_missing(doc.service_end_date) and end_date is None:
        failures.append(
            CheckFailure(
                code="invalid_service_date",
                reason=f"Service end date '{doc.service_end_date}' is not a valid YYYY-MM-DD calendar date.",
            )
        )
    if start_date is not None and end_date is not None and start_date > end_date:
        failures.append(
            CheckFailure(
                code="service_dates_out_of_order",
                reason=(
                    f"Service start date ({doc.service_start_date}) is after "
                    f"service end date ({doc.service_end_date})."
                ),
            )
        )

    # Also verify document date (statement_date or payment_date) is a real calendar date
    doc_date_label = "Statement date" if isinstance(doc, ClaimSummary) else "Payment date"
    doc_date_value = doc.statement_date if isinstance(doc, ClaimSummary) else doc.payment_date
    if not _is_missing(doc_date_value) and _parse_iso_date(doc_date_value) is None:
        failures.append(
            CheckFailure(
                code="invalid_document_date",
                reason=f"{doc_date_label} '{doc_date_value}' is not a valid YYYY-MM-DD calendar date.",
            )
        )

    # 3. Member ID matches generated SNF-XXXXXX-LL format
    if not _is_missing(doc.member_id) and not MEMBER_ID_RE.match(doc.member_id):
        failures.append(
            CheckFailure(
                code="invalid_member_id_format",
                reason=(
                    f"Member ID '{doc.member_id}' does not match the expected "
                    "format SNF-XXXXXX-LL (6 digits, 2 uppercase letters)."
                ),
            )
        )

    # 4. Line-item field validity (4-digit revenue code, positive units, non-negative amounts)
    for idx, item in enumerate(doc.line_items):
        line_num = idx + 1
        if not _is_missing(item.revenue_code) and not REVENUE_CODE_RE.match(item.revenue_code.strip()):
            failures.append(
                CheckFailure(
                    code="invalid_revenue_code_format",
                    reason=(
                        f"Line item {line_num} revenue code '{item.revenue_code}' "
                        "does not match the expected 4-digit format."
                    ),
                )
            )
        if item.units is not None and item.units <= 0:
            failures.append(
                CheckFailure(
                    code="invalid_line_item_units",
                    reason=f"Line item {line_num} units ({item.units}) must be a positive integer.",
                )
            )
        if item.amount is not None and (not math.isfinite(item.amount) or item.amount < 0):
            failures.append(
                CheckFailure(
                    code="invalid_line_item_amount",
                    reason=f"Line item {line_num} amount ({item.amount}) must be a non-negative finite number.",
                )
            )

    if doc.total is not None and (not math.isfinite(doc.total) or doc.total < 0):
        failures.append(
            CheckFailure(
                code="invalid_total_amount",
                reason=f"Printed total ({doc.total}) must be a non-negative finite number.",
            )
        )

    return CheckResult(needs_review=bool(failures), failures=failures)


_CROSS_PATH_TOP_FIELDS = (
    "document_type",
    "claim_number",
    "statement_date",
    "remittance_number",
    "payment_date",
    "eft_trace_number",
    "facility",
    "patient_name",
    "member_id",
    "payer",
    "service_start_date",
    "service_end_date",
    "total",
)

_CROSS_PATH_LINE_FIELDS = ("revenue_code", "description", "units", "amount")


def _values_agree(field_name: str, ocr_val: Any, image_val: Any) -> bool:
    if ocr_val is None and image_val is None:
        return True
    if ocr_val is None or image_val is None:
        return False
    if field_name in ("total", "amount"):
        try:
            return round(float(ocr_val), 2) == round(float(image_val), 2)
        except (TypeError, ValueError):
            return ocr_val == image_val
    if isinstance(ocr_val, str) and isinstance(image_val, str):
        return ocr_val.strip() == image_val.strip()
    return ocr_val == image_val


def compare_cross_path(
    ocr_extracted: dict[str, Any],
    image_extracted: dict[str, Any],
) -> list[CheckFailure]:
    """Compare OCR-path and image-path extracted dicts field by field.

    Never picks a winner and never alters either dict. Returns one
    ``CheckFailure(code="cross_path_disagreement", reason=...)`` per disagreement.
    """
    failures: list[CheckFailure] = []

    for field_name in _CROSS_PATH_TOP_FIELDS:
        if field_name not in ocr_extracted and field_name not in image_extracted:
            continue
        ocr_val = ocr_extracted.get(field_name)
        image_val = image_extracted.get(field_name)
        if not _values_agree(field_name, ocr_val, image_val):
            failures.append(
                CheckFailure(
                    code="cross_path_disagreement",
                    reason=f"{field_name}: OCR path says {ocr_val}, image path says {image_val}",
                    field=field_name,
                )
            )

    ocr_items = ocr_extracted.get("line_items") or []
    image_items = image_extracted.get("line_items") or []
    if len(ocr_items) != len(image_items):
        failures.append(
            CheckFailure(
                code="cross_path_disagreement",
                reason=f"line_items_count: OCR path says {len(ocr_items)}, image path says {len(image_items)}",
                field="line_items_count",
            )
        )

    max_lines = max(len(ocr_items), len(image_items))
    for idx in range(max_lines):
        line_num = idx + 1
        ocr_item = ocr_items[idx] if idx < len(ocr_items) else None
        image_item = image_items[idx] if idx < len(image_items) else None
        for item_field in _CROSS_PATH_LINE_FIELDS:
            ocr_val = ocr_item.get(item_field) if isinstance(ocr_item, dict) else None
            image_val = image_item.get(item_field) if isinstance(image_item, dict) else None
            if not _values_agree(item_field, ocr_val, image_val):
                failures.append(
                    CheckFailure(
                        code="cross_path_disagreement",
                        reason=(
                            f"{item_field} on line {line_num}: "
                            f"OCR path says {ocr_val}, image path says {image_val}"
                        ),
                        field=item_field,
                    )
                )

    return failures
