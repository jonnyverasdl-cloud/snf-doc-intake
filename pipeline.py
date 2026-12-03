"""LangGraph intake pipeline for SNF billing documents (M5).

Each graph node is a thin wrapper around the existing modules (``ocr``, ``extract``,
``checks``, ``store``) — never duplicating their logic. Documents with any review
flag (critical or minor) pause at ``human_review`` via LangGraph ``interrupt()``,
persisted in SQLite via ``SqliteSaver``, and resume with ``Command(resume=...)``.

CLI examples:
    python pipeline.py --doc CLM-001 --from-store
    python pipeline.py --all --from-store
    python pipeline.py --doc CLM-001 --live
    python pipeline.py --all --from-store --db-path data/intake_hard.db --scans-dir data/scans_hard --ocr-dir data/ocr_hard
"""

from __future__ import annotations

import argparse
import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, TypedDict

from langchain_core.language_models.chat_models import BaseChatModel
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

import checks
import extract
import ocr
import schemas
import store

DEFAULT_DB_PATH = store.DEFAULT_DB_PATH
DEFAULT_SCANS_DIR = extract.DEFAULT_SCANS_DIR
DEFAULT_OCR_DIR = extract.DEFAULT_OCR_DIR


class IntakeState(TypedDict, total=False):
    """Typed, JSON-serializable state for one document intake run."""

    doc_id: str
    from_store: bool
    scan_path: str | None
    ocr_text: str | None
    ocr_gated: bool
    gate_reasons: list[str]
    ocr_extraction: dict[str, Any] | None
    image_extraction: dict[str, Any] | None
    ocr_error: str | None
    image_error: str | None
    ocr_checks: dict[str, Any]
    image_checks: dict[str, Any]
    cross_path_disagreements: list[dict[str, Any]]
    review_reasons: list[dict[str, Any]]
    review_decision: dict[str, Any] | None
    final_status: str
    api_calls: int
    failed_api_calls: int
    model_name: str | None


@dataclass(frozen=True)
class PausedDocument:
    """Summary of one document paused at ``human_review`` in the SQLite checkpointer."""

    doc_id: str
    thread_id: str
    payload: dict[str, Any]
    created_at: str | None

    @property
    def critical_count(self) -> int:
        return int(self.payload.get("critical_count", 0))

    @property
    def minor_count(self) -> int:
        return int(self.payload.get("minor_count", 0))

    @property
    def highest_severity(self) -> str:
        return str(self.payload.get("highest_severity", "minor"))


@dataclass(frozen=True)
class RunOutcome:
    """Result returned by ``run_document`` or ``resume_document``."""

    doc_id: str
    status: Literal["completed", "paused", "approved", "corrected", "rejected"]
    already_finished: bool
    api_calls: int
    failed_api_calls: int
    interrupt_payload: dict[str, Any] | None
    state: dict[str, Any]


def _model_from_dict(data: dict[str, Any]) -> schemas.ExtractedDocument:
    doc_type = data.get("document_type")
    if doc_type == "claim_summary":
        return schemas.ClaimSummary.model_validate(data)
    if doc_type == "remittance_advice":
        return schemas.RemittanceAdvice.model_validate(data)
    raise ValueError(f"Unsupported document_type in stored extraction: {doc_type!r}")


def _failure_to_dict(failure: checks.CheckFailure, *, path: str) -> dict[str, Any]:
    return {
        "code": failure.code,
        "reason": failure.reason,
        "severity": failure.severity or checks.severity_for_reason(failure.code, failure.reason, failure.field),
        "field": failure.field,
        "path": path,
    }


def _collect_sorted_reasons(state: IntakeState) -> list[dict[str, Any]]:
    """Combine single-path and cross-path failures, ordered critical first then minor."""
    combined: list[dict[str, Any]] = []
    for item in state.get("ocr_checks", {}).get("failures", []):
        combined.append(dict(item))
    for item in state.get("image_checks", {}).get("failures", []):
        combined.append(dict(item))
    for item in state.get("cross_path_disagreements", []):
        combined.append(dict(item))
    combined.sort(key=lambda r: (0 if r["severity"] == "critical" else 1, r["path"], r["code"], r["reason"]))
    return combined


def _has_any_flags(state: IntakeState) -> bool:
    if state.get("ocr_checks", {}).get("needs_review"):
        return True
    if state.get("image_checks", {}).get("needs_review"):
        return True
    if state.get("cross_path_disagreements"):
        return True
    return False


def build_intake_graph(
    *,
    db_path: Path = DEFAULT_DB_PATH,
    scans_dir: Path = DEFAULT_SCANS_DIR,
    ocr_dir: Path = DEFAULT_OCR_DIR,
    model: BaseChatModel | None = None,
    model_name: str | None = None,
    checkpointer: Any = None,
) -> Any:
    """Build and compile the LangGraph ``StateGraph`` for one-document SNF intake."""

    def load_document(state: IntakeState) -> dict[str, Any]:
        doc_id = state["doc_id"]
        scan_file = scans_dir / f"{doc_id}.png"
        scan_path = state.get("scan_path") or (str(scan_file) if scan_file.is_file() else str(scan_file))

        if state.get("from_store"):
            rows = [r for r in store.fetch_extractions(db_path=db_path) if r["doc_id"] == doc_id]
            by_path = {r["path"]: r for r in rows}
            if not by_path:
                raise FileNotFoundError(
                    f"No stored extractions found for '{doc_id}' in {db_path}."
                )

            ocr_row = by_path.get("ocr")
            img_row = by_path.get("image")

            ocr_gated = False
            ocr_error: str | None = None
            ocr_extraction: dict[str, Any] | None = None
            ocr_text: str | None = None
            gate_reasons: list[str] = []

            if ocr_row is not None:
                ocr_text = ocr_row.get("raw_ocr_text")
                codes = set(ocr_row.get("check_codes", []))
                if ocr_row["document_type"] == "unreadable" or "scan_not_readable" in codes:
                    ocr_gated = True
                    if ocr_text:
                        _, gate_reasons = extract.check_ocr_readability(ocr_text)
                elif ocr_row["document_type"] == "error" or "extraction_error" in codes:
                    reasons = ocr_row.get("review_reasons") or ["Unknown OCR extraction error"]
                    ocr_error = reasons[0]
                elif ocr_row.get("extracted"):
                    ocr_extraction = ocr_row["extracted"]

            img_error: str | None = None
            img_extraction: dict[str, Any] | None = None
            if img_row is not None:
                codes = set(img_row.get("check_codes", []))
                if img_row["document_type"] == "error" or "extraction_error" in codes:
                    reasons = img_row.get("review_reasons") or ["Unknown image extraction error"]
                    img_error = reasons[0]
                elif img_row.get("extracted"):
                    img_extraction = img_row["extracted"]

            return {
                "scan_path": scan_path,
                "ocr_text": ocr_text,
                "ocr_gated": ocr_gated,
                "gate_reasons": gate_reasons,
                "ocr_extraction": ocr_extraction,
                "image_extraction": img_extraction,
                "ocr_error": ocr_error,
                "image_error": img_error,
                "api_calls": 0,
                "failed_api_calls": 0,
                "model_name": model_name or (ocr_row or img_row or {}).get("model_name"),
            }

        return {
            "scan_path": scan_path,
            "ocr_gated": False,
            "gate_reasons": [],
            "ocr_extraction": None,
            "image_extraction": None,
            "ocr_error": None,
            "image_error": None,
            "api_calls": 0,
            "failed_api_calls": 0,
            "model_name": model_name,
        }

    def run_ocr(state: IntakeState) -> dict[str, Any]:
        if state.get("ocr_text") is not None:
            return {"ocr_text": state["ocr_text"]}
        scan_path = Path(state["scan_path"] or (scans_dir / f"{state['doc_id']}.png"))
        raw_text = ocr.ocr_image(scan_path)
        return {"ocr_text": raw_text}

    def readability_gate(state: IntakeState) -> dict[str, Any]:
        is_readable, missing_anchors = extract.check_ocr_readability(state.get("ocr_text") or "")
        return {
            "ocr_gated": not is_readable,
            "gate_reasons": missing_anchors,
        }

    def extract_ocr(state: IntakeState) -> dict[str, Any]:
        if model is None:
            raise RuntimeError("A chat model is required for live/model extraction.")
        rec = extract.extract_from_ocr_text(
            doc_id=state["doc_id"],
            ocr_text=state.get("ocr_text") or "",
            model=model,
        )
        return {
            "ocr_gated": rec.gated,
            "gate_reasons": list(rec.gate_reasons),
            "ocr_extraction": rec.extracted.model_dump() if rec.extracted is not None else None,
            "ocr_error": rec.error,
            "api_calls": state.get("api_calls", 0) + rec.api_calls,
            "failed_api_calls": state.get("failed_api_calls", 0) + rec.failed_api_calls,
        }

    def extract_image(state: IntakeState) -> dict[str, Any]:
        if model is None:
            raise RuntimeError("A chat model is required for live/model extraction.")
        scan_path = Path(state["scan_path"] or (scans_dir / f"{state['doc_id']}.png"))
        rec = extract.extract_from_image(
            doc_id=state["doc_id"],
            image_path=scan_path,
            model=model,
        )
        return {
            "image_extraction": rec.extracted.model_dump() if rec.extracted is not None else None,
            "image_error": rec.error,
            "api_calls": state.get("api_calls", 0) + rec.api_calls,
            "failed_api_calls": state.get("failed_api_calls", 0) + rec.failed_api_calls,
        }

    def run_doc_checks(state: IntakeState) -> dict[str, Any]:
        ocr_failures: list[dict[str, Any]] = []
        if state.get("ocr_gated"):
            ocr_failures.append(
                _failure_to_dict(
                    checks.CheckFailure(code="scan_not_readable", reason="scan not readable"),
                    path="ocr",
                )
            )
        elif state.get("ocr_error"):
            err = state["ocr_error"]
            reason = err if err.startswith("Extraction failed:") else f"Extraction failed: {err}"
            ocr_failures.append(
                _failure_to_dict(
                    checks.CheckFailure(code="extraction_error", reason=reason),
                    path="ocr",
                )
            )
        elif state.get("ocr_extraction") is not None:
            ocr_doc = _model_from_dict(state["ocr_extraction"])
            ocr_res = checks.run_checks(ocr_doc)
            ocr_failures = [_failure_to_dict(f, path="ocr") for f in ocr_res.failures]

        img_failures: list[dict[str, Any]] = []
        if state.get("image_error"):
            err = state["image_error"]
            reason = err if err.startswith("Extraction failed:") else f"Extraction failed: {err}"
            img_failures.append(
                _failure_to_dict(
                    checks.CheckFailure(code="extraction_error", reason=reason),
                    path="image",
                )
            )
        elif state.get("image_extraction") is not None:
            img_doc = _model_from_dict(state["image_extraction"])
            img_res = checks.run_checks(img_doc)
            img_failures = [_failure_to_dict(f, path="image") for f in img_res.failures]

        return {
            "ocr_checks": {"needs_review": bool(ocr_failures), "failures": ocr_failures},
            "image_checks": {"needs_review": bool(img_failures), "failures": img_failures},
            "cross_path_disagreements": [],
        }

    def cross_path_check(state: IntakeState) -> dict[str, Any]:
        ocr_ext = state.get("ocr_extraction")
        img_ext = state.get("image_extraction")
        if not ocr_ext or not img_ext:
            return {"cross_path_disagreements": []}
        failures = checks.compare_cross_path(ocr_ext, img_ext)
        return {
            "cross_path_disagreements": [
                _failure_to_dict(f, path="cross_path") for f in failures
            ]
        }

    def human_review(state: IntakeState) -> dict[str, Any]:
        reasons = _collect_sorted_reasons(state)
        critical_count = sum(1 for r in reasons if r["severity"] == "critical")
        minor_count = sum(1 for r in reasons if r["severity"] == "minor")
        img_ext = state.get("image_extraction")
        ocr_ext = state.get("ocr_extraction")
        doc_type = (
            (img_ext or {}).get("document_type")
            or (ocr_ext or {}).get("document_type")
            or ("unreadable" if state.get("ocr_gated") else "unknown")
        )
        payload = {
            "doc_id": state["doc_id"],
            "document_type": doc_type,
            "scan_path": state.get("scan_path"),
            "ocr_gated": bool(state.get("ocr_gated")),
            "ocr_extraction": ocr_ext,
            "image_extraction": img_ext,
            "reasons": reasons,
            "critical_count": critical_count,
            "minor_count": minor_count,
            "highest_severity": "critical" if critical_count > 0 else "minor",
        }
        decision_input = interrupt(payload)
        if not isinstance(decision_input, dict):
            raise ValueError("Review resume payload must be a dict with decision, note, reviewer.")
        validated = store.validate_review_decision(
            decision=str(decision_input.get("decision", "")),
            corrected=decision_input.get("corrected"),
            note=str(decision_input.get("note", "")),
            reviewer=str(decision_input.get("reviewer", "reviewer")),
        )
        return {
            "review_reasons": reasons,
            "review_decision": validated,
        }

    def persist(state: IntakeState) -> dict[str, Any]:
        doc_id = state["doc_id"]
        cross_failures = [
            checks.CheckFailure(
                code=item["code"],
                reason=item["reason"],
                field=item.get("field"),
                severity=item.get("severity"),
            )
            for item in state.get("cross_path_disagreements", [])
        ]

        # Only write raw extractions when this run performed extraction (never overwrite raw
        # extractions in --from-store mode or when persisting a human review).
        if not state.get("from_store"):
            ocr_ext_dict = state.get("ocr_extraction")
            ocr_doc = _model_from_dict(ocr_ext_dict) if ocr_ext_dict is not None else None
            ocr_base = [
                checks.CheckFailure(
                    code=item["code"],
                    reason=item["reason"],
                    field=item.get("field"),
                    severity=item.get("severity"),
                )
                for item in state.get("ocr_checks", {}).get("failures", [])
            ]
            ocr_all = ocr_base + (cross_failures if ocr_doc is not None else [])
            store.save_extraction(
                doc_id=doc_id,
                path="ocr",
                extracted=ocr_doc,
                checks=checks.CheckResult(needs_review=bool(ocr_all), failures=ocr_all),
                db_path=db_path,
                raw_ocr_text=state.get("ocr_text"),
                model_name=state.get("model_name"),
            )

            img_ext_dict = state.get("image_extraction")
            img_doc = _model_from_dict(img_ext_dict) if img_ext_dict is not None else None
            img_base = [
                checks.CheckFailure(
                    code=item["code"],
                    reason=item["reason"],
                    field=item.get("field"),
                    severity=item.get("severity"),
                )
                for item in state.get("image_checks", {}).get("failures", [])
            ]
            img_all = img_base + (cross_failures if img_doc is not None else [])
            store.save_extraction(
                doc_id=doc_id,
                path="image",
                extracted=img_doc,
                checks=checks.CheckResult(needs_review=bool(img_all), failures=img_all),
                db_path=db_path,
                raw_ocr_text=None,
                model_name=state.get("model_name"),
            )

        decision = state.get("review_decision")
        if decision is not None:
            store.save_review(
                doc_id=doc_id,
                decision=decision["decision"],
                corrected=decision.get("corrected"),
                note=decision.get("note", ""),
                reviewer=decision.get("reviewer", "reviewer"),
                db_path=db_path,
            )
            status_map = {
                "approve": "approved",
                "correct": "corrected",
                "reject": "rejected",
            }
            return {"final_status": status_map[decision["decision"]]}

        return {"final_status": "completed"}

    # Conditional routers
    def route_after_load(state: IntakeState) -> Literal["run_doc_checks", "run_ocr"]:
        return "run_doc_checks" if state.get("from_store") else "run_ocr"

    def route_after_gate(state: IntakeState) -> Literal["extract_ocr", "extract_image"]:
        return "extract_image" if state.get("ocr_gated") else "extract_ocr"

    def route_after_doc_checks(
        state: IntakeState,
    ) -> Literal["cross_path_check", "human_review", "persist"]:
        if state.get("ocr_extraction") is not None and state.get("image_extraction") is not None:
            return "cross_path_check"
        return "human_review" if _has_any_flags(state) else "persist"

    def route_after_cross_path(state: IntakeState) -> Literal["human_review", "persist"]:
        return "human_review" if _has_any_flags(state) else "persist"

    builder = StateGraph(IntakeState)
    builder.add_node("load_document", load_document)
    builder.add_node("run_ocr", run_ocr)
    builder.add_node("readability_gate", readability_gate)
    builder.add_node("extract_ocr", extract_ocr)
    builder.add_node("extract_image", extract_image)
    builder.add_node("run_doc_checks", run_doc_checks)
    builder.add_node("cross_path_check", cross_path_check)
    builder.add_node("human_review", human_review)
    builder.add_node("persist", persist)

    builder.add_edge(START, "load_document")
    builder.add_conditional_edges(
        "load_document",
        route_after_load,
        {"run_doc_checks": "run_doc_checks", "run_ocr": "run_ocr"},
    )
    builder.add_edge("run_ocr", "readability_gate")
    builder.add_conditional_edges(
        "readability_gate",
        route_after_gate,
        {"extract_ocr": "extract_ocr", "extract_image": "extract_image"},
    )
    builder.add_edge("extract_ocr", "extract_image")
    builder.add_edge("extract_image", "run_doc_checks")
    builder.add_conditional_edges(
        "run_doc_checks",
        route_after_doc_checks,
        {
            "cross_path_check": "cross_path_check",
            "human_review": "human_review",
            "persist": "persist",
        },
    )
    builder.add_conditional_edges(
        "cross_path_check",
        route_after_cross_path,
        {"human_review": "human_review", "persist": "persist"},
    )
    builder.add_edge("human_review", "persist")
    builder.add_edge("persist", END)

    return builder.compile(checkpointer=checkpointer)


def export_mermaid_diagram() -> str:
    """Return the exact Mermaid diagram of the compiled intake graph."""
    graph = build_intake_graph()
    return graph.get_graph().draw_mermaid()


def run_document(
    doc_id: str,
    *,
    db_path: Path = DEFAULT_DB_PATH,
    scans_dir: Path = DEFAULT_SCANS_DIR,
    ocr_dir: Path = DEFAULT_OCR_DIR,
    from_store: bool = True,
    model: BaseChatModel | None = None,
    model_name: str | None = None,
    thread_id: str | None = None,
) -> RunOutcome:
    """Run one document through the persistent SQLite-checkpointed intake graph.

    - One thread per document run (``thread_id`` defaults to ``doc_id``).
    - If the thread already finished, returns its existing outcome without re-persisting
      duplicate rows or spending API calls.
    - If the thread is already paused at ``human_review``, returns its paused payload.
    """
    store.init_db(db_path)
    tid = thread_id or doc_id
    config = {"configurable": {"thread_id": tid}}

    with SqliteSaver.from_conn_string(str(db_path)) as checkpointer:
        graph = build_intake_graph(
            db_path=db_path,
            scans_dir=scans_dir,
            ocr_dir=ocr_dir,
            model=model,
            model_name=model_name,
            checkpointer=checkpointer,
        )
        existing = graph.get_state(config)
        if existing.values:
            if existing.interrupts:
                return RunOutcome(
                    doc_id=doc_id,
                    status="paused",
                    already_finished=False,
                    api_calls=0,
                    failed_api_calls=0,
                    interrupt_payload=existing.interrupts[0].value,
                    state=dict(existing.values),
                )
            if not existing.next and existing.values.get("final_status"):
                return RunOutcome(
                    doc_id=doc_id,
                    status=existing.values["final_status"],
                    already_finished=True,
                    api_calls=0,
                    failed_api_calls=0,
                    interrupt_payload=None,
                    state=dict(existing.values),
                )

        initial: IntakeState = {
            "doc_id": doc_id,
            "from_store": from_store,
        }
        result = graph.invoke(initial, config)
        snap = graph.get_state(config)
        if snap.interrupts:
            return RunOutcome(
                doc_id=doc_id,
                status="paused",
                already_finished=False,
                api_calls=int(snap.values.get("api_calls", 0)),
                failed_api_calls=int(snap.values.get("failed_api_calls", 0)),
                interrupt_payload=snap.interrupts[0].value,
                state=dict(snap.values),
            )
        final_status = result.get("final_status", "completed")
        return RunOutcome(
            doc_id=doc_id,
            status=final_status,
            already_finished=False,
            api_calls=int(result.get("api_calls", 0)),
            failed_api_calls=int(result.get("failed_api_calls", 0)),
            interrupt_payload=None,
            state=dict(result),
        )


def resume_document(
    doc_id: str,
    *,
    decision: str,
    corrected: dict[str, Any] | None = None,
    note: str = "",
    reviewer: str = "reviewer",
    db_path: Path = DEFAULT_DB_PATH,
    scans_dir: Path = DEFAULT_SCANS_DIR,
    ocr_dir: Path = DEFAULT_OCR_DIR,
    thread_id: str | None = None,
) -> RunOutcome:
    """Resume a paused document thread with a validated human decision via ``Command(resume=...)``."""
    validated = store.validate_review_decision(
        decision=decision,
        corrected=corrected,
        note=note,
        reviewer=reviewer,
    )
    tid = thread_id or doc_id
    config = {"configurable": {"thread_id": tid}}

    with SqliteSaver.from_conn_string(str(db_path)) as checkpointer:
        graph = build_intake_graph(
            db_path=db_path,
            scans_dir=scans_dir,
            ocr_dir=ocr_dir,
            checkpointer=checkpointer,
        )
        snap = graph.get_state(config)
        if not snap.interrupts:
            raise ValueError(f"Document '{doc_id}' (thread '{tid}') is not currently paused for review.")

        result = graph.invoke(Command(resume=validated), config)
        return RunOutcome(
            doc_id=doc_id,
            status=result.get("final_status", "completed"),
            already_finished=False,
            api_calls=0,
            failed_api_calls=0,
            interrupt_payload=None,
            state=dict(result),
        )


def list_paused_documents(
    db_path: Path = DEFAULT_DB_PATH,
    *,
    scans_dir: Path = DEFAULT_SCANS_DIR,
    ocr_dir: Path = DEFAULT_OCR_DIR,
) -> list[PausedDocument]:
    """Return all currently paused documents in ``db_path``, ordered critical first."""
    if not db_path.is_file():
        return []

    paused: list[PausedDocument] = []
    with SqliteSaver.from_conn_string(str(db_path)) as checkpointer:
        has_table = checkpointer.conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoints'"
        ).fetchone()
        if not has_table:
            return []

        thread_ids = [
            row[0]
            for row in checkpointer.conn.execute(
                "SELECT DISTINCT thread_id FROM checkpoints ORDER BY thread_id"
            ).fetchall()
        ]
        graph = build_intake_graph(
            db_path=db_path,
            scans_dir=scans_dir,
            ocr_dir=ocr_dir,
            checkpointer=checkpointer,
        )
        for tid in thread_ids:
            snap = graph.get_state({"configurable": {"thread_id": tid}})
            if snap.interrupts:
                payload = snap.interrupts[0].value
                paused.append(
                    PausedDocument(
                        doc_id=str(payload.get("doc_id", tid)),
                        thread_id=tid,
                        payload=payload,
                        created_at=snap.created_at,
                    )
                )

    paused.sort(
        key=lambda item: (
            0 if item.highest_severity == "critical" else 1,
            -item.critical_count,
            -item.minor_count,
            item.doc_id,
        )
    )
    return paused


def _discover_doc_ids(
    *,
    db_path: Path,
    scans_dir: Path,
    from_store: bool,
) -> list[str]:
    if from_store:
        rows = store.fetch_extractions(db_path=db_path)
        return sorted({r["doc_id"] for r in rows})
    return sorted(p.stem for p in scans_dir.glob("*.png"))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run SNF billing documents through the LangGraph intake pipeline."
    )
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--doc", type=str, help="Single document ID (e.g., CLM-001).")
    target.add_argument("--all", action="store_true", help="Run all documents in store or scans-dir.")
    target.add_argument(
        "--export-mermaid",
        type=Path,
        help="Write the compiled graph Mermaid diagram to a Markdown file and exit.",
    )

    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--from-store",
        action="store_true",
        help="Default mode: load existing extractions from SQLite and skip OCR/LLM calls.",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Opt-in live mode: run OCR and call Gemini API (reads GOOGLE_API_KEY and GEMINI_MODEL from .env).",
    )

    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument("--scans-dir", type=Path, default=DEFAULT_SCANS_DIR)
    parser.add_argument("--ocr-dir", type=Path, default=DEFAULT_OCR_DIR)
    args = parser.parse_args()

    if args.export_mermaid is not None:
        mermaid = export_mermaid_diagram()
        content = (
            "# SNF Document Intake Graph (M5)\n\n"
            "Exported directly from the compiled LangGraph `StateGraph` via "
            "`graph.get_graph().draw_mermaid()`.\n\n"
            "```mermaid\n"
            f"{mermaid.strip()}\n"
            "```\n"
        )
        args.export_mermaid.parent.mkdir(parents=True, exist_ok=True)
        args.export_mermaid.write_text(content, encoding="utf-8")
        print(f"Wrote Mermaid diagram to {args.export_mermaid}")
        return

    from_store = not args.live
    model: BaseChatModel | None = None
    model_name: str | None = None
    if args.live:
        model_name = extract.load_gemini_model_name()
        model = extract.build_chat_model(model_name=model_name)

    doc_ids = (
        [args.doc]
        if args.doc
        else _discover_doc_ids(db_path=args.db_path, scans_dir=args.scans_dir, from_store=from_store)
    )
    if not doc_ids:
        raise SystemExit("No documents found to process.")

    total_api_calls = 0
    total_failed_calls = 0
    paused_count = 0
    for doc_id in doc_ids:
        outcome = run_document(
            doc_id,
            db_path=args.db_path,
            scans_dir=args.scans_dir,
            ocr_dir=args.ocr_dir,
            from_store=from_store,
            model=model,
            model_name=model_name,
        )
        total_api_calls += outcome.api_calls
        total_failed_calls += outcome.failed_api_calls
        if outcome.status == "paused" and outcome.interrupt_payload:
            paused_count += 1
            p = outcome.interrupt_payload
            print(
                f"{doc_id}: PAUSED ({p['highest_severity']} — "
                f"{p['critical_count']} critical, {p['minor_count']} minor)"
            )
        else:
            note = " (already finished)" if outcome.already_finished else ""
            print(f"{doc_id}: {outcome.status.upper()}{note}")

    if args.live:
        print(
            f"Live run complete (model={model_name}): {len(doc_ids)} doc(s), "
            f"{paused_count} paused, {total_api_calls} API calls ({total_failed_calls} failed)."
        )
    else:
        print(
            f"From-store run complete (db={args.db_path}): {len(doc_ids)} doc(s), "
            f"{paused_count} paused, 0 API calls."
        )


if __name__ == "__main__":
    main()
