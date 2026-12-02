"""Offline and opt-in live tests for M3 (read-only SQLite tools, create_agent, conversation history).

Rule 3: Default tests are 100% offline using a fake chat model (no key, no network).
Live Gemini tests are marked ``@pytest.mark.live`` and opt-in via ``pytest -m live``.
"""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, ToolMessage

import agent
import checks
import extract
import schemas
import store


class RecordingFakeAgentModel(GenericFakeChatModel):
    """Offline fake chat model supporting ``bind_tools`` and recording every input message list."""

    seen_prompts: list[list[Any]] = []

    def bind_tools(self, tools: Any, **kwargs: Any) -> Any:
        return self

    def _generate(self, messages: Any, stop: Any = None, run_manager: Any = None, **kwargs: Any) -> Any:
        self.seen_prompts.append(list(messages))
        return super()._generate(messages, stop=stop, run_manager=run_manager, **kwargs)


def _seed_test_db(db_path: Path) -> None:
    """Populate a temporary SQLite store with a clean doc, a needs_review doc, and a gated doc."""
    clean_claim = schemas.ClaimSummary(
        claim_number="CLM-2026-1001",
        statement_date="2026-02-17",
        facility="Birchwood Skilled Nursing Center",
        patient_name="Frederick Davenport",
        member_id="SNF-598502-BG",
        payer="Midwest Mutual Health Plan",
        service_start_date="2026-02-06",
        service_end_date="2026-02-13",
        line_items=[
            schemas.LineItem(
                revenue_code="0191",
                description="Subacute Skilled Nursing Level I",
                units=11,
                amount=5046.25,
            ),
            schemas.LineItem(
                revenue_code="0440",
                description="Speech-Language Pathology",
                units=4,
                amount=814.00,
            ),
        ],
        total=5860.25,
    )
    store.save_extraction(
        doc_id="CLM-001",
        path="ocr",
        extracted=clean_claim,
        checks=checks.run_checks(clean_claim),
        db_path=db_path,
        raw_ocr_text="RAW OCR CLM-001",
        model_name="fake-model",
    )

    mismatch_claim = schemas.ClaimSummary(
        claim_number="CLM-2026-1006",
        statement_date="2026-05-09",
        facility="Cedar Creek Care Pavilion",
        patient_name="Dorothy Halvorsen",
        member_id="SNF-596792-BJ",
        payer="Prairie Star Medicare Advantage",
        service_start_date="2026-04-29",
        service_end_date="2026-05-07",
        line_items=[
            schemas.LineItem(
                revenue_code="0191",
                description="Subacute Skilled Nursing Level I",
                units=10,
                amount=4247.50,
            ),
            schemas.LineItem(
                revenue_code="0420",
                description="Physical Therapy - Visit",
                units=12,
                amount=1743.00,
            ),
        ],
        total=6115.50,  # +$125.00 mismatch
    )
    store.save_extraction(
        doc_id="CLM-006",
        path="ocr",
        extracted=mismatch_claim,
        checks=checks.run_checks(mismatch_claim),
        db_path=db_path,
        raw_ocr_text="RAW OCR CLM-006",
        model_name="fake-model",
    )

    # Gated document ("scan not readable") with raw OCR text present in DB that must NEVER leak
    gated_checks = checks.CheckResult(
        needs_review=True,
        failures=[checks.CheckFailure(code="scan_not_readable", reason="scan not readable")],
    )
    store.save_extraction(
        doc_id="REM-006",
        path="ocr",
        extracted=None,
        checks=gated_checks,
        db_path=db_path,
        raw_ocr_text="SECRET RAW OCR TEXT FOR REM-006 ARTHUR ALDRIDGE $5,645.76",
        model_name="fake-model",
    )


def test_readonly_sqlite_connection_rejects_writes(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    _seed_test_db(db_path)

    with agent._connect_readonly(db_path) as conn:
        with pytest.raises(sqlite3.OperationalError, match="readonly"):
            conn.execute("DELETE FROM extractions")


def test_each_tool_individually_and_gated_doc_isolation(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    _seed_test_db(db_path)

    tools = {t.name: t for t in agent.make_store_tools(db_path=db_path, path="ocr")}
    assert set(tools.keys()) == {"search_documents", "get_document", "list_needs_review"}

    # 1. search_documents
    search_res = json.loads(tools["search_documents"].invoke({"query": "Birchwood"}))
    assert [m["doc_id"] for m in search_res["matches"]] == ["CLM-001"]

    # Gated doc's raw OCR text must NOT match search_documents
    gated_search = json.loads(tools["search_documents"].invoke({"query": "ARTHUR ALDRIDGE"}))
    assert gated_search["matches"] == []

    # Searching by gated doc_id returns only not_readable summary
    rem6_search = json.loads(tools["search_documents"].invoke({"query": "REM-006"}))
    assert len(rem6_search["matches"]) == 1
    assert rem6_search["matches"][0]["status"] == "not_readable"
    assert rem6_search["matches"][0]["review_reasons"] == ["scan not readable"]

    # 2. get_document — normal extracted document
    clm6 = json.loads(tools["get_document"].invoke({"doc_id": "CLM-006"}))
    assert clm6["found"] is True
    assert clm6["needs_review"] is True
    assert clm6["extracted"]["patient_name"] == "Dorothy Halvorsen"
    assert len(clm6["extracted"]["line_items"]) == 2
    assert "raw_ocr_text" not in clm6

    # get_document — gated document never leaks raw OCR text or extracted fields
    rem6_raw = tools["get_document"].invoke({"doc_id": "REM-006"})
    assert "ARTHUR ALDRIDGE" not in rem6_raw
    assert "5,645.76" not in rem6_raw
    rem6 = json.loads(rem6_raw)
    assert rem6["found"] is True
    assert rem6["status"] == "not_readable"
    assert rem6["review_reasons"] == ["scan not readable"]
    assert "extracted" not in rem6

    # get_document — missing document
    missing = json.loads(tools["get_document"].invoke({"doc_id": "CLM-999"}))
    assert missing["found"] is False

    # 3. list_needs_review
    review = json.loads(tools["list_needs_review"].invoke({}))
    assert review["needs_review_count"] == 2
    assert [d["doc_id"] for d in review["documents"]] == ["CLM-006", "REM-006"]
    assert review["documents"][1]["status"] == "not_readable"


def test_agent_question_requiring_two_tool_calls(tmp_path: Path) -> None:
    """Offline test: question requires search_documents -> get_document (two tool calls)."""
    db_path = tmp_path / "intake.db"
    _seed_test_db(db_path)

    fake_model = RecordingFakeAgentModel(
        seen_prompts=[],
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_documents",
                            "args": {"query": "Dorothy Halvorsen"},
                            "id": "call_1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_document",
                            "args": {"doc_id": "CLM-006"},
                            "id": "call_2",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(
                    content=(
                        "Document CLM-006 (Dorothy Halvorsen) has 2 line items totaling $5,990.50 "
                        "against a printed total of $6,115.50, and is marked needs_review due to "
                        "a $125.00 line-items total mismatch."
                    )
                ),
            ]
        ),
    )

    compiled = agent.build_agent(model=fake_model, db_path=db_path, path="ocr")
    turn = agent.ask_agent(
        compiled,
        "What line items are on Dorothy Halvorsen's claim and why is it flagged?",
        thread_id="t-two-tools",
    )

    assert [tc["name"] for tc in turn.tool_calls] == ["search_documents", "get_document"]
    assert turn.tool_calls[0]["args"] == {"query": "Dorothy Halvorsen"}
    assert turn.tool_calls[1]["args"] == {"doc_id": "CLM-006"}
    assert "CLM-006" in turn.answer

    # Verify both real ToolMessages actually reached the model with SQLite data
    final_prompt_msgs = fake_model.seen_prompts[-1]
    tool_msgs = [m for m in final_prompt_msgs if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 2
    assert "Cedar Creek Care Pavilion" in tool_msgs[0].content
    assert "Physical Therapy - Visit" in tool_msgs[1].content


def test_agent_question_store_cannot_answer(tmp_path: Path) -> None:
    """Offline test: store has no matching document, agent says so."""
    db_path = tmp_path / "intake.db"
    _seed_test_db(db_path)

    fake_model = RecordingFakeAgentModel(
        seen_prompts=[],
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "search_documents",
                            "args": {"query": "Zelda Montgomery"},
                            "id": "call_1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(
                    content="The document store does not contain any records for Zelda Montgomery."
                ),
            ]
        ),
    )

    compiled = agent.build_agent(model=fake_model, db_path=db_path, path="ocr")
    turn = agent.ask_agent(
        compiled,
        "What is the total paid amount for Zelda Montgomery?",
        thread_id="t-missing",
    )

    assert [tc["name"] for tc in turn.tool_calls] == ["search_documents"]
    assert "does not contain" in turn.answer.lower()

    tool_msgs = [m for m in fake_model.seen_prompts[-1] if isinstance(m, ToolMessage)]
    assert len(tool_msgs) == 1
    assert '"matches": []' in tool_msgs[0].content


def test_agent_keeps_conversation_history_within_thread(tmp_path: Path) -> None:
    """Offline test: InMemorySaver retains turn 1 history on turn 2 for the same thread_id."""
    db_path = tmp_path / "intake.db"
    _seed_test_db(db_path)

    fake_model = RecordingFakeAgentModel(
        seen_prompts=[],
        messages=iter(
            [
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "list_needs_review",
                            "args": {},
                            "id": "call_1",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(content="Documents needing review: CLM-006 and REM-006."),
                AIMessage(
                    content="",
                    tool_calls=[
                        {
                            "name": "get_document",
                            "args": {"doc_id": "REM-006"},
                            "id": "call_2",
                            "type": "tool_call",
                        }
                    ],
                ),
                AIMessage(
                    content="REM-006 is marked needs_review because the scan is not readable."
                ),
            ]
        ),
    )

    compiled = agent.build_agent(model=fake_model, db_path=db_path, path="ocr")
    turn1 = agent.ask_agent(compiled, "Which documents need review?", thread_id="session-1")
    turn2 = agent.ask_agent(compiled, "Tell me about the second one.", thread_id="session-1")

    assert [tc["name"] for tc in turn1.tool_calls] == ["list_needs_review"]
    assert [tc["name"] for tc in turn2.tool_calls] == ["get_document"]
    assert "REM-006" in turn2.answer
    assert "not readable" in turn2.answer.lower()

    # Turn 2's prompt must include turn 1's question & answer from InMemorySaver
    turn2_prompt_text = " ".join(str(m.content) for m in fake_model.seen_prompts[-1])
    assert "Which documents need review?" in turn2_prompt_text
    assert "Documents needing review: CLM-006 and REM-006." in turn2_prompt_text


def _make_claim_for_cross_path(*, units_line1: int = 11) -> schemas.ClaimSummary:
    return schemas.ClaimSummary(
        claim_number="CLM-2026-1005",
        statement_date="2026-04-20",
        facility="Birchwood Skilled Nursing Center",
        patient_name="Gladys Fairchild",
        member_id="SNF-712345-KL",
        payer="Midwest Mutual Health Plan",
        service_start_date="2026-04-08",
        service_end_date="2026-04-18",
        line_items=[
            schemas.LineItem(
                revenue_code="0191",
                description="Subacute Skilled Nursing Level I",
                units=units_line1,
                amount=4400.00,
            ),
            schemas.LineItem(
                revenue_code="0420",
                description="Physical Therapy - Visit",
                units=4,
                amount=600.00,
            ),
        ],
        total=5000.00,
    )


def test_cross_path_disagreement_flags_both_without_mutating_values(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    ocr_doc = _make_claim_for_cross_path(units_line1=16)
    img_doc = _make_claim_for_cross_path(units_line1=11)

    store.save_extraction(
        doc_id="CLM-005", path="ocr", extracted=ocr_doc, checks=checks.run_checks(ocr_doc), db_path=db_path
    )
    store.save_extraction(
        doc_id="CLM-005", path="image", extracted=img_doc, checks=checks.run_checks(img_doc), db_path=db_path
    )

    # Before cross-path check, both passed single-path checks silently
    assert all(not r["needs_review"] for r in store.fetch_extractions(db_path=db_path))

    disagreements = store.apply_cross_path_checks(db_path=db_path)
    assert list(disagreements.keys()) == ["CLM-005"]
    expected_reason = "units on line 1: OCR path says 16, image path says 11"
    assert [f.reason for f in disagreements["CLM-005"]] == [expected_reason]

    rows = {r["path"]: r for r in store.fetch_extractions(db_path=db_path)}
    assert rows["ocr"]["needs_review"] is True
    assert rows["image"]["needs_review"] is True
    assert rows["ocr"]["review_reasons"] == [expected_reason]
    assert rows["image"]["review_reasons"] == [expected_reason]
    assert rows["ocr"]["check_codes"] == ["cross_path_disagreement"]
    assert rows["image"]["check_codes"] == ["cross_path_disagreement"]

    # Rule 4: never pick a winner and never change stored values
    assert rows["ocr"]["extracted"]["line_items"][0]["units"] == 16
    assert rows["image"]["extracted"]["line_items"][0]["units"] == 11

    # Idempotent if re-run
    store.apply_cross_path_checks(db_path=db_path)
    rows_again = {r["path"]: r for r in store.fetch_extractions(db_path=db_path)}
    assert rows_again["ocr"]["review_reasons"] == [expected_reason]
    assert rows_again["image"]["review_reasons"] == [expected_reason]


def test_cross_path_agreement_keeps_both_clean(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    doc = _make_claim_for_cross_path(units_line1=11)

    store.save_extraction(
        doc_id="CLM-005", path="ocr", extracted=doc, checks=checks.run_checks(doc), db_path=db_path
    )
    store.save_extraction(
        doc_id="CLM-005", path="image", extracted=doc, checks=checks.run_checks(doc), db_path=db_path
    )

    disagreements = store.apply_cross_path_checks(db_path=db_path)
    assert disagreements == {}

    rows = {r["path"]: r for r in store.fetch_extractions(db_path=db_path)}
    assert rows["ocr"]["needs_review"] is False
    assert rows["image"]["needs_review"] is False
    assert rows["ocr"]["review_reasons"] == []
    assert rows["image"]["review_reasons"] == []


def test_cross_path_skips_gated_document_and_keeps_scan_not_readable(tmp_path: Path) -> None:
    db_path = tmp_path / "intake.db"
    gated_checks = checks.CheckResult(
        needs_review=True,
        failures=[checks.CheckFailure(code="scan_not_readable", reason="scan not readable")],
    )
    store.save_extraction(
        doc_id="REM-006",
        path="ocr",
        extracted=None,
        checks=gated_checks,
        db_path=db_path,
        raw_ocr_text="unreadable fragment",
    )
    img_doc = _make_claim_for_cross_path(units_line1=11)
    store.save_extraction(
        doc_id="REM-006",
        path="image",
        extracted=img_doc,
        checks=checks.run_checks(img_doc),
        db_path=db_path,
    )

    disagreements = store.apply_cross_path_checks(db_path=db_path)
    assert disagreements == {}

    rows = {r["path"]: r for r in store.fetch_extractions(db_path=db_path)}
    assert rows["ocr"]["needs_review"] is True
    assert rows["ocr"]["review_reasons"] == ["scan not readable"]
    assert rows["ocr"]["check_codes"] == ["scan_not_readable"]
    assert rows["image"]["needs_review"] is False
    assert rows["image"]["review_reasons"] == []


def test_search_documents_ignores_json_keys_escapes_wildcards_and_preserves_null_total(
    tmp_path: Path,
) -> None:
    db_path = tmp_path / "intake.db"
    _seed_test_db(db_path)

    partial_claim = schemas.ClaimSummary(
        claim_number="CLM-2026-1009",
        statement_date="2026-06-01",
        facility="Oak Hollow Health & Rehab",
        patient_name="Norman Whitaker",
        member_id="SNF-222333-AB",
        payer="Heartland Senior Care Insurance",
        service_start_date="2026-05-20",
        service_end_date="2026-05-25",
        line_items=[
            schemas.LineItem(
                revenue_code="0191",
                description="Subacute Skilled Nursing Level I",
                units=5,
                amount=2000.00,
            )
        ],
        total=None,
    )
    store.save_extraction(
        doc_id="CLM-009",
        path="ocr",
        extracted=partial_claim,
        checks=checks.run_checks(partial_claim),
        db_path=db_path,
    )

    tools = {t.name: t for t in agent.make_store_tools(db_path=db_path, path="ocr")}

    # JSON keys and SQL LIKE wildcards must not match documents
    # ("CLM_001" would match "CLM-001" under unescaped SQL LIKE, but must not match literally)
    for non_matching in ("revenue_code", "line_items", "units", "%", "CLM_001"):
        res = json.loads(tools["search_documents"].invoke({"query": non_matching}))
        assert res["matches"] == [], f"Unexpected match for query {non_matching!r}"

    # Multi-word search across distinct fields and line-item values still match
    cross_field = json.loads(tools["search_documents"].invoke({"query": "Birchwood Davenport"}))
    assert [m["doc_id"] for m in cross_field["matches"]] == ["CLM-001"]

    by_rev = json.loads(tools["search_documents"].invoke({"query": "0440"}))
    assert [m["doc_id"] for m in by_rev["matches"]] == ["CLM-001"]

    # Partial extraction with total=None reports null (not 0.0) in summary output
    partial_res = json.loads(tools["search_documents"].invoke({"query": "Norman Whitaker"}))
    assert len(partial_res["matches"]) == 1
    assert partial_res["matches"][0]["doc_id"] == "CLM-009"
    assert partial_res["matches"][0]["total"] is None


def test_chat_loop_handles_ask_agent_errors_without_crashing(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import chat

    inputs = iter(["First question", "Second question", "exit"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(inputs))
    monkeypatch.setattr(chat, "load_gemini_model_name", lambda: "fake-model")
    monkeypatch.setattr(chat, "build_chat_model", lambda model_name=None: object())
    monkeypatch.setattr(chat, "build_agent", lambda **kwargs: object())

    calls: list[str] = []

    def fake_ask_agent(_agent: Any, question: str, *, thread_id: str = "default") -> agent.AgentTurn:
        calls.append(question)
        if len(calls) == 1:
            raise RuntimeError("503 UNAVAILABLE")
        return agent.AgentTurn(
            question=question,
            answer="Recovered cleanly on CLM-001.",
            tool_calls=[{"name": "get_document", "args": {"doc_id": "CLM-001"}}],
        )

    monkeypatch.setattr(chat, "ask_agent", fake_ask_agent)
    chat.run_chat_loop(show_tools=True)

    captured = capsys.readouterr().out
    assert calls == ["First question", "Second question"]
    assert "[error] RuntimeError: 503 UNAVAILABLE" in captured
    assert "Recovered cleanly on CLM-001." in captured
    assert "Goodbye." in captured


@pytest.mark.live
def test_live_agent_lists_needs_review_and_handles_gated_doc() -> None:
    """Opt-in live test (`pytest -m live`): runs create_agent over data/intake.db."""
    model_name = extract.load_gemini_model_name()
    model = extract.build_chat_model(model_name=model_name)
    compiled = agent.build_agent(model=model, db_path=store.DEFAULT_DB_PATH, path="ocr")

    turn = agent.ask_agent(compiled, "What is on document REM-006?", thread_id="live-test")
    assert any(tc["name"] in {"get_document", "search_documents", "list_needs_review"} for tc in turn.tool_calls)
    assert "REM-006" in turn.answer
    assert "not readable" in turn.answer.lower()
