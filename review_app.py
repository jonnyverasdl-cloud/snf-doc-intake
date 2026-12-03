"""Local FastAPI review queue UI & API for paused LangGraph intake documents (M6).

Synthetic data. Local demo only. Bound strictly to 127.0.0.1 with no authentication.
All review decisions resume the LangGraph StateGraph via ``pipeline.resume_document``;
this module never writes directly to SQLite.

Usage:
    python review_app.py --db-path data/intake.db
    python review_app.py --db-path data/intake_hard.db --scans-dir data/scans_hard
"""

from __future__ import annotations

import argparse
import math
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

import checks
import pipeline
import schemas
import store

STATIC_DIR = Path(__file__).resolve().parent / "static"

_CLAIM_TOP_FIELDS = (
    "claim_number",
    "statement_date",
    "facility",
    "patient_name",
    "member_id",
    "payer",
    "service_start_date",
    "service_end_date",
    "total",
)

_REMITTANCE_TOP_FIELDS = (
    "remittance_number",
    "payment_date",
    "eft_trace_number",
    "facility",
    "patient_name",
    "member_id",
    "payer",
    "service_start_date",
    "service_end_date",
    "total",
)

_STR_FIELDS = frozenset(
    {
        "document_type",
        "claim_number",
        "statement_date",
        "remittance_number",
        "payment_date",
        "eft_trace_number",
        "facility",
        "patient_name",
        "member_id",
        "payer",
        "service_start_date",
        "service_end_date",
        "revenue_code",
        "description",
    }
)
_FLOAT_FIELDS = frozenset({"total", "amount"})
_INT_FIELDS = frozenset({"units"})

_DECISION_TO_STATUS = {
    "approve": "approved",
    "correct": "corrected",
    "reject": "rejected",
}


class DecisionRequest(BaseModel):
    decision: str = Field(..., description="One of 'approve', 'correct', or 'reject'.")
    reviewer: str = Field(default="reviewer", description="Reviewer name.")
    note: str = Field(default="", description="Review note (required for 'correct').")
    corrected: dict[str, Any] | None = Field(
        default=None,
        description="Schema-validated corrected fields (required for 'correct').",
    )


def _schema_for_doc_type(document_type: str | None) -> type[schemas.ClaimSummary] | type[schemas.RemittanceAdvice] | None:
    if document_type == "claim_summary":
        return schemas.ClaimSummary
    if document_type == "remittance_advice":
        return schemas.RemittanceAdvice
    return None


def _check_scalar_type(field_name: str, value: Any) -> Any:
    if value is None:
        return None
    if field_name in _STR_FIELDS:
        if not isinstance(value, str):
            raise ValueError(
                f"Field '{field_name}' must be a string (got {type(value).__name__})."
            )
        return value
    if field_name in _FLOAT_FIELDS:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(
                f"Field '{field_name}' must be a number (got {type(value).__name__})."
            )
        num = float(value)
        if not math.isfinite(num):
            raise ValueError(f"Field '{field_name}' must be a finite number.")
        return num
    if field_name in _INT_FIELDS:
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(
                f"Field '{field_name}' must be an integer (got {type(value).__name__})."
            )
        return value
    return value


def validate_correction_against_schema(
    document_type: str | None,
    corrected: dict[str, Any],
) -> dict[str, Any]:
    """Strictly validate corrected field names and types against the document's Pydantic schema."""
    if not isinstance(corrected, dict) or not corrected:
        raise ValueError("Corrected fields must be a non-empty JSON object.")

    schema_cls = _schema_for_doc_type(document_type)
    if schema_cls is not None:
        allowed_fields = set(schema_cls.model_fields.keys())
        schema_label = schema_cls.__name__
    else:
        allowed_fields = set(schemas.ClaimSummary.model_fields.keys()) | set(
            schemas.RemittanceAdvice.model_fields.keys()
        )
        schema_label = "ClaimSummary/RemittanceAdvice"

    cleaned: dict[str, Any] = {}
    line_item_allowed = set(schemas.LineItem.model_fields.keys())

    for key, val in corrected.items():
        if key not in allowed_fields:
            raise ValueError(
                f"Unknown field '{key}' for {schema_label}. "
                f"Allowed fields: {', '.join(sorted(allowed_fields))}."
            )
        if key == "document_type":
            expected_dt = document_type if schema_cls is not None else None
            if not isinstance(val, str) or val not in ("claim_summary", "remittance_advice"):
                raise ValueError(
                    "Field 'document_type' must be 'claim_summary' or 'remittance_advice'."
                )
            if expected_dt is not None and val != expected_dt:
                raise ValueError(
                    f"Field 'document_type' cannot be changed from '{expected_dt}' to '{val}'."
                )
            cleaned[key] = val
            continue

        if key == "line_items":
            if not isinstance(val, list):
                raise ValueError(
                    f"Field 'line_items' must be a list of line item objects (got {type(val).__name__})."
                )
            cleaned_items: list[dict[str, Any]] = []
            for idx, item in enumerate(val):
                if not isinstance(item, dict):
                    raise ValueError(
                        f"Field 'line_items[{idx}]' must be an object (got {type(item).__name__})."
                    )
                cleaned_item: dict[str, Any] = {}
                for sub_key, sub_val in item.items():
                    if sub_key not in line_item_allowed:
                        raise ValueError(
                            f"Unknown field 'line_items[{idx}].{sub_key}'. "
                            f"Allowed line item fields: {', '.join(sorted(line_item_allowed))}."
                        )
                    cleaned_item[sub_key] = _check_scalar_type(sub_key, sub_val)
                # Confirm Pydantic LineItem accepts the cleaned item
                schemas.LineItem.model_validate(cleaned_item)
                cleaned_items.append(cleaned_item)
            cleaned["line_items"] = cleaned_items
            continue

        cleaned[key] = _check_scalar_type(key, val)

    # Validate the partial correction dict against the document's Pydantic model
    if schema_cls is not None:
        schema_cls.model_validate(cleaned)

    return cleaned


def _waiting_seconds(created_at: str | None) -> int | None:
    if not created_at:
        return None
    try:
        ts = datetime.fromisoformat(created_at.replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        delta = datetime.now(timezone.utc) - ts
        return max(0, int(delta.total_seconds()))
    except ValueError:
        return None


def _top_fields_for_type(doc_type: str | None) -> list[str]:
    if doc_type == "remittance_advice":
        return list(_REMITTANCE_TOP_FIELDS)
    return list(_CLAIM_TOP_FIELDS)


def _extraction_flags_from_store(db_path: Path, doc_id: str) -> dict[str, Any]:
    """Compute extraction flags & severities for a document from stored extraction rows."""
    rows = [r for r in store.fetch_extractions(db_path=db_path) if r["doc_id"].upper() == doc_id.upper()]
    by_path = {r["path"]: r for r in rows}

    ocr_row = by_path.get("ocr")
    img_row = by_path.get("image")

    ocr_gated = bool(
        ocr_row
        and (
            ocr_row["document_type"] == "unreadable"
            or "scan_not_readable" in ocr_row.get("check_codes", [])
        )
    )
    ocr_ext = None if (not ocr_row or ocr_gated or not ocr_row.get("extracted")) else ocr_row["extracted"]
    img_ext = None if (not img_row or not img_row.get("extracted")) else img_row["extracted"]

    reasons: list[dict[str, Any]] = []
    seen_cross: set[str] = set()
    for path_key, row in (("ocr", ocr_row), ("image", img_row)):
        if not row:
            continue
        for code, reason in zip(row.get("check_codes", []), row.get("review_reasons", [])):
            if code == "cross_path_disagreement":
                if reason in seen_cross:
                    continue
                seen_cross.add(reason)
                sev = checks.severity_for_reason(code, reason)
                reasons.append({"code": code, "reason": reason, "severity": sev, "path": "cross_path"})
            else:
                sev = checks.severity_for_reason(code, reason)
                reasons.append({"code": code, "reason": reason, "severity": sev, "path": path_key})

    reasons.sort(key=lambda r: (0 if r["severity"] == "critical" else 1, r["path"], r["code"], r["reason"]))
    critical_count = sum(1 for r in reasons if r["severity"] == "critical")
    minor_count = sum(1 for r in reasons if r["severity"] == "minor")
    doc_type = (
        (img_ext or {}).get("document_type")
        or (ocr_ext or {}).get("document_type")
        or ("unreadable" if ocr_gated else "unknown")
    )
    return {
        "document_type": doc_type,
        "ocr_gated": ocr_gated,
        "ocr_extraction": ocr_ext,
        "image_extraction": img_ext,
        "reasons": reasons,
        "critical_count": critical_count,
        "minor_count": minor_count,
        "highest_severity": "critical" if critical_count > 0 else ("minor" if minor_count > 0 else "none"),
    }


_LINE_ITEM_KEY_RE = re.compile(r"^line_items\[(\d+)\]\.([a-zA-Z0-9_]+)$")


def _lookup_field_value(ext: dict[str, Any] | None, key: str) -> Any:
    if not isinstance(ext, dict):
        return None
    if key in ext:
        return ext.get(key)
    m = _LINE_ITEM_KEY_RE.match(key)
    if m:
        idx = int(m.group(1))
        sub_key = m.group(2)
        items = ext.get("line_items") or []
        if 0 <= idx < len(items) and isinstance(items[idx], dict):
            return items[idx].get(sub_key)
    return None


def _describe_changes(
    corrected: dict[str, Any] | None,
    ocr_ext: dict[str, Any] | None,
    img_ext: dict[str, Any] | None,
) -> list[dict[str, Any]]:
    if not corrected:
        return []
    changes: list[dict[str, Any]] = []
    for key, new_val in corrected.items():
        if key == "line_items" and isinstance(new_val, list):
            ocr_items = (ocr_ext or {}).get("line_items") or []
            img_items = (img_ext or {}).get("line_items") or []
            for idx, item in enumerate(new_val):
                o_item = ocr_items[idx] if idx < len(ocr_items) else {}
                i_item = img_items[idx] if idx < len(img_items) else {}
                for sub_key, sub_val in item.items():
                    o_v = o_item.get(sub_key) if isinstance(o_item, dict) else None
                    i_v = i_item.get(sub_key) if isinstance(i_item, dict) else None
                    if not (
                        checks._values_agree(sub_key, o_v, sub_val)
                        and checks._values_agree(sub_key, i_v, sub_val)
                    ):
                        changes.append(
                            {
                                "field": f"line_items[{idx + 1}].{sub_key}",
                                "ocr_value": o_v,
                                "image_value": i_v,
                                "corrected_value": sub_val,
                            }
                        )
        else:
            changes.append(
                {
                    "field": key,
                    "ocr_value": _lookup_field_value(ocr_ext, key),
                    "image_value": _lookup_field_value(img_ext, key),
                    "corrected_value": new_val,
                }
            )
    return changes


def _resolve_safe_scan_path(
    doc_id: str,
    *,
    payload_scan_path: str | None,
    allowed_scan_dirs: list[Path],
) -> Path:
    """Resolve a PNG path for ``doc_id`` strictly inside ``allowed_scan_dirs`` (else HTTP 403)."""
    if not doc_id or "/" in doc_id or "\\" in doc_id or ".." in doc_id or "\x00" in doc_id:
        raise HTTPException(
            status_code=403,
            detail="Access denied: invalid document id or path outside allowed scans directories.",
        )

    resolved_allowed = [d.resolve() for d in allowed_scan_dirs]

    def _is_within_allowed(candidate: Path) -> bool:
        try:
            resolved = candidate.resolve()
        except OSError:
            return False
        return any(resolved.is_relative_to(base) for base in resolved_allowed)

    if payload_scan_path:
        cand = Path(payload_scan_path)
        if not _is_within_allowed(cand):
            raise HTTPException(
                status_code=403,
                detail="Access denied: scan path is outside allowed scans directories.",
            )
        if cand.is_file():
            return cand.resolve()

    for base in resolved_allowed:
        cand = (base / f"{doc_id}.png").resolve()
        if not cand.is_relative_to(base):
            raise HTTPException(
                status_code=403,
                detail="Access denied: path outside allowed scans directories.",
            )
        if cand.is_file():
            return cand

    raise HTTPException(status_code=404, detail=f"Scan image for '{doc_id}' not found.")


def create_app(
    *,
    db_path: Path = store.DEFAULT_DB_PATH,
    scans_dir: Path | None = None,
    allowed_scan_dirs: list[Path] | None = None,
) -> FastAPI:
    """Create the local FastAPI application for reviewing paused intake documents."""
    default_scans = scans_dir or pipeline.DEFAULT_SCANS_DIR
    if allowed_scan_dirs is not None:
        scan_dirs = list(allowed_scan_dirs)
    elif scans_dir is not None:
        scan_dirs = [scans_dir]
    else:
        scan_dirs = [Path("data/scans"), Path("data/scans_hard")]

    app = FastAPI(
        title="SNF Document Intake — Local Review Queue",
        description="Synthetic data. Local demo only. No authentication.",
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    def _paused_map() -> dict[str, pipeline.PausedDocument]:
        return {
            p.doc_id: p
            for p in pipeline.list_paused_documents(db_path=db_path, scans_dir=default_scans)
        }

    @app.get("/", include_in_schema=False)
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html", media_type="text/html")

    @app.get("/api/queue")
    def get_queue() -> dict[str, Any]:
        paused = pipeline.list_paused_documents(db_path=db_path, scans_dir=default_scans)
        reviews = store.fetch_reviews(db_path=db_path)

        items = []
        for p in paused:
            payload = p.payload
            items.append(
                {
                    "doc_id": p.doc_id,
                    "document_type": payload.get("document_type", "unknown"),
                    "review_status": "pending",
                    "highest_severity": p.highest_severity,
                    "critical_count": p.critical_count,
                    "minor_count": p.minor_count,
                    "ocr_gated": bool(payload.get("ocr_gated")),
                    "created_at": p.created_at,
                    "waiting_seconds": _waiting_seconds(p.created_at),
                    "reasons": payload.get("reasons", []),
                }
            )

        return {
            "db_name": db_path.name,
            "pending_count": len(items),
            "critical_docs": sum(1 for i in items if i["highest_severity"] == "critical"),
            "minor_only_docs": sum(1 for i in items if i["highest_severity"] == "minor"),
            "history_count": len(reviews),
            "documents": items,
        }

    @app.get("/api/queue/{doc_id}")
    def get_queue_document(doc_id: str) -> dict[str, Any]:
        paused_by_id = _paused_map()
        latest_review = store.fetch_latest_review(db_path=db_path, doc_id=doc_id)

        if doc_id in paused_by_id:
            p = paused_by_id[doc_id]
            payload = p.payload
            doc_type = payload.get("document_type", "unknown")
            return {
                "doc_id": p.doc_id,
                "document_type": doc_type,
                "is_paused": True,
                "review_status": "pending",
                "highest_severity": p.highest_severity,
                "critical_count": p.critical_count,
                "minor_count": p.minor_count,
                "ocr_gated": bool(payload.get("ocr_gated")),
                "ocr_extraction": payload.get("ocr_extraction"),
                "image_extraction": payload.get("image_extraction"),
                "reasons": payload.get("reasons", []),
                "created_at": p.created_at,
                "waiting_seconds": _waiting_seconds(p.created_at),
                "scan_url": f"/api/scans/{p.doc_id}",
                "top_fields": _top_fields_for_type(doc_type),
                "latest_review": latest_review,
            }

        # Not currently paused — check if it exists in store / reviews so History can inspect it
        rows = [
            r for r in store.fetch_extractions(db_path=db_path) if r["doc_id"].upper() == doc_id.upper()
        ]
        if not rows and latest_review is None:
            raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")

        canonical_id = rows[0]["doc_id"] if rows else latest_review["doc_id"]
        flags = _extraction_flags_from_store(db_path, canonical_id)
        review_status = (
            _DECISION_TO_STATUS[latest_review["decision"]]
            if latest_review is not None
            else "completed"
        )
        return {
            "doc_id": canonical_id,
            "document_type": flags["document_type"],
            "is_paused": False,
            "review_status": review_status,
            "highest_severity": flags["highest_severity"],
            "critical_count": flags["critical_count"],
            "minor_count": flags["minor_count"],
            "ocr_gated": flags["ocr_gated"],
            "ocr_extraction": flags["ocr_extraction"],
            "image_extraction": flags["image_extraction"],
            "reasons": flags["reasons"],
            "created_at": None,
            "waiting_seconds": None,
            "scan_url": f"/api/scans/{canonical_id}",
            "top_fields": _top_fields_for_type(flags["document_type"]),
            "latest_review": latest_review,
        }

    @app.get("/api/scans/{doc_id:path}")
    def get_scan_image(doc_id: str) -> FileResponse:
        paused_by_id = _paused_map()
        payload_scan_path = (
            paused_by_id[doc_id].payload.get("scan_path") if doc_id in paused_by_id else None
        )
        safe_path = _resolve_safe_scan_path(
            doc_id,
            payload_scan_path=payload_scan_path,
            allowed_scan_dirs=scan_dirs,
        )
        return FileResponse(safe_path, media_type="image/png")

    @app.post("/api/reviews/{doc_id}/decision")
    def submit_decision(doc_id: str, body: DecisionRequest) -> dict[str, Any]:
        paused_by_id = _paused_map()
        if doc_id not in paused_by_id:
            latest = store.fetch_latest_review(db_path=db_path, doc_id=doc_id)
            rows = [
                r
                for r in store.fetch_extractions(db_path=db_path)
                if r["doc_id"].upper() == doc_id.upper()
            ]
            if latest is not None:
                status_label = _DECISION_TO_STATUS.get(latest["decision"], latest["decision"])
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Document '{doc_id}' is no longer paused for review "
                        f"(already {status_label} by {latest['reviewer']}). No new review was written."
                    ),
                )
            if rows:
                raise HTTPException(
                    status_code=409,
                    detail=(
                        f"Document '{doc_id}' is not currently paused for review. "
                        "No new review was written."
                    ),
                )
            raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")

        paused_doc = paused_by_id[doc_id]
        doc_type = paused_doc.payload.get("document_type")

        try:
            validated = store.validate_review_decision(
                decision=body.decision,
                corrected=body.corrected,
                note=body.note,
                reviewer=body.reviewer,
            )
            cleaned_corrected = (
                validate_correction_against_schema(doc_type, validated["corrected"])
                if validated["decision"] == "correct"
                else None
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        try:
            outcome = pipeline.resume_document(
                doc_id,
                decision=validated["decision"],
                corrected=cleaned_corrected,
                note=validated["note"],
                reviewer=validated["reviewer"],
                db_path=db_path,
                scans_dir=default_scans,
            )
        except ValueError as exc:
            msg = str(exc)
            if "not currently paused" in msg:
                raise HTTPException(status_code=409, detail=msg) from exc
            raise HTTPException(status_code=422, detail=msg) from exc

        remaining = pipeline.list_paused_documents(db_path=db_path, scans_dir=default_scans)
        latest = store.fetch_latest_review(db_path=db_path, doc_id=doc_id)
        return {
            "doc_id": outcome.doc_id,
            "status": outcome.status,
            "review": latest,
            "next_doc_id": remaining[0].doc_id if remaining else None,
            "remaining_count": len(remaining),
        }

    @app.get("/api/reviews")
    def list_reviews() -> dict[str, Any]:
        reviews = store.fetch_reviews(db_path=db_path)
        items = []
        for rev in reversed(reviews):  # newest first
            flags = _extraction_flags_from_store(db_path, rev["doc_id"])
            items.append(
                {
                    "id": rev["id"],
                    "doc_id": rev["doc_id"],
                    "document_type": flags["document_type"],
                    "decision": rev["decision"],
                    "review_status": _DECISION_TO_STATUS.get(rev["decision"], rev["decision"]),
                    "reviewer": rev["reviewer"],
                    "reviewed_at": rev["reviewed_at"],
                    "note": rev["note"],
                    "corrected": rev["corrected"],
                    "changes": _describe_changes(
                        rev["corrected"], flags["ocr_extraction"], flags["image_extraction"]
                    ),
                    "extraction_flags": {
                        "critical_count": flags["critical_count"],
                        "minor_count": flags["minor_count"],
                        "highest_severity": flags["highest_severity"],
                        "ocr_gated": flags["ocr_gated"],
                        "reasons": flags["reasons"],
                    },
                }
            )
        pending_count = len(pipeline.list_paused_documents(db_path=db_path, scans_dir=default_scans))
        return {"count": len(items), "pending_count": pending_count, "reviews": items}

    return app


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Run the local FastAPI review queue UI on 127.0.0.1 only."
    )
    parser.add_argument("--db-path", type=Path, default=store.DEFAULT_DB_PATH)
    parser.add_argument("--scans-dir", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    app = create_app(db_path=args.db_path, scans_dir=args.scans_dir)
    print(
        f"Starting local SNF Review Queue on http://127.0.0.1:{args.port} "
        f"(db={args.db_path}). Synthetic data. Local demo only."
    )
    uvicorn.run(app, host="127.0.0.1", port=args.port)


if __name__ == "__main__":
    main()
