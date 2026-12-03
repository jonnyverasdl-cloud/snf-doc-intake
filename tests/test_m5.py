"""Offline tests for M5: LangGraph intake pipeline, SqliteSaver interrupt/resume, severity, reviews, and agent visibility.

Rule 3: All tests here run completely offline with fake chat models (no API key, no network).
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from PIL import Image

import agent
import checks
import pipeline
import review
import schemas
import store

_READABLE_CLAIM_OCR = (
    "SKILLED NURSING FACILITY - CLAIM SUMMARY\n"
    "Institutional Billing Statement | Document ID: CLM-001\n"
    "Facility: Birchwood Skilled Nursing Center   Claim Number: CLM-2026-1001\n"
    "Patient Name: Frederick Davenport            Statement Date: 2026-02-17\n"
    "Member ID: SNF-598502-BG                     Service Start Date: 2026-02-06\n"
    "Payer: Midwest Mutual Health Plan            Service End Date: 2026-02-13\n"
    "0191 Subacute Skilled Nursing Level I 10 $4,000.00\n"
    "0420 Physical Therapy - Visit 2 $350.50\n"
    "TOTAL BILLED CHARGES: $4,350.50\n"
)


class CountingFakeStructuredModel(GenericFakeChatModel):
    """Offline fake chat model supporting ``bind_tools`` -> ``with_structured_output`` and counting calls."""

    call_count: int = 0

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        self.call_count += 1
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def _fake_model_for_payloads(tool_responses: list[tuple[str, dict[str, Any]]]) -> CountingFakeStructuredModel:
    msgs = [
        AIMessage(
            content="",
            tool_calls=[
                {
                    "name": tool_name,
                    "args": payload,
                    "id": f"call_{idx}",
                    "type": "tool_call",
                }
            ],
        )
        for idx, (tool_name, payload) in enumerate(tool_responses, start=1)
    ]
    return CountingFakeStructuredModel(messages=iter(msgs))


def _claim_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "document_type": "claim_summary",
        "claim_number": "CLM-2026-1001",
        "statement_date": "2026-02-17",
        "facility": "Birchwood Skilled Nursing Center",
        "patient_name": "Frederick Davenport",
        "member_id": "SNF-598502-BG",
        "payer": "Midwest Mutual Health Plan",
        "service_start_date": "2026-02-06",
        "service_end_date": "2026-02-13",
        "line_items": [
            {
                "revenue_code": "0191",
                "description": "Subacute Skilled Nursing Level I",
                "units": 10,
                "amount": 4000.00,
            },
            {
                "revenue_code": "0420",
                "description": "Physical Therapy - Visit",
                "units": 2,
                "amount": 350.50,
            },
        ],
        "total": 4350.50,
    }
    base.update(overrides)
    return base


def _write_dummy_scan(scans_dir: Path, doc_id: str) -> Path:
    scans_dir.mkdir(parents=True, exist_ok=True)
    p = scans_dir / f"{doc_id}.png"
    Image.new("RGB", (60, 60), color=(235, 235, 235)).save(p)
    return p


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        ("missing_required_field", "critical"),
        ("missing_line_items", "critical"),
        ("line_items_total_mismatch", "critical"),
        ("invalid_service_date", "critical"),
        ("service_dates_out_of_order", "critical"),
        ("invalid_document_date", "critical"),
        ("invalid_member_id_format", "critical"),
        ("invalid_revenue_code_format", "critical"),
        ("invalid_line_item_units", "critical"),
        ("invalid_line_item_amount", "critical"),
        ("invalid_total_amount", "critical"),
        ("scan_not_readable", "critical"),
        ("extraction_error", "critical"),
        ("cross_path_disagreement", "critical"),
    ],
)
def test_every_check_code_has_a_severity(code: str, expected: str) -> None:
    assert code in checks.CHECK_CODE_SEVERITY
    assert checks.severity_for_check(code) == expected
    failure = checks.CheckFailure(code=code, reason=f"test reason for {code}")
    assert failure.severity == expected


def test_all_emitted_check_codes_in_codebase_are_mapped() -> None:
    import re

    emitted: set[str] = set()
    for module_file in (Path(checks.__file__), Path("extract.py"), Path("pipeline.py")):
        src = module_file.read_text(encoding="utf-8")
        emitted.update(re.findall(r'code="([a-z0-9_]+)"', src))
    assert emitted
    missing = emitted - set(checks.CHECK_CODE_SEVERITY.keys())
    assert not missing, f"Unmapped check codes found: {missing}"


def test_cross_path_field_severity_distinguishes_critical_and_minor() -> None:
    for minor_field in ("facility", "patient_name", "payer", "description"):
        assert checks.severity_for_check("cross_path_disagreement", minor_field) == "minor"
        f = checks.CheckFailure(
            code="cross_path_disagreement",
            reason=f"{minor_field}: OCR path says A, image path says B",
            field=minor_field,
        )
        assert f.severity == "minor"

    for crit_field in (
        "document_type",
        "claim_number",
        "statement_date",
        "remittance_number",
        "payment_date",
        "eft_trace_number",
        "member_id",
        "service_start_date",
        "service_end_date",
        "total",
        "line_items_count",
        "revenue_code",
        "units",
        "amount",
    ):
        assert checks.severity_for_check("cross_path_disagreement", crit_field) == "critical"

    with pytest.raises(KeyError):
        checks.severity_for_check("nonexistent_check_code")


def test_clean_document_runs_to_end_with_no_pause(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-001")

    clean = _claim_dict()
    model = _fake_model_for_payloads(
        [
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", clean),
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", clean),
        ]
    )

    with patch("ocr.ocr_image", return_value=_READABLE_CLAIM_OCR):
        outcome = pipeline.run_document(
            "CLM-001",
            db_path=db_path,
            scans_dir=scans_dir,
            from_store=False,
            model=model,
            model_name="fake-model",
        )

    assert outcome.status == "completed"
    assert outcome.interrupt_payload is None
    assert outcome.api_calls == 4
    assert model.call_count == 4
    assert pipeline.list_paused_documents(db_path=db_path) == []
    assert len(store.fetch_extractions(db_path=db_path)) == 2
    assert store.fetch_reviews(db_path=db_path) == []


def test_failed_check_and_minor_only_both_pause_with_reasons_and_severities(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-001")
    _write_dummy_scan(scans_dir, "CLM-006")

    # CLM-001: minor-only cross-path disagreement ("Level" vs "Level I") — MUST still pause!
    ocr_minor = _claim_dict()
    ocr_minor["line_items"][0]["description"] = "Subacute Skilled Nursing Level"
    img_clean = _claim_dict()
    for path_name, payload in (("ocr", ocr_minor), ("image", img_clean)):
        doc = schemas.ClaimSummary.model_validate(payload)
        store.save_extraction(
            doc_id="CLM-001", path=path_name, extracted=doc, checks=checks.run_checks(doc), db_path=db_path
        )

    # CLM-006: critical total mismatch
    bad_total = _claim_dict(total=4475.50)
    for path_name in ("ocr", "image"):
        doc = schemas.ClaimSummary.model_validate(bad_total)
        store.save_extraction(
            doc_id="CLM-006", path=path_name, extracted=doc, checks=checks.run_checks(doc), db_path=db_path
        )

    out_minor = pipeline.run_document("CLM-001", db_path=db_path, scans_dir=scans_dir, from_store=True)
    out_crit = pipeline.run_document("CLM-006", db_path=db_path, scans_dir=scans_dir, from_store=True)

    assert out_minor.status == "paused"
    assert out_minor.interrupt_payload is not None
    assert out_minor.interrupt_payload["highest_severity"] == "minor"
    assert out_minor.interrupt_payload["critical_count"] == 0
    assert out_minor.interrupt_payload["minor_count"] == 1
    assert out_minor.interrupt_payload["reasons"][0]["severity"] == "minor"

    assert out_crit.status == "paused"
    assert out_crit.interrupt_payload is not None
    assert out_crit.interrupt_payload["highest_severity"] == "critical"
    assert out_crit.interrupt_payload["critical_count"] >= 1
    assert out_crit.interrupt_payload["reasons"][0]["severity"] == "critical"

    # Queue lists critical first, then minor only
    paused = pipeline.list_paused_documents(db_path=db_path)
    assert [p.doc_id for p in paused] == ["CLM-006", "CLM-001"]
    table = review.format_queue_table(paused)
    assert "1 critical, 1 minor only" in table


def test_gated_document_makes_zero_ocr_model_calls_and_reaches_review(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "REM-006")

    # Model only gets 2 scripted responses (for the image path ONLY).
    # If OCR path tried to call the model, the iterator would run dry and fail.
    img_payload = _claim_dict()
    model = _fake_model_for_payloads(
        [
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", img_payload),
        ]
    )

    with patch("ocr.ocr_image", return_value="garbled short fax"):
        outcome = pipeline.run_document(
            "REM-006",
            db_path=db_path,
            scans_dir=scans_dir,
            from_store=False,
            model=model,
            model_name="fake-model",
        )

    assert outcome.status == "paused"
    assert model.call_count == 2  # 0 OCR calls + 2 image calls
    assert outcome.api_calls == 2
    assert outcome.interrupt_payload is not None
    assert outcome.interrupt_payload["ocr_gated"] is True
    assert outcome.interrupt_payload["ocr_extraction"] is None
    assert any(
        r["code"] == "scan_not_readable" and r["severity"] == "critical"
        for r in outcome.interrupt_payload["reasons"]
    )


def test_from_store_makes_zero_model_calls(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-001")

    doc = schemas.ClaimSummary.model_validate(_claim_dict())
    for p in ("ocr", "image"):
        store.save_extraction(
            doc_id="CLM-001", path=p, extracted=doc, checks=checks.run_checks(doc), db_path=db_path
        )

    # Pass model=None and forbid ocr.ocr_image — proves neither OCR nor LLM is invoked
    with patch("ocr.ocr_image", side_effect=AssertionError("OCR must not run in --from-store")):
        outcome = pipeline.run_document(
            "CLM-001",
            db_path=db_path,
            scans_dir=scans_dir,
            from_store=True,
            model=None,
        )

    assert outcome.status == "completed"
    assert outcome.api_calls == 0


def test_resume_approve_correct_refuse_missing_note_and_preserve_raw_extraction(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-002")
    _write_dummy_scan(scans_dir, "CLM-006")

    bad = schemas.ClaimSummary.model_validate(_claim_dict(total=4475.50))
    for doc_id in ("CLM-002", "CLM-006"):
        for p in ("ocr", "image"):
            store.save_extraction(
                doc_id=doc_id, path=p, extracted=bad, checks=checks.run_checks(bad), db_path=db_path
            )

    # Snapshot raw extraction bytes before running pipeline / reviews
    with sqlite3.connect(db_path) as conn:
        raw_before = conn.execute(
            "SELECT path, extracted_json, total FROM extractions WHERE doc_id = 'CLM-006' ORDER BY path"
        ).fetchall()

    # 1. Pause both documents
    out2 = pipeline.run_document("CLM-002", db_path=db_path, scans_dir=scans_dir, from_store=True)
    out6 = pipeline.run_document("CLM-006", db_path=db_path, scans_dir=scans_dir, from_store=True)
    assert out2.status == "paused"
    assert out6.status == "paused"

    # 2. Resume CLM-002 with approve -> writes review row and finishes
    res2 = pipeline.resume_document(
        "CLM-002",
        decision="approve",
        note="Confirmed with billing office.",
        reviewer="Jon",
        db_path=db_path,
        scans_dir=scans_dir,
    )
    assert res2.status == "approved"
    reviews2 = store.fetch_reviews(db_path=db_path, doc_id="CLM-002")
    assert len(reviews2) == 1
    assert reviews2[0]["decision"] == "approve"
    assert reviews2[0]["reviewer"] == "Jon"

    # 3. Resume CLM-006 with correct and NO note -> refused, and CLM-006 remains paused!
    with pytest.raises(ValueError, match="note is required"):
        pipeline.resume_document(
            "CLM-006",
            decision="correct",
            corrected={"total": 4350.50},
            note="   ",
            reviewer="Jon",
            db_path=db_path,
            scans_dir=scans_dir,
        )
    assert [p.doc_id for p in pipeline.list_paused_documents(db_path=db_path)] == ["CLM-006"]

    # 4. Resume CLM-006 with correct and valid note -> stores correction, raw extraction byte-for-byte unchanged
    res6 = pipeline.resume_document(
        "CLM-006",
        decision="correct",
        corrected={"total": 4350.50},
        note="Matches sum of verified line items.",
        reviewer="Jon",
        db_path=db_path,
        scans_dir=scans_dir,
    )
    assert res6.status == "corrected"
    assert pipeline.list_paused_documents(db_path=db_path) == []

    with sqlite3.connect(db_path) as conn:
        raw_after = conn.execute(
            "SELECT path, extracted_json, total FROM extractions WHERE doc_id = 'CLM-006' ORDER BY path"
        ).fetchall()
    assert raw_after == raw_before

    # 5. A second review of CLM-006 appends a second row and never edits the first
    store.save_review(
        doc_id="CLM-006",
        decision="approve",
        note="Second-level QA signoff.",
        reviewer="QA Lead",
        db_path=db_path,
    )
    all_clm6_reviews = store.fetch_reviews(db_path=db_path, doc_id="CLM-006")
    assert len(all_clm6_reviews) == 2
    assert all_clm6_reviews[0]["decision"] == "correct"
    assert all_clm6_reviews[0]["corrected"] == {"total": 4350.50}
    assert all_clm6_reviews[1]["decision"] == "approve"
    assert all_clm6_reviews[1]["reviewer"] == "QA Lead"

    # 6. Agent's read-only get_document returns latest_review beside extracted without merging
    tools = {t.name: t for t in agent.make_store_tools(db_path=db_path, path="ocr")}
    detail = json.loads(tools["get_document"].invoke({"doc_id": "CLM-006"}))
    assert detail["extracted"]["total"] == 4475.50  # raw extraction untouched!
    assert detail["latest_review"]["decision"] == "approve"
    assert detail["latest_review"]["reviewer"] == "QA Lead"


def test_paused_run_survives_closing_and_reopening_checkpointer(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-006")

    bad = schemas.ClaimSummary.model_validate(_claim_dict(total=4475.50))
    for p in ("ocr", "image"):
        store.save_extraction(
            doc_id="CLM-006", path=p, extracted=bad, checks=checks.run_checks(bad), db_path=db_path
        )

    # First checkpointer lifecycle (process 1): pause and close SQLite connection
    out = pipeline.run_document("CLM-006", db_path=db_path, scans_dir=scans_dir, from_store=True)
    assert out.status == "paused"

    # Second checkpointer lifecycle (process 2): reopen fresh SqliteSaver, inspect, and resume
    paused = pipeline.list_paused_documents(db_path=db_path, scans_dir=scans_dir)
    assert len(paused) == 1
    assert paused[0].doc_id == "CLM-006"

    resumed = pipeline.resume_document(
        "CLM-006",
        decision="reject",
        note="Source document had printing error.",
        reviewer="Jon",
        db_path=db_path,
        scans_dir=scans_dir,
    )
    assert resumed.status == "rejected"
    assert pipeline.list_paused_documents(db_path=db_path, scans_dir=scans_dir) == []


def test_running_finished_document_again_creates_no_duplicate_rows(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-001")
    _write_dummy_scan(scans_dir, "CLM-006")

    clean = schemas.ClaimSummary.model_validate(_claim_dict())
    bad = schemas.ClaimSummary.model_validate(_claim_dict(total=4475.50))
    for p in ("ocr", "image"):
        store.save_extraction(
            doc_id="CLM-001", path=p, extracted=clean, checks=checks.run_checks(clean), db_path=db_path
        )
        store.save_extraction(
            doc_id="CLM-006", path=p, extracted=bad, checks=checks.run_checks(bad), db_path=db_path
        )

    # Finish clean doc and reviewed doc
    first_clean = pipeline.run_document("CLM-001", db_path=db_path, scans_dir=scans_dir, from_store=True)
    assert first_clean.status == "completed"
    pipeline.run_document("CLM-006", db_path=db_path, scans_dir=scans_dir, from_store=True)
    pipeline.resume_document("CLM-006", decision="approve", note="ok", reviewer="Jon", db_path=db_path)

    # Re-run both finished documents
    again_clean = pipeline.run_document("CLM-001", db_path=db_path, scans_dir=scans_dir, from_store=True)
    again_bad = pipeline.run_document("CLM-006", db_path=db_path, scans_dir=scans_dir, from_store=True)

    assert again_clean.already_finished is True
    assert again_clean.status == "completed"
    assert again_bad.already_finished is True
    assert again_bad.status == "approved"

    assert len(store.fetch_extractions(db_path=db_path)) == 4  # 2 docs * 2 paths, no duplicates
    assert len(store.fetch_reviews(db_path=db_path, doc_id="CLM-006")) == 1  # no duplicate review row


def test_graph_produces_same_check_codes_as_direct_functions(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    _write_dummy_scan(scans_dir, "CLM-005")

    ocr_dict = _claim_dict(member_id="BAD-ID")
    ocr_dict["line_items"][0]["units"] = 16
    ocr_dict["line_items"][0]["description"] = "Subacute Skilled Nursing Level"
    img_dict = _claim_dict()

    ocr_doc = schemas.ClaimSummary.model_validate(ocr_dict)
    img_doc = schemas.ClaimSummary.model_validate(img_dict)

    direct_ocr_codes = checks.run_checks(ocr_doc).codes
    direct_img_codes = checks.run_checks(img_doc).codes
    direct_cross_codes = [f.code for f in checks.compare_cross_path(ocr_dict, img_dict)]

    store.save_extraction(
        doc_id="CLM-005", path="ocr", extracted=ocr_doc, checks=checks.run_checks(ocr_doc), db_path=db_path
    )
    store.save_extraction(
        doc_id="CLM-005", path="image", extracted=img_doc, checks=checks.run_checks(img_doc), db_path=db_path
    )

    outcome = pipeline.run_document("CLM-005", db_path=db_path, scans_dir=scans_dir, from_store=True)
    assert outcome.status == "paused"

    graph_ocr_codes = [f["code"] for f in outcome.state["ocr_checks"]["failures"]]
    graph_img_codes = [f["code"] for f in outcome.state["image_checks"]["failures"]]
    graph_cross_codes = [f["code"] for f in outcome.state["cross_path_disagreements"]]

    assert graph_ocr_codes == direct_ocr_codes
    assert graph_img_codes == direct_img_codes
    assert graph_cross_codes == direct_cross_codes


def test_mermaid_diagram_exports_expected_nodes() -> None:
    diagram = pipeline.export_mermaid_diagram()
    for node_name in (
        "load_document",
        "run_ocr",
        "readability_gate",
        "extract_ocr",
        "extract_image",
        "run_doc_checks",
        "cross_path_check",
        "human_review",
        "persist",
    ):
        assert node_name in diagram
