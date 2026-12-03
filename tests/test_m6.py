"""Offline ASGI TestClient tests for M6 (FastAPI local review queue UI & API).

Rule 3: All tests run offline with no API key and no network.
"""

from __future__ import annotations

import asyncio
import json
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
import websockets
from fastapi.testclient import TestClient
from PIL import Image

import checks
import pipeline
import review_app
import schemas
import store


def _claim_dict(**overrides: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "document_type": "claim_summary",
        "claim_number": "CLM-2026-1006",
        "statement_date": "2026-05-09",
        "facility": "Cedar Creek Care Pavilion",
        "patient_name": "Dorothy Halvorsen",
        "member_id": "SNF-596792-BJ",
        "payer": "Prairie Star Medicare Advantage",
        "service_start_date": "2026-04-29",
        "service_end_date": "2026-05-07",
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
        "total": 4475.50,  # +$125.00 mismatch
    }
    base.update(overrides)
    return base


def _seed_paused_env(tmp_path: Path) -> tuple[Path, Path, TestClient]:
    db_path = tmp_path / "intake.db"
    scans_dir = tmp_path / "scans"
    scans_dir.mkdir(parents=True, exist_ok=True)

    for doc_id in ("CLM-001", "CLM-006", "REM-006"):
        Image.new("RGB", (80, 80), color=(230, 230, 230)).save(scans_dir / f"{doc_id}.png")

    # CLM-001: minor-only cross-path disagreement
    ocr1 = _claim_dict(claim_number="CLM-2026-1001", total=4350.50)
    ocr1["line_items"][0]["description"] = "Subacute Skilled Nursing Level"
    img1 = _claim_dict(claim_number="CLM-2026-1001", total=4350.50)
    for p, d in (("ocr", ocr1), ("image", img1)):
        m = schemas.ClaimSummary.model_validate(d)
        store.save_extraction(doc_id="CLM-001", path=p, extracted=m, checks=checks.run_checks(m), db_path=db_path)

    # CLM-006: critical total mismatch + HTML payload in patient_name to verify safe textContent handling
    bad6 = schemas.ClaimSummary.model_validate(
        _claim_dict(patient_name='<img src=x onerror="window.__xss=1"><b>Dorothy</b>')
    )
    for p in ("ocr", "image"):
        store.save_extraction(
            doc_id="CLM-006", path=p, extracted=bad6, checks=checks.run_checks(bad6), db_path=db_path
        )

    # REM-006: gated OCR scan ("scan not readable") + image extraction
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
    rem6_img = schemas.RemittanceAdvice(
        remittance_number="ERA-2026-5006",
        payment_date="2026-09-09",
        eft_trace_number="EFT-840822",
        facility="Oak Hollow Health & Rehab",
        patient_name="Arthur Aldridge",
        member_id="SNF-9421-X",
        payer="Midwest Mutual Health Plan",
        service_start_date="2026-08-10",
        service_end_date="2026-08-26",
        line_items=[
            schemas.LineItem(
                revenue_code="0191",
                description="Subacute Skilled Nursing Level I",
                units=7,
                amount=2958.86,
            )
        ],
        total=2958.86,
    )
    store.save_extraction(
        doc_id="REM-006",
        path="image",
        extracted=rem6_img,
        checks=checks.run_checks(rem6_img),
        db_path=db_path,
    )

    for doc_id in ("CLM-001", "CLM-006", "REM-006"):
        out = pipeline.run_document(doc_id, db_path=db_path, scans_dir=scans_dir, from_store=True)
        assert out.status == "paused"

    app = review_app.create_app(db_path=db_path, scans_dir=scans_dir, allowed_scan_dirs=[scans_dir])
    return db_path, scans_dir, TestClient(app)


def test_static_assets_offline_banner_and_no_innerhtml(tmp_path: Path) -> None:
    _, _, client = _seed_paused_env(tmp_path)

    idx = client.get("/")
    assert idx.status_code == 200
    assert "Synthetic data. Local demo." in idx.text
    assert "http://" not in idx.text and "https://" not in idx.text

    css = client.get("/static/styles.css")
    assert css.status_code == 200
    assert "http://" not in css.text and "https://" not in css.text

    js = client.get("/static/app.js")
    assert js.status_code == 200
    assert "http://" not in js.text and "https://" not in js.text
    assert "innerHTML" not in js.text
    assert "outerHTML" not in js.text
    assert "insertAdjacentHTML" not in js.text


def test_queue_and_document_payload_and_html_text_preserved(tmp_path: Path) -> None:
    _, _, client = _seed_paused_env(tmp_path)

    q = client.get("/api/queue")
    assert q.status_code == 200
    data = q.json()
    assert data["db_name"] == "intake.db"
    assert "db_path" not in data
    assert data["pending_count"] == 3
    assert data["critical_docs"] == 2
    assert data["minor_only_docs"] == 1
    # Critical docs (CLM-006, REM-006) come before minor-only (CLM-001)
    ids = [d["doc_id"] for d in data["documents"]]
    assert ids[-1] == "CLM-001"
    assert set(ids[:2]) == {"CLM-006", "REM-006"}
    assert all(d["review_status"] == "pending" for d in data["documents"])

    # HTML-containing patient name is returned cleanly as data (rendered via textContent in UI)
    d6 = client.get("/api/queue/CLM-006")
    assert d6.status_code == 200
    body6 = d6.json()
    assert body6["is_paused"] is True
    assert body6["review_status"] == "pending"
    assert body6["ocr_extraction"]["patient_name"] == '<img src=x onerror="window.__xss=1"><b>Dorothy</b>'

    # Gated document exposes ocr_gated=True and ocr_extraction=None
    rem6 = client.get("/api/queue/REM-006")
    assert rem6.status_code == 200
    body_rem6 = rem6.json()
    assert body_rem6["ocr_gated"] is True
    assert body_rem6["ocr_extraction"] is None
    assert body_rem6["image_extraction"]["patient_name"] == "Arthur Aldridge"


def test_decision_resumes_graph_writes_review_and_rejects_duplicate_with_409(tmp_path: Path) -> None:
    db_path, _, client = _seed_paused_env(tmp_path)

    with sqlite3.connect(db_path) as conn:
        raw_before = conn.execute(
            "SELECT path, extracted_json FROM extractions WHERE doc_id = 'CLM-006' ORDER BY path"
        ).fetchall()

    # Valid correction resumes graph and persists review row
    resp = client.post(
        "/api/reviews/CLM-006/decision",
        json={
            "decision": "correct",
            "reviewer": "Jon",
            "note": "Verified sum of line items is $4,350.50.",
            "corrected": {"total": 4350.50},
        },
    )
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["doc_id"] == "CLM-006"
    assert payload["status"] == "corrected"
    assert payload["remaining_count"] == 2
    assert payload["next_doc_id"] in {"REM-006", "CLM-001"}

    # Raw extractions stay byte-for-byte unchanged
    with sqlite3.connect(db_path) as conn:
        raw_after = conn.execute(
            "SELECT path, extracted_json FROM extractions WHERE doc_id = 'CLM-006' ORDER BY path"
        ).fetchall()
    assert raw_after == raw_before

    # Submitting a second decision on CLM-006 (no longer paused) returns 409 and writes no second row
    dup = client.post(
        "/api/reviews/CLM-006/decision",
        json={"decision": "approve", "reviewer": "Jon", "note": "Accidental double submit"},
    )
    assert dup.status_code == 409
    assert "no longer paused" in dup.json()["detail"].lower()
    assert len(store.fetch_reviews(db_path=db_path, doc_id="CLM-006")) == 1

    # Inspecting CLM-006 now shows final review status beside extraction flags
    detail = client.get("/api/queue/CLM-006").json()
    assert detail["is_paused"] is False
    assert detail["review_status"] == "corrected"
    assert detail["critical_count"] >= 1

    # History endpoint lists the decision with status, flags, and field diff
    hist = client.get("/api/reviews")
    assert hist.status_code == 200
    hdata = hist.json()
    assert hdata["count"] == 1
    rev = hdata["reviews"][0]
    assert rev["doc_id"] == "CLM-006"
    assert rev["review_status"] == "corrected"
    assert rev["extraction_flags"]["critical_count"] >= 1
    assert rev["changes"][0]["field"] == "total"
    assert rev["changes"][0]["corrected_value"] == 4350.5


def test_correction_validation_refuses_missing_note_unknown_fields_and_wrong_types(
    tmp_path: Path,
) -> None:
    db_path, _, client = _seed_paused_env(tmp_path)

    # 1. Missing note
    r_note = client.post(
        "/api/reviews/CLM-006/decision",
        json={"decision": "correct", "reviewer": "Jon", "note": "   ", "corrected": {"total": 4350.50}},
    )
    assert r_note.status_code == 422
    assert "note" in r_note.json()["detail"].lower()

    # 2. Unknown top-level field
    r_unknown = client.post(
        "/api/reviews/CLM-006/decision",
        json={
            "decision": "correct",
            "reviewer": "Jon",
            "note": "Fixing typo",
            "corrected": {"made_up_field": "oops"},
        },
    )
    assert r_unknown.status_code == 422
    assert "made_up_field" in r_unknown.json()["detail"]

    # 3. Wrong type for float field (string instead of number)
    r_type_str = client.post(
        "/api/reviews/CLM-006/decision",
        json={
            "decision": "correct",
            "reviewer": "Jon",
            "note": "Fixing total",
            "corrected": {"total": "not-a-number"},
        },
    )
    assert r_type_str.status_code == 422
    assert "total" in r_type_str.json()["detail"]

    # 4. Wrong type for bool passed as number
    r_type_bool = client.post(
        "/api/reviews/CLM-006/decision",
        json={
            "decision": "correct",
            "reviewer": "Jon",
            "note": "Fixing total",
            "corrected": {"total": True},
        },
    )
    assert r_type_bool.status_code == 422
    assert "total" in r_type_bool.json()["detail"]

    # 5. Wrong type / unknown field inside line_items
    r_line_bad = client.post(
        "/api/reviews/CLM-006/decision",
        json={
            "decision": "correct",
            "reviewer": "Jon",
            "note": "Fixing line item",
            "corrected": {"line_items": [{"revenue_code": "0191", "units": "ten"}]},
        },
    )
    assert r_line_bad.status_code == 422
    assert "units" in r_line_bad.json()["detail"]

    r_line_unknown = client.post(
        "/api/reviews/CLM-006/decision",
        json={
            "decision": "correct",
            "reviewer": "Jon",
            "note": "Fixing line item",
            "corrected": {"line_items": [{"revenue_code": "0191", "bogus": 1}]},
        },
    )
    assert r_line_unknown.status_code == 422
    assert "bogus" in r_line_unknown.json()["detail"]

    # CLM-006 is still paused and zero reviews were written
    assert store.fetch_reviews(db_path=db_path, doc_id="CLM-006") == []
    assert client.get("/api/queue/CLM-006").json()["is_paused"] is True


def test_scan_endpoint_serves_only_files_inside_allowed_scans_dirs(tmp_path: Path) -> None:
    db_path, scans_dir, client = _seed_paused_env(tmp_path)

    # Valid scan inside scans_dir succeeds
    ok = client.get("/api/scans/CLM-006")
    assert ok.status_code == 200
    assert ok.headers["content-type"] == "image/png"
    assert ok.content.startswith(b"\x89PNG")

    # Path traversal in URL is refused (403)
    secret_file = tmp_path / "outside.png"
    Image.new("RGB", (20, 20), color=(255, 0, 0)).save(secret_file)

    trav1 = client.get("/api/scans/..%2Foutside")
    assert trav1.status_code == 403

    trav2 = client.get("/api/scans/..\\outside")
    assert trav2.status_code == 403

    # Even if a paused checkpoint had a scan_path outside allowed_scan_dirs, it is refused with 403
    doc_outside = schemas.ClaimSummary.model_validate(_claim_dict(total=9999.0))
    for p in ("ocr", "image"):
        store.save_extraction(
            doc_id="OUT-001", path=p, extracted=doc_outside, checks=checks.run_checks(doc_outside), db_path=db_path
        )
    pipeline.run_document("OUT-001", db_path=db_path, scans_dir=tmp_path, from_store=True)

    refused = client.get("/api/scans/OUT-001")
    assert refused.status_code == 403
    assert "outside allowed scans" in refused.json()["detail"].lower()


def _find_chrome() -> Path | None:
    for candidate in (
        Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
        Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    ):
        if candidate.exists():
            return candidate
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return Path(found)
    return None


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_extracted_html_renders_as_plain_text_in_browser_dom(tmp_path: Path) -> None:
    """Extracted text containing HTML/script payload renders strictly as plain text (no XSS)."""
    chrome_exe = _find_chrome()
    if chrome_exe is None:
        pytest.skip("Local headless Chrome/Edge not available")

    db_path, scans_dir, _ = _seed_paused_env(tmp_path)
    app = review_app.create_app(db_path=db_path, scans_dir=scans_dir, allowed_scan_dirs=[scans_dir])
    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    base_url = f"http://127.0.0.1:{port}"
    for _ in range(50):
        try:
            if httpx.get(f"{base_url}/api/queue", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("Local review server did not start")

    cdp_port = _free_port()
    user_data_dir = tempfile.mkdtemp(prefix="snf-m6-dom-")
    chrome_proc = subprocess.Popen(
        [
            str(chrome_exe),
            "--headless=new",
            "--disable-gpu",
            "--no-first-run",
            "--no-default-browser-check",
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={user_data_dir}",
            "about:blank",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    async def _check_dom() -> dict[str, Any]:
        ws_url = None
        for _ in range(50):
            try:
                targets = httpx.get(f"http://127.0.0.1:{cdp_port}/json/list", timeout=1.0).json()
                page_target = next((t for t in targets if t.get("type") == "page"), None)
                if page_target:
                    ws_url = page_target["webSocketDebuggerUrl"]
                    break
            except Exception:
                time.sleep(0.15)
        if not ws_url:
            raise RuntimeError("Could not connect to headless browser CDP")

        async with websockets.connect(ws_url, max_size=10 * 1024 * 1024) as ws:
            msg_id = 0

            async def send(method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
                nonlocal msg_id
                msg_id += 1
                rid = msg_id
                await ws.send(json.dumps({"id": rid, "method": method, "params": params or {}}))
                while True:
                    msg = json.loads(await ws.recv())
                    if msg.get("id") == rid:
                        if "error" in msg:
                            raise RuntimeError(f"CDP error: {msg['error']}")
                        return msg.get("result", {})

            await send("Page.enable")
            await send("Runtime.enable")
            await send("Page.navigate", {"url": base_url})
            await asyncio.sleep(0.8)

            # Open CLM-006 (contains '<img src=x onerror="window.__xss=1"><b>Dorothy</b>')
            await send(
                "Runtime.evaluate",
                {
                    "expression": """
                    (() => {
                      const rows = Array.from(document.querySelectorAll('#queue-container tbody tr'));
                      const row = rows.find(r => r.textContent.includes('CLM-006'));
                      row.querySelector('button').click();
                    })()
                    """,
                    "returnByValue": True,
                },
            )
            await asyncio.sleep(0.8)

            res = await send(
                "Runtime.evaluate",
                {
                    "expression": """
                    ({
                      xssFlag: window.__xss ?? null,
                      injectedImgs: document.querySelectorAll('img[src="x"]').length,
                      injectedBold: document.querySelectorAll('#fields-table-wrap b').length,
                      hasLiteralText: document.getElementById('fields-table-wrap').textContent.includes('<img src=x onerror="window.__xss=1"><b>Dorothy</b>'),
                      dbLabel: document.getElementById('db-label').textContent,
                      zoomLabel: document.getElementById('zoom-level').textContent,
                      fitButtons: Array.from(document.querySelectorAll('.zoom-controls button')).filter(b => b.textContent.trim() === 'Fit').length,
                      totalCurrencyShown: document.getElementById('fields-table-wrap').textContent.includes('$4,475.50'),
                      lineCurrencyShown: document.getElementById('line-items-wrap').textContent.includes('$4,000.00') && document.getElementById('line-items-wrap').textContent.includes('$350.50'),
                      lineTableCount: document.querySelectorAll('#line-items-wrap table').length,
                      lineRowCount: document.querySelectorAll('#line-items-wrap tbody tr').length
                    })
                    """,
                    "returnByValue": True,
                },
            )
            assert "exceptionDetails" not in res, f"JS exception: {res['exceptionDetails']}"
            return res["result"]["value"]

    try:
        dom = asyncio.run(_check_dom())
        assert dom["xssFlag"] is None
        assert dom["injectedImgs"] == 0
        assert dom["injectedBold"] == 0
        assert dom["hasLiteralText"] is True
        assert dom["dbLabel"] == "Store: intake.db"
        assert dom["zoomLabel"] == "Zoom: Fit"
        assert dom["fitButtons"] == 1
        assert dom["totalCurrencyShown"] is True
        assert dom["lineCurrencyShown"] is True
        assert dom["lineTableCount"] == 1
        assert dom["lineRowCount"] == 2
    finally:
        chrome_proc.terminate()
        try:
            chrome_proc.wait(timeout=5)
        except Exception:
            chrome_proc.kill()
        shutil.rmtree(user_data_dir, ignore_errors=True)
        server.should_exit = True
        srv_thread.join(timeout=5)
