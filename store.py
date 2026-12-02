"""SQLite persistence for extracted documents, review flags, and check reasons."""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from checks import CheckResult
from schemas import ExtractedDocument

DEFAULT_DB_PATH = Path("data/intake.db")

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS extractions (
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
);
"""


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create the SQLite database and ``extractions`` table if needed."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(_SCHEMA_SQL)
        conn.commit()


def save_extraction(
    *,
    doc_id: str,
    path: str,
    extracted: ExtractedDocument | None,
    checks: CheckResult,
    db_path: Path = DEFAULT_DB_PATH,
    raw_ocr_text: str | None = None,
    model_name: str | None = None,
) -> None:
    """Upsert an extracted document (or error record) along with ``needs_review`` and reasons."""
    init_db(db_path)
    now = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO extractions (
                doc_id, path, document_type, facility, patient_name, member_id, payer,
                service_start_date, service_end_date, total, extracted_json,
                needs_review, review_reasons_json, check_codes_json,
                raw_ocr_text, model_name, extracted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(doc_id, path) DO UPDATE SET
                document_type = excluded.document_type,
                facility = excluded.facility,
                patient_name = excluded.patient_name,
                member_id = excluded.member_id,
                payer = excluded.payer,
                service_start_date = excluded.service_start_date,
                service_end_date = excluded.service_end_date,
                total = excluded.total,
                extracted_json = excluded.extracted_json,
                needs_review = excluded.needs_review,
                review_reasons_json = excluded.review_reasons_json,
                check_codes_json = excluded.check_codes_json,
                raw_ocr_text = excluded.raw_ocr_text,
                model_name = excluded.model_name,
                extracted_at = excluded.extracted_at
            """,
            (
                doc_id,
                path,
                extracted.document_type
                if extracted is not None
                else ("unreadable" if "scan_not_readable" in checks.codes else "error"),
                (extracted.facility or "") if extracted is not None else "",
                (extracted.patient_name or "") if extracted is not None else "",
                (extracted.member_id or "") if extracted is not None else "",
                (extracted.payer or "") if extracted is not None else "",
                (extracted.service_start_date or "") if extracted is not None else "",
                (extracted.service_end_date or "") if extracted is not None else "",
                extracted.total if (extracted is not None and extracted.total is not None) else 0.0,
                extracted.model_dump_json() if extracted is not None else "{}",
                1 if checks.needs_review else 0,
                json.dumps(checks.reasons),
                json.dumps(checks.codes),
                raw_ocr_text,
                model_name,
                now,
            ),
        )
        conn.commit()


def fetch_extractions(
    db_path: Path = DEFAULT_DB_PATH,
    *,
    path: str | None = None,
) -> list[dict[str, Any]]:
    """Load stored extraction rows as dictionaries."""
    if not db_path.exists():
        return []
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        if path is not None:
            rows = conn.execute(
                "SELECT * FROM extractions WHERE path = ? ORDER BY doc_id",
                (path,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM extractions ORDER BY path, doc_id"
            ).fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["extracted"] = json.loads(item["extracted_json"])
        item["needs_review"] = bool(item["needs_review"])
        item["review_reasons"] = json.loads(item["review_reasons_json"])
        item["check_codes"] = json.loads(item["check_codes_json"])
        results.append(item)
    return results
