"""SQLite persistence for extracted documents, review flags, and check reasons."""

from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from checks import CheckFailure, CheckResult, compare_cross_path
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
    total REAL,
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

_REVIEWS_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS reviews (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL,
    decision TEXT NOT NULL CHECK (decision IN ('approve', 'correct', 'reject')),
    corrected_json TEXT,
    note TEXT NOT NULL,
    reviewer TEXT NOT NULL,
    reviewed_at TEXT NOT NULL
);
"""


def _migrate_nullable_total(conn: sqlite3.Connection) -> None:
    """Migrate legacy ``extractions`` tables where ``total`` had a ``NOT NULL`` constraint."""
    columns = conn.execute("PRAGMA table_info(extractions)").fetchall()
    total_col = next((col for col in columns if col[1] == "total"), None)
    if total_col is None or total_col[3] == 0:
        return

    conn.row_factory = sqlite3.Row
    existing_rows = conn.execute("SELECT * FROM extractions").fetchall()
    conn.execute("DROP TABLE IF EXISTS extractions__migrating")
    conn.execute(_SCHEMA_SQL.replace("CREATE TABLE IF NOT EXISTS extractions", "CREATE TABLE extractions__migrating", 1))
    for row in existing_rows:
        extracted = json.loads(row["extracted_json"])
        migrated_total = (
            row["total"]
            if isinstance(extracted, dict) and extracted and extracted.get("total") is not None
            else None
        )
        conn.execute(
            """
            INSERT INTO extractions__migrating (
                doc_id, path, document_type, facility, patient_name, member_id, payer,
                service_start_date, service_end_date, total, extracted_json,
                needs_review, review_reasons_json, check_codes_json,
                raw_ocr_text, model_name, extracted_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row["doc_id"],
                row["path"],
                row["document_type"],
                row["facility"],
                row["patient_name"],
                row["member_id"],
                row["payer"],
                row["service_start_date"],
                row["service_end_date"],
                migrated_total,
                row["extracted_json"],
                row["needs_review"],
                row["review_reasons_json"],
                row["check_codes_json"],
                row["raw_ocr_text"],
                row["model_name"],
                row["extracted_at"],
            ),
        )
    conn.execute("DROP TABLE extractions")
    conn.execute("ALTER TABLE extractions__migrating RENAME TO extractions")


def init_db(db_path: Path = DEFAULT_DB_PATH) -> None:
    """Create the SQLite database and ``extractions`` / ``reviews`` tables if needed."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.execute(_SCHEMA_SQL)
        _migrate_nullable_total(conn)
        conn.execute(_REVIEWS_SCHEMA_SQL)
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
                extracted.total if extracted is not None else None,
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


VALID_REVIEW_DECISIONS = ("approve", "correct", "reject")


def validate_review_decision(
    *,
    decision: str,
    corrected: dict[str, Any] | None = None,
    note: str = "",
    reviewer: str = "",
) -> dict[str, Any]:
    """Validate a human review decision payload before resuming or saving."""
    clean_decision = (decision or "").strip().lower()
    if clean_decision not in VALID_REVIEW_DECISIONS:
        raise ValueError(
            f"Invalid review decision {decision!r}; must be one of {VALID_REVIEW_DECISIONS}."
        )
    clean_note = (note or "").strip()
    clean_reviewer = (reviewer or "").strip() or "reviewer"
    if clean_decision == "correct":
        if not clean_note:
            raise ValueError("A non-empty note is required when submitting a 'correct' decision.")
        if not isinstance(corrected, dict) or not corrected:
            raise ValueError(
                "Non-empty corrected fields dict is required when submitting a 'correct' decision."
            )
    return {
        "decision": clean_decision,
        "corrected": corrected if clean_decision == "correct" else None,
        "note": clean_note,
        "reviewer": clean_reviewer,
    }


def save_review(
    *,
    doc_id: str,
    decision: str,
    corrected: dict[str, Any] | None = None,
    note: str = "",
    reviewer: str = "reviewer",
    db_path: Path = DEFAULT_DB_PATH,
) -> dict[str, Any]:
    """Append a human review row to ``reviews``. Never modifies ``extractions`` or prior reviews."""
    validated = validate_review_decision(
        decision=decision,
        corrected=corrected,
        note=note,
        reviewer=reviewer,
    )
    init_db(db_path)
    reviewed_at = datetime.now(timezone.utc).isoformat()
    corrected_json = (
        json.dumps(validated["corrected"], sort_keys=True)
        if validated["corrected"] is not None
        else None
    )
    with sqlite3.connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO reviews (doc_id, decision, corrected_json, note, reviewer, reviewed_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                doc_id,
                validated["decision"],
                corrected_json,
                validated["note"],
                validated["reviewer"],
                reviewed_at,
            ),
        )
        review_id = cursor.lastrowid
        conn.commit()
    return {
        "id": review_id,
        "doc_id": doc_id,
        "decision": validated["decision"],
        "corrected": validated["corrected"],
        "note": validated["note"],
        "reviewer": validated["reviewer"],
        "reviewed_at": reviewed_at,
    }


def fetch_reviews(
    db_path: Path = DEFAULT_DB_PATH,
    *,
    doc_id: str | None = None,
) -> list[dict[str, Any]]:
    """Fetch human review rows in chronological order (oldest first)."""
    if not db_path.exists():
        return []
    with sqlite3.connect(db_path) as conn:
        conn.row_factory = sqlite3.Row
        has_table = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='reviews'"
        ).fetchone()
        if not has_table:
            return []
        if doc_id is not None:
            rows = conn.execute(
                "SELECT * FROM reviews WHERE UPPER(doc_id) = UPPER(?) ORDER BY id ASC",
                (doc_id,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM reviews ORDER BY id ASC").fetchall()

    results: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["corrected"] = json.loads(item["corrected_json"]) if item["corrected_json"] else None
        results.append(item)
    return results


def fetch_latest_review(
    db_path: Path = DEFAULT_DB_PATH,
    *,
    doc_id: str,
) -> dict[str, Any] | None:
    """Return the most recent review row for ``doc_id``, or None."""
    reviews = fetch_reviews(db_path=db_path, doc_id=doc_id)
    return reviews[-1] if reviews else None


def _is_non_comparable_row(row: dict[str, Any]) -> bool:
    """Return True if a row is gated ('scan not readable') or errored and cannot be compared."""
    doc_type = row.get("document_type")
    codes = set(row.get("check_codes", []))
    return (
        doc_type in ("unreadable", "error")
        or "scan_not_readable" in codes
        or "extraction_error" in codes
        or not row.get("extracted")
    )


def apply_cross_path_checks(db_path: Path = DEFAULT_DB_PATH) -> dict[str, list[CheckFailure]]:
    """Compare OCR-path and image-path records per document in SQLite without changing stored values.

    - Any field disagreement sets ``needs_review=1`` on BOTH records and appends the
      disagreement reasons naming the field and both values.
    - Never picks a winner and never modifies any extracted field column or ``extracted_json``.
    - Gated (``scan not readable``) or errored records are skipped and left untouched.
    - Idempotent: re-running replaces any prior ``cross_path_disagreement`` entries cleanly.

    Returns a mapping ``{doc_id: [CheckFailure, ...]}`` for documents with disagreements.
    """
    rows = fetch_extractions(db_path=db_path)
    by_doc: dict[str, dict[str, dict[str, Any]]] = {}
    for row in rows:
        by_doc.setdefault(row["doc_id"], {})[row["path"]] = row

    disagreements_by_doc: dict[str, list[CheckFailure]] = {}

    with sqlite3.connect(db_path) as conn:
        for doc_id in sorted(by_doc.keys()):
            pair = by_doc[doc_id]
            ocr_row = pair.get("ocr")
            img_row = pair.get("image")
            if ocr_row is None or img_row is None:
                continue
            if _is_non_comparable_row(ocr_row) or _is_non_comparable_row(img_row):
                continue

            failures = compare_cross_path(ocr_row["extracted"], img_row["extracted"])
            if failures:
                disagreements_by_doc[doc_id] = failures

            for row in (ocr_row, img_row):
                # Keep all non-cross-path reasons/codes intact; replace only cross_path_disagreement entries
                kept_pairs = [
                    (code, reason)
                    for code, reason in zip(row["check_codes"], row["review_reasons"])
                    if code != "cross_path_disagreement"
                ]
                new_codes = [c for c, _ in kept_pairs] + [f.code for f in failures]
                new_reasons = [r for _, r in kept_pairs] + [f.reason for f in failures]
                new_needs_review = 1 if new_codes else 0

                conn.execute(
                    """
                    UPDATE extractions
                    SET needs_review = ?,
                        review_reasons_json = ?,
                        check_codes_json = ?
                    WHERE doc_id = ? AND path = ?
                    """,
                    (
                        new_needs_review,
                        json.dumps(new_reasons),
                        json.dumps(new_codes),
                        doc_id,
                        row["path"],
                    ),
                )
        conn.commit()

    return disagreements_by_doc


def main() -> None:
    parser = argparse.ArgumentParser(description="SQLite extraction store utilities.")
    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite store (default: {DEFAULT_DB_PATH})",
    )
    parser.add_argument(
        "--cross-path",
        action="store_true",
        help="Run cross-path (OCR vs. image) agreement checks on existing stored extractions.",
    )
    args = parser.parse_args()

    if args.cross_path:
        disagreements = apply_cross_path_checks(db_path=args.db_path)
        print(f"Cross-path check complete on '{args.db_path}': {len(disagreements)} documents flagged.")
        for doc_id, failures in sorted(disagreements.items()):
            print(f"  {doc_id} ({len(failures)} disagreements):")
            for f in failures:
                print(f"    - {f.reason}")


if __name__ == "__main__":
    main()
