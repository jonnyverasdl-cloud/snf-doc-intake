"""Pydantic extraction schemas for skilled nursing facility billing documents.

One Pydantic model per document kind (ClaimSummary and RemittanceAdvice).
Intentionally contains NO ``anomalies`` or validation-fixing logic: the model
extracts values literally as printed, and deterministic checks in ``checks.py``
flag discrepancies afterward (Brief Rule 4: derived is not invented).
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

    revenue_code: str = Field(
        description="4-digit revenue code exactly as printed (preserving leading zeros, e.g. '0191')."
    )
    description: str = Field(description="Service description exactly as printed on the line.")
    units: int = Field(description="Integer quantity of units/days/visits as printed.")
    amount: float = Field(description="Dollar amount printed on this line item (numeric, no '$' sign).")


class ClaimSummary(BaseModel):
    """Structured fields for a Skilled Nursing Facility Claim Summary."""

    document_type: Literal["claim_summary"] = Field(
        default="claim_summary",
        description="Always 'claim_summary' for a Claim Summary document.",
    )
    claim_number: str = Field(description="Claim number printed on the document.")
    statement_date: str = Field(description="Statement date as printed (YYYY-MM-DD).")
    facility: str = Field(description="Skilled nursing facility name as printed.")
    patient_name: str = Field(description="Patient full name as printed.")
    member_id: str = Field(description="Member ID exactly as printed on the document.")
    payer: str = Field(description="Insurance payer name as printed.")
    service_start_date: str = Field(description="Service start date as printed (YYYY-MM-DD).")
    service_end_date: str = Field(description="Service end date as printed (YYYY-MM-DD).")
    line_items: list[LineItem] = Field(description="All billed service line items in document order.")
    total: float = Field(
        description="Total billed charges printed on the document (do not recalculate from line items)."
    )


class RemittanceAdvice(BaseModel):
    """Structured fields for an Electronic Remittance Advice (ERA)."""

    document_type: Literal["remittance_advice"] = Field(
        default="remittance_advice",
        description="Always 'remittance_advice' for a Remittance Advice document.",
    )
    remittance_number: str = Field(description="Remittance number printed on the document.")
    payment_date: str = Field(description="Payment date as printed (YYYY-MM-DD).")
    eft_trace_number: str = Field(description="EFT trace number printed on the document.")
    facility: str = Field(description="Payee skilled nursing facility name as printed.")
    patient_name: str = Field(description="Patient full name as printed.")
    member_id: str = Field(description="Member ID exactly as printed on the document.")
    payer: str = Field(description="Payer name as printed.")
    service_start_date: str = Field(description="Service start date as printed (YYYY-MM-DD).")
    service_end_date: str = Field(description="Service end date as printed (YYYY-MM-DD).")
    line_items: list[LineItem] = Field(description="All remittance payment line items in document order.")
    total: float = Field(
        description="Total paid amount printed on the document (do not recalculate from line items)."
    )


ExtractedDocument = ClaimSummary | RemittanceAdvice
