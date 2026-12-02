"""Deterministic post-extraction validation checks.

Brief Rule 4: Derived is not invented. When a check fails, the document is marked
``needs_review`` with human-readable reasons. This module never mutates or fixes
any extracted value to make a check pass.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from schemas import ClaimSummary, ExtractedDocument

ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
MEMBER_ID_RE = re.compile(r"^SNF-\d{6}-[A-Z]{2}$")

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
    elif doc.total is not None and all(item.amount is not None for item in doc.line_items):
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

    return CheckResult(needs_review=bool(failures), failures=failures)
