"""CLI to inspect paused documents and submit human review decisions (M5).

Examples:
    python review.py --list
    python review.py --list --db-path data/intake_hard.db
    python review.py --doc CLM-006 --approve --note "Verified" --reviewer "Jon"
    python review.py --doc CLM-006 --reject --note "Duplicate scan" --reviewer "Jon"
    python review.py --doc CLM-006 --correct fix.json --note "Verified total" --reviewer "Jon"
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import pipeline
import store


def format_queue_table(paused: list[pipeline.PausedDocument]) -> str:
    if not paused:
        return "Review queue is empty (0 paused documents)."

    critical_docs = sum(1 for item in paused if item.highest_severity == "critical")
    minor_only_docs = sum(1 for item in paused if item.highest_severity == "minor")

    lines = [
        f"Paused documents: {len(paused)} ({critical_docs} critical, {minor_only_docs} minor only)",
        "",
        "| Doc ID | Severity | Critical | Minor | Reasons |",
        "| --- | --- | --- | --- | --- |",
    ]
    for item in paused:
        reasons = item.payload.get("reasons", [])
        reason_summary = "; ".join(
            f"[{r['severity']}/{r['path']}] {str(r['reason']).replace('|', '/')}"
            for r in reasons
        )
        lines.append(
            f"| {item.doc_id} | {item.highest_severity} | {item.critical_count} | "
            f"{item.minor_count} | {reason_summary} |"
        )
    return "\n".join(lines)


def _load_correction_file(path: Path) -> dict[str, Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data:
        raise ValueError(f"Correction file '{path}' must contain a non-empty JSON object.")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(
        description="List paused intake documents or submit a review decision to resume the graph."
    )
    parser.add_argument("--db-path", type=Path, default=store.DEFAULT_DB_PATH)
    parser.add_argument("--list", action="store_true", help="Show paused documents, critical first.")
    parser.add_argument("--doc", type=str, help="Document ID to review (e.g., CLM-006).")

    decision_group = parser.add_mutually_exclusive_group()
    decision_group.add_argument("--approve", action="store_true", help="Approve the document.")
    decision_group.add_argument("--reject", action="store_true", help="Reject the document.")
    decision_group.add_argument(
        "--correct",
        type=Path,
        metavar="FILE_JSON",
        help="Submit corrected fields from a JSON file (requires --note).",
    )

    parser.add_argument("--note", type=str, default="", help="Review note (required for --correct).")
    parser.add_argument("--reviewer", type=str, default="reviewer", help="Reviewer name.")
    args = parser.parse_args()

    if args.list:
        paused = pipeline.list_paused_documents(db_path=args.db_path)
        print(format_queue_table(paused))
        return

    if not args.doc:
        parser.error("Provide either --list or --doc <DOC_ID> with --approve / --reject / --correct.")

    if args.approve:
        decision = "approve"
        corrected = None
    elif args.reject:
        decision = "reject"
        corrected = None
    elif args.correct is not None:
        decision = "correct"
        corrected = _load_correction_file(args.correct)
    else:
        parser.error("Provide one of --approve, --reject, or --correct <FILE_JSON>.")

    outcome = pipeline.resume_document(
        args.doc,
        decision=decision,
        corrected=corrected,
        note=args.note,
        reviewer=args.reviewer,
        db_path=args.db_path,
    )
    print(f"{outcome.doc_id}: resumed -> {outcome.status.upper()} (reviewer={args.reviewer})")


if __name__ == "__main__":
    main()
