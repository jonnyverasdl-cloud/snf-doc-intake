# Extraction Evaluation Baseline (M2)

- **Date:** 2026-12-01
- **Model (`GEMINI_MODEL`):** `gemini-3.5-flash-lite`
- **Documents evaluated:** 12
- **API calls:** 49 total (25 OCR path + 24 direct-image path; 2 calls per document per path: classify + extract)
- **Failed API calls:** 1 (1 OCR path + 0 direct-image path); errored documents: 0 OCR, 0 image
- **Sampling note:** This is a single run with the model's default temperature, so these numbers represent one sample.

## Accuracy per field (side by side)

| Field | OCR -> Gemini | Image -> Gemini |
| --- | --- | --- |
| `document_type` | 12/12 (100.0%) | 12/12 (100.0%) |
| `facility` | 12/12 (100.0%) | 12/12 (100.0%) |
| `patient_name` | 11/12 (91.7%) | 12/12 (100.0%) |
| `member_id` | 12/12 (100.0%) | 12/12 (100.0%) |
| `payer` | 12/12 (100.0%) | 12/12 (100.0%) |
| `service_start_date` | 12/12 (100.0%) | 12/12 (100.0%) |
| `service_end_date` | 12/12 (100.0%) | 12/12 (100.0%) |
| `reference_number` | 12/12 (100.0%) | 12/12 (100.0%) |
| `document_date` | 12/12 (100.0%) | 12/12 (100.0%) |
| `eft_trace_number` | 5/6 (83.3%) | 6/6 (100.0%) |
| `total` | 11/12 (91.7%) | 12/12 (100.0%) |
| `line_items_count` | 12/12 (100.0%) | 12/12 (100.0%) |
| `line_item.revenue_code` | 51/51 (100.0%) | 51/51 (100.0%) |
| `line_item.description` | 39/51 (76.5%) | 51/51 (100.0%) |
| `line_item.units` | 44/51 (86.3%) | 51/51 (100.0%) |
| `line_item.amount` | 51/51 (100.0%) | 51/51 (100.0%) |
| `check.needs_review` | 11/12 (91.7%) | 12/12 (100.0%) |
| `check.anomaly_codes` | 11/12 (91.7%) | 12/12 (100.0%) |
| **Overall (extracted fields)** | **320/342 (93.6%)** | **342/342 (100.0%)** |

## Deterministic checks vs. ground-truth anomalies

| Doc ID | Ground Truth Anomalies | OCR Path (`needs_review` / codes) | Image Path (`needs_review` / codes) |
| --- | --- | --- | --- |
| `CLM-002` | `none` | `True (line_items_total_mismatch)` | `False` |
| `CLM-006` | `line_items_total_mismatch` | `True (line_items_total_mismatch)` | `True (line_items_total_mismatch)` |
| `REM-005` | `service_dates_out_of_order` | `True (service_dates_out_of_order)` | `True (service_dates_out_of_order)` |
| `REM-006` | `invalid_member_id_format` | `True (invalid_member_id_format)` | `True (invalid_member_id_format)` |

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
| `ocr` | `CLM-004` | `line_item.units` | `[0] 1` | `[0] 17` |
| `ocr` | `CLM-005` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-005` | `line_item.units` | `[0] 15` | `[0] 11` |
| `ocr` | `CLM-006` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-001` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-002` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-002` | `line_item.units` | `[1] 1` | `[1] 7` |
| `ocr` | `REM-002` | `line_item.units` | `[2] 8` | `[2] 3` |
| `ocr` | `REM-003` | `patient_name` | `_Lillian Kensington` | `Lillian Kensington` |
| `ocr` | `REM-003` | `eft_trace_number` | `—EFT-840411` | `EFT-840411` |
| `ocr` | `REM-003` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-004` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-005` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-005` | `line_item.units` | `[1] 5` | `[1] 7` |
| `ocr` | `REM-006` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
