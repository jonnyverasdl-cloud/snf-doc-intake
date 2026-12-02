"""Evaluate OCR-to-Gemini and direct-image-to-Gemini extraction against ground truth.

Only this module (and tests) reads ``data/ground_truth/*.json``.
Prints a side-by-side per-field accuracy table for both paths, compares deterministic
``needs_review`` checks against ground-truth anomalies, and lists every wrong value
beside the right one. Any document that failed extraction is never dropped and never
counted as correct; its fields are recorded as ``error``.
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel

from extract import (
    DEFAULT_MAX_RETRIES,
    DEFAULT_OCR_DIR,
    DEFAULT_RETRY_BASE_DELAY_SECONDS,
    DEFAULT_SCANS_DIR,
    ExtractionPath,
    ExtractionRecord,
    build_chat_model,
    extract_ocr_directory,
    extract_scans_directory,
    load_gemini_model_name,
)
from schemas import ClaimSummary, RemittanceAdvice
from store import DEFAULT_DB_PATH

DEFAULT_GROUND_TRUTH_DIR = Path("data/ground_truth")

FIELD_ORDER = [
    "document_type",
    "facility",
    "patient_name",
    "member_id",
    "payer",
    "service_start_date",
    "service_end_date",
    "reference_number",
    "document_date",
    "eft_trace_number",
    "total",
    "line_items_count",
    "line_item.revenue_code",
    "line_item.description",
    "line_item.units",
    "line_item.amount",
    "check.needs_review",
    "check.anomaly_codes",
]


@dataclass(frozen=True)
class FieldMismatch:
    path: ExtractionPath
    doc_id: str
    field_name: str
    extracted_value: Any
    ground_truth_value: Any


@dataclass
class FieldScore:
    correct: int = 0
    total: int = 0

    @property
    def accuracy_pct(self) -> float:
        if self.total == 0:
            return 0.0
        return (self.correct / self.total) * 100.0

    def format_cell(self) -> str:
        if self.total == 0:
            return "n/a"
        return f"{self.correct}/{self.total} ({self.accuracy_pct:.1f}%)"


@dataclass
class PathEvaluation:
    path: ExtractionPath
    scores: dict[str, FieldScore] = field(default_factory=lambda: {f: FieldScore() for f in FIELD_ORDER})
    mismatches: list[FieldMismatch] = field(default_factory=list)
    api_calls: int = 0
    failed_api_calls: int = 0
    errored_docs: dict[str, str] = field(default_factory=dict)
    gated_docs: dict[str, list[str]] = field(default_factory=dict)
    records_by_id: dict[str, ExtractionRecord] = field(default_factory=dict)

    def record_comparison(
        self,
        *,
        doc_id: str,
        field_name: str,
        got: Any,
        expected: Any,
        matched: bool,
    ) -> None:
        score = self.scores[field_name]
        score.total += 1
        if matched:
            score.correct += 1
        else:
            self.mismatches.append(
                FieldMismatch(
                    path=self.path,
                    doc_id=doc_id,
                    field_name=field_name,
                    extracted_value=got,
                    ground_truth_value=expected,
                )
            )

    @property
    def overall_extraction_score(self) -> FieldScore:
        """Aggregate score across all extracted document & line-item fields (excluding check.* rows)."""
        correct = sum(
            s.correct for name, s in self.scores.items() if not name.startswith("check.")
        )
        total = sum(
            s.total for name, s in self.scores.items() if not name.startswith("check.")
        )
        return FieldScore(correct=correct, total=total)


def load_ground_truth(ground_truth_dir: Path = DEFAULT_GROUND_TRUTH_DIR) -> dict[str, dict[str, Any]]:
    """Load all ``<doc_id>.json`` ground-truth files into a dict keyed by ``doc_id``."""
    gt_files = sorted(ground_truth_dir.glob("*.json"))
    if not gt_files:
        raise FileNotFoundError(f"No ground-truth .json files found in {ground_truth_dir}")
    gt_by_id: dict[str, dict[str, Any]] = {}
    for gt_path in gt_files:
        payload = json.loads(gt_path.read_text(encoding="utf-8"))
        gt_by_id[payload["doc_id"]] = payload
    return gt_by_id


def _str_equal(got: Any, expected: Any) -> bool:
    if not isinstance(got, str) or not isinstance(expected, str):
        return got == expected
    return got.strip() == expected.strip()


def _money_equal(got: Any, expected: Any) -> bool:
    try:
        return round(float(got), 2) == round(float(expected), 2)
    except (TypeError, ValueError):
        return False


def _extract_reference_fields(record: ExtractionRecord) -> tuple[str | None, str | None, str | None]:
    doc = record.extracted
    if isinstance(doc, ClaimSummary):
        return doc.claim_number, doc.statement_date, None
    if isinstance(doc, RemittanceAdvice):
        return doc.remittance_number, doc.payment_date, doc.eft_trace_number
    raise TypeError(f"Unsupported extracted document type: {type(doc).__name__}")


def _gt_reference_fields(gt: dict[str, Any]) -> tuple[str, str, str | None]:
    if gt["document_type"] == "claim_summary":
        return gt["claim_number"], gt["statement_date"], None
    return gt["remittance_number"], gt["payment_date"], gt.get("eft_trace_number")


def _record_non_extracted_document(
    ev: PathEvaluation,
    *,
    doc_id: str,
    gt: dict[str, Any],
    marker: str,
    record: ExtractionRecord | None = None,
) -> None:
    """Record every expected field of an errored or gated document (never dropped, never correct)."""
    for fname in (
        "document_type",
        "facility",
        "patient_name",
        "member_id",
        "payer",
        "service_start_date",
        "service_end_date",
    ):
        ev.record_comparison(
            doc_id=doc_id,
            field_name=fname,
            got=marker,
            expected=gt[fname],
            matched=False,
        )

    exp_ref, exp_doc_date, exp_eft = _gt_reference_fields(gt)
    ev.record_comparison(
        doc_id=doc_id,
        field_name="reference_number",
        got=marker,
        expected=exp_ref,
        matched=False,
    )
    ev.record_comparison(
        doc_id=doc_id,
        field_name="document_date",
        got=marker,
        expected=exp_doc_date,
        matched=False,
    )
    if exp_eft is not None:
        ev.record_comparison(
            doc_id=doc_id,
            field_name="eft_trace_number",
            got=marker,
            expected=exp_eft,
            matched=False,
        )

    ev.record_comparison(
        doc_id=doc_id,
        field_name="total",
        got=marker,
        expected=gt["total"],
        matched=False,
    )

    exp_items = gt["line_items"]
    ev.record_comparison(
        doc_id=doc_id,
        field_name="line_items_count",
        got=marker,
        expected=len(exp_items),
        matched=False,
    )
    for idx, exp_item in enumerate(exp_items):
        ev.record_comparison(
            doc_id=doc_id,
            field_name="line_item.revenue_code",
            got=marker,
            expected=f"[{idx}] {exp_item['revenue_code']}",
            matched=False,
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="line_item.description",
            got=marker,
            expected=f"[{idx}] {exp_item['description']}",
            matched=False,
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="line_item.units",
            got=marker,
            expected=f"[{idx}] {exp_item['units']}",
            matched=False,
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="line_item.amount",
            got=marker,
            expected=f"[{idx}] {exp_item['amount']}",
            matched=False,
        )

    gt_anomalies = sorted(gt.get("anomalies", []))
    if record is not None and record.gated:
        got_codes = sorted(record.checks.codes)
        ev.record_comparison(
            doc_id=doc_id,
            field_name="check.needs_review",
            got=record.checks.needs_review,
            expected=bool(gt_anomalies),
            matched=record.checks.needs_review == bool(gt_anomalies),
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="check.anomaly_codes",
            got=got_codes,
            expected=gt_anomalies,
            matched=set(got_codes) == set(gt_anomalies),
        )
    else:
        ev.record_comparison(
            doc_id=doc_id,
            field_name="check.needs_review",
            got=marker,
            expected=bool(gt_anomalies),
            matched=False,
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="check.anomaly_codes",
            got=marker,
            expected=gt_anomalies,
            matched=False,
        )


def evaluate_path(
    records: list[ExtractionRecord],
    ground_truth: dict[str, dict[str, Any]],
    *,
    path: ExtractionPath,
) -> PathEvaluation:
    """Compare all extracted fields and deterministic check flags against ground truth."""
    ev = PathEvaluation(path=path)
    ev.api_calls = sum(r.api_calls for r in records)
    ev.failed_api_calls = sum(r.failed_api_calls for r in records)
    ev.records_by_id = {r.doc_id: r for r in records}

    for doc_id in sorted(ground_truth.keys()):
        gt = ground_truth[doc_id]
        record = ev.records_by_id.get(doc_id)
        if record is None:
            ev.errored_docs[doc_id] = f"Missing {path} extraction record"
            _record_non_extracted_document(ev, doc_id=doc_id, gt=gt, marker="error")
            continue

        if record.gated:
            ev.gated_docs[doc_id] = list(record.gate_reasons)
            _record_non_extracted_document(
                ev,
                doc_id=doc_id,
                gt=gt,
                marker="scan_not_readable",
                record=record,
            )
            continue

        if record.extracted is None or record.error is not None:
            ev.errored_docs[doc_id] = record.error or "Unknown extraction error"
            _record_non_extracted_document(ev, doc_id=doc_id, gt=gt, marker="error")
            continue

        doc = record.extracted

        # Core string fields
        for fname in (
            "document_type",
            "facility",
            "patient_name",
            "member_id",
            "payer",
            "service_start_date",
            "service_end_date",
        ):
            got = getattr(doc, fname)
            exp = gt[fname]
            ev.record_comparison(
                doc_id=doc_id,
                field_name=fname,
                got=got,
                expected=exp,
                matched=_str_equal(got, exp),
            )

        # Document-kind-specific metadata fields
        got_ref, got_doc_date, got_eft = _extract_reference_fields(record)
        exp_ref, exp_doc_date, exp_eft = _gt_reference_fields(gt)

        ev.record_comparison(
            doc_id=doc_id,
            field_name="reference_number",
            got=got_ref,
            expected=exp_ref,
            matched=_str_equal(got_ref, exp_ref),
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="document_date",
            got=got_doc_date,
            expected=exp_doc_date,
            matched=_str_equal(got_doc_date, exp_doc_date),
        )
        if exp_eft is not None:
            ev.record_comparison(
                doc_id=doc_id,
                field_name="eft_trace_number",
                got=got_eft,
                expected=exp_eft,
                matched=_str_equal(got_eft, exp_eft),
            )

        # Total amount
        ev.record_comparison(
            doc_id=doc_id,
            field_name="total",
            got=doc.total,
            expected=gt["total"],
            matched=_money_equal(doc.total, gt["total"]),
        )

        # Line items (compared in document order; missing or extra items count as mismatches)
        got_items = doc.line_items
        exp_items = gt["line_items"]
        ev.record_comparison(
            doc_id=doc_id,
            field_name="line_items_count",
            got=len(got_items),
            expected=len(exp_items),
            matched=len(got_items) == len(exp_items),
        )

        max_lines = max(len(got_items), len(exp_items))
        for idx in range(max_lines):
            got_item = got_items[idx] if idx < len(got_items) else None
            exp_item = exp_items[idx] if idx < len(exp_items) else None

            got_rev = got_item.revenue_code if got_item else None
            exp_rev = exp_item["revenue_code"] if exp_item else None
            ev.record_comparison(
                doc_id=doc_id,
                field_name="line_item.revenue_code",
                got=f"[{idx}] {got_rev}",
                expected=f"[{idx}] {exp_rev}",
                matched=got_item is not None and exp_item is not None and _str_equal(got_rev, exp_rev),
            )

            got_desc = got_item.description if got_item else None
            exp_desc = exp_item["description"] if exp_item else None
            ev.record_comparison(
                doc_id=doc_id,
                field_name="line_item.description",
                got=f"[{idx}] {got_desc}",
                expected=f"[{idx}] {exp_desc}",
                matched=got_item is not None and exp_item is not None and _str_equal(got_desc, exp_desc),
            )

            got_units = got_item.units if got_item else None
            exp_units = exp_item["units"] if exp_item else None
            ev.record_comparison(
                doc_id=doc_id,
                field_name="line_item.units",
                got=f"[{idx}] {got_units}",
                expected=f"[{idx}] {exp_units}",
                matched=got_item is not None and exp_item is not None and got_units == exp_units,
            )

            got_amt = got_item.amount if got_item else None
            exp_amt = exp_item["amount"] if exp_item else None
            ev.record_comparison(
                doc_id=doc_id,
                field_name="line_item.amount",
                got=f"[{idx}] {got_amt}",
                expected=f"[{idx}] {exp_amt}",
                matched=got_item is not None and exp_item is not None and _money_equal(got_amt, exp_amt),
            )

        # Deterministic check comparison vs. ground-truth anomalies
        gt_anomalies = sorted(gt.get("anomalies", []))
        got_codes = sorted(record.checks.codes)
        ev.record_comparison(
            doc_id=doc_id,
            field_name="check.needs_review",
            got=record.checks.needs_review,
            expected=bool(gt_anomalies),
            matched=record.checks.needs_review == bool(gt_anomalies),
        )
        ev.record_comparison(
            doc_id=doc_id,
            field_name="check.anomaly_codes",
            got=got_codes,
            expected=gt_anomalies,
            matched=set(got_codes) == set(gt_anomalies),
        )

    return ev


def _md_escape(value: Any) -> str:
    text = str(value).replace("|", "\\|").replace("\n", " ")
    return f"`{text}`"


def _format_check_cell(record: ExtractionRecord | None) -> str:
    if record is None:
        return "error"
    if record.gated:
        return "True (scan_not_readable)"
    if record.extracted is None or record.error is not None:
        return "error"
    if record.checks.codes:
        return f"{record.checks.needs_review} ({', '.join(record.checks.codes)})"
    return f"{record.checks.needs_review}"


def format_evaluation_report(
    *,
    ocr_eval: PathEvaluation,
    image_eval: PathEvaluation,
    ground_truth: dict[str, dict[str, Any]],
    model_name: str,
    run_date: str | None = None,
    title: str = "Extraction Evaluation Baseline (M2)",
) -> str:
    """Format the side-by-side evaluation table, check comparison, and mismatch listing."""
    effective_date = run_date or date.today().isoformat()
    total_api_calls = ocr_eval.api_calls + image_eval.api_calls
    total_failed_calls = ocr_eval.failed_api_calls + image_eval.failed_api_calls
    doc_count = len(ground_truth)

    lines: list[str] = [
        f"# {title}",
        "",
        f"- **Date:** {effective_date}",
        f"- **Model (`GEMINI_MODEL`):** `{model_name}`",
        f"- **Documents evaluated:** {doc_count}",
        f"- **API calls:** {total_api_calls} total ({ocr_eval.api_calls} OCR path + {image_eval.api_calls} direct-image path; 2 calls per non-gated document per path: classify + extract)",
        f"- **OCR readability gate:** stopped {len(ocr_eval.gated_docs)}/{doc_count} documents before calling the model (0 API calls for gated docs)",
        f"- **Failed API calls:** {total_failed_calls} ({ocr_eval.failed_api_calls} OCR path + {image_eval.failed_api_calls} direct-image path); errored documents: {len(ocr_eval.errored_docs)} OCR, {len(image_eval.errored_docs)} image",
        "- **Sampling note:** This is a single run with the model's default temperature, so these numbers represent one sample.",
        "",
        "## Accuracy per field (side by side)",
        "",
        "| Field | OCR -> Gemini | Image -> Gemini |",
        "| --- | --- | --- |",
    ]

    for fname in FIELD_ORDER:
        lines.append(
            f"| `{fname}` | {ocr_eval.scores[fname].format_cell()} | {image_eval.scores[fname].format_cell()} |"
        )

    lines.append(
        f"| **Overall (extracted fields)** | **{ocr_eval.overall_extraction_score.format_cell()}** | **{image_eval.overall_extraction_score.format_cell()}** |"
    )

    # Deterministic checks vs ground-truth anomalies table
    lines.extend(
        [
            "",
            "## Deterministic checks vs. ground-truth anomalies",
            "",
            "| Doc ID | Ground Truth Anomalies | OCR Path (`needs_review` / codes) | Image Path (`needs_review` / codes) |",
            "| --- | --- | --- | --- |",
        ]
    )

    any_flagged = False
    for doc_id in sorted(ground_truth.keys()):
        gt_anom = ground_truth[doc_id].get("anomalies", [])
        ocr_rec = ocr_eval.records_by_id.get(doc_id)
        img_rec = image_eval.records_by_id.get(doc_id)
        ocr_flagged = ocr_rec is None or ocr_rec.error is not None or ocr_rec.checks.needs_review
        img_flagged = img_rec is None or img_rec.error is not None or img_rec.checks.needs_review
        if gt_anom or ocr_flagged or img_flagged:
            any_flagged = True
            gt_str = ", ".join(gt_anom) if gt_anom else "none"
            lines.append(
                f"| `{doc_id}` | `{gt_str}` | `{_format_check_cell(ocr_rec)}` | `{_format_check_cell(img_rec)}` |"
            )

    if not any_flagged:
        lines.append("| — | none | none | none |")

    # OCR readability gate summary (if any)
    if ocr_eval.gated_docs:
        lines.extend(
            [
                "",
                "## OCR readability gate stops",
                "",
                "| Doc ID | Reason | Missing anchors |",
                "| --- | --- | --- |",
            ]
        )
        for doc_id, reasons in sorted(ocr_eval.gated_docs.items()):
            lines.append(f"| `{doc_id}` | `scan not readable` | {_md_escape(', '.join(reasons))} |")

    # Errored documents summary (if any)
    if ocr_eval.errored_docs or image_eval.errored_docs:
        lines.extend(
            [
                "",
                "## Extraction errors",
                "",
                "| Path | Doc ID | Error |",
                "| --- | --- | --- |",
            ]
        )
        for doc_id, err in sorted(ocr_eval.errored_docs.items()):
            lines.append(f"| `ocr` | `{doc_id}` | {_md_escape(err)} |")
        for doc_id, err in sorted(image_eval.errored_docs.items()):
            lines.append(f"| `image` | `{doc_id}` | {_md_escape(err)} |")

    # Every wrong value beside the right one
    all_mismatches = ocr_eval.mismatches + image_eval.mismatches
    lines.extend(["", "## Wrong values beside ground truth", ""])
    if not all_mismatches:
        lines.append("No mismatches in either path.")
    else:
        lines.extend(
            [
                "| Path | Doc ID | Field | Extracted (Wrong) | Ground Truth (Right) |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for m in all_mismatches:
            lines.append(
                f"| `{m.path}` | `{m.doc_id}` | `{m.field_name}` | "
                f"{_md_escape(m.extracted_value)} | {_md_escape(m.ground_truth_value)} |"
            )

    return "\n".join(lines) + "\n"


def run_evaluation(
    *,
    model: BaseChatModel,
    model_name: str,
    ocr_dir: Path = DEFAULT_OCR_DIR,
    scans_dir: Path = DEFAULT_SCANS_DIR,
    ground_truth_dir: Path = DEFAULT_GROUND_TRUTH_DIR,
    db_path: Path | None = DEFAULT_DB_PATH,
    run_date: str | None = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    retry_base_delay: float = DEFAULT_RETRY_BASE_DELAY_SECONDS,
    progress: bool = False,
    title: str = "Extraction Evaluation Baseline (M2)",
) -> tuple[PathEvaluation, PathEvaluation, str]:
    """Execute both extraction paths, compare with ground truth, and return the report."""
    ground_truth = load_ground_truth(ground_truth_dir)
    ocr_records = extract_ocr_directory(
        model=model,
        ocr_dir=ocr_dir,
        db_path=db_path,
        model_name=model_name,
        max_retries=max_retries,
        retry_base_delay=retry_base_delay,
        progress=progress,
    )
    image_records = extract_scans_directory(
        model=model,
        scans_dir=scans_dir,
        db_path=db_path,
        model_name=model_name,
        max_retries=max_retries,
        retry_base_delay=retry_base_delay,
        progress=progress,
    )

    ocr_eval = evaluate_path(ocr_records, ground_truth, path="ocr")
    image_eval = evaluate_path(image_records, ground_truth, path="image")
    report = format_evaluation_report(
        ocr_eval=ocr_eval,
        image_eval=image_eval,
        ground_truth=ground_truth,
        model_name=model_name,
        run_date=run_date,
        title=title,
    )
    return ocr_eval, image_eval, report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run OCR and direct-image extraction and print side-by-side accuracy vs. ground truth."
    )
    parser.add_argument("--ocr-dir", type=Path, default=DEFAULT_OCR_DIR)
    parser.add_argument("--scans-dir", type=Path, default=DEFAULT_SCANS_DIR)
    parser.add_argument("--ground-truth-dir", type=Path, default=DEFAULT_GROUND_TRUTH_DIR)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument(
        "--title",
        type=str,
        default="Extraction Evaluation Baseline (M2)",
        help="Markdown heading for the evaluation report.",
    )
    parser.add_argument(
        "--save-report",
        type=Path,
        default=None,
        help="Optional path to save the Markdown report (e.g., docs/EVAL_BASELINE.md).",
    )
    args = parser.parse_args()

    model_name = load_gemini_model_name()
    model = build_chat_model(model_name=model_name)

    _, _, report = run_evaluation(
        model=model,
        model_name=model_name,
        ocr_dir=args.ocr_dir,
        scans_dir=args.scans_dir,
        ground_truth_dir=args.ground_truth_dir,
        db_path=args.db_path,
        progress=True,
        title=args.title,
    )
    print(report)
    if args.save_report is not None:
        args.save_report.parent.mkdir(parents=True, exist_ok=True)
        args.save_report.write_text(report, encoding="utf-8")
        print(f"Saved report to {args.save_report}")


if __name__ == "__main__":
    main()
