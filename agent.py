"""LangChain 1.x SQLite document intake agent (M3).

Uses verified LangChain 1.5.2 APIs (see ``docs/VERIFIED.md``):
- ``langchain.agents.create_agent`` (keyword-only ``system_prompt`` and ``checkpointer``)
- ``langgraph.checkpoint.memory.InMemorySaver`` for multi-turn conversation history
- Three read-only tools over the SQLite store (opened with SQLite ``?mode=ro``):
  ``search_documents(query)``, ``get_document(doc_id)``, and ``list_needs_review()``.
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain.agents import create_agent
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.tools import BaseTool, tool
from langgraph.checkpoint.memory import InMemorySaver

from store import DEFAULT_DB_PATH

DEFAULT_AGENT_PATH = "ocr"

AGENT_SYSTEM_PROMPT = (
    "You are an assistant for skilled nursing facility (SNF) billing document intake. "
    "You have three read-only tools over the local SQLite document store: "
    "search_documents(query), get_document(doc_id), and list_needs_review().\n\n"
    "Rules you must always follow:\n"
    "1. Answer ONLY from facts returned by your tool calls. Never guess, invent, or rely on outside knowledge.\n"
    "2. Always name the exact document ID(s) (for example, CLM-001 or REM-006) that you used in your answer.\n"
    "3. If the store does not contain the requested document or fact, state clearly that the store does not have the answer.\n"
    "4. If a document has status 'not_readable' or review reason 'scan not readable' (stopped by the readability gate), "
    "report ONLY that the document is not readable and marked needs_review ('scan not readable'). "
    "Never summarize, reconstruct, or guess its contents.\n"
    "5. When discussing a needs_review document, report its needs_review status and review reasons verbatim. "
    "Never recalculate or alter any stored value to make a check pass.\n"
    "6. If latest_review is present on a document, never merge it into the extracted fields. "
    "Explicitly state which values come from the raw extraction and which come from the human review "
    "(decision, reviewer, timestamp, note, and corrected fields)."
)


@dataclass(frozen=True)
class AgentTurn:
    """Structured result of a single user turn with the agent."""

    question: str
    answer: str
    tool_calls: list[dict[str, Any]]


def _connect_readonly(db_path: Path) -> sqlite3.Connection:
    """Open the SQLite database strictly in read-only mode (``?mode=ro``)."""
    resolved = db_path.resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"SQLite store not found: {resolved}")
    conn = sqlite3.connect(f"file:{resolved.as_posix()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _is_gated_row(row: sqlite3.Row) -> bool:
    check_codes = json.loads(row["check_codes_json"])
    return row["document_type"] == "unreadable" or "scan_not_readable" in check_codes


def _extract_json_values(obj: Any) -> list[str]:
    """Recursively collect scalar values (never dict keys) from extracted JSON."""
    values: list[str] = []
    if obj is None:
        return values
    if isinstance(obj, dict):
        for val in obj.values():
            values.extend(_extract_json_values(val))
    elif isinstance(obj, list):
        for item in obj:
            values.extend(_extract_json_values(item))
    else:
        text = str(obj).strip()
        if text:
            values.append(text.lower())
    return values


def _row_search_haystacks(row: sqlite3.Row) -> list[str]:
    """Collect lowercase searchable field values for a row, never touching raw OCR text."""
    haystacks: list[str] = []
    for col in ("doc_id", "document_type"):
        val = row[col]
        if val:
            haystacks.append(str(val).lower())

    if _is_gated_row(row):
        return haystacks

    for col in (
        "facility",
        "patient_name",
        "member_id",
        "payer",
        "service_start_date",
        "service_end_date",
    ):
        val = row[col]
        if val:
            haystacks.append(str(val).lower())

    extracted = json.loads(row["extracted_json"])
    haystacks.extend(_extract_json_values(extracted))
    return haystacks


def _format_summary_row(row: sqlite3.Row) -> dict[str, Any]:
    review_reasons = json.loads(row["review_reasons_json"])
    if _is_gated_row(row):
        return {
            "doc_id": row["doc_id"],
            "path": row["path"],
            "status": "not_readable",
            "needs_review": True,
            "review_reasons": review_reasons,
        }
    extracted = json.loads(row["extracted_json"])
    summary_total = (
        None
        if isinstance(extracted, dict) and "total" in extracted and extracted["total"] is None
        else row["total"]
    )
    return {
        "doc_id": row["doc_id"],
        "path": row["path"],
        "document_type": row["document_type"],
        "facility": row["facility"],
        "patient_name": row["patient_name"],
        "member_id": row["member_id"],
        "payer": row["payer"],
        "service_start_date": row["service_start_date"],
        "service_end_date": row["service_end_date"],
        "total": summary_total,
        "needs_review": bool(row["needs_review"]),
        "review_reasons": review_reasons,
    }


def _fetch_latest_review_readonly(
    conn: sqlite3.Connection, doc_id: str
) -> dict[str, Any] | None:
    """Read the latest human review row for ``doc_id`` over an existing read-only connection."""
    has_table = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews'"
    ).fetchone()
    if not has_table:
        return None
    row = conn.execute(
        "SELECT decision, corrected_json, note, reviewer, reviewed_at "
        "FROM reviews WHERE UPPER(doc_id) = UPPER(?) ORDER BY id DESC LIMIT 1",
        (doc_id,),
    ).fetchone()
    if row is None:
        return None
    return {
        "decision": row["decision"],
        "corrected_fields": json.loads(row["corrected_json"]) if row["corrected_json"] else None,
        "note": row["note"],
        "reviewer": row["reviewer"],
        "reviewed_at": row["reviewed_at"],
    }


def _format_detail_row(
    row: sqlite3.Row,
    latest_review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    review_reasons = json.loads(row["review_reasons_json"])
    check_codes = json.loads(row["check_codes_json"])
    if _is_gated_row(row):
        return {
            "found": True,
            "doc_id": row["doc_id"],
            "path": row["path"],
            "status": "not_readable",
            "needs_review": True,
            "review_reasons": review_reasons,
            "note": (
                "Scan not readable: stopped by the OCR readability gate. "
                "No fields were extracted; do not summarize or infer contents."
            ),
            "latest_review": latest_review,
        }
    return {
        "found": True,
        "doc_id": row["doc_id"],
        "path": row["path"],
        "document_type": row["document_type"],
        "needs_review": bool(row["needs_review"]),
        "review_reasons": review_reasons,
        "check_codes": check_codes,
        "extracted": json.loads(row["extracted_json"]),
        "latest_review": latest_review,
    }


def make_store_tools(
    db_path: Path = DEFAULT_DB_PATH,
    *,
    path: str | None = DEFAULT_AGENT_PATH,
) -> list[BaseTool]:
    """Create the three read-only SQLite tools scoped to ``db_path`` and optional ``path``."""
    effective_path = None if path in (None, "all") else path

    @tool
    def search_documents(query: str) -> str:
        """Search extracted billing documents by patient name, facility, payer, member ID, doc ID, revenue code, date, or service description.

        Read-only. Returns matching document summaries (including doc_id and needs_review status).
        """
        cleaned = query.strip()
        if not cleaned:
            return json.dumps({"matches": [], "message": "Empty search query."})

        with _connect_readonly(db_path) as conn:
            if effective_path is not None:
                all_rows = conn.execute(
                    "SELECT * FROM extractions WHERE path = ? ORDER BY doc_id, path",
                    (effective_path,),
                ).fetchall()
            else:
                all_rows = conn.execute(
                    "SELECT * FROM extractions ORDER BY doc_id, path"
                ).fetchall()

        phrase = cleaned.lower()
        indexed_rows = [(r, _row_search_haystacks(r)) for r in all_rows]
        rows = [r for r, haystacks in indexed_rows if any(phrase in text for text in haystacks)]

        # Fallback: if multi-word phrase had no match, match rows containing all tokens
        if not rows:
            tokens = [tok for tok in phrase.split() if len(tok) >= 2]
            if len(tokens) > 1:
                rows = [
                    r
                    for r, haystacks in indexed_rows
                    if all(any(tok in text for text in haystacks) for tok in tokens)
                ]

        matches = [_format_summary_row(r) for r in rows]
        if not matches:
            return json.dumps(
                {"matches": [], "message": f"No documents matched query '{cleaned}'."}
            )
        return json.dumps({"matches": matches}, indent=2)

    @tool
    def get_document(doc_id: str) -> str:
        """Fetch full structured details (metadata, line items, total, needs_review status and reasons) plus latest human review (if any, kept separate from the extraction) for a specific document ID such as 'CLM-001' or 'REM-006'.

        Read-only. For gated unreadable scans, returns only the 'not_readable' status and never raw OCR text.
        """
        cleaned = doc_id.strip()
        with _connect_readonly(db_path) as conn:
            if effective_path is not None:
                rows = conn.execute(
                    "SELECT * FROM extractions WHERE UPPER(doc_id) = UPPER(?) AND path = ? ORDER BY path",
                    (cleaned, effective_path),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM extractions WHERE UPPER(doc_id) = UPPER(?) ORDER BY path",
                    (cleaned,),
                ).fetchall()
            latest_review = _fetch_latest_review_readonly(conn, cleaned) if rows else None

        if not rows:
            return json.dumps(
                {
                    "found": False,
                    "doc_id": cleaned,
                    "message": f"Document '{cleaned}' was not found in the store.",
                }
            )
        if len(rows) == 1:
            return json.dumps(_format_detail_row(rows[0], latest_review=latest_review), indent=2)
        return json.dumps(
            {
                "found": True,
                "documents": [_format_detail_row(r, latest_review=latest_review) for r in rows],
            },
            indent=2,
        )

    @tool
    def list_needs_review() -> str:
        """List all documents currently marked needs_review=True along with their doc_id and stored review reasons.

        Read-only.
        """
        with _connect_readonly(db_path) as conn:
            if effective_path is not None:
                rows = conn.execute(
                    "SELECT * FROM extractions WHERE needs_review = 1 AND path = ? ORDER BY doc_id",
                    (effective_path,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM extractions WHERE needs_review = 1 ORDER BY doc_id, path"
                ).fetchall()

        items = [_format_summary_row(r) for r in rows]
        return json.dumps({"needs_review_count": len(items), "documents": items}, indent=2)

    return [search_documents, get_document, list_needs_review]


def build_agent(
    *,
    model: BaseChatModel,
    db_path: Path = DEFAULT_DB_PATH,
    path: str | None = DEFAULT_AGENT_PATH,
    checkpointer: InMemorySaver | None = None,
) -> Any:
    """Build the LangChain v1 ``create_agent`` graph with read-only SQLite tools and memory."""
    tools = make_store_tools(db_path=db_path, path=path)
    saver = checkpointer if checkpointer is not None else InMemorySaver()
    return create_agent(
        model=model,
        tools=tools,
        system_prompt=AGENT_SYSTEM_PROMPT,
        checkpointer=saver,
    )


def _extract_text_content(content: Any) -> str:
    """Normalize LangChain v1 ``AIMessage.content`` (str or content-block list) to plain text."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict) and block.get("type") == "text":
                text = block.get("text", "")
                if text:
                    parts.append(str(text))
        return "\n".join(parts).strip()
    return str(content).strip()


def ask_agent(
    agent: Any,
    question: str,
    *,
    thread_id: str = "default",
) -> AgentTurn:
    """Send one user turn on ``thread_id`` and return the answer plus tools called in this turn."""
    result = agent.invoke(
        {"messages": [{"role": "user", "content": question}]},
        config={"configurable": {"thread_id": thread_id}},
    )
    messages = result["messages"]

    # Slice to messages produced during THIS turn (after the final HumanMessage)
    last_human_idx = -1
    for idx, msg in enumerate(messages):
        if isinstance(msg, HumanMessage):
            last_human_idx = idx
    turn_messages = messages[last_human_idx + 1 :] if last_human_idx >= 0 else messages

    tool_calls: list[dict[str, Any]] = []
    answer = ""
    for msg in turn_messages:
        if isinstance(msg, AIMessage):
            for tc in msg.tool_calls:
                tool_calls.append({"name": tc["name"], "args": tc["args"]})
            text = _extract_text_content(msg.content)
            if text:
                answer = text

    return AgentTurn(question=question, answer=answer, tool_calls=tool_calls)
