"""Structured extraction for SNF billing documents via two paths: OCR text and direct PNG image.

Strict isolation rules:
- This module NEVER reads or references ``data/ground_truth``.
- ``GOOGLE_API_KEY`` and ``GEMINI_MODEL`` are loaded from ``.env`` via ``python-dotenv``.
- The API key is never printed, logged, or written to disk.
- Model names are never hard-coded.
- Deterministic checks run after extraction and never alter extracted values (Rule 4).
- Transient rate-limit errors are retried with backoff; persistent API errors are
  recorded on the document rather than aborting the batch.
"""

from __future__ import annotations

import base64
import os
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from checks import CheckFailure, CheckResult, run_checks
from schemas import ClaimSummary, DocumentKind, ExtractedDocument, RemittanceAdvice
from store import DEFAULT_DB_PATH, save_extraction

DEFAULT_OCR_DIR = Path("data/ocr")
DEFAULT_SCANS_DIR = Path("data/scans")
DEFAULT_MAX_RETRIES = 3
DEFAULT_RETRY_BASE_DELAY_SECONDS = 5.0
DEFAULT_REQUEST_TIMEOUT_SECONDS = 60.0

MIN_OCR_TEXT_CHARS = 350
_DOC_TYPE_ANCHOR_RE = re.compile(r"\b(claim|remittance|era)\b", re.IGNORECASE)
_PATIENT_ANCHOR_RE = re.compile(r"\bpatient\b", re.IGNORECASE)
_MEMBER_ANCHOR_RE = re.compile(r"\bmember\b", re.IGNORECASE)
_PAYER_ANCHOR_RE = re.compile(r"\bpayer\b", re.IGNORECASE)
_TOTAL_ANCHOR_RE = re.compile(r"\btotal\b", re.IGNORECASE)
_ISO_DATE_ANCHOR_RE = re.compile(r"\b\d{4}-\d{2}-\d{2}\b")
_CURRENCY_ANCHOR_RE = re.compile(r"\$\s*\d[\d,]*\.\d{2}")

ExtractionPath = Literal["ocr", "image"]

CLASSIFY_SYSTEM_PROMPT = (
    "You classify skilled nursing facility billing documents into either "
    "'claim_summary' or 'remittance_advice'. Base your answer strictly on the provided document."
)

EXTRACT_SYSTEM_PROMPT = (
    "You extract structured billing fields from a skilled nursing facility document. "
    "Copy every value literally as printed on the document. "
    "Do not fix, recalculate, or invent any value—even if line items do not add up to the printed total, "
    "service dates appear out of order, or a member ID looks malformed. "
    "Format dates as YYYY-MM-DD."
)


@dataclass(frozen=True)
class ExtractionRecord:
    """Result of extracting and checking a single document along one path."""

    doc_id: str
    path: ExtractionPath
    extracted: ExtractedDocument | None
    checks: CheckResult
    api_calls: int
    failed_api_calls: int = 0
    error: str | None = None
    gated: bool = False
    gate_reasons: list[str] = field(default_factory=list)
    raw_ocr_text: str | None = None
    source_image_path: str | None = None


def check_ocr_readability(ocr_text: str) -> tuple[bool, list[str]]:
    """Pre-model readability gate for the OCR path.

    Returns ``(is_readable, missing_anchors)``. A billing document OCR text must
    meet a minimum length and contain standard document anchors (document kind,
    patient & member labels, payer label, at least two ISO dates, at least two
    currency amounts, and a total label) before invoking the LLM.
    """
    missing: list[str] = []
    stripped = ocr_text.strip()
    if len(stripped) < MIN_OCR_TEXT_CHARS:
        missing.append(f"too_short({len(stripped)}<{MIN_OCR_TEXT_CHARS})")
    if not _DOC_TYPE_ANCHOR_RE.search(stripped):
        missing.append("missing_document_type_anchor")
    if not _PATIENT_ANCHOR_RE.search(stripped) or not _MEMBER_ANCHOR_RE.search(stripped):
        missing.append("missing_patient_or_member_anchor")
    if not _PAYER_ANCHOR_RE.search(stripped):
        missing.append("missing_payer_anchor")
    if len(_ISO_DATE_ANCHOR_RE.findall(stripped)) < 2:
        missing.append("missing_dates_anchor")
    if len(_CURRENCY_ANCHOR_RE.findall(stripped)) < 2:
        missing.append("missing_amounts_anchor")
    if not _TOTAL_ANCHOR_RE.search(stripped):
        missing.append("missing_total_anchor")
    return (len(missing) == 0, missing)


class _InvocationFailure(Exception):
    """Internal wrapper carrying attempt/failure counts out of ``_invoke_with_retry``."""

    def __init__(self, original: Exception, *, api_calls: int, failed_api_calls: int) -> None:
        super().__init__(str(original))
        self.original = original
        self.api_calls = api_calls
        self.failed_api_calls = failed_api_calls


def _is_retryable_api_error(exc: Exception) -> bool:
    """Return True for transient rate-limit, availability, or timeout errors."""
    if isinstance(exc, TimeoutError):
        return True
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    if status in (429, 503, 504):
        return True
    haystack = f"{type(exc).__name__} {exc}".lower()
    return any(
        token in haystack
        for token in (
            "429",
            "resource_exhausted",
            "resource exhausted",
            "rate limit",
            "too many requests",
            "quota",
            "503",
            "service unavailable",
            "unavailable",
            "overloaded",
            "504",
            "deadline_exceeded",
            "deadline exceeded",
            "gateway timeout",
            "timed out",
            "timeout",
        )
    )


def _invoke_with_retry(
    runnable: Any,
    messages: list[Any],
    *,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
) -> tuple[Any, int, int]:
    """Invoke a runnable, retrying transient API errors (429/503/504/timeout) with backoff."""
    api_calls = 0
    failed_api_calls = 0
    for attempt in range(max_retries + 1):
        api_calls += 1
        try:
            result = runnable.invoke(messages)
            return result, api_calls, failed_api_calls
        except Exception as exc:
            failed_api_calls += 1
            if _is_retryable_api_error(exc) and attempt < max_retries:
                delay = retry_base_delay * (2**attempt)
                if delay > 0:
                    time.sleep(delay)
                continue
            raise _InvocationFailure(
                exc,
                api_calls=api_calls,
                failed_api_calls=failed_api_calls,
            ) from exc
    raise AssertionError("unreachable")


def load_gemini_model_name(dotenv_path: Path | None = None) -> str:
    """Load ``.env`` and verify both ``GOOGLE_API_KEY`` and ``GEMINI_MODEL`` are present.

    Returns only the model name; never returns or prints the API key.
    """
    load_dotenv(dotenv_path=dotenv_path)
    if not os.environ.get("GOOGLE_API_KEY"):
        raise ValueError(
            "GOOGLE_API_KEY is not set. Add GOOGLE_API_KEY to .env or your environment."
        )
    model_name = os.environ.get("GEMINI_MODEL", "").strip()
    if not model_name:
        raise ValueError(
            "GEMINI_MODEL is not set. Add GEMINI_MODEL to .env or your environment (never hard-coded)."
        )
    return model_name


def build_chat_model(
    *,
    model_name: str | None = None,
    dotenv_path: Path | None = None,
    timeout: float = DEFAULT_REQUEST_TIMEOUT_SECONDS,
) -> ChatGoogleGenerativeAI:
    """Instantiate ``ChatGoogleGenerativeAI`` from ``.env`` / environment variables."""
    resolved_model = model_name or load_gemini_model_name(dotenv_path=dotenv_path)
    if model_name is not None:
        load_dotenv(dotenv_path=dotenv_path)
        if not os.environ.get("GOOGLE_API_KEY"):
            raise ValueError(
                "GOOGLE_API_KEY is not set. Add GOOGLE_API_KEY to .env or your environment."
            )
    return ChatGoogleGenerativeAI(model=resolved_model, timeout=timeout)


def _schema_for_kind(document_type: str) -> type[ClaimSummary] | type[RemittanceAdvice]:
    if document_type == "claim_summary":
        return ClaimSummary
    if document_type == "remittance_advice":
        return RemittanceAdvice
    raise ValueError(f"Unsupported document_type: {document_type!r}")


def _classify_and_extract(
    *,
    classify_user_msg: HumanMessage,
    extract_user_msg: HumanMessage,
    model: BaseChatModel,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
) -> tuple[ExtractedDocument, int, int]:
    """Two-step structured output: classify document kind, then extract with that kind's schema."""
    total_calls = 0
    total_failed = 0

    classifier = model.with_structured_output(DocumentKind)
    kind, calls1, failed1 = _invoke_with_retry(
        classifier,
        [SystemMessage(content=CLASSIFY_SYSTEM_PROMPT), classify_user_msg],
        max_retries=max_retries,
        retry_base_delay=retry_base_delay,
    )
    total_calls += calls1
    total_failed += failed1

    if not isinstance(kind, DocumentKind):
        kind = DocumentKind.model_validate(kind)

    schema = _schema_for_kind(kind.document_type)
    extractor = model.with_structured_output(schema)
    try:
        extracted, calls2, failed2 = _invoke_with_retry(
            extractor,
            [SystemMessage(content=EXTRACT_SYSTEM_PROMPT), extract_user_msg],
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
        )
    except _InvocationFailure as exc:
        raise _InvocationFailure(
            exc.original,
            api_calls=total_calls + exc.api_calls,
            failed_api_calls=total_failed + exc.failed_api_calls,
        ) from exc

    total_calls += calls2
    total_failed += failed2
    if not isinstance(extracted, schema):
        extracted = schema.model_validate(extracted)

    return extracted, total_calls, total_failed


def _error_record(
    *,
    doc_id: str,
    path: ExtractionPath,
    exc: Exception,
    api_calls: int,
    failed_api_calls: int,
    raw_ocr_text: str | None = None,
    source_image_path: str | None = None,
) -> ExtractionRecord:
    error_text = f"{type(exc).__name__}: {exc}"
    return ExtractionRecord(
        doc_id=doc_id,
        path=path,
        extracted=None,
        checks=CheckResult(
            needs_review=True,
            failures=[
                CheckFailure(
                    code="extraction_error",
                    reason=f"Extraction failed: {error_text}",
                )
            ],
        ),
        api_calls=api_calls,
        failed_api_calls=failed_api_calls,
        error=error_text,
        raw_ocr_text=raw_ocr_text,
        source_image_path=source_image_path,
    )


def extract_from_ocr_text(
    *,
    doc_id: str,
    ocr_text: str,
    model: BaseChatModel,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
) -> ExtractionRecord:
    """Path 1: extract structured billing data from raw Tesseract OCR text."""
    is_readable, missing_anchors = check_ocr_readability(ocr_text)
    if not is_readable:
        return ExtractionRecord(
            doc_id=doc_id,
            path="ocr",
            extracted=None,
            checks=CheckResult(
                needs_review=True,
                failures=[
                    CheckFailure(
                        code="scan_not_readable",
                        reason="scan not readable",
                    )
                ],
            ),
            api_calls=0,
            failed_api_calls=0,
            gated=True,
            gate_reasons=missing_anchors,
            raw_ocr_text=ocr_text,
        )

    classify_msg = HumanMessage(
        content=f"Classify this OCR text from a skilled nursing facility billing document:\n\n{ocr_text}"
    )
    extract_msg = HumanMessage(
        content=f"Extract all structured fields from this OCR text:\n\n{ocr_text}"
    )
    try:
        extracted, api_calls, failed_api_calls = _classify_and_extract(
            classify_user_msg=classify_msg,
            extract_user_msg=extract_msg,
            model=model,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
        )
    except _InvocationFailure as fail:
        return _error_record(
            doc_id=doc_id,
            path="ocr",
            exc=fail.original,
            api_calls=fail.api_calls,
            failed_api_calls=fail.failed_api_calls,
            raw_ocr_text=ocr_text,
        )
    except Exception as exc:
        return _error_record(
            doc_id=doc_id,
            path="ocr",
            exc=exc,
            api_calls=0,
            failed_api_calls=1,
            raw_ocr_text=ocr_text,
        )

    checks = run_checks(extracted)
    return ExtractionRecord(
        doc_id=doc_id,
        path="ocr",
        extracted=extracted,
        checks=checks,
        api_calls=api_calls,
        failed_api_calls=failed_api_calls,
        raw_ocr_text=ocr_text,
    )


def _encode_image_block(image_path: Path) -> dict[str, str]:
    """Read a PNG file once and build a LangChain v1 standard image content block."""
    image_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    return {
        "type": "image",
        "base64": image_b64,
        "mime_type": "image/png",
    }


def _build_image_message(
    prompt_text: str,
    image_path: Path,
    *,
    image_block: dict[str, str] | None = None,
) -> HumanMessage:
    """Construct a LangChain v1 standard multimodal HumanMessage for a PNG image."""
    block = image_block if image_block is not None else _encode_image_block(image_path)
    return HumanMessage(
        content=[
            {"type": "text", "text": prompt_text},
            block,
        ]
    )


def extract_from_image(
    *,
    doc_id: str,
    image_path: Path,
    model: BaseChatModel,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
) -> ExtractionRecord:
    """Path 2: extract structured billing data directly from a scanned PNG image (no Tesseract)."""
    image_block = _encode_image_block(image_path)
    classify_msg = _build_image_message(
        "Classify this scanned skilled nursing facility billing document image.",
        image_path,
        image_block=image_block,
    )
    extract_msg = _build_image_message(
        "Extract all structured billing fields directly from this scanned document image.",
        image_path,
        image_block=image_block,
    )
    try:
        extracted, api_calls, failed_api_calls = _classify_and_extract(
            classify_user_msg=classify_msg,
            extract_user_msg=extract_msg,
            model=model,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
        )
    except _InvocationFailure as fail:
        return _error_record(
            doc_id=doc_id,
            path="image",
            exc=fail.original,
            api_calls=fail.api_calls,
            failed_api_calls=fail.failed_api_calls,
            source_image_path=str(image_path),
        )
    except Exception as exc:
        return _error_record(
            doc_id=doc_id,
            path="image",
            exc=exc,
            api_calls=0,
            failed_api_calls=1,
            source_image_path=str(image_path),
        )

    checks = run_checks(extracted)
    return ExtractionRecord(
        doc_id=doc_id,
        path="image",
        extracted=extracted,
        checks=checks,
        api_calls=api_calls,
        failed_api_calls=failed_api_calls,
        source_image_path=str(image_path),
    )


def extract_ocr_directory(
    *,
    model: BaseChatModel,
    ocr_dir: Path = DEFAULT_OCR_DIR,
    db_path: Path | None = DEFAULT_DB_PATH,
    model_name: str | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
    progress: bool = False,
) -> list[ExtractionRecord]:
    """Run OCR-path extraction across all ``*.txt`` files in ``ocr_dir``."""
    txt_files = sorted(ocr_dir.glob("*.txt"))
    if not txt_files:
        raise FileNotFoundError(f"No OCR .txt files found in {ocr_dir}")

    records: list[ExtractionRecord] = []
    total_files = len(txt_files)
    for idx, txt_path in enumerate(txt_files, start=1):
        doc_id = txt_path.stem
        ocr_text = txt_path.read_text(encoding="utf-8")
        record = extract_from_ocr_text(
            doc_id=doc_id,
            ocr_text=ocr_text,
            model=model,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
        )
        if progress:
            if record.gated:
                status = f"GATED (scan not readable: {', '.join(record.gate_reasons)})"
            elif record.error:
                status = f"ERROR ({record.error})"
            else:
                status = f"ok (needs_review={record.checks.needs_review})"
            print(f"[ocr {idx}/{total_files}] {doc_id}: {status}", flush=True)
        if db_path is not None:
            save_extraction(
                doc_id=record.doc_id,
                path=record.path,
                extracted=record.extracted,
                checks=record.checks,
                db_path=db_path,
                raw_ocr_text=record.raw_ocr_text,
                model_name=model_name,
            )
        records.append(record)
    return records


def extract_scans_directory(
    *,
    model: BaseChatModel,
    scans_dir: Path = DEFAULT_SCANS_DIR,
    db_path: Path | None = DEFAULT_DB_PATH,
    model_name: str | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
    progress: bool = False,
) -> list[ExtractionRecord]:
    """Run direct-image extraction across all ``*.png`` files in ``scans_dir``."""
    png_files = sorted(scans_dir.glob("*.png"))
    if not png_files:
        raise FileNotFoundError(f"No scanned .png files found in {scans_dir}")

    records: list[ExtractionRecord] = []
    total_files = len(png_files)
    for idx, png_path in enumerate(png_files, start=1):
        doc_id = png_path.stem
        record = extract_from_image(
            doc_id=doc_id,
            image_path=png_path,
            model=model,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
        )
        if progress:
            status = f"ERROR ({record.error})" if record.error else f"ok (needs_review={record.checks.needs_review})"
            print(f"[image {idx}/{total_files}] {doc_id}: {status}", flush=True)
        if db_path is not None:
            save_extraction(
                doc_id=record.doc_id,
                path=record.path,
                extracted=record.extracted,
                checks=record.checks,
                db_path=db_path,
                raw_ocr_text=None,
                model_name=model_name,
            )
        records.append(record)
    return records
