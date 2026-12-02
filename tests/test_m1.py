"""Offline unit and integration tests for M1 (synthetic docs + OCR).

Rule 3: These tests never call any external network service or require an API key.
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
from PIL import Image

import make_docs
import ocr

MEMBER_ID_RE = re.compile(r"^SNF-\d{6}-[A-Z]{2}$")


def test_build_document_specs_counts_and_determinism() -> None:
    specs_a = make_docs.build_document_specs(seed=make_docs.DEFAULT_SEED)
    specs_b = make_docs.build_document_specs(seed=make_docs.DEFAULT_SEED)

    assert len(specs_a) == 12
    assert [s.to_ground_truth_dict() for s in specs_a] == [
        s.to_ground_truth_dict() for s in specs_b
    ]

    claims = [s for s in specs_a if s.document_type == "claim_summary"]
    remits = [s for s in specs_a if s.document_type == "remittance_advice"]
    assert len(claims) == 6
    assert len(remits) == 6


def test_ground_truth_invariants_and_deliberate_anomalies() -> None:
    specs = make_docs.build_document_specs(seed=make_docs.DEFAULT_SEED)
    by_id = {s.doc_id: s for s in specs}

    for spec in specs:
        assert len(spec.line_items) >= 3
        line_sum = round(sum(item.amount for item in spec.line_items), 2)
        start = date.fromisoformat(spec.service_start_date)
        end = date.fromisoformat(spec.service_end_date)

        if not spec.anomalies:
            assert line_sum == spec.total, f"{spec.doc_id} should sum cleanly"
            assert start <= end, f"{spec.doc_id} dates should be ordered"
            assert MEMBER_ID_RE.match(spec.member_id), f"{spec.doc_id} member_id invalid"

    # Verify the three deliberate anomaly documents
    assert by_id["CLM-006"].anomalies == ["line_items_total_mismatch"]
    assert round(sum(i.amount for i in by_id["CLM-006"].line_items), 2) != by_id["CLM-006"].total

    assert by_id["REM-005"].anomalies == ["service_dates_out_of_order"]
    assert date.fromisoformat(by_id["REM-005"].service_start_date) > date.fromisoformat(
        by_id["REM-005"].service_end_date
    )

    assert by_id["REM-006"].anomalies == ["invalid_member_id_format"]
    assert not MEMBER_ID_RE.match(by_id["REM-006"].member_id)


@pytest.fixture(scope="module")
def generated_corpus(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, list[make_docs.DocumentSpec]]:
    """Generate the 12 baseline PDFs, scans, and ground-truth JSON files once per test module."""
    out_dir = tmp_path_factory.mktemp("snf_corpus")
    specs = make_docs.generate_all_documents(output_dir=out_dir, seed=make_docs.DEFAULT_SEED)
    return out_dir, specs


def test_generate_all_documents_writes_pdfs_scans_and_json(
    generated_corpus: tuple[Path, list[make_docs.DocumentSpec]],
) -> None:
    out_dir, specs = generated_corpus
    assert len(specs) == 12

    pdfs = sorted((out_dir / "pdfs").glob("*.pdf"))
    scans = sorted((out_dir / "scans").glob("*.png"))
    gts = sorted((out_dir / "ground_truth").glob("*.json"))

    assert len(pdfs) == 12
    assert len(scans) == 12
    assert len(gts) == 12

    # Spot-check PDF header, scanned PNG properties, and ground truth schema
    assert pdfs[0].read_bytes().startswith(b"%PDF-")

    with Image.open(scans[0]) as img:
        assert img.mode == "RGB"
        assert img.width > 1000 and img.height > 1000
        arr = np.asarray(img, dtype=np.float32)
        # Background should be darkened (< 255) and noisy (non-zero std in a paper margin)
        margin_patch = arr[80:140, 80:140]
        assert margin_patch.mean() < 252.0
        assert margin_patch.std() > 1.0

    gt_data = json.loads(gts[0].read_text(encoding="utf-8"))
    for key in (
        "doc_id",
        "document_type",
        "facility",
        "patient_name",
        "member_id",
        "payer",
        "service_start_date",
        "service_end_date",
        "line_items",
        "total",
    ):
        assert key in gt_data


def test_render_scanned_png_applies_nonzero_rotation_and_degradation(tmp_path: Path) -> None:
    spec = make_docs.build_document_specs(seed=make_docs.DEFAULT_SEED)[0]
    pdf_path = tmp_path / "sample.pdf"
    png_path = tmp_path / "sample.png"
    make_docs.render_pdf(spec, pdf_path)

    params = make_docs.render_scanned_png(pdf_path, png_path, rng=np.random.default_rng(42))
    assert abs(params["angle_deg"]) >= 0.45
    assert 0.70 <= params["contrast_factor"] < 0.95
    assert params["noise_sigma"] > 0.0
    assert png_path.is_file()


def test_generate_hard_scans_writes_12_low_dpi_fax_scans(
    generated_corpus: tuple[Path, list[make_docs.DocumentSpec]],
) -> None:
    out_dir, _ = generated_corpus
    meta = make_docs.generate_hard_scans(output_dir=out_dir, seed=make_docs.DEFAULT_SEED)

    assert len(meta) == 12
    hard_pngs = sorted((out_dir / "scans_hard").glob("*.png"))
    assert len(hard_pngs) == 12

    mark_kinds = {m["mark_kind"] for m in meta}
    assert mark_kinds == {"stamp", "handwriting"}
    for m in meta:
        assert m["dpi"] == make_docs.HARD_SCAN_DPI
        assert abs(m["angle_deg"]) >= 2.5
        assert m["noise_sigma"] >= 14.0

    # ~100 DPI letter image is roughly 850x1100 (smaller than 200 DPI baseline)
    with Image.open(hard_pngs[0]) as img:
        assert img.mode == "RGB"
        assert 750 <= img.width <= 950
        assert 1000 <= img.height <= 1200


def test_ocr_directory_writes_raw_text_files_offline(tmp_path: Path) -> None:
    scans_dir = tmp_path / "scans"
    ocr_dir = tmp_path / "ocr"
    scans_dir.mkdir()

    for doc_id in ("CLM-001", "REM-001"):
        Image.new("RGB", (100, 40), color=(240, 240, 240)).save(scans_dir / f"{doc_id}.png")

    with (
        patch("ocr.find_tesseract_cmd", return_value="fake-tesseract"),
        patch("ocr.ocr_image", side_effect=lambda p, **kw: f"RAW TEXT FOR {p.stem}\n"),
    ):
        outputs = ocr.ocr_directory(scans_dir=scans_dir, output_dir=ocr_dir)

    assert sorted(outputs.keys()) == ["CLM-001", "REM-001"]
    assert (ocr_dir / "CLM-001.txt").read_text(encoding="utf-8") == "RAW TEXT FOR CLM-001\n"
    assert (ocr_dir / "REM-001.txt").read_text(encoding="utf-8") == "RAW TEXT FOR REM-001\n"


def test_ocr_directory_raises_when_empty(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        ocr.ocr_directory(scans_dir=tmp_path, output_dir=tmp_path / "ocr")


def test_find_tesseract_cmd_raises_for_missing_explicit_path() -> None:
    with pytest.raises(RuntimeError, match="not found"):
        ocr.find_tesseract_cmd("/definitely/does/not/exist/tesseract")


def test_real_tesseract_ocr_reads_generated_scan(tmp_path: Path) -> None:
    """End-to-end local Tesseract test on a generated scanned document (no network)."""
    try:
        ocr.resolve_ocr_backend()
    except RuntimeError as exc:
        pytest.skip(f"Tesseract backend unavailable locally: {exc}")

    spec = make_docs.build_document_specs(seed=make_docs.DEFAULT_SEED)[0]
    pdf_path = tmp_path / "pdfs" / f"{spec.doc_id}.pdf"
    png_path = tmp_path / "scans" / f"{spec.doc_id}.png"
    make_docs.render_pdf(spec, pdf_path)
    make_docs.render_scanned_png(pdf_path, png_path, rng=np.random.default_rng(make_docs.DEFAULT_SEED))

    raw_text = ocr.ocr_image(png_path)
    assert len(raw_text.strip()) > 100
    assert spec.doc_id in raw_text
    assert spec.member_id in raw_text
    assert spec.patient_name in raw_text
