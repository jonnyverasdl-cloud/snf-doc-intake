# Extraction Evaluation — Hard Fax Scans v2 (M2c)

- **Date:** 2026-12-01
- **Model (`GEMINI_MODEL`):** `gemini-3.5-flash-lite`
- **Documents evaluated:** 12
- **API calls:** 24 total (0 OCR path + 24 direct-image path; 2 calls per non-gated document per path: classify + extract)
- **OCR readability gate:** stopped 12/12 documents before calling the model (0 API calls for gated docs)
- **Failed API calls:** 0 (0 OCR path + 0 direct-image path); errored documents: 0 OCR, 0 image
- **Sampling note:** This is a single run with the model's default temperature, so these numbers represent one sample.

## Accuracy per field (side by side)

| Field | OCR -> Gemini | Image -> Gemini |
| --- | --- | --- |
| `document_type` | 0/12 (0.0%) | 12/12 (100.0%) |
| `facility` | 0/12 (0.0%) | 12/12 (100.0%) |
| `patient_name` | 0/12 (0.0%) | 12/12 (100.0%) |
| `member_id` | 0/12 (0.0%) | 11/12 (91.7%) |
| `payer` | 0/12 (0.0%) | 12/12 (100.0%) |
| `service_start_date` | 0/12 (0.0%) | 12/12 (100.0%) |
| `service_end_date` | 0/12 (0.0%) | 12/12 (100.0%) |
| `reference_number` | 0/12 (0.0%) | 11/12 (91.7%) |
| `document_date` | 0/12 (0.0%) | 12/12 (100.0%) |
| `eft_trace_number` | 0/6 (0.0%) | 6/6 (100.0%) |
| `total` | 0/12 (0.0%) | 12/12 (100.0%) |
| `line_items_count` | 0/12 (0.0%) | 12/12 (100.0%) |
| `line_item.revenue_code` | 0/51 (0.0%) | 51/51 (100.0%) |
| `line_item.description` | 0/51 (0.0%) | 51/51 (100.0%) |
| `line_item.units` | 0/51 (0.0%) | 49/51 (96.1%) |
| `line_item.amount` | 0/51 (0.0%) | 50/51 (98.0%) |
| `check.needs_review` | 3/12 (25.0%) | 10/12 (83.3%) |
| `check.anomaly_codes` | 0/12 (0.0%) | 10/12 (83.3%) |
| **Overall (extracted fields)** | **0/342 (0.0%)** | **337/342 (98.5%)** |

## Deterministic checks vs. ground-truth anomalies

| Doc ID | Ground Truth Anomalies | OCR Path (`needs_review` / codes) | Image Path (`needs_review` / codes) |
| --- | --- | --- | --- |
| `CLM-001` | `none` | `True (scan_not_readable)` | `False` |
| `CLM-002` | `none` | `True (scan_not_readable)` | `False` |
| `CLM-003` | `none` | `True (scan_not_readable)` | `True (line_items_total_mismatch)` |
| `CLM-004` | `none` | `True (scan_not_readable)` | `True (invalid_member_id_format)` |
| `CLM-005` | `none` | `True (scan_not_readable)` | `False` |
| `CLM-006` | `line_items_total_mismatch` | `True (scan_not_readable)` | `True (line_items_total_mismatch)` |
| `REM-001` | `none` | `True (scan_not_readable)` | `False` |
| `REM-002` | `none` | `True (scan_not_readable)` | `False` |
| `REM-003` | `none` | `True (scan_not_readable)` | `False` |
| `REM-004` | `none` | `True (scan_not_readable)` | `False` |
| `REM-005` | `service_dates_out_of_order` | `True (scan_not_readable)` | `True (service_dates_out_of_order)` |
| `REM-006` | `invalid_member_id_format` | `True (scan_not_readable)` | `True (invalid_member_id_format)` |

## OCR readability gate stops

| Doc ID | Reason | Missing anchors |
| --- | --- | --- |
| `CLM-001` | `scan not readable` | `too_short(304<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `CLM-002` | `scan not readable` | `too_short(151<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `CLM-003` | `scan not readable` | `missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `CLM-004` | `scan not readable` | `missing_total_anchor` |
| `CLM-005` | `scan not readable` | `too_short(11<350), missing_document_type_anchor, missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `CLM-006` | `scan not readable` | `too_short(238<350), missing_patient_or_member_anchor, missing_dates_anchor, missing_total_anchor` |
| `REM-001` | `scan not readable` | `too_short(221<350), missing_patient_or_member_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `REM-002` | `scan not readable` | `too_short(180<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `REM-003` | `scan not readable` | `too_short(36<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `REM-004` | `scan not readable` | `too_short(38<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |
| `REM-005` | `scan not readable` | `too_short(345<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_amounts_anchor, missing_total_anchor` |
| `REM-006` | `scan not readable` | `too_short(186<350), missing_patient_or_member_anchor, missing_payer_anchor, missing_dates_anchor, missing_amounts_anchor, missing_total_anchor` |

## Wrong values beside ground truth

| Path | Doc ID | Field | Extracted (Wrong) | Ground Truth (Right) |
| --- | --- | --- | --- | --- |
| `ocr` | `CLM-001` | `document_type` | `scan_not_readable` | `claim_summary` |
| `ocr` | `CLM-001` | `facility` | `scan_not_readable` | `Birchwood Skilled Nursing Center` |
| `ocr` | `CLM-001` | `patient_name` | `scan_not_readable` | `Frederick Davenport` |
| `ocr` | `CLM-001` | `member_id` | `scan_not_readable` | `SNF-598502-BG` |
| `ocr` | `CLM-001` | `payer` | `scan_not_readable` | `Midwest Mutual Health Plan` |
| `ocr` | `CLM-001` | `service_start_date` | `scan_not_readable` | `2026-02-06` |
| `ocr` | `CLM-001` | `service_end_date` | `scan_not_readable` | `2026-02-13` |
| `ocr` | `CLM-001` | `reference_number` | `scan_not_readable` | `CLM-2026-1001` |
| `ocr` | `CLM-001` | `document_date` | `scan_not_readable` | `2026-02-17` |
| `ocr` | `CLM-001` | `total` | `scan_not_readable` | `6164.75` |
| `ocr` | `CLM-001` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `CLM-001` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `CLM-001` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-001` | `line_item.units` | `scan_not_readable` | `[0] 11` |
| `ocr` | `CLM-001` | `line_item.amount` | `scan_not_readable` | `[0] 5046.25` |
| `ocr` | `CLM-001` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0270` |
| `ocr` | `CLM-001` | `line_item.description` | `scan_not_readable` | `[1] Medical/Surgical Supplies` |
| `ocr` | `CLM-001` | `line_item.units` | `scan_not_readable` | `[1] 6` |
| `ocr` | `CLM-001` | `line_item.amount` | `scan_not_readable` | `[1] 189.0` |
| `ocr` | `CLM-001` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0440` |
| `ocr` | `CLM-001` | `line_item.description` | `scan_not_readable` | `[2] Speech-Language Pathology` |
| `ocr` | `CLM-001` | `line_item.units` | `scan_not_readable` | `[2] 4` |
| `ocr` | `CLM-001` | `line_item.amount` | `scan_not_readable` | `[2] 814.0` |
| `ocr` | `CLM-001` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0300` |
| `ocr` | `CLM-001` | `line_item.description` | `scan_not_readable` | `[3] Clinical Laboratory Panel` |
| `ocr` | `CLM-001` | `line_item.units` | `scan_not_readable` | `[3] 1` |
| `ocr` | `CLM-001` | `line_item.amount` | `scan_not_readable` | `[3] 115.5` |
| `ocr` | `CLM-001` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-001` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `CLM-002` | `document_type` | `scan_not_readable` | `claim_summary` |
| `ocr` | `CLM-002` | `facility` | `scan_not_readable` | `Cedar Creek Care Pavilion` |
| `ocr` | `CLM-002` | `patient_name` | `scan_not_readable` | `Kenneth Bramwell` |
| `ocr` | `CLM-002` | `member_id` | `scan_not_readable` | `SNF-609065-RV` |
| `ocr` | `CLM-002` | `payer` | `scan_not_readable` | `Prairie Star Medicare Advantage` |
| `ocr` | `CLM-002` | `service_start_date` | `scan_not_readable` | `2026-02-24` |
| `ocr` | `CLM-002` | `service_end_date` | `scan_not_readable` | `2026-03-03` |
| `ocr` | `CLM-002` | `reference_number` | `scan_not_readable` | `CLM-2026-1002` |
| `ocr` | `CLM-002` | `document_date` | `scan_not_readable` | `2026-03-05` |
| `ocr` | `CLM-002` | `total` | `scan_not_readable` | `8946.75` |
| `ocr` | `CLM-002` | `line_items_count` | `scan_not_readable` | `5` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `CLM-002` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-002` | `line_item.units` | `scan_not_readable` | `[0] 15` |
| `ocr` | `CLM-002` | `line_item.amount` | `scan_not_readable` | `[0] 6030.0` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0440` |
| `ocr` | `CLM-002` | `line_item.description` | `scan_not_readable` | `[1] Speech-Language Pathology` |
| `ocr` | `CLM-002` | `line_item.units` | `scan_not_readable` | `[1] 3` |
| `ocr` | `CLM-002` | `line_item.amount` | `scan_not_readable` | `[1] 481.5` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0430` |
| `ocr` | `CLM-002` | `line_item.description` | `scan_not_readable` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-002` | `line_item.units` | `scan_not_readable` | `[2] 5` |
| `ocr` | `CLM-002` | `line_item.amount` | `scan_not_readable` | `[2] 923.75` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0420` |
| `ocr` | `CLM-002` | `line_item.description` | `scan_not_readable` | `[3] Physical Therapy - Visit` |
| `ocr` | `CLM-002` | `line_item.units` | `scan_not_readable` | `[3] 7` |
| `ocr` | `CLM-002` | `line_item.amount` | `scan_not_readable` | `[3] 1188.25` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `scan_not_readable` | `[4] 0250` |
| `ocr` | `CLM-002` | `line_item.description` | `scan_not_readable` | `[4] Pharmacy - General Drugs` |
| `ocr` | `CLM-002` | `line_item.units` | `scan_not_readable` | `[4] 3` |
| `ocr` | `CLM-002` | `line_item.amount` | `scan_not_readable` | `[4] 323.25` |
| `ocr` | `CLM-002` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-002` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `CLM-003` | `document_type` | `scan_not_readable` | `claim_summary` |
| `ocr` | `CLM-003` | `facility` | `scan_not_readable` | `Maple Ridge Rehabilitation & Nursing` |
| `ocr` | `CLM-003` | `patient_name` | `scan_not_readable` | `Clarence Whitaker` |
| `ocr` | `CLM-003` | `member_id` | `scan_not_readable` | `SNF-196816-DL` |
| `ocr` | `CLM-003` | `payer` | `scan_not_readable` | `Heartland Senior Care Insurance` |
| `ocr` | `CLM-003` | `service_start_date` | `scan_not_readable` | `2026-03-09` |
| `ocr` | `CLM-003` | `service_end_date` | `scan_not_readable` | `2026-03-22` |
| `ocr` | `CLM-003` | `reference_number` | `scan_not_readable` | `CLM-2026-1003` |
| `ocr` | `CLM-003` | `document_date` | `scan_not_readable` | `2026-03-24` |
| `ocr` | `CLM-003` | `total` | `scan_not_readable` | `8765.5` |
| `ocr` | `CLM-003` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `CLM-003` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-003` | `line_item.units` | `scan_not_readable` | `[0] 12` |
| `ocr` | `CLM-003` | `line_item.amount` | `scan_not_readable` | `[0] 5337.0` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0420` |
| `ocr` | `CLM-003` | `line_item.description` | `scan_not_readable` | `[1] Physical Therapy - Visit` |
| `ocr` | `CLM-003` | `line_item.units` | `scan_not_readable` | `[1] 8` |
| `ocr` | `CLM-003` | `line_item.amount` | `scan_not_readable` | `[1] 1260.0` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0430` |
| `ocr` | `CLM-003` | `line_item.description` | `scan_not_readable` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-003` | `line_item.units` | `scan_not_readable` | `[2] 9` |
| `ocr` | `CLM-003` | `line_item.amount` | `scan_not_readable` | `[2] 1318.5` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0250` |
| `ocr` | `CLM-003` | `line_item.description` | `scan_not_readable` | `[3] Pharmacy - General Drugs` |
| `ocr` | `CLM-003` | `line_item.units` | `scan_not_readable` | `[3] 8` |
| `ocr` | `CLM-003` | `line_item.amount` | `scan_not_readable` | `[3] 850.0` |
| `ocr` | `CLM-003` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-003` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `CLM-004` | `document_type` | `scan_not_readable` | `claim_summary` |
| `ocr` | `CLM-004` | `facility` | `scan_not_readable` | `Oak Hollow Health & Rehab` |
| `ocr` | `CLM-004` | `patient_name` | `scan_not_readable` | `Harold Langley` |
| `ocr` | `CLM-004` | `member_id` | `scan_not_readable` | `SNF-414035-UE` |
| `ocr` | `CLM-004` | `payer` | `scan_not_readable` | `Great Lakes Benefit Trust` |
| `ocr` | `CLM-004` | `service_start_date` | `scan_not_readable` | `2026-03-30` |
| `ocr` | `CLM-004` | `service_end_date` | `scan_not_readable` | `2026-04-09` |
| `ocr` | `CLM-004` | `reference_number` | `scan_not_readable` | `CLM-2026-1004` |
| `ocr` | `CLM-004` | `document_date` | `scan_not_readable` | `2026-04-14` |
| `ocr` | `CLM-004` | `total` | `scan_not_readable` | `9262.0` |
| `ocr` | `CLM-004` | `line_items_count` | `scan_not_readable` | `5` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `CLM-004` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-004` | `line_item.units` | `scan_not_readable` | `[0] 17` |
| `ocr` | `CLM-004` | `line_item.amount` | `scan_not_readable` | `[0] 7365.25` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0250` |
| `ocr` | `CLM-004` | `line_item.description` | `scan_not_readable` | `[1] Pharmacy - General Drugs` |
| `ocr` | `CLM-004` | `line_item.units` | `scan_not_readable` | `[1] 2` |
| `ocr` | `CLM-004` | `line_item.amount` | `scan_not_readable` | `[1] 229.5` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0430` |
| `ocr` | `CLM-004` | `line_item.description` | `scan_not_readable` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-004` | `line_item.units` | `scan_not_readable` | `[2] 7` |
| `ocr` | `CLM-004` | `line_item.amount` | `scan_not_readable` | `[2] 1013.25` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0270` |
| `ocr` | `CLM-004` | `line_item.description` | `scan_not_readable` | `[3] Medical/Surgical Supplies` |
| `ocr` | `CLM-004` | `line_item.units` | `scan_not_readable` | `[3] 4` |
| `ocr` | `CLM-004` | `line_item.amount` | `scan_not_readable` | `[3] 306.0` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `scan_not_readable` | `[4] 0440` |
| `ocr` | `CLM-004` | `line_item.description` | `scan_not_readable` | `[4] Speech-Language Pathology` |
| `ocr` | `CLM-004` | `line_item.units` | `scan_not_readable` | `[4] 2` |
| `ocr` | `CLM-004` | `line_item.amount` | `scan_not_readable` | `[4] 348.0` |
| `ocr` | `CLM-004` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-004` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `CLM-005` | `document_type` | `scan_not_readable` | `claim_summary` |
| `ocr` | `CLM-005` | `facility` | `scan_not_readable` | `Birchwood Skilled Nursing Center` |
| `ocr` | `CLM-005` | `patient_name` | `scan_not_readable` | `Gladys Fairchild` |
| `ocr` | `CLM-005` | `member_id` | `scan_not_readable` | `SNF-383405-PP` |
| `ocr` | `CLM-005` | `payer` | `scan_not_readable` | `Midwest Mutual Health Plan` |
| `ocr` | `CLM-005` | `service_start_date` | `scan_not_readable` | `2026-04-16` |
| `ocr` | `CLM-005` | `service_end_date` | `scan_not_readable` | `2026-04-27` |
| `ocr` | `CLM-005` | `reference_number` | `scan_not_readable` | `CLM-2026-1005` |
| `ocr` | `CLM-005` | `document_date` | `scan_not_readable` | `2026-05-02` |
| `ocr` | `CLM-005` | `total` | `scan_not_readable` | `5690.75` |
| `ocr` | `CLM-005` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `CLM-005` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-005` | `line_item.units` | `scan_not_readable` | `[0] 11` |
| `ocr` | `CLM-005` | `line_item.amount` | `scan_not_readable` | `[0] 5040.75` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0250` |
| `ocr` | `CLM-005` | `line_item.description` | `scan_not_readable` | `[1] Pharmacy - General Drugs` |
| `ocr` | `CLM-005` | `line_item.units` | `scan_not_readable` | `[1] 1` |
| `ocr` | `CLM-005` | `line_item.amount` | `scan_not_readable` | `[1] 79.0` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0420` |
| `ocr` | `CLM-005` | `line_item.description` | `scan_not_readable` | `[2] Physical Therapy - Visit` |
| `ocr` | `CLM-005` | `line_item.units` | `scan_not_readable` | `[2] 3` |
| `ocr` | `CLM-005` | `line_item.amount` | `scan_not_readable` | `[2] 466.5` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0300` |
| `ocr` | `CLM-005` | `line_item.description` | `scan_not_readable` | `[3] Clinical Laboratory Panel` |
| `ocr` | `CLM-005` | `line_item.units` | `scan_not_readable` | `[3] 1` |
| `ocr` | `CLM-005` | `line_item.amount` | `scan_not_readable` | `[3] 104.5` |
| `ocr` | `CLM-005` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-005` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `CLM-006` | `document_type` | `scan_not_readable` | `claim_summary` |
| `ocr` | `CLM-006` | `facility` | `scan_not_readable` | `Cedar Creek Care Pavilion` |
| `ocr` | `CLM-006` | `patient_name` | `scan_not_readable` | `Dorothy Halvorsen` |
| `ocr` | `CLM-006` | `member_id` | `scan_not_readable` | `SNF-596792-BJ` |
| `ocr` | `CLM-006` | `payer` | `scan_not_readable` | `Prairie Star Medicare Advantage` |
| `ocr` | `CLM-006` | `service_start_date` | `scan_not_readable` | `2026-04-29` |
| `ocr` | `CLM-006` | `service_end_date` | `scan_not_readable` | `2026-05-07` |
| `ocr` | `CLM-006` | `reference_number` | `scan_not_readable` | `CLM-2026-1006` |
| `ocr` | `CLM-006` | `document_date` | `scan_not_readable` | `2026-05-09` |
| `ocr` | `CLM-006` | `total` | `scan_not_readable` | `7239.75` |
| `ocr` | `CLM-006` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `CLM-006` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-006` | `line_item.units` | `scan_not_readable` | `[0] 10` |
| `ocr` | `CLM-006` | `line_item.amount` | `scan_not_readable` | `[0] 4247.5` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0420` |
| `ocr` | `CLM-006` | `line_item.description` | `scan_not_readable` | `[1] Physical Therapy - Visit` |
| `ocr` | `CLM-006` | `line_item.units` | `scan_not_readable` | `[1] 12` |
| `ocr` | `CLM-006` | `line_item.amount` | `scan_not_readable` | `[1] 1743.0` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0430` |
| `ocr` | `CLM-006` | `line_item.description` | `scan_not_readable` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-006` | `line_item.units` | `scan_not_readable` | `[2] 5` |
| `ocr` | `CLM-006` | `line_item.amount` | `scan_not_readable` | `[2] 721.25` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0440` |
| `ocr` | `CLM-006` | `line_item.description` | `scan_not_readable` | `[3] Speech-Language Pathology` |
| `ocr` | `CLM-006` | `line_item.units` | `scan_not_readable` | `[3] 2` |
| `ocr` | `CLM-006` | `line_item.amount` | `scan_not_readable` | `[3] 403.0` |
| `ocr` | `CLM-006` | `check.anomaly_codes` | `['scan_not_readable']` | `['line_items_total_mismatch']` |
| `ocr` | `REM-001` | `document_type` | `scan_not_readable` | `remittance_advice` |
| `ocr` | `REM-001` | `facility` | `scan_not_readable` | `Maple Ridge Rehabilitation & Nursing` |
| `ocr` | `REM-001` | `patient_name` | `scan_not_readable` | `Irene Granger` |
| `ocr` | `REM-001` | `member_id` | `scan_not_readable` | `SNF-110086-BF` |
| `ocr` | `REM-001` | `payer` | `scan_not_readable` | `Great Lakes Benefit Trust` |
| `ocr` | `REM-001` | `service_start_date` | `scan_not_readable` | `2026-05-18` |
| `ocr` | `REM-001` | `service_end_date` | `scan_not_readable` | `2026-05-26` |
| `ocr` | `REM-001` | `reference_number` | `scan_not_readable` | `ERA-2026-5001` |
| `ocr` | `REM-001` | `document_date` | `scan_not_readable` | `2026-06-07` |
| `ocr` | `REM-001` | `eft_trace_number` | `scan_not_readable` | `EFT-840137` |
| `ocr` | `REM-001` | `total` | `scan_not_readable` | `6782.66` |
| `ocr` | `REM-001` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `REM-001` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-001` | `line_item.units` | `scan_not_readable` | `[0] 18` |
| `ocr` | `REM-001` | `line_item.amount` | `scan_not_readable` | `[0] 5634.67` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0440` |
| `ocr` | `REM-001` | `line_item.description` | `scan_not_readable` | `[1] Speech-Language Pathology` |
| `ocr` | `REM-001` | `line_item.units` | `scan_not_readable` | `[1] 4` |
| `ocr` | `REM-001` | `line_item.amount` | `scan_not_readable` | `[1] 564.57` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0270` |
| `ocr` | `REM-001` | `line_item.description` | `scan_not_readable` | `[2] Medical/Surgical Supplies` |
| `ocr` | `REM-001` | `line_item.units` | `scan_not_readable` | `[2] 5` |
| `ocr` | `REM-001` | `line_item.amount` | `scan_not_readable` | `[2] 320.87` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0430` |
| `ocr` | `REM-001` | `line_item.description` | `scan_not_readable` | `[3] Occupational Therapy - Visit` |
| `ocr` | `REM-001` | `line_item.units` | `scan_not_readable` | `[3] 2` |
| `ocr` | `REM-001` | `line_item.amount` | `scan_not_readable` | `[3] 262.55` |
| `ocr` | `REM-001` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-001` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `REM-002` | `document_type` | `scan_not_readable` | `remittance_advice` |
| `ocr` | `REM-002` | `facility` | `scan_not_readable` | `Oak Hollow Health & Rehab` |
| `ocr` | `REM-002` | `patient_name` | `scan_not_readable` | `Beatrice Caldwell` |
| `ocr` | `REM-002` | `member_id` | `scan_not_readable` | `SNF-778593-DU` |
| `ocr` | `REM-002` | `payer` | `scan_not_readable` | `Midwest Mutual Health Plan` |
| `ocr` | `REM-002` | `service_start_date` | `scan_not_readable` | `2026-06-02` |
| `ocr` | `REM-002` | `service_end_date` | `scan_not_readable` | `2026-06-19` |
| `ocr` | `REM-002` | `reference_number` | `scan_not_readable` | `ERA-2026-5002` |
| `ocr` | `REM-002` | `document_date` | `scan_not_readable` | `2026-07-02` |
| `ocr` | `REM-002` | `eft_trace_number` | `scan_not_readable` | `EFT-840274` |
| `ocr` | `REM-002` | `total` | `scan_not_readable` | `4813.37` |
| `ocr` | `REM-002` | `line_items_count` | `scan_not_readable` | `3` |
| `ocr` | `REM-002` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `REM-002` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-002` | `line_item.units` | `scan_not_readable` | `[0] 12` |
| `ocr` | `REM-002` | `line_item.amount` | `scan_not_readable` | `[0] 3999.06` |
| `ocr` | `REM-002` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0250` |
| `ocr` | `REM-002` | `line_item.description` | `scan_not_readable` | `[1] Pharmacy - General Drugs` |
| `ocr` | `REM-002` | `line_item.units` | `scan_not_readable` | `[1] 7` |
| `ocr` | `REM-002` | `line_item.amount` | `scan_not_readable` | `[1] 431.56` |
| `ocr` | `REM-002` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0430` |
| `ocr` | `REM-002` | `line_item.description` | `scan_not_readable` | `[2] Occupational Therapy - Visit` |
| `ocr` | `REM-002` | `line_item.units` | `scan_not_readable` | `[2] 3` |
| `ocr` | `REM-002` | `line_item.amount` | `scan_not_readable` | `[2] 382.75` |
| `ocr` | `REM-002` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-002` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `REM-003` | `document_type` | `scan_not_readable` | `remittance_advice` |
| `ocr` | `REM-003` | `facility` | `scan_not_readable` | `Birchwood Skilled Nursing Center` |
| `ocr` | `REM-003` | `patient_name` | `scan_not_readable` | `Lillian Kensington` |
| `ocr` | `REM-003` | `member_id` | `scan_not_readable` | `SNF-570725-WV` |
| `ocr` | `REM-003` | `payer` | `scan_not_readable` | `Prairie Star Medicare Advantage` |
| `ocr` | `REM-003` | `service_start_date` | `scan_not_readable` | `2026-06-18` |
| `ocr` | `REM-003` | `service_end_date` | `scan_not_readable` | `2026-06-24` |
| `ocr` | `REM-003` | `reference_number` | `scan_not_readable` | `ERA-2026-5003` |
| `ocr` | `REM-003` | `document_date` | `scan_not_readable` | `2026-07-02` |
| `ocr` | `REM-003` | `eft_trace_number` | `scan_not_readable` | `EFT-840411` |
| `ocr` | `REM-003` | `total` | `scan_not_readable` | `4275.97` |
| `ocr` | `REM-003` | `line_items_count` | `scan_not_readable` | `5` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `REM-003` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-003` | `line_item.units` | `scan_not_readable` | `[0] 6` |
| `ocr` | `REM-003` | `line_item.amount` | `scan_not_readable` | `[0] 2180.25` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0300` |
| `ocr` | `REM-003` | `line_item.description` | `scan_not_readable` | `[1] Clinical Laboratory Panel` |
| `ocr` | `REM-003` | `line_item.units` | `scan_not_readable` | `[1] 4` |
| `ocr` | `REM-003` | `line_item.amount` | `scan_not_readable` | `[1] 249.32` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0440` |
| `ocr` | `REM-003` | `line_item.description` | `scan_not_readable` | `[2] Speech-Language Pathology` |
| `ocr` | `REM-003` | `line_item.units` | `scan_not_readable` | `[2] 3` |
| `ocr` | `REM-003` | `line_item.amount` | `scan_not_readable` | `[2] 469.92` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0250` |
| `ocr` | `REM-003` | `line_item.description` | `scan_not_readable` | `[3] Pharmacy - General Drugs` |
| `ocr` | `REM-003` | `line_item.units` | `scan_not_readable` | `[3] 1` |
| `ocr` | `REM-003` | `line_item.amount` | `scan_not_readable` | `[3] 66.08` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `scan_not_readable` | `[4] 0420` |
| `ocr` | `REM-003` | `line_item.description` | `scan_not_readable` | `[4] Physical Therapy - Visit` |
| `ocr` | `REM-003` | `line_item.units` | `scan_not_readable` | `[4] 8` |
| `ocr` | `REM-003` | `line_item.amount` | `scan_not_readable` | `[4] 1310.4` |
| `ocr` | `REM-003` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-003` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `REM-004` | `document_type` | `scan_not_readable` | `remittance_advice` |
| `ocr` | `REM-004` | `facility` | `scan_not_readable` | `Cedar Creek Care Pavilion` |
| `ocr` | `REM-004` | `patient_name` | `scan_not_readable` | `Evelyn Pendleton` |
| `ocr` | `REM-004` | `member_id` | `scan_not_readable` | `SNF-047076-WP` |
| `ocr` | `REM-004` | `payer` | `scan_not_readable` | `Heartland Senior Care Insurance` |
| `ocr` | `REM-004` | `service_start_date` | `scan_not_readable` | `2026-07-05` |
| `ocr` | `REM-004` | `service_end_date` | `scan_not_readable` | `2026-07-19` |
| `ocr` | `REM-004` | `reference_number` | `scan_not_readable` | `ERA-2026-5004` |
| `ocr` | `REM-004` | `document_date` | `scan_not_readable` | `2026-08-09` |
| `ocr` | `REM-004` | `eft_trace_number` | `scan_not_readable` | `EFT-840548` |
| `ocr` | `REM-004` | `total` | `scan_not_readable` | `5446.81` |
| `ocr` | `REM-004` | `line_items_count` | `scan_not_readable` | `5` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `REM-004` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-004` | `line_item.units` | `scan_not_readable` | `[0] 8` |
| `ocr` | `REM-004` | `line_item.amount` | `scan_not_readable` | `[0] 3025.86` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0440` |
| `ocr` | `REM-004` | `line_item.description` | `scan_not_readable` | `[1] Speech-Language Pathology` |
| `ocr` | `REM-004` | `line_item.units` | `scan_not_readable` | `[1] 5` |
| `ocr` | `REM-004` | `line_item.amount` | `scan_not_readable` | `[1] 852.17` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0420` |
| `ocr` | `REM-004` | `line_item.description` | `scan_not_readable` | `[2] Physical Therapy - Visit` |
| `ocr` | `REM-004` | `line_item.units` | `scan_not_readable` | `[2] 10` |
| `ocr` | `REM-004` | `line_item.amount` | `scan_not_readable` | `[2] 1441.8` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0250` |
| `ocr` | `REM-004` | `line_item.description` | `scan_not_readable` | `[3] Pharmacy - General Drugs` |
| `ocr` | `REM-004` | `line_item.units` | `scan_not_readable` | `[3] 1` |
| `ocr` | `REM-004` | `line_item.amount` | `scan_not_readable` | `[3] 37.38` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `scan_not_readable` | `[4] 0300` |
| `ocr` | `REM-004` | `line_item.description` | `scan_not_readable` | `[4] Clinical Laboratory Panel` |
| `ocr` | `REM-004` | `line_item.units` | `scan_not_readable` | `[4] 1` |
| `ocr` | `REM-004` | `line_item.amount` | `scan_not_readable` | `[4] 89.6` |
| `ocr` | `REM-004` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-004` | `check.anomaly_codes` | `['scan_not_readable']` | `[]` |
| `ocr` | `REM-005` | `document_type` | `scan_not_readable` | `remittance_advice` |
| `ocr` | `REM-005` | `facility` | `scan_not_readable` | `Maple Ridge Rehabilitation & Nursing` |
| `ocr` | `REM-005` | `patient_name` | `scan_not_readable` | `Norman Ellsworth` |
| `ocr` | `REM-005` | `member_id` | `scan_not_readable` | `SNF-234676-BT` |
| `ocr` | `REM-005` | `payer` | `scan_not_readable` | `Great Lakes Benefit Trust` |
| `ocr` | `REM-005` | `service_start_date` | `scan_not_readable` | `2026-07-31` |
| `ocr` | `REM-005` | `service_end_date` | `scan_not_readable` | `2026-07-22` |
| `ocr` | `REM-005` | `reference_number` | `scan_not_readable` | `ERA-2026-5005` |
| `ocr` | `REM-005` | `document_date` | `scan_not_readable` | `2026-08-08` |
| `ocr` | `REM-005` | `eft_trace_number` | `scan_not_readable` | `EFT-840685` |
| `ocr` | `REM-005` | `total` | `scan_not_readable` | `4734.53` |
| `ocr` | `REM-005` | `line_items_count` | `scan_not_readable` | `4` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `scan_not_readable` | `[0] 0191` |
| `ocr` | `REM-005` | `line_item.description` | `scan_not_readable` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-005` | `line_item.units` | `scan_not_readable` | `[0] 8` |
| `ocr` | `REM-005` | `line_item.amount` | `scan_not_readable` | `[0] 2723.76` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `scan_not_readable` | `[1] 0430` |
| `ocr` | `REM-005` | `line_item.description` | `scan_not_readable` | `[1] Occupational Therapy - Visit` |
| `ocr` | `REM-005` | `line_item.units` | `scan_not_readable` | `[1] 7` |
| `ocr` | `REM-005` | `line_item.amount` | `scan_not_readable` | `[1] 835.03` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `scan_not_readable` | `[2] 0420` |
| `ocr` | `REM-005` | `line_item.description` | `scan_not_readable` | `[2] Physical Therapy - Visit` |
| `ocr` | `REM-005` | `line_item.units` | `scan_not_readable` | `[2] 4` |
| `ocr` | `REM-005` | `line_item.amount` | `scan_not_readable` | `[2] 628.32` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `scan_not_readable` | `[3] 0440` |
| `ocr` | `REM-005` | `line_item.description` | `scan_not_readable` | `[3] Speech-Language Pathology` |
| `ocr` | `REM-005` | `line_item.units` | `scan_not_readable` | `[3] 3` |
| `ocr` | `REM-005` | `line_item.amount` | `scan_not_readable` | `[3] 547.42` |
| `ocr` | `REM-005` | `check.anomaly_codes` | `['scan_not_readable']` | `['service_dates_out_of_order']` |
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
| `image` | `CLM-002` | `line_item.units` | `[2] 6` | `[2] 5` |
| `image` | `CLM-003` | `line_item.amount` | `[2] 1348.5` | `[2] 1318.5` |
| `image` | `CLM-003` | `check.needs_review` | `True` | `False` |
| `image` | `CLM-003` | `check.anomaly_codes` | `['line_items_total_mismatch']` | `[]` |
| `image` | `CLM-004` | `member_id` | `SNF-41035-UE` | `SNF-414035-UE` |
| `image` | `CLM-004` | `check.needs_review` | `True` | `False` |
| `image` | `CLM-004` | `check.anomaly_codes` | `['invalid_member_id_format']` | `[]` |
| `image` | `REM-003` | `line_item.units` | `[3] 8` | `[3] 1` |
| `image` | `REM-004` | `reference_number` | `REM-004` | `ERA-2026-5004` |
