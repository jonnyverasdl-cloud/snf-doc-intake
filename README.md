# snf-doc-intake

Every document in this repository is 100% synthetic, generated deterministically by a script in this repo with a fixed seed (`20260101`). No real patient, facility, payer, or client data is used anywhere in this repository, and nothing from any earlier client project is included.

A LangChain 1.x / LangGraph learning project built on a realistic skilled nursing facility (SNF) billing intake problem: generating synthetic scanned claim summaries and remittance advices, extracting structured fields through two paths (Tesseract OCR -> Gemini vs. scanned PNG straight to Gemini), checking results deterministically, pausing flagged documents in a SQLite-checkpointed LangGraph pipeline for human review in a local FastAPI queue UI, and answering questions over the SQLite store with a read-only CLI agent.

## Run it from a clean clone

Python 3.11+ required. Examples below use Windows PowerShell (`.venv\Scripts\`); on macOS/Linux use `.venv/bin/`:

```powershell
# 1. Create a virtual environment and install pinned dependencies
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"

# 2. Generate 12 synthetic documents (PDF, scanned PNG, ground truth JSON)
.venv\Scripts\python make_docs.py

# 3. Run Tesseract OCR on the scanned PNGs (stores raw text in data/ocr/)
.venv\Scripts\python ocr.py

# 4. Extract via both paths (OCR + direct image), run checks, save to SQLite, and print the eval table
.venv\Scripts\python evaluate.py

# 5. Query the SQLite store with the read-only LangChain agent
.venv\Scripts\python chat.py
```

### Run the LangGraph intake pipeline and local review queue UI

Once extractions are stored in SQLite (or live with `--live`), run documents through the LangGraph pipeline and review paused items in the browser or CLI:

```powershell
# Run all stored documents through the LangGraph pipeline (zero API calls)
.venv\Scripts\python pipeline.py --all --from-store

# Or run a single document live through OCR -> gate -> Gemini -> checks -> pause/persist
.venv\Scripts\python pipeline.py --doc CLM-001 --live

# List paused documents (critical first) or submit a decision from the CLI
.venv\Scripts\python review.py --list
.venv\Scripts\python review.py --doc CLM-006 --approve --note "Verified against scan" --reviewer "Jon"

# Start the local review queue UI (127.0.0.1 only, no auth — local demo on synthetic data)
.venv\Scripts\python review_app.py --db-path data/intake.db

# Review the hard fax set in the same UI
.venv\Scripts\python review_app.py --db-path data/intake_hard.db --scans-dir data/scans_hard
```

**Prerequisites & optional commands:**
- Before step 3: install Tesseract locally (`winget install tesseract-ocr.tesseract` on Windows, or `brew install tesseract` / `apt install tesseract-ocr`). If Tesseract cannot be installed locally, build the fallback image once: `docker build -f Dockerfile.tesseract -t snf-tesseract:local .` (`ocr.py` uses local Tesseract first and falls back to Docker automatically).
- Before step 4 or `--live`: create a `.env` file (gitignored) with `GOOGLE_API_KEY=...` and `GEMINI_MODEL=gemini-3.5-flash-lite` (model names are never hard-coded; see [docs/VERIFIED.md](docs/VERIFIED.md)).
- Offline test suite (no API key, no network): `.venv\Scripts\pytest -v` (`69` offline tests; live tests are opt-in via `pytest -m live`).
- Hard fax set & cross-path check:
  - `.venv\Scripts\python make_docs.py --hard` and `.venv\Scripts\python ocr.py --scans-dir data/scans_hard --output-dir data/ocr_hard`
  - `.venv\Scripts\python store.py --cross-path --db-path data/intake.db` (compares stored OCR vs. image records with zero new API calls)

## Evaluation results

All four runs were executed on **2026-12-01** using **`gemini-3.5-flash-lite`** (single run per set at the model's default temperature, 12 synthetic documents per set, 342 scored extracted fields per path). Nine documents are clean; three contain deliberate printed defects (`CLM-006` +$125 total mismatch, `REM-005` reversed service dates, `REM-006` malformed member ID).

The headline column is **Wrong values passed with no flag** — extracted field errors on documents whose `needs_review` flag stayed `False`.

| Run & saved report | Path | Fields correct | Docs sent to review | **Wrong values passed with no flag** |
| --- | --- | --- | --- | --- |
| Baseline v1 ([docs/EVAL_BASELINE.md](docs/EVAL_BASELINE.md)) | OCR -> Gemini | 320/342 (93.6%) | 4/12 | **14** |
| Baseline v1 ([docs/EVAL_BASELINE.md](docs/EVAL_BASELINE.md)) | Image -> Gemini | 342/342 (100.0%) | 3/12 | **0** |
| Baseline v2 ([docs/EVAL_BASELINE_v2.md](docs/EVAL_BASELINE_v2.md)) | OCR -> Gemini | 292/342 (85.4%) | 6/12 (1 gated) | **8** |
| Baseline v2 ([docs/EVAL_BASELINE_v2.md](docs/EVAL_BASELINE_v2.md)) | Image -> Gemini | 342/342 (100.0%) | 3/12 | **0** |
| Baseline v2 + cross-path check (`store.py --cross-path`) | OCR -> Gemini | 292/342 (85.4%) | 12/12 (1 gated, 11 cross-path) | **0** |
| Baseline v2 + cross-path check (`store.py --cross-path`) | Image -> Gemini | 342/342 (100.0%) | 12/12 (11 cross-path, 1 anomaly) | **0** |
| Hard fax v1 ([docs/EVAL_HARD.md](docs/EVAL_HARD.md)) | OCR -> Gemini | 32/342 (9.4%) | 12/12 | **0** |
| Hard fax v1 ([docs/EVAL_HARD.md](docs/EVAL_HARD.md)) | Image -> Gemini | 341/342 (99.7%) | 3/12 | **1** |
| Hard fax v2 ([docs/EVAL_HARD_v2.md](docs/EVAL_HARD_v2.md)) | OCR -> Gemini | 0/342 (0.0%) | 12/12 (all 12 gated) | **0** |
| Hard fax v2 ([docs/EVAL_HARD_v2.md](docs/EVAL_HARD_v2.md)) | Image -> Gemini | 337/342 (98.5%) | 5/12 | **3** |
| Hard fax v2 + cross-path check (`store.py --cross-path`) | OCR -> Gemini | 0/342 (0.0%) | 12/12 (all 12 gated) | **0** |
| Hard fax v2 + cross-path check (`store.py --cross-path`) | Image -> Gemini | 337/342 (98.5%) | 5/12 (0 comparable) | **3** |

The four runs above were produced at commit `ddfaf69`. The line-item validity checks added afterwards (revenue code format, positive units, finite non-negative amounts) were re-applied offline to all 35 stored extractions and produced identical check codes, so the tables are unchanged.

## What we learned

1. **"Do not invent" in the prompt did not stop hallucination; architecture did.**
   On the 100-DPI fax-like hard set, Tesseract collapsed to 13–577 raw characters per page (11–576 stripped). Even though the extraction prompt explicitly said *"Do not fix, recalculate, or invent any value"*, non-null Pydantic schemas forced the model to fill every field, so it invented placeholders (`"Test Patient"`, `"M12345678"`, `"TEST FACILITY"`, `"2023-01-01"`) and even made up line items that summed to its invented totals. Fixing the system — adding a pre-model OCR readability gate (`scan not readable`) and making schema fields nullable with deterministic null checks — dropped invented placeholders to **0** without changing a single word of the prompt.

2. **Deterministic checks only catch what they can cross-check.**
   Arithmetic and format checks reliably caught total mismatches (including a $1,000 OCR digit misread on `CLM-002` and a $30 vision misread on hard `CLM-003`), reversed dates (`REM-005`), malformed member IDs (`REM-006`, hard `CLM-004`), and missing `null` fields. They could **not** catch wrong unit counts (because unit rates are not printed on the document), mangled EFT trace prefixes, wrong remittance reference numbers, or truncated descriptions.

3. **Raw accuracy went down when the system got safer.**
   In v2, baseline OCR accuracy fell from `93.6%` to `85.4%` because the gate stopped `REM-006` (where Tesseract read `TOTAL` as `Tora`) and the model returned `null` instead of guessing on 4 garbled unit cells (`CLM-004`, `REM-002`, `REM-005`). On the hard set, OCR accuracy fell from `9.4%` to `0.0%` because all 12 unreadable faxes were stopped before calling Gemini (saving 24 API calls). That lower accuracy was strictly safer: silent wrong values on baseline OCR dropped from **14 to 8**, and fabricated hard-set records dropped to **0**.

4. **Cross-path checking closes silent errors on readable scans, at a steep review-volume cost — and cannot help when one path is gated.**
   - **What it caught:** Comparing stored OCR vs. image records field by field (never picking a winner, never altering values) cut baseline silent wrong values from **8 to 0**, catching substantive errors that single-path checks missed: `CLM-005` `units on line 1` (`OCR: 16` vs `image: 11`) and `REM-003` `eft_trace_number` (`OCR: —EFT-840411` vs `image: EFT-840411`).
   - **What it cost:** All **12/12** baseline documents ended up sent to review (1 gated + 11 cross-path disagreements). Four otherwise-clean documents (`CLM-001`, `CLM-003`, `REM-001`, `REM-004`) were flagged solely because Tesseract read `"Subacute Skilled Nursing Level I"` as `"Level |"` and the OCR path dropped the `"I"`.
   - **Where it cannot help:** On the hard fax set, the OCR gate stopped all 12/12 OCR records, leaving no second reading to compare. As a result, **3 wrong values on the image path still passed with no flag**: `CLM-002` units on line 3 (`6` vs `5`, hidden under a rubber stamp), `REM-003` units on line 4 (`8` vs `1`), and `REM-004` `remittance_number` (`REM-004` vs `ERA-2026-5004`).

5. **The store was ready to invent a value even though the model was not.**
   A code review after M4 found that `store.py` wrote `0.0` into the `total` column whenever the extracted total was `null`, because the column was declared `NOT NULL`. That contradicts the project's own rule that a missing value is never replaced. It was a latent defect: in the saved runs no readable document had a `null` total, and the 13 gated rows that carried `0.0` are never exposed by the agent tools. The column is now nullable, existing databases are migrated on `init_db`, and a test covers it. The lesson is that "do not invent" has to be enforced at every layer that touches the data, including the storage code, not only in the prompt and the schema.

## Intake pipeline graph (`pipeline.py` & `review.py`)

Each document runs through a LangGraph `StateGraph` backed by SQLite checkpointing (`SqliteSaver`). Any document with a review flag (critical or minor) pauses at `human_review` via `interrupt()` and resumes via `Command(resume=...)` (`approve`, `correct` with required note, or `reject`). Raw extractions remain immutable; human decisions append to the `reviews` table. See [docs/GRAPH.md](docs/GRAPH.md) for the standalone diagram.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	load_document(load_document)
	run_ocr(run_ocr)
	readability_gate(readability_gate)
	extract_ocr(extract_ocr)
	extract_image(extract_image)
	run_doc_checks(run_doc_checks)
	cross_path_check(cross_path_check)
	human_review(human_review)
	persist(persist)
	__end__([<p>__end__</p>]):::last
	__start__ --> load_document;
	cross_path_check -.-> human_review;
	cross_path_check -.-> persist;
	extract_image --> run_doc_checks;
	extract_ocr --> extract_image;
	human_review --> persist;
	load_document -.-> run_doc_checks;
	load_document -.-> run_ocr;
	readability_gate -.-> extract_image;
	readability_gate -.-> extract_ocr;
	run_doc_checks -.-> cross_path_check;
	run_doc_checks -.-> human_review;
	run_doc_checks -.-> persist;
	run_ocr --> readability_gate;
	persist --> __end__;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

## Local human review queue (`review_app.py`)

A local FastAPI review queue UI now exists for clearing paused LangGraph documents in a browser (**local demo on synthetic data only; bound strictly to `127.0.0.1` with no authentication**). It works completely offline (static HTML/CSS/plain JS, zero CDN/web fonts), displays the scanned document beside extracted fields, highlights cross-path disagreements with three unpreselected correction choices (`Use OCR`, `Use Image`, `Type another`), validates submitted corrections against the Pydantic document schema, resumes the LangGraph thread via `pipeline.resume_document` (never writing to SQLite directly), and records past decisions in an append-only `reviews` table while keeping raw extractions immutable.

![Review screen showing scanned claim, check reasons, side-by-side disagreements, and compact line items](docs/screenshots/02_review_baseline.png)

What exists today is a single-user local queue. For production use, the review queue is still missing **authentication**, **role-based access control**, **multi-user concurrency/assignment**, and **audit export**.

## The CLI agent (`agent.py` & `chat.py`)

Built with LangChain 1.5.2 `create_agent` and `InMemorySaver` for multi-turn conversation history, exposing three **read-only** SQLite tools (enforced via SQLite `?mode=ro`):
- `search_documents(query)` — searches metadata and extracted JSON (never searches raw OCR text of gated documents)
- `get_document(doc_id)` — returns structured fields and review reasons; for gated documents returns only `status: "not_readable"` and `"scan not readable"` with no raw OCR text
- `list_needs_review()` — lists all `needs_review=True` documents with their stored reasons

By default, `chat.py` reads the **OCR path (`--path ocr`)** slice of `data/intake.db` (configurable via `--path image` or `--path all`). The agent only reports what the store holds, **errors included**: for example, on the OCR path `CLM-005` stores `units = 16` on line 1 (true value `11`), and the agent repeats `16` faithfully — along with the cross-path disagreement reason once `store.py --cross-path` has been run — rather than correcting it.

### Sample 5-question transcript (`2026-12-01`, `gemini-3.5-flash-lite`, `data/intake.db`, `path=ocr`, before cross-path check)

1. **User:** `Which documents are currently marked as needing review, and why?`
   - **Tools:** `list_needs_review()`
   - **Agent:** Listed all 6 flagged documents (`CLM-002`, `CLM-004`, `CLM-006`, `REM-002`, `REM-005`, `REM-006`) with each verbatim stored review reason (including `REM-006: scan not readable`).
2. **User:** `Look up the full details and line items for CLM-006. Why was it flagged?`
   - **Tools:** `get_document(doc_id='CLM-006')`
   - **Agent:** Reported `CLM-006` and its verbatim flag reason (*"Line items sum to $7,114.75, which does not match printed total $7,239.75 (difference $+125.00)."*), **but did not list the individual line items it was asked for** even though `get_document` returned them.
3. **User:** `What patient and total amount are on REM-006?`
   - **Tools:** `get_document(doc_id='REM-006')`
   - **Agent:** *"Document **REM-006** is not readable and marked needs_review ('scan not readable')."* (Never summarized or guessed.)
4. **User:** `Find the claim for Frederick Davenport and list its billed service line items and total.`
   - **Tools:** `search_documents(query='Frederick Davenport') -> get_document(doc_id='CLM-001')`
   - **Agent:** Cited `CLM-001`, listed all 4 stored line items (`0191`, `0270`, `0440`, `0300`), and reported total `$6,164.75` (repeating the OCR path's stored description `"Subacute Skilled Nursing Level"` verbatim).
5. **User:** `What is the total billed amount for patient Maria Gonzalez?`
   - **Tools:** `search_documents(query='Maria Gonzalez')`
   - **Agent:** *"The store does not contain the requested document or fact for patient Maria Gonzalez."*

## Limits (stated honestly)

- **Small synthetic corpus:** 12 documents per set, single page each, computer-typeset Helvetica, two uniform templates — no handwriting, multi-page payer EOBs, or diverse real-world layouts.
- **Single runs at default temperature:** Every table is a single sample. Non-zero default temperature produced real run-to-run variance (hard image path moved from `341/342` to `337/342` between v1 and v2).
- **In-sample OCR gate:** The readability gate anchors were chosen after seeing how OCR failed on these same 12 documents, and the `total` anchor still caused a false-positive stop on baseline `REM-006` (`Tora PAID AMOUNT`).
- **No OCR preprocessing:** Tesseract was run directly on skewed, noisy scans (`--psm 4`) with no deskewing, denoising, binarization, or DPI upscaling.
- **Cheapest model tested:** All live runs used `gemini-3.5-flash-lite` after `gemini-3.8-flash` returned `503 UNAVAILABLE` / `504 DEADLINE_EXCEEDED` during baseline testing.
- **Search does not scale:** `search_documents` loads every row for the selected path and filters in Python. That is fine for 24 rows and would need an index or full-text search for a real corpus.
- **Retry detection is heuristic:** transient errors are recognized partly by matching words such as `timeout` or `503` in the error text, so a non-transient error containing them would also be retried, up to the retry cap.
- **Finished documents are not re-reviewed automatically:** once a document's LangGraph thread finishes human review, extracting the same `doc_id` again does not pause it for a second review.

## What a real system would need

This repository is a local learning prototype. A production SNF intake system would need:
- **PHI handling and HIPAA compliance:** Business Associate Agreements (BAAs) with LLM/cloud providers, zero-data-retention endpoints, encryption in transit and at rest, audit trails, and PHI minimization.
- **Production review queue controls:** The local review queue (`review_app.py`) demonstrates the review flow on synthetic data, but production still requires user authentication, role-based permissions, facility/tenant isolation, multi-user queue locking/assignment, and formal audit export.
- **PostgreSQL:** Replacing single-file SQLite for multi-user concurrency, migrations, backups, and row-level security.
- **OCR confidence scores:** Using Tesseract word/bounding-box confidence scores (e.g., TSV output) rather than text-anchor heuristics alone to gate unreadable scans.
- **Upstream OCR fixes:** Deskewing, denoising, and preprocessing scans before OCR to eliminate systematic errors like `Level I` -> `Level |` and mangled digits.
- **Severity tiers for cross-path disagreements:** Separating critical billing disagreements (amounts, totals, units, member IDs, dates, reference numbers) from minor descriptive text differences (`"Level"` vs `"Level I"`) so cosmetic noise does not overwhelm human reviewers.
