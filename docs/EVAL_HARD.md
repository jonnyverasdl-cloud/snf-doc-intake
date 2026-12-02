# Extraction Evaluation — Hard Fax Scans (M2b)

- **Date:** 2026-12-01
- **Model (`GEMINI_MODEL`):** `gemini-3.5-flash-lite`
- **Documents evaluated:** 12
- **API calls:** 48 total (24 OCR path + 24 direct-image path; 2 calls per document per path: classify + extract)
- **Failed API calls:** 0 (0 OCR path + 0 direct-image path); errored documents: 0 OCR, 0 image
- **Sampling note:** This is a single run with the model's default temperature, so these numbers represent one sample.

## Accuracy per field (side by side)

| Field | OCR -> Gemini | Image -> Gemini |
| --- | --- | --- |
| `document_type` | 12/12 (100.0%) | 12/12 (100.0%) |
| `facility` | 2/12 (16.7%) | 12/12 (100.0%) |
| `patient_name` | 2/12 (16.7%) | 12/12 (100.0%) |
| `member_id` | 0/12 (0.0%) | 12/12 (100.0%) |
| `payer` | 0/12 (0.0%) | 12/12 (100.0%) |
| `service_start_date` | 2/12 (16.7%) | 12/12 (100.0%) |
| `service_end_date` | 3/12 (25.0%) | 12/12 (100.0%) |
| `reference_number` | 0/12 (0.0%) | 12/12 (100.0%) |
| `document_date` | 3/12 (25.0%) | 12/12 (100.0%) |
| `eft_trace_number` | 0/6 (0.0%) | 6/6 (100.0%) |
| `total` | 0/12 (0.0%) | 12/12 (100.0%) |
| `line_items_count` | 1/12 (8.3%) | 12/12 (100.0%) |
| `line_item.revenue_code` | 5/51 (9.8%) | 51/51 (100.0%) |
| `line_item.description` | 0/51 (0.0%) | 51/51 (100.0%) |
| `line_item.units` | 2/51 (3.9%) | 50/51 (98.0%) |
| `line_item.amount` | 0/51 (0.0%) | 51/51 (100.0%) |
| `check.needs_review` | 3/12 (25.0%) | 12/12 (100.0%) |
| `check.anomaly_codes` | 1/12 (8.3%) | 12/12 (100.0%) |
| **Overall (extracted fields)** | **32/342 (9.4%)** | **341/342 (99.7%)** |

## Deterministic checks vs. ground-truth anomalies

| Doc ID | Ground Truth Anomalies | OCR Path (`needs_review` / codes) | Image Path (`needs_review` / codes) |
| --- | --- | --- | --- |
| `CLM-001` | `none` | `True (invalid_member_id_format)` | `False` |
| `CLM-002` | `none` | `True (invalid_member_id_format)` | `False` |
| `CLM-003` | `none` | `True (invalid_member_id_format)` | `False` |
| `CLM-004` | `none` | `True (invalid_member_id_format)` | `False` |
| `CLM-005` | `none` | `True (missing_line_items, invalid_service_date, invalid_service_date, invalid_document_date, invalid_member_id_format)` | `False` |
| `CLM-006` | `line_items_total_mismatch` | `True (invalid_member_id_format)` | `True (line_items_total_mismatch)` |
| `REM-001` | `none` | `True (missing_line_items, invalid_member_id_format)` | `False` |
| `REM-002` | `none` | `True (missing_line_items, invalid_member_id_format)` | `False` |
| `REM-003` | `none` | `True (missing_line_items, invalid_service_date, invalid_service_date, invalid_document_date, invalid_member_id_format)` | `False` |
| `REM-004` | `none` | `True (missing_line_items, invalid_member_id_format)` | `False` |
| `REM-005` | `service_dates_out_of_order` | `True (missing_line_items, invalid_member_id_format)` | `True (service_dates_out_of_order)` |
| `REM-006` | `invalid_member_id_format` | `True (invalid_member_id_format)` | `True (invalid_member_id_format)` |

## Wrong values beside ground truth

| Path | Doc ID | Field | Extracted (Wrong) | Ground Truth (Right) |
| --- | --- | --- | --- | --- |
| `ocr` | `CLM-001` | `facility` | `Skilled Nursing Facility` | `Birchwood Skilled Nursing Center` |
| `ocr` | `CLM-001` | `patient_name` | `Test Patient` | `Frederick Davenport` |
| `ocr` | `CLM-001` | `member_id` | `M12345678` | `SNF-598502-BG` |
| `ocr` | `CLM-001` | `payer` | `Synthetic Insurance` | `Midwest Mutual Health Plan` |
| `ocr` | `CLM-001` | `reference_number` | `SYNTHETIC-001` | `CLM-2026-1001` |
| `ocr` | `CLM-001` | `document_date` | `2026-02-14` | `2026-02-17` |
| `ocr` | `CLM-001` | `total` | `4225.0` | `6164.75` |
| `ocr` | `CLM-001` | `line_item.description` | `[0] Subacute Skilled Nursing Level` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-001` | `line_item.units` | `[0] 7` | `[0] 11` |
| `ocr` | `CLM-001` | `line_item.amount` | `[0] 3500.0` | `[0] 5046.25` |
| `ocr` | `CLM-001` | `line_item.description` | `[1] Medical Surgical Supplies` | `[1] Medical/Surgical Supplies` |
| `ocr` | `CLM-001` | `line_item.units` | `[1] 2` | `[1] 6` |
| `ocr` | `CLM-001` | `line_item.amount` | `[1] 150.0` | `[1] 189.0` |
| `ocr` | `CLM-001` | `line_item.description` | `[2] Speech Pathology` | `[2] Speech-Language Pathology` |
| `ocr` | `CLM-001` | `line_item.units` | `[2] 3` | `[2] 4` |
| `ocr` | `CLM-001` | `line_item.amount` | `[2] 450.0` | `[2] 814.0` |
| `ocr` | `CLM-001` | `line_item.description` | `[3] General Laboratory` | `[3] Clinical Laboratory Panel` |
| `ocr` | `CLM-001` | `line_item.amount` | `[3] 125.0` | `[3] 115.5` |
| `ocr` | `CLM-001` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-001` | `check.anomaly_codes` | `['invalid_member_id_format']` | `[]` |
| `ocr` | `CLM-002` | `facility` | `SKILLED NURSIN G FACILITY` | `Cedar Creek Care Pavilion` |
| `ocr` | `CLM-002` | `patient_name` | `Test` | `Kenneth Bramwell` |
| `ocr` | `CLM-002` | `member_id` | `7` | `SNF-609065-RV` |
| `ocr` | `CLM-002` | `payer` | `Unknown` | `Prairie Star Medicare Advantage` |
| `ocr` | `CLM-002` | `service_start_date` | `2026-03-05` | `2026-02-24` |
| `ocr` | `CLM-002` | `service_end_date` | `2026-03-05` | `2026-03-03` |
| `ocr` | `CLM-002` | `reference_number` | `5` | `CLM-2026-1002` |
| `ocr` | `CLM-002` | `total` | `0.0` | `8946.75` |
| `ocr` | `CLM-002` | `line_items_count` | `1` | `5` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `[0] 0001` | `[0] 0191` |
| `ocr` | `CLM-002` | `line_item.description` | `[0] Test line item` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-002` | `line_item.units` | `[0] 1` | `[0] 15` |
| `ocr` | `CLM-002` | `line_item.amount` | `[0] 0.0` | `[0] 6030.0` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `[1] None` | `[1] 0440` |
| `ocr` | `CLM-002` | `line_item.description` | `[1] None` | `[1] Speech-Language Pathology` |
| `ocr` | `CLM-002` | `line_item.units` | `[1] None` | `[1] 3` |
| `ocr` | `CLM-002` | `line_item.amount` | `[1] None` | `[1] 481.5` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `[2] None` | `[2] 0430` |
| `ocr` | `CLM-002` | `line_item.description` | `[2] None` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-002` | `line_item.units` | `[2] None` | `[2] 5` |
| `ocr` | `CLM-002` | `line_item.amount` | `[2] None` | `[2] 923.75` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `[3] None` | `[3] 0420` |
| `ocr` | `CLM-002` | `line_item.description` | `[3] None` | `[3] Physical Therapy - Visit` |
| `ocr` | `CLM-002` | `line_item.units` | `[3] None` | `[3] 7` |
| `ocr` | `CLM-002` | `line_item.amount` | `[3] None` | `[3] 1188.25` |
| `ocr` | `CLM-002` | `line_item.revenue_code` | `[4] None` | `[4] 0250` |
| `ocr` | `CLM-002` | `line_item.description` | `[4] None` | `[4] Pharmacy - General Drugs` |
| `ocr` | `CLM-002` | `line_item.units` | `[4] None` | `[4] 3` |
| `ocr` | `CLM-002` | `line_item.amount` | `[4] None` | `[4] 323.25` |
| `ocr` | `CLM-002` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-002` | `check.anomaly_codes` | `['invalid_member_id_format']` | `[]` |
| `ocr` | `CLM-003` | `member_id` | `SNF-A96BIEDE` | `SNF-196816-DL` |
| `ocr` | `CLM-003` | `payer` | `Synthetic Payer` | `Heartland Senior Care Insurance` |
| `ocr` | `CLM-003` | `service_start_date` | `2026-03-08` | `2026-03-09` |
| `ocr` | `CLM-003` | `reference_number` | `GLM-2026-1003` | `CLM-2026-1003` |
| `ocr` | `CLM-003` | `document_date` | `2026-03-26` | `2026-03-24` |
| `ocr` | `CLM-003` | `total` | `1350.0` | `8765.5` |
| `ocr` | `CLM-003` | `line_items_count` | `2` | `4` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `[0] 0420` | `[0] 0191` |
| `ocr` | `CLM-003` | `line_item.description` | `[0] Physical Therapy - Visit` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-003` | `line_item.units` | `[0] 5` | `[0] 12` |
| `ocr` | `CLM-003` | `line_item.amount` | `[0] 750.0` | `[0] 5337.0` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `[1] 0430` | `[1] 0420` |
| `ocr` | `CLM-003` | `line_item.description` | `[1] Occupational Therapy - Visit` | `[1] Physical Therapy - Visit` |
| `ocr` | `CLM-003` | `line_item.units` | `[1] 4` | `[1] 8` |
| `ocr` | `CLM-003` | `line_item.amount` | `[1] 600.0` | `[1] 1260.0` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `[2] None` | `[2] 0430` |
| `ocr` | `CLM-003` | `line_item.description` | `[2] None` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-003` | `line_item.units` | `[2] None` | `[2] 9` |
| `ocr` | `CLM-003` | `line_item.amount` | `[2] None` | `[2] 1318.5` |
| `ocr` | `CLM-003` | `line_item.revenue_code` | `[3] None` | `[3] 0250` |
| `ocr` | `CLM-003` | `line_item.description` | `[3] None` | `[3] Pharmacy - General Drugs` |
| `ocr` | `CLM-003` | `line_item.units` | `[3] None` | `[3] 8` |
| `ocr` | `CLM-003` | `line_item.amount` | `[3] None` | `[3] 850.0` |
| `ocr` | `CLM-003` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-003` | `check.anomaly_codes` | `['invalid_member_id_format']` | `[]` |
| `ocr` | `CLM-004` | `member_id` | `GH-414036UE` | `SNF-414035-UE` |
| `ocr` | `CLM-004` | `payer` | `MediCare` | `Great Lakes Benefit Trust` |
| `ocr` | `CLM-004` | `service_start_date` | `2026-03-20` | `2026-03-30` |
| `ocr` | `CLM-004` | `reference_number` | `CUN-2026-1008` | `CLM-2026-1004` |
| `ocr` | `CLM-004` | `total` | `2622.2` | `9262.0` |
| `ocr` | `CLM-004` | `line_items_count` | `4` | `5` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `[0] 0430` | `[0] 0191` |
| `ocr` | `CLM-004` | `line_item.description` | `[0] Occupational Therapy - Visit` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-004` | `line_item.units` | `[0] 3` | `[0] 17` |
| `ocr` | `CLM-004` | `line_item.amount` | `[0] 1013.25` | `[0] 7365.25` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `[1] 0270` | `[1] 0250` |
| `ocr` | `CLM-004` | `line_item.description` | `[1] Medical Surgical Supplies` | `[1] Pharmacy - General Drugs` |
| `ocr` | `CLM-004` | `line_item.amount` | `[1] 306.0` | `[1] 229.5` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `[2] 0440` | `[2] 0430` |
| `ocr` | `CLM-004` | `line_item.description` | `[2] Speech-Language Pathology` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-004` | `line_item.units` | `[2] 1` | `[2] 7` |
| `ocr` | `CLM-004` | `line_item.amount` | `[2] 248.0` | `[2] 1013.25` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `[3] 0191` | `[3] 0270` |
| `ocr` | `CLM-004` | `line_item.description` | `[3] Skilled Nursing Services` | `[3] Medical/Surgical Supplies` |
| `ocr` | `CLM-004` | `line_item.units` | `[3] 14` | `[3] 4` |
| `ocr` | `CLM-004` | `line_item.amount` | `[3] 1054.95` | `[3] 306.0` |
| `ocr` | `CLM-004` | `line_item.revenue_code` | `[4] None` | `[4] 0440` |
| `ocr` | `CLM-004` | `line_item.description` | `[4] None` | `[4] Speech-Language Pathology` |
| `ocr` | `CLM-004` | `line_item.units` | `[4] None` | `[4] 2` |
| `ocr` | `CLM-004` | `line_item.amount` | `[4] None` | `[4] 348.0` |
| `ocr` | `CLM-004` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-004` | `check.anomaly_codes` | `['invalid_member_id_format']` | `[]` |
| `ocr` | `CLM-005` | `facility` | `` | `Birchwood Skilled Nursing Center` |
| `ocr` | `CLM-005` | `patient_name` | `` | `Gladys Fairchild` |
| `ocr` | `CLM-005` | `member_id` | `` | `SNF-383405-PP` |
| `ocr` | `CLM-005` | `payer` | `` | `Midwest Mutual Health Plan` |
| `ocr` | `CLM-005` | `service_start_date` | `` | `2026-04-16` |
| `ocr` | `CLM-005` | `service_end_date` | `` | `2026-04-27` |
| `ocr` | `CLM-005` | `reference_number` | `` | `CLM-2026-1005` |
| `ocr` | `CLM-005` | `document_date` | `` | `2026-05-02` |
| `ocr` | `CLM-005` | `total` | `0.0` | `5690.75` |
| `ocr` | `CLM-005` | `line_items_count` | `0` | `4` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `[0] None` | `[0] 0191` |
| `ocr` | `CLM-005` | `line_item.description` | `[0] None` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-005` | `line_item.units` | `[0] None` | `[0] 11` |
| `ocr` | `CLM-005` | `line_item.amount` | `[0] None` | `[0] 5040.75` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `[1] None` | `[1] 0250` |
| `ocr` | `CLM-005` | `line_item.description` | `[1] None` | `[1] Pharmacy - General Drugs` |
| `ocr` | `CLM-005` | `line_item.units` | `[1] None` | `[1] 1` |
| `ocr` | `CLM-005` | `line_item.amount` | `[1] None` | `[1] 79.0` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `[2] None` | `[2] 0420` |
| `ocr` | `CLM-005` | `line_item.description` | `[2] None` | `[2] Physical Therapy - Visit` |
| `ocr` | `CLM-005` | `line_item.units` | `[2] None` | `[2] 3` |
| `ocr` | `CLM-005` | `line_item.amount` | `[2] None` | `[2] 466.5` |
| `ocr` | `CLM-005` | `line_item.revenue_code` | `[3] None` | `[3] 0300` |
| `ocr` | `CLM-005` | `line_item.description` | `[3] None` | `[3] Clinical Laboratory Panel` |
| `ocr` | `CLM-005` | `line_item.units` | `[3] None` | `[3] 1` |
| `ocr` | `CLM-005` | `line_item.amount` | `[3] None` | `[3] 104.5` |
| `ocr` | `CLM-005` | `check.needs_review` | `True` | `False` |
| `ocr` | `CLM-005` | `check.anomaly_codes` | `['invalid_document_date', 'invalid_member_id_format', 'invalid_service_date', 'invalid_service_date', 'missing_line_items']` | `[]` |
| `ocr` | `CLM-006` | `facility` | `SYNTHENC` | `Cedar Creek Care Pavilion` |
| `ocr` | `CLM-006` | `patient_name` | `Test` | `Dorothy Halvorsen` |
| `ocr` | `CLM-006` | `member_id` | `123456` | `SNF-596792-BJ` |
| `ocr` | `CLM-006` | `payer` | `Test Payer` | `Prairie Star Medicare Advantage` |
| `ocr` | `CLM-006` | `service_start_date` | `2023-01-01` | `2026-04-29` |
| `ocr` | `CLM-006` | `service_end_date` | `2023-01-31` | `2026-05-07` |
| `ocr` | `CLM-006` | `reference_number` | `CLM-4,2a7-50` | `CLM-2026-1006` |
| `ocr` | `CLM-006` | `document_date` | `2023-01-01` | `2026-05-09` |
| `ocr` | `CLM-006` | `total` | `2867.25` | `7239.75` |
| `ocr` | `CLM-006` | `line_items_count` | `3` | `4` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `[0] 0421` | `[0] 0191` |
| `ocr` | `CLM-006` | `line_item.description` | `[0] Physical Therapy Visit` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `CLM-006` | `line_item.units` | `[0] 1` | `[0] 10` |
| `ocr` | `CLM-006` | `line_item.amount` | `[0] 1743.0` | `[0] 4247.5` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `[1] 0431` | `[1] 0420` |
| `ocr` | `CLM-006` | `line_item.description` | `[1] Occupational Therapy Visit` | `[1] Physical Therapy - Visit` |
| `ocr` | `CLM-006` | `line_item.units` | `[1] 1` | `[1] 12` |
| `ocr` | `CLM-006` | `line_item.amount` | `[1] 721.25` | `[1] 1743.0` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `[2] 0441` | `[2] 0430` |
| `ocr` | `CLM-006` | `line_item.description` | `[2] Speech Therapy` | `[2] Occupational Therapy - Visit` |
| `ocr` | `CLM-006` | `line_item.units` | `[2] 1` | `[2] 5` |
| `ocr` | `CLM-006` | `line_item.amount` | `[2] 403.0` | `[2] 721.25` |
| `ocr` | `CLM-006` | `line_item.revenue_code` | `[3] None` | `[3] 0440` |
| `ocr` | `CLM-006` | `line_item.description` | `[3] None` | `[3] Speech-Language Pathology` |
| `ocr` | `CLM-006` | `line_item.units` | `[3] None` | `[3] 2` |
| `ocr` | `CLM-006` | `line_item.amount` | `[3] None` | `[3] 403.0` |
| `ocr` | `CLM-006` | `check.anomaly_codes` | `['invalid_member_id_format']` | `['line_items_total_mismatch']` |
| `ocr` | `REM-001` | `facility` | `SYNTRENC Test Docume SNe ra fe ioc Seectonment ani` | `Maple Ridge Rehabilitation & Nursing` |
| `ocr` | `REM-001` | `patient_name` | `Ne rest patent` | `Irene Granger` |
| `ocr` | `REM-001` | `member_id` | `Recon` | `SNF-110086-BF` |
| `ocr` | `REM-001` | `payer` | `SF payer doin` | `Great Lakes Benefit Trust` |
| `ocr` | `REM-001` | `service_start_date` | `2026-06-01` | `2026-05-18` |
| `ocr` | `REM-001` | `service_end_date` | `2026-06-07` | `2026-05-26` |
| `ocr` | `REM-001` | `reference_number` | `ERA2026-5001` | `ERA-2026-5001` |
| `ocr` | `REM-001` | `eft_trace_number` | `EFT-84o137` | `EFT-840137` |
| `ocr` | `REM-001` | `total` | `0.0` | `6782.66` |
| `ocr` | `REM-001` | `line_items_count` | `0` | `4` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `[0] None` | `[0] 0191` |
| `ocr` | `REM-001` | `line_item.description` | `[0] None` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-001` | `line_item.units` | `[0] None` | `[0] 18` |
| `ocr` | `REM-001` | `line_item.amount` | `[0] None` | `[0] 5634.67` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `[1] None` | `[1] 0440` |
| `ocr` | `REM-001` | `line_item.description` | `[1] None` | `[1] Speech-Language Pathology` |
| `ocr` | `REM-001` | `line_item.units` | `[1] None` | `[1] 4` |
| `ocr` | `REM-001` | `line_item.amount` | `[1] None` | `[1] 564.57` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `[2] None` | `[2] 0270` |
| `ocr` | `REM-001` | `line_item.description` | `[2] None` | `[2] Medical/Surgical Supplies` |
| `ocr` | `REM-001` | `line_item.units` | `[2] None` | `[2] 5` |
| `ocr` | `REM-001` | `line_item.amount` | `[2] None` | `[2] 320.87` |
| `ocr` | `REM-001` | `line_item.revenue_code` | `[3] None` | `[3] 0430` |
| `ocr` | `REM-001` | `line_item.description` | `[3] None` | `[3] Occupational Therapy - Visit` |
| `ocr` | `REM-001` | `line_item.units` | `[3] None` | `[3] 2` |
| `ocr` | `REM-001` | `line_item.amount` | `[3] None` | `[3] 262.55` |
| `ocr` | `REM-001` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-001` | `check.anomaly_codes` | `['invalid_member_id_format', 'missing_line_items']` | `[]` |
| `ocr` | `REM-002` | `facility` | `ICE` | `Oak Hollow Health & Rehab` |
| `ocr` | `REM-002` | `patient_name` | `` | `Beatrice Caldwell` |
| `ocr` | `REM-002` | `member_id` | `` | `SNF-778593-DU` |
| `ocr` | `REM-002` | `payer` | `` | `Midwest Mutual Health Plan` |
| `ocr` | `REM-002` | `service_start_date` | `2008-01-01` | `2026-06-02` |
| `ocr` | `REM-002` | `service_end_date` | `2008-01-01` | `2026-06-19` |
| `ocr` | `REM-002` | `reference_number` | `ERA` | `ERA-2026-5002` |
| `ocr` | `REM-002` | `document_date` | `2008-07-02` | `2026-07-02` |
| `ocr` | `REM-002` | `eft_trace_number` | `SAOZTS` | `EFT-840274` |
| `ocr` | `REM-002` | `total` | `0.0` | `4813.37` |
| `ocr` | `REM-002` | `line_items_count` | `0` | `3` |
| `ocr` | `REM-002` | `line_item.revenue_code` | `[0] None` | `[0] 0191` |
| `ocr` | `REM-002` | `line_item.description` | `[0] None` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-002` | `line_item.units` | `[0] None` | `[0] 12` |
| `ocr` | `REM-002` | `line_item.amount` | `[0] None` | `[0] 3999.06` |
| `ocr` | `REM-002` | `line_item.revenue_code` | `[1] None` | `[1] 0250` |
| `ocr` | `REM-002` | `line_item.description` | `[1] None` | `[1] Pharmacy - General Drugs` |
| `ocr` | `REM-002` | `line_item.units` | `[1] None` | `[1] 7` |
| `ocr` | `REM-002` | `line_item.amount` | `[1] None` | `[1] 431.56` |
| `ocr` | `REM-002` | `line_item.revenue_code` | `[2] None` | `[2] 0430` |
| `ocr` | `REM-002` | `line_item.description` | `[2] None` | `[2] Occupational Therapy - Visit` |
| `ocr` | `REM-002` | `line_item.units` | `[2] None` | `[2] 3` |
| `ocr` | `REM-002` | `line_item.amount` | `[2] None` | `[2] 382.75` |
| `ocr` | `REM-002` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-002` | `check.anomaly_codes` | `['invalid_member_id_format', 'missing_line_items']` | `[]` |
| `ocr` | `REM-003` | `facility` | `` | `Birchwood Skilled Nursing Center` |
| `ocr` | `REM-003` | `patient_name` | `` | `Lillian Kensington` |
| `ocr` | `REM-003` | `member_id` | `` | `SNF-570725-WV` |
| `ocr` | `REM-003` | `payer` | `` | `Prairie Star Medicare Advantage` |
| `ocr` | `REM-003` | `service_start_date` | `` | `2026-06-18` |
| `ocr` | `REM-003` | `service_end_date` | `` | `2026-06-24` |
| `ocr` | `REM-003` | `reference_number` | `` | `ERA-2026-5003` |
| `ocr` | `REM-003` | `document_date` | `` | `2026-07-02` |
| `ocr` | `REM-003` | `eft_trace_number` | `` | `EFT-840411` |
| `ocr` | `REM-003` | `total` | `0.0` | `4275.97` |
| `ocr` | `REM-003` | `line_items_count` | `0` | `5` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `[0] None` | `[0] 0191` |
| `ocr` | `REM-003` | `line_item.description` | `[0] None` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-003` | `line_item.units` | `[0] None` | `[0] 6` |
| `ocr` | `REM-003` | `line_item.amount` | `[0] None` | `[0] 2180.25` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `[1] None` | `[1] 0300` |
| `ocr` | `REM-003` | `line_item.description` | `[1] None` | `[1] Clinical Laboratory Panel` |
| `ocr` | `REM-003` | `line_item.units` | `[1] None` | `[1] 4` |
| `ocr` | `REM-003` | `line_item.amount` | `[1] None` | `[1] 249.32` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `[2] None` | `[2] 0440` |
| `ocr` | `REM-003` | `line_item.description` | `[2] None` | `[2] Speech-Language Pathology` |
| `ocr` | `REM-003` | `line_item.units` | `[2] None` | `[2] 3` |
| `ocr` | `REM-003` | `line_item.amount` | `[2] None` | `[2] 469.92` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `[3] None` | `[3] 0250` |
| `ocr` | `REM-003` | `line_item.description` | `[3] None` | `[3] Pharmacy - General Drugs` |
| `ocr` | `REM-003` | `line_item.units` | `[3] None` | `[3] 1` |
| `ocr` | `REM-003` | `line_item.amount` | `[3] None` | `[3] 66.08` |
| `ocr` | `REM-003` | `line_item.revenue_code` | `[4] None` | `[4] 0420` |
| `ocr` | `REM-003` | `line_item.description` | `[4] None` | `[4] Physical Therapy - Visit` |
| `ocr` | `REM-003` | `line_item.units` | `[4] None` | `[4] 8` |
| `ocr` | `REM-003` | `line_item.amount` | `[4] None` | `[4] 1310.4` |
| `ocr` | `REM-003` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-003` | `check.anomaly_codes` | `['invalid_document_date', 'invalid_member_id_format', 'invalid_service_date', 'invalid_service_date', 'missing_line_items']` | `[]` |
| `ocr` | `REM-004` | `facility` | `N/A` | `Cedar Creek Care Pavilion` |
| `ocr` | `REM-004` | `patient_name` | `N/A` | `Evelyn Pendleton` |
| `ocr` | `REM-004` | `member_id` | `N/A` | `SNF-047076-WP` |
| `ocr` | `REM-004` | `payer` | `N/A` | `Heartland Senior Care Insurance` |
| `ocr` | `REM-004` | `service_start_date` | `1900-01-01` | `2026-07-05` |
| `ocr` | `REM-004` | `service_end_date` | `1900-01-01` | `2026-07-19` |
| `ocr` | `REM-004` | `reference_number` | `N/A` | `ERA-2026-5004` |
| `ocr` | `REM-004` | `document_date` | `1900-01-01` | `2026-08-09` |
| `ocr` | `REM-004` | `eft_trace_number` | `N/A` | `EFT-840548` |
| `ocr` | `REM-004` | `total` | `0.0` | `5446.81` |
| `ocr` | `REM-004` | `line_items_count` | `0` | `5` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `[0] None` | `[0] 0191` |
| `ocr` | `REM-004` | `line_item.description` | `[0] None` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-004` | `line_item.units` | `[0] None` | `[0] 8` |
| `ocr` | `REM-004` | `line_item.amount` | `[0] None` | `[0] 3025.86` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `[1] None` | `[1] 0440` |
| `ocr` | `REM-004` | `line_item.description` | `[1] None` | `[1] Speech-Language Pathology` |
| `ocr` | `REM-004` | `line_item.units` | `[1] None` | `[1] 5` |
| `ocr` | `REM-004` | `line_item.amount` | `[1] None` | `[1] 852.17` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `[2] None` | `[2] 0420` |
| `ocr` | `REM-004` | `line_item.description` | `[2] None` | `[2] Physical Therapy - Visit` |
| `ocr` | `REM-004` | `line_item.units` | `[2] None` | `[2] 10` |
| `ocr` | `REM-004` | `line_item.amount` | `[2] None` | `[2] 1441.8` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `[3] None` | `[3] 0250` |
| `ocr` | `REM-004` | `line_item.description` | `[3] None` | `[3] Pharmacy - General Drugs` |
| `ocr` | `REM-004` | `line_item.units` | `[3] None` | `[3] 1` |
| `ocr` | `REM-004` | `line_item.amount` | `[3] None` | `[3] 37.38` |
| `ocr` | `REM-004` | `line_item.revenue_code` | `[4] None` | `[4] 0300` |
| `ocr` | `REM-004` | `line_item.description` | `[4] None` | `[4] Clinical Laboratory Panel` |
| `ocr` | `REM-004` | `line_item.units` | `[4] None` | `[4] 1` |
| `ocr` | `REM-004` | `line_item.amount` | `[4] None` | `[4] 89.6` |
| `ocr` | `REM-004` | `check.needs_review` | `True` | `False` |
| `ocr` | `REM-004` | `check.anomaly_codes` | `['invalid_member_id_format', 'missing_line_items']` | `[]` |
| `ocr` | `REM-005` | `facility` | `SYNTHETIC TEST DOCUMENT` | `Maple Ridge Rehabilitation & Nursing` |
| `ocr` | `REM-005` | `patient_name` | `pornen Elsworth` | `Norman Ellsworth` |
| `ocr` | `REM-005` | `member_id` | `UNKNOWN` | `SNF-234676-BT` |
| `ocr` | `REM-005` | `payer` | `SYNTHETIC TEST DOCUMENT` | `Great Lakes Benefit Trust` |
| `ocr` | `REM-005` | `service_end_date` | `2028-07-22` | `2026-07-22` |
| `ocr` | `REM-005` | `reference_number` | `EM-005` | `ERA-2026-5005` |
| `ocr` | `REM-005` | `document_date` | `2026-07-31` | `2026-08-08` |
| `ocr` | `REM-005` | `eft_trace_number` | `EFT-340685` | `EFT-840685` |
| `ocr` | `REM-005` | `total` | `0.0` | `4734.53` |
| `ocr` | `REM-005` | `line_items_count` | `0` | `4` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `[0] None` | `[0] 0191` |
| `ocr` | `REM-005` | `line_item.description` | `[0] None` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-005` | `line_item.units` | `[0] None` | `[0] 8` |
| `ocr` | `REM-005` | `line_item.amount` | `[0] None` | `[0] 2723.76` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `[1] None` | `[1] 0430` |
| `ocr` | `REM-005` | `line_item.description` | `[1] None` | `[1] Occupational Therapy - Visit` |
| `ocr` | `REM-005` | `line_item.units` | `[1] None` | `[1] 7` |
| `ocr` | `REM-005` | `line_item.amount` | `[1] None` | `[1] 835.03` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `[2] None` | `[2] 0420` |
| `ocr` | `REM-005` | `line_item.description` | `[2] None` | `[2] Physical Therapy - Visit` |
| `ocr` | `REM-005` | `line_item.units` | `[2] None` | `[2] 4` |
| `ocr` | `REM-005` | `line_item.amount` | `[2] None` | `[2] 628.32` |
| `ocr` | `REM-005` | `line_item.revenue_code` | `[3] None` | `[3] 0440` |
| `ocr` | `REM-005` | `line_item.description` | `[3] None` | `[3] Speech-Language Pathology` |
| `ocr` | `REM-005` | `line_item.units` | `[3] None` | `[3] 3` |
| `ocr` | `REM-005` | `line_item.amount` | `[3] None` | `[3] 547.42` |
| `ocr` | `REM-005` | `check.anomaly_codes` | `['invalid_member_id_format', 'missing_line_items']` | `['service_dates_out_of_order']` |
| `ocr` | `REM-006` | `facility` | `TEST FACILITY` | `Oak Hollow Health & Rehab` |
| `ocr` | `REM-006` | `patient_name` | `TEST PATIENT` | `Arthur Aldridge` |
| `ocr` | `REM-006` | `member_id` | `12345` | `SNF-9421-X` |
| `ocr` | `REM-006` | `payer` | `TEST PAYER` | `Midwest Mutual Health Plan` |
| `ocr` | `REM-006` | `service_start_date` | `2023-01-01` | `2026-08-10` |
| `ocr` | `REM-006` | `service_end_date` | `2023-01-01` | `2026-08-26` |
| `ocr` | `REM-006` | `reference_number` | `12345` | `ERA-2026-5006` |
| `ocr` | `REM-006` | `document_date` | `2023-01-01` | `2026-09-09` |
| `ocr` | `REM-006` | `eft_trace_number` | `12345` | `EFT-840822` |
| `ocr` | `REM-006` | `total` | `100.0` | `5645.76` |
| `ocr` | `REM-006` | `line_items_count` | `1` | `4` |
| `ocr` | `REM-006` | `line_item.description` | `[0] ROOM AND BOARD` | `[0] Subacute Skilled Nursing Level I` |
| `ocr` | `REM-006` | `line_item.units` | `[0] 1` | `[0] 7` |
| `ocr` | `REM-006` | `line_item.amount` | `[0] 100.0` | `[0] 2958.86` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `[1] None` | `[1] 0420` |
| `ocr` | `REM-006` | `line_item.description` | `[1] None` | `[1] Physical Therapy - Visit` |
| `ocr` | `REM-006` | `line_item.units` | `[1] None` | `[1] 11` |
| `ocr` | `REM-006` | `line_item.amount` | `[1] None` | `[1] 1486.48` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `[2] None` | `[2] 0270` |
| `ocr` | `REM-006` | `line_item.description` | `[2] None` | `[2] Medical/Surgical Supplies` |
| `ocr` | `REM-006` | `line_item.units` | `[2] None` | `[2] 5` |
| `ocr` | `REM-006` | `line_item.amount` | `[2] None` | `[2] 200.23` |
| `ocr` | `REM-006` | `line_item.revenue_code` | `[3] None` | `[3] 0430` |
| `ocr` | `REM-006` | `line_item.description` | `[3] None` | `[3] Occupational Therapy - Visit` |
| `ocr` | `REM-006` | `line_item.units` | `[3] None` | `[3] 7` |
| `ocr` | `REM-006` | `line_item.amount` | `[3] None` | `[3] 1000.19` |
| `image` | `CLM-002` | `line_item.units` | `[2] 6` | `[2] 5` |
