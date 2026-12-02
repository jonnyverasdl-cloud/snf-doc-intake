"""Pydantic extraction schemas for skilled nursing facility billing documents.

One Pydantic model per document kind (ClaimSummary and RemittanceAdvice).
Intentionally contains NO ``anomalies`` or validation-fixing logic: the model
extracts values literally as printed, and deterministic checks in ``checks.py``
flag discrepancies afterward (Brief Rule 4: derived is not invented).

All extracted data fields are nullable so the model can return ``null`` when a
field is not readable instead of inventing placeholder values.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class DocumentKind(BaseModel):
    """Document classification result used to pick the extraction schema."""

    document_type: Literal["claim_summary", "remittance_advice"] = Field(
        description=(
            "The kind of skilled nursing facility billing document: "
            "'claim_summary' for a facility claim summary / billing statement, or "
            "'remittance_advice' for a payer electronic remittance advice (ERA)."
        )
    )


class LineItem(BaseModel):
    """A single billed or paid service line item."""

    revenue_code: str | None = Field(
        default=None,
        description="4-digit revenue code exactly as printed (preserving leading zeros, e.g. '0191'), or null if not readable.",
    )
    description: str | None = Field(
        default=None,
        description="Service description exactly as printed on the line, or null if not readable.",
    )
    units: int | None = Field(
        default=None,
        description="Integer quantity of units/days/visits as printed, or null if not readable.",
    )
    amount: float | None = Field(
        default=None,
        description="Dollar amount printed on this line item (numeric, no '$' sign), or null if not readable.",
    )


class ClaimSummary(BaseModel):
    """Structured fields for a Skilled Nursing Facility Claim Summary."""

    document_type: Literal["claim_summary"] = Field(
        default="claim_summary",
        description="Always 'claim_summary' for a Claim Summary document.",
    )
    claim_number: str | None = Field(
        default=None,
        description="Claim number printed on the document, or null if not readable.",
    )
    statement_date: str | None = Field(
        default=None,
        description="Statement date as printed (YYYY-MM-DD), or null if not readable.",
    )
    facility: str | None = Field(
        default=None,
        description="Skilled nursing facility name as printed, or null if not readable.",
    )
    patient_name: str | None = Field(
        default=None,
        description="Patient full name as printed, or null if not readable.",
    )
    member_id: str | None = Field(
        default=None,
        description="Member ID exactly as printed on the document, or null if not readable.",
    )
    payer: str | None = Field(
        default=None,
        description="Insurance payer name as printed, or null if not readable.",
    )
    service_start_date: str | None = Field(
        default=None,
        description="Service start date as printed (YYYY-MM-DD), or null if not readable.",
    )
    service_end_date: str | None = Field(
        default=None,
        description="Service end date as printed (YYYY-MM-DD), or null if not readable.",
    )
    line_items: list[LineItem] = Field(
        default_factory=list,
        description="All readable billed service line items in document order.",
    )
    total: float | None = Field(
        default=None,
        description="Total billed charges printed on the document (do not recalculate from line items), or null if not readable.",
    )


class RemittanceAdvice(BaseModel):
    """Structured fields for an Electronic Remittance Advice (ERA)."""

    document_type: Literal["remittance_advice"] = Field(
        default="remittance_advice",
        description="Always 'remittance_advice' for a Remittance Advice document.",
    )
    remittance_number: str | None = Field(
        default=None,
        description="Remittance number printed on the document, or null if not readable.",
    )
    payment_date: str | None = Field(
        default=None,
        description="Payment date as printed (YYYY-MM-DD), or null if not readable.",
    )
    eft_trace_number: str | None = Field(
        default=None,
        description="EFT trace number printed on the document, or null if not readable.",
    )
    facility: str | None = Field(
        default=None,
        description="Payee skilled nursing facility name as printed, or null if not readable.",
    )
    patient_name: str | None = Field(
        default=None,
        description="Patient full name as printed, or null if not readable.",
    )
    member_id: str | None = Field(
        default=None,
        description="Member ID exactly as printed on the document, or null if not readable.",
    )
    payer: str | None = Field(
        default=None,
        description="Payer name as printed, or null if not readable.",
    )
    service_start_date: str | None = Field(
        default=None,
        description="Service start date as printed (YYYY-MM-DD), or null if not readable.",
    )
    service_end_date: str | None = Field(
        default=None,
        description="Service end date as printed (YYYY-MM-DD), or null if not readable.",
    )
    line_items: list[LineItem] = Field(
        default_factory=list,
        description="All readable remittance payment line items in document order.",
    )
    total: float | None = Field(
        default=None,
        description="Total paid amount printed on the document (do not recalculate from line items), or null if not readable.",
    )


ExtractedDocument = ClaimSummary | RemittanceAdvice
