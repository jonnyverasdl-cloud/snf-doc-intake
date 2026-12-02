# Extraction Evaluation Baseline v2 (M2c)

- **Date:** 2026-12-01
- **Model (`GEMINI_MODEL`):** `gemini-3.5-flash-lite`
- **Documents evaluated:** 12
- **API calls:** 46 total (22 OCR path + 24 direct-image path; 2 calls per non-gated document per path: classify + extract)
- **OCR readability gate:** stopped 1/12 documents before calling the model (0 API calls for gated docs)
- **Failed API calls:** 0 (0 OCR path + 0 direct-image path); errored documents: 0 OCR, 0 image
- **Sampling note:** This is a single run with the model's default temperature, so these numbers represent one sample.

## Accuracy per field (side by side)

| Field | OCR -> Gemini | Image -> Gemini |
| --- | --- | --- |
| `document_type` | 11/12 (91.7%) | 12/12 (100.0%) |
| `facility` | 11/12 (91.7%) | 12/12 (100.0%) |
| `patient_name` | 11/12 (91.7%) | 12/12 (100.0%) |
| `member_id` | 11/12 (91.7%) | 12/12 (100.0%) |
| `payer` | 11/12 (91.7%) | 12/12 (100.0%) |
| `service_start_date` | 11/12 (91.7%) | 12/12 (100.0%) |
| `service_end_date` | 11/12 (91.7%) | 12/12 (100.0%) |
| `reference_number` | 11/12 (91.7%) | 12/12 (100.0%) |
| `document_date` | 11/12 (91.7%) | 12/12 (100.0%) |
| `eft_trace_number` | 4/6 (66.7%) | 6/6 (100.0%) |
| `total` | 10/12 (83.3%) | 12/12 (100.0%) |
| `line_items_count` | 11/12 (91.7%) | 12/12 (100.0%) |
| `line_item.revenue_code` | 47/51 (92.2%) | 51/51 (100.0%) |
| `line_item.description` | 34/51 (66.7%) | 51/51 (100.0%) |
| `line_item.units` | 40/51 (78.4%) | 51/51 (100.0%) |
| `line_item.amount` | 47/51 (92.2%) | 51/51 (100.0%) |
| `check.needs_review` | 9/12 (75.0%) | 12/12 (100.0%) |
| `check.anomaly_codes` | 7/12 (58.3%) | 12/12 (100.0%) |
| **Overall (extracted fields)** | **292/342 (85.4%)** | **342/342 (100.0%)** |

## Deterministic checks vs. ground-truth anomalies

| Doc ID | Ground Truth Anomalies | OCR Path (`needs_review` / codes) | Image Path (`needs_review` / codes) |
| --- | --- | --- | --- |
| `CLM-002` | `none` | `True (line_items_total_mismatch)` | `False` |
| `CLM-004` | `none` | `True (missing_required_field)` | `False` |
| `CLM-006` | `line_items_total_mismatch` | `True (line_items_total_mismatch)` | `True (line_items_total_mismatch)` |
| `REM-002` | `none` | `True (missing_required_field, missing_required_field)` | `False` |
| `REM-005` | `service_dates_out_of_order` | `True (missing_required_field, service_dates_out_of_order)` | `True (service_dates_out_of_order)` |
| `REM-006` | `invalid_member_id_format` | `True (scan_not_readable)` | `True (invalid_member_id_format)` |

## OCR readability gate stops

| Doc ID | Reason | Missing anchors |
| --- | --- | --- |
| `REM-006` | `scan not readable` | `missing_total_anchor` |

## Wrong values beside ground truth

| Path | Doc ID | Field | Extracted (Wrong) | Ground Truth (Right) |
| --- | --- | --- | --- | --- |
| `ocr` | `CLM-001` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-002` | `total` | `9946.75` | `8946.75` |
| `ocr` | `CLM-002` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-002` | `line_item.units` | `[2] 13` | `[2] 5` |
| `ocr` | `CLM-002` | `line_item.units` | `[4] 5` | `[4] 3` |
| `ocr` | `CLM-002` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-002` | `check.anomaly_codes` | `['line_items_total_mismatch']` | `[]` |
| `ocr` | `CLM-003` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-004` | `line_item.description` | `[0] Subacute Skilled Nursing Level \| ai` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-004` | `line_item.units` | `[0] None` | `[0] 17` |
| `ocr` | `CLM-004` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-004` | `check.anomaly_codes` | `['missing_required_field']` | `[]` |
| `ocr` | `CLM-005` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-005` | `line_item.units` | `[0] 16` | `[0] 11` |
| `ocr` | `CLM-006` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-001` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-002` | `line_item.description` | `[0] Subacute Skilled Nursing Level \|` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-002` | `line_item.description` | `[1] Pharmacy - General Drugs U` | `[1] Pharmacy - General Drugs` |
| `ocr` | `REM-002` | `line_item.units` | `[1] None` | `[1] 7` |
| `ocr` | `REM-002` | `line_item.description` | `[2] Occupational Therapy - Visit 8)` | `[2] Occupational Therapy - Visit` |
| `ocr` | `REM-002` | `line_item.units` | `[2] None` | `[2] 3` |
| `ocr` | `REM-002` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-002` | `check.anomaly_codes` | `['missing_required_field', 'missing_required_field']` | `[]` |
| `ocr` | `REM-003` | `eft_trace_number` | `—EFT-840411` | `EFT-840411` |
| `ocr` | `REM-003` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-004` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-005` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-005` | `line_item.units` | `[1] None` | `[1] 7` |
| `ocr` | `REM-005` | `check.anomaly_codes` | `['missing_required_field', 'service_dates_out_of_order']` | `['service_dates_out_of_order']` |
| `ocr` | `REM-006` | `document_type` | `scan_not_readable` | `remittance_advice` |
| `ocr` | `REM-006` | `facility` | `scan_not_readable` | `Oak Hollow Health & Rehab` |
| `ocr` | `REM-006` | `patient_name` | `scan_not_readable` | `Arthur Aldridge` |
| `ocr` | `REM-006` | `member_id` | `scan_not_readable` | `SNF-9421-X` |
| `ocr` | `REM-006` | `payer` | `scan_not_readable` | `Midwest Mutual Health Plan` |
| `ocr` | `REM-006` | `service_start_date` | `scan_not_readable` | `2026-08-10` |
| `ocr` | `REM-006` | `service_end_date` | `scan_not_readable` | `2026-08-26` |
| `ocr` | `REM-006` | `reference_number` | `scan_not_readable` | `ERA-2026-5006` |
| `ocr` | `REM-006` | `document_date` | `scan_not_readable` | `2026-09-09` |
| `ocr` | `REM-006` | `eft_trace_number` | `scan_not_readable` | `EFT-840822` |
| `ocr` | `REM-006` | `total` | `scan_not_readable` | `5645.76` |
| `ocr` | `REM-006` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `REM-006` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-006` | `line_item.units` | `scan_not_readable` | `[0] 7` |
| `ocr` | `REM-006` | `line_item.amount` | `scan_not_readable` | `[0] 2958.86` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0420` |
| `ocr` | `REM-006` | `line_item.description` | `scan_not_readable` | `[1] Physical Therapy - Visit` |
| `ocr` | `REM-006` | `line_item.units` | `scan_not_readable` | `[1] 11` |
| `ocr` | `REM-006` | `line_item.amount` | `scan_not_readable` | `[1] 1486.48` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0270` |
| `ocr` | `REM-006` | `line_item.description` | `scan_not_readable` | `[2] Medical/Surgical Supplies` |
| `ocr` | `REM-006` | `line_item.units` | `scan_not_readable` | `[2] 5` |
| `ocr` | `REM-006` | `line_item.amount` | `scan_not_readable` | `[2] 200.23` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0430` |
| `ocr` | `REM-006` | `line_item.description` | `scan_not_readable` | `[3] Occupational Therapy - Visit` |
| `ocr` | `REM-006` | `line_item.units` | `scan_not_readable` | `[3] 7` |
| `ocr` | `REM-006` | `line_item.amount` | `scan_not_readable` | `[3] 1000.19` |
| `ocr` | `REM-006` | `check.anomaly_codes` | `['scan_not_readable']` | `['invalid_member_id_format']` |
