"""Tests for M2: Pydantic schemas, deterministic checks, SQLite storage, extraction, and evaluation.

Rule 3: Default tests are 100% offline using ``GenericFakeChatModel`` (no key, no network).
Live Gemini tests are marked ``@pytest.mark.live`` and opt-in via ``pytest -m live``.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from PIL import Image

import checks
import evaluate
import extract
import schemas
import store


class FakeStructuredChatModel(GenericFakeChatModel):
    """Offline fake chat model that supports ``bind_tools`` -> ``with_structured_output``."""

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self


def _fake_model_from_sequence(tool_responses: list[tuple[str, dict[str, Any]]]) -> FakeStructuredChatModel:
    """Build an offline LangChain fake chat model yielding structured tool-call responses."""
    messages = [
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
    return FakeStructuredChatModel(messages=iter(messages))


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

_READABLE_REMIT_OCR = (
    "ELECTRONIC REMITTANCE ADVICE (ERA)\n"
    "Payer Payment Notice | Document ID: REM-006\n"
    "Payer: Great Lakes Benefit Trust             Remittance Number: ERA-2026-5001\n"
    "Payee Facility: Maple Ridge Rehabilitation   Payment Date: 2026-06-07\n"
    "Patient Name: Irene Granger                  EFT Trace Number: EFT-840137\n"
    "Member ID: SNF-9421-X                        Service Dates: 2026-05-18 to 2026-05-26\n"
    "0191 Subacute Skilled Nursing Level I 8 $2,500.00\n"
    "TOTAL PAID AMOUNT: $2,500.00\n"
)


def _sample_claim_dict(**overrides: Any) -> dict[str, Any]:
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


def _sample_remittance_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "document_type": "remittance_advice",
        "remittance_number": "ERA-2026-5001",
        "payment_date": "2026-06-07",
        "eft_trace_number": "EFT-840137",
        "facility": "Maple Ridge Rehabilitation & Nursing",
        "patient_name": "Irene Granger",
        "member_id": "SNF-110086-BF",
        "payer": "Great Lakes Benefit Trust",
        "service_start_date": "2026-05-18",
        "service_end_date": "2026-05-26",
        "line_items": [
            {
                "revenue_code": "0191",
                "description": "Subacute Skilled Nursing Level I",
                "units": 8,
                "amount": 2500.00,
            }
        ],
        "total": 2500.00,
    }
    base.update(overrides)
    return base


def test_schemas_have_no_anomalies_field() -> None:
    for model_cls in (
        schemas.DocumentKind,
        schemas.LineItem,
        schemas.ClaimSummary,
        schemas.RemittanceAdvice,
    ):
        assert "anomalies" not in model_cls.model_fields


def test_extract_module_never_references_ground_truth() -> None:
    source = Path(extract.__file__).read_text(encoding="utf-8")
    # Strip docstring comment explaining the rule, verify no code references ground_truth
    code_lines = [
        line for line in source.splitlines() if not line.strip().startswith(("-", "#", '"', "'"))
    ]
    assert "ground_truth" not in "\n".join(code_lines)


def test_checks_pass_on_valid_claim_and_remittance() -> None:
    claim = schemas.ClaimSummary.model_validate(_sample_claim_dict())
    remit = schemas.RemittanceAdvice.model_validate(_sample_remittance_dict())

    assert checks.run_checks(claim).needs_review is False
    assert checks.run_checks(remit).needs_review is False


def test_checks_flag_total_mismatch_without_modifying_doc() -> None:
    claim = schemas.ClaimSummary.model_validate(_sample_claim_dict(total=4475.50))
    result = checks.run_checks(claim)

    assert result.needs_review is True
    assert result.codes == ["line_items_total_mismatch"]
    assert "$4,350.50" in result.reasons[0]
    assert "$4,475.50" in result.reasons[0]
    # Rule 4: never mutate the extracted total to make the check pass
    assert claim.total == 4475.50


def test_checks_flag_date_order_and_invalid_calendar_date() -> None:
    reversed_doc = schemas.RemittanceAdvice.model_validate(
        _sample_remittance_dict(service_start_date="2026-05-26", service_end_date="2026-05-18")
    )
    rev_result = checks.run_checks(reversed_doc)
    assert rev_result.needs_review is True
    assert rev_result.codes == ["service_dates_out_of_order"]
    assert reversed_doc.service_start_date == "2026-05-26"

    impossible_date = schemas.ClaimSummary.model_validate(
        _sample_claim_dict(service_start_date="2026-02-30")
    )
    inv_result = checks.run_checks(impossible_date)
    assert inv_result.needs_review is True
    assert "invalid_service_date" in inv_result.codes


def test_checks_flag_invalid_member_id_and_empty_line_items() -> None:
    bad_member = schemas.RemittanceAdvice.model_validate(
        _sample_remittance_dict(member_id="SNF-9421-X")
    )
    res_member = checks.run_checks(bad_member)
    assert res_member.needs_review is True
    assert res_member.codes == ["invalid_member_id_format"]
    assert bad_member.member_id == "SNF-9421-X"

    no_lines = schemas.ClaimSummary.model_validate(_sample_claim_dict(line_items=[]))
    res_lines = checks.run_checks(no_lines)
    assert res_lines.needs_review is True
    assert "missing_line_items" in res_lines.codes


def test_extract_ocr_and_image_paths_with_fake_chat_model(tmp_path: Path) -> None:
    claim_payload = _sample_claim_dict()
    remit_payload = _sample_remittance_dict(member_id="SNF-9421-X")

    fake_ocr_model = _fake_model_from_sequence(
        [
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", claim_payload),
        ]
    )
    ocr_rec = extract.extract_from_ocr_text(
        doc_id="CLM-001",
        ocr_text=_READABLE_CLAIM_OCR,
        model=fake_ocr_model,
    )
    assert ocr_rec.path == "ocr"
    assert ocr_rec.api_calls == 2
    assert isinstance(ocr_rec.extracted, schemas.ClaimSummary)
    assert ocr_rec.checks.needs_review is False

    png_path = tmp_path / "REM-006.png"
    Image.new("RGB", (64, 64), color=(235, 235, 235)).save(png_path)
    fake_img_model = _fake_model_from_sequence(
        [
            ("DocumentKind", {"document_type": "remittance_advice"}),
            ("RemittanceAdvice", remit_payload),
        ]
    )
    img_rec = extract.extract_from_image(
        doc_id="REM-006",
        image_path=png_path,
        model=fake_img_model,
    )
    assert img_rec.path == "image"
    assert img_rec.api_calls == 2
    assert isinstance(img_rec.extracted, schemas.RemittanceAdvice)
    assert img_rec.checks.needs_review is True
    assert img_rec.checks.codes == ["invalid_member_id_format"]


def test_build_image_message_uses_langchain_v1_standard_image_block(tmp_path: Path) -> None:
    png_path = tmp_path / "doc.png"
    Image.new("RGB", (32, 32), color=(200, 200, 200)).save(png_path)

    msg = extract._build_image_message("Read this scan.", png_path)
    assert isinstance(msg.content, list)
    assert msg.content[0] == {"type": "text", "text": "Read this scan."}
    assert msg.content[1]["type"] == "image"
    assert msg.content[1]["mime_type"] == "image/png"
    assert isinstance(msg.content[1]["base64"], str) and len(msg.content[1]["base64"]) > 20


def test_load_gemini_model_name_reads_dotenv_and_never_leaks_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)

    env_file = tmp_path / ".env"
    env_file.write_text("GOOGLE_API_KEY=dummy-secret-value\nGEMINI_MODEL=test-model-x\n", encoding="utf-8")

    assert extract.load_gemini_model_name(dotenv_path=env_file) == "test-model-x"

    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    env_missing_model = tmp_path / ".env.nomodel"
    env_missing_model.write_text("GOOGLE_API_KEY=dummy-secret-value\n", encoding="utf-8")
    with pytest.raises(ValueError, match="GEMINI_MODEL") as exc_info:
        extract.load_gemini_model_name(dotenv_path=env_missing_model)
    assert "dummy-secret-value" not in str(exc_info.value)


def test_sqlite_store_persists_needs_review_and_reasons(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    doc = schemas.ClaimSummary.model_validate(_sample_claim_dict(total=9999.99))
    chk = checks.run_checks(doc)

    store.save_extraction(
        doc_id="CLM-006",
        path="ocr",
        extracted=doc,
        checks=chk,
        db_path=db_path,
        raw_ocr_text="raw text",
        model_name="fake-model",
    )

    rows = store.fetch_extractions(db_path=db_path, path="ocr")
    assert len(rows) == 1
    assert rows[0]["doc_id"] == "CLM-006"
    assert rows[0]["needs_review"] is True
    assert rows[0]["check_codes"] == ["line_items_total_mismatch"]
    assert len(rows[0]["review_reasons"]) == 1


def test_evaluate_offline_produces_side_by_side_table_and_mismatches(tmp_path: Path) -> None:
    ocr_dir = tmp_path / "ocr"
    scans_dir = tmp_path / "scans"
    gt_dir = tmp_path / "ground_truth"
    db_path = tmp_path / "intake.db"
    for d in (ocr_dir, scans_dir, gt_dir):
        d.mkdir()

    gt_claim = _sample_claim_dict()
    gt_claim["doc_id"] = "CLM-001"
    gt_claim["anomalies"] = []
    (gt_dir / "CLM-001.json").write_text(json.dumps(gt_claim), encoding="utf-8")
    (ocr_dir / "CLM-001.txt").write_text(_READABLE_CLAIM_OCR, encoding="utf-8")
    Image.new("RGB", (40, 40), color=(240, 240, 240)).save(scans_dir / "CLM-001.png")

    gt_remit = _sample_remittance_dict(member_id="SNF-9421-X")
    gt_remit["doc_id"] = "REM-006"
    gt_remit["anomalies"] = ["invalid_member_id_format"]
    (gt_dir / "REM-006.json").write_text(json.dumps(gt_remit), encoding="utf-8")
    (ocr_dir / "REM-006.txt").write_text(_READABLE_REMIT_OCR, encoding="utf-8")
    Image.new("RGB", (40, 40), color=(240, 240, 240)).save(scans_dir / "REM-006.png")

    # Simulate 1 OCR typo ("Level |" instead of "Level I") while image path gets 100%
    ocr_claim_with_typo = _sample_claim_dict()
    ocr_claim_with_typo["line_items"][0]["description"] = "Subacute Skilled Nursing Level |"

    fake_model = _fake_model_from_sequence(
        [
            # OCR path: CLM-001, REM-006
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", ocr_claim_with_typo),
            ("DocumentKind", {"document_type": "remittance_advice"}),
            ("RemittanceAdvice", _sample_remittance_dict(member_id="SNF-9421-X")),
            # Image path: CLM-001, REM-006
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", _sample_claim_dict()),
            ("DocumentKind", {"document_type": "remittance_advice"}),
            ("RemittanceAdvice", _sample_remittance_dict(member_id="SNF-9421-X")),
        ]
    )

    ocr_ev, img_ev, report = evaluate.run_evaluation(
        model=fake_model,
        model_name="fake-offline-model",
        ocr_dir=ocr_dir,
        scans_dir=scans_dir,
        ground_truth_dir=gt_dir,
        db_path=db_path,
        run_date="2026-12-01",
    )

    assert ocr_ev.api_calls == 4
    assert img_ev.api_calls == 4
    assert len(ocr_ev.mismatches) == 1
    assert ocr_ev.mismatches[0].field_name == "line_item.description"
    assert len(img_ev.mismatches) == 0
    assert ocr_ev.scores["check.needs_review"].correct == 2
    assert img_ev.scores["check.anomaly_codes"].correct == 2

    assert "OCR -> Gemini" in report
    assert "Image -> Gemini" in report
    assert "8 total" in report
    assert "Failed API calls:** 0" in report
    assert "single run with the model's default temperature" in report
    assert "Subacute Skilled Nursing Level \\|" in report
    assert "Subacute Skilled Nursing Level I" in report
    assert len(store.fetch_extractions(db_path=db_path)) == 4


class _FlakyStructuredChatModel(FakeStructuredChatModel):
    """Fake chat model whose turns can either raise exceptions or return structured tool calls."""

    scripted_events: list[Any]

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        event = self.scripted_events.pop(0)
        if isinstance(event, Exception):
            raise event
        from langchain_core.outputs import ChatGeneration, ChatResult

        return ChatResult(generations=[ChatGeneration(message=event)])


def _tool_ai_msg(tool_name: str, payload: dict[str, Any], call_id: str) -> AIMessage:
    return AIMessage(
        content="",
        tool_calls=[{"name": tool_name, "args": payload, "id": call_id, "type": "tool_call"}],
    )


def test_rate_limit_retries_and_counts_failed_calls() -> None:
    model = _FlakyStructuredChatModel(
        messages=iter([]),
        scripted_events=[
            RuntimeError("429 RESOURCE_EXHAUSTED: rate limit exceeded"),
            _tool_ai_msg("DocumentKind", {"document_type": "claim_summary"}, "c1"),
            RuntimeError("429 Too Many Requests"),
            _tool_ai_msg("ClaimSummary", _sample_claim_dict(), "c2"),
        ],
    )

    rec = extract.extract_from_ocr_text(
        doc_id="CLM-001",
        ocr_text=_READABLE_CLAIM_OCR,
        model=model,
        max_retries=3,
        retry_base_delay=0.0,
    )
    assert rec.error is None
    assert isinstance(rec.extracted, schemas.ClaimSummary)
    assert rec.api_calls == 4
    assert rec.failed_api_calls == 2


def test_persistent_api_error_is_recorded_never_dropped_and_never_counted_correct(
    tmp_path: Path,
) -> None:
    ocr_dir = tmp_path / "ocr"
    scans_dir = tmp_path / "scans"
    gt_dir = tmp_path / "ground_truth"
    db_path = tmp_path / "intake.db"
    for d in (ocr_dir, scans_dir, gt_dir):
        d.mkdir()

    gt_claim = _sample_claim_dict()
    gt_claim["doc_id"] = "CLM-001"
    gt_claim["anomalies"] = []
    (gt_dir / "CLM-001.json").write_text(json.dumps(gt_claim), encoding="utf-8")
    (ocr_dir / "CLM-001.txt").write_text(_READABLE_CLAIM_OCR, encoding="utf-8")
    Image.new("RGB", (40, 40), color=(240, 240, 240)).save(scans_dir / "CLM-001.png")

    gt_remit = _sample_remittance_dict()
    gt_remit["doc_id"] = "REM-001"
    gt_remit["anomalies"] = []
    (gt_dir / "REM-001.json").write_text(json.dumps(gt_remit), encoding="utf-8")
    (ocr_dir / "REM-001.txt").write_text(_READABLE_REMIT_OCR, encoding="utf-8")
    Image.new("RGB", (40, 40), color=(240, 240, 240)).save(scans_dir / "REM-001.png")

    # CLM-001 OCR fails permanently (non-rate-limit error); REM-001 OCR and both image docs succeed
    model = _FlakyStructuredChatModel(
        messages=iter([]),
        scripted_events=[
            # OCR CLM-001 fails on classify
            ValueError("500 internal backend error"),
            # OCR REM-001 succeeds
            _tool_ai_msg("DocumentKind", {"document_type": "remittance_advice"}, "c1"),
            _tool_ai_msg("RemittanceAdvice", _sample_remittance_dict(), "c2"),
            # Image CLM-001 succeeds
            _tool_ai_msg("DocumentKind", {"document_type": "claim_summary"}, "c3"),
            _tool_ai_msg("ClaimSummary", _sample_claim_dict(), "c4"),
            # Image REM-001 succeeds
            _tool_ai_msg("DocumentKind", {"document_type": "remittance_advice"}, "c5"),
            _tool_ai_msg("RemittanceAdvice", _sample_remittance_dict(), "c6"),
        ],
    )

    ocr_ev, img_ev, report = evaluate.run_evaluation(
        model=model,
        model_name="fake-flaky-model",
        ocr_dir=ocr_dir,
        scans_dir=scans_dir,
        ground_truth_dir=gt_dir,
        db_path=db_path,
        run_date="2026-12-01",
        max_retries=2,
        retry_base_delay=0.0,
    )

    # CLM-001 was NOT dropped: denominator for document_type is still 2, correct is 1
    assert ocr_ev.scores["document_type"].total == 2
    assert ocr_ev.scores["document_type"].correct == 1
    assert ocr_ev.scores["check.needs_review"].total == 2
    assert ocr_ev.scores["check.needs_review"].correct == 1
    assert ocr_ev.failed_api_calls == 1
    assert "CLM-001" in ocr_ev.errored_docs
    assert img_ev.failed_api_calls == 0
    assert img_ev.scores["document_type"].correct == 2

    # Report shows "error" in table and records the failed call count
    assert "| `ocr` | `CLM-001` | `document_type` | `error` | `claim_summary` |" in report
    assert "Failed API calls:** 1" in report
    assert "## Extraction errors" in report


def test_nullable_schemas_and_null_required_field_checks() -> None:
    partial_claim = schemas.ClaimSummary.model_validate(
        _sample_claim_dict(
            payer=None,
            total=None,
            line_items=[
                {
                    "revenue_code": "0191",
                    "description": "Subacute Skilled Nursing Level I",
                    "units": None,
                    "amount": 4000.00,
                }
            ],
        )
    )
    assert partial_claim.payer is None
    assert partial_claim.total is None
    assert partial_claim.line_items[0].units is None

    result = checks.run_checks(partial_claim)
    assert result.needs_review is True
    assert result.codes.count("missing_required_field") == 3
    joined = "\n".join(result.reasons)
    assert "'payer'" in joined
    assert "'total'" in joined
    assert "'line_items[0].units'" in joined


def test_ocr_readability_gate_blocks_unreadable_text_without_calling_model(tmp_path: Path) -> None:
    # A model that explodes if invoked — proving the gate never calls the model
    exploding_model = _FlakyStructuredChatModel(
        messages=iter([]),
        scripted_events=[AssertionError("Model must not be called for gated OCR text")],
    )

    rec_short = extract.extract_from_ocr_text(
        doc_id="CLM-005",
        ocr_text="13 chars only",
        model=exploding_model,
    )
    assert rec_short.gated is True
    assert rec_short.extracted is None
    assert rec_short.api_calls == 0
    assert rec_short.failed_api_calls == 0
    assert rec_short.checks.needs_review is True
    assert rec_short.checks.reasons == ["scan not readable"]
    assert rec_short.checks.codes == ["scan_not_readable"]

    # Long text that still lacks billing anchors (no dates, amounts, total, or payer)
    rec_no_anchors = extract.extract_from_ocr_text(
        doc_id="CLM-003",
        ocr_text="garbled noise text " * 30,
        model=exploding_model,
    )
    assert rec_no_anchors.gated is True
    assert rec_no_anchors.api_calls == 0
    assert rec_no_anchors.checks.reasons == ["scan not readable"]

    # Verify SQLite persistence and evaluate.py report handling for gated docs
    ocr_dir = tmp_path / "ocr"
    scans_dir = tmp_path / "scans"
    gt_dir = tmp_path / "ground_truth"
    db_path = tmp_path / "intake.db"
    for d in (ocr_dir, scans_dir, gt_dir):
        d.mkdir()

    gt_claim = _sample_claim_dict()
    gt_claim["doc_id"] = "CLM-001"
    gt_claim["anomalies"] = []
    (gt_dir / "CLM-001.json").write_text(json.dumps(gt_claim), encoding="utf-8")
    (ocr_dir / "CLM-001.txt").write_text("unreadable fax fragment", encoding="utf-8")
    Image.new("RGB", (40, 40), color=(240, 240, 240)).save(scans_dir / "CLM-001.png")

    # Model only gets called for the direct-image path (2 calls), 0 for OCR path
    img_only_model = _fake_model_from_sequence(
        [
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", _sample_claim_dict()),
        ]
    )
    ocr_ev, img_ev, report = evaluate.run_evaluation(
        model=img_only_model,
        model_name="fake-gate-model",
        ocr_dir=ocr_dir,
        scans_dir=scans_dir,
        ground_truth_dir=gt_dir,
        db_path=db_path,
        run_date="2026-12-01",
    )
    assert ocr_ev.api_calls == 0
    assert img_ev.api_calls == 2
    assert "CLM-001" in ocr_ev.gated_docs
    assert ocr_ev.scores["facility"].total == 1
    assert ocr_ev.scores["facility"].correct == 0
    assert "OCR readability gate:** stopped 1/1" in report
    assert "## OCR readability gate stops" in report
    assert "| `ocr` | `CLM-001` | `facility` | `scan_not_readable` |" in report

    rows = store.fetch_extractions(db_path=db_path, path="ocr")
    assert len(rows) == 1
    assert rows[0]["needs_review"] is True
    assert rows[0]["review_reasons"] == ["scan not readable"]


def test_checks_flag_invalid_revenue_code_units_and_negative_amounts() -> None:
    bad_claim = schemas.ClaimSummary.model_validate(
        _sample_claim_dict(
            line_items=[
                {
                    "revenue_code": "191",  # missing leading zero
                    "description": "Subacute Skilled Nursing Level I",
                    "units": 0,
                    "amount": -100.00,
                }
            ],
            total=-100.00,
        )
    )
    res = checks.run_checks(bad_claim)
    assert res.needs_review is True
    assert "invalid_revenue_code_format" in res.codes
    assert "invalid_line_item_units" in res.codes
    assert "invalid_line_item_amount" in res.codes
    assert "invalid_total_amount" in res.codes
    # Rule 4: values must never be mutated
    assert bad_claim.line_items[0].revenue_code == "191"
    assert bad_claim.line_items[0].units == 0
    assert bad_claim.line_items[0].amount == -100.00
    assert bad_claim.total == -100.00


def test_transient_503_504_and_timeout_errors_are_retried() -> None:
    model = _FlakyStructuredChatModel(
        messages=iter([]),
        scripted_events=[
            RuntimeError("503 UNAVAILABLE: model overloaded"),
            TimeoutError("request timed out"),
            _tool_ai_msg("DocumentKind", {"document_type": "claim_summary"}, "c1"),
            RuntimeError("504 DEADLINE_EXCEEDED"),
            _tool_ai_msg("ClaimSummary", _sample_claim_dict(), "c2"),
        ],
    )
    rec = extract.extract_from_ocr_text(
        doc_id="CLM-001",
        ocr_text=_READABLE_CLAIM_OCR,
        model=model,
        max_retries=3,
        retry_base_delay=0.0,
    )
    assert rec.error is None
    assert isinstance(rec.extracted, schemas.ClaimSummary)
    assert rec.api_calls == 5
    assert rec.failed_api_calls == 3


def test_extract_from_image_reads_png_only_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    png_path = tmp_path / "CLM-001.png"
    Image.new("RGB", (32, 32), color=(230, 230, 230)).save(png_path)

    encode_calls = 0
    real_encode = extract._encode_image_block

    def counting_encode(path: Path) -> dict[str, str]:
        nonlocal encode_calls
        encode_calls += 1
        return real_encode(path)

    monkeypatch.setattr(extract, "_encode_image_block", counting_encode)

    fake_img_model = _fake_model_from_sequence(
        [
            ("DocumentKind", {"document_type": "claim_summary"}),
            ("ClaimSummary", _sample_claim_dict()),
        ]
    )
    rec = extract.extract_from_image(doc_id="CLM-001", image_path=png_path, model=fake_img_model)
    assert rec.error is None
    assert isinstance(rec.extracted, schemas.ClaimSummary)
    assert encode_calls == 1


def test_sqlite_store_preserves_null_total_and_migrates_legacy_not_null_table(tmp_path: Path) -> None:
    import sqlite3

    # 1. Fresh DB stores None (not 0.0) when total is missing
    db_path = tmp_path / "fresh.db"
    partial_claim = schemas.ClaimSummary.model_validate(_sample_claim_dict(total=None))
    store.save_extraction(
        doc_id="CLM-009",
        path="ocr",
        extracted=partial_claim,
        checks=checks.run_checks(partial_claim),
        db_path=db_path,
    )
    rows = store.fetch_extractions(db_path=db_path, path="ocr")
    assert len(rows) == 1
    assert rows[0]["total"] is None
    assert rows[0]["extracted"]["total"] is None

    # 2. Legacy DB with `total REAL NOT NULL` migrates cleanly without losing valid totals
    legacy_db = tmp_path / "legacy.db"
    with sqlite3.connect(legacy_db) as conn:
        conn.execute(
            """
            CREATE TABLE extractions (
                doc_id TEXT NOT NULL,
                path TEXT NOT NULL,
                document_type TEXT NOT NULL,
                facility TEXT NOT NULL,
                patient_name TEXT NOT NULL,
                member_id TEXT NOT NULL,
                payer TEXT NOT NULL,
                service_start_date TEXT NOT NULL,
                service_end_date TEXT NOT NULL,
                total REAL NOT NULL,
                extracted_json TEXT NOT NULL,
                needs_review INTEGER NOT NULL,
                review_reasons_json TEXT NOT NULL,
                check_codes_json TEXT NOT NULL,
                raw_ocr_text TEXT,
                model_name TEXT,
                extracted_at TEXT NOT NULL,
                PRIMARY KEY (doc_id, path)
            )
            """
        )
        valid_claim = schemas.ClaimSummary.model_validate(_sample_claim_dict())
        conn.execute(
            """
            INSERT INTO extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "CLM-001", "ocr", "claim_summary", valid_claim.facility, valid_claim.patient_name,
                valid_claim.member_id, valid_claim.payer, valid_claim.service_start_date,
                valid_claim.service_end_date, 4350.50, valid_claim.model_dump_json(),
                0, "[]", "[]", "ocr", "m", "2026-12-01T00:00:00Z",
            ),
        )
        conn.execute(
            """
            INSERT INTO extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                "REM-006", "ocr", "unreadable", "", "", "", "", "", "", 0.0, "{}",
                1, '["scan not readable"]', '["scan_not_readable"]', "raw", "m", "2026-12-01T00:00:00Z",
            ),
        )
        conn.commit()

    store.save_extraction(
        doc_id="CLM-009",
        path="ocr",
        extracted=partial_claim,
        checks=checks.run_checks(partial_claim),
        db_path=legacy_db,
    )
    migrated = {r["doc_id"]: r for r in store.fetch_extractions(db_path=legacy_db, path="ocr")}
    assert migrated["CLM-001"]["total"] == 4350.50
    assert migrated["REM-006"]["total"] is None
    assert migrated["CLM-009"]["total"] is None


@pytest.mark.live
def test_live_gemini_extracts_claim_summary_both_paths() -> None:
    """Opt-in live test (`pytest -m live`): extracts CLM-001 via OCR and image paths."""
    model_name = extract.load_gemini_model_name()
    model = extract.build_chat_model(model_name=model_name)

    ocr_text = Path("data/ocr/CLM-001.txt").read_text(encoding="utf-8")
    ocr_rec = extract.extract_from_ocr_text(doc_id="CLM-001", ocr_text=ocr_text, model=model)
    assert isinstance(ocr_rec.extracted, schemas.ClaimSummary)
    assert ocr_rec.api_calls == 2

    img_rec = extract.extract_from_image(
        doc_id="CLM-001",
        image_path=Path("data/scans/CLM-001.png"),
        model=model,
    )
    assert isinstance(img_rec.extracted, schemas.ClaimSummary)
    assert img_rec.api_calls == 2
