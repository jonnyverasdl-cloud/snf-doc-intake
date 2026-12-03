# snf-doc-intake: brief for M5 and M6

Same owner, rules and working agreement as docs/BRIEF.md. Rules 1 to 5 still
hold. This brief changes one thing in the original scope: a local review UI is
now in scope (M6). Everything else under "Out of scope" stays out.

Jon commits. No agent runs git commit or push. One milestone at a time: stop
after each and report. Each milestone ends with commit_msg.txt and the file list.

## Before coding: verify, do not recall

Read the current docs and record what you verified in docs/VERIFIED.md (page
URLs, date, exact imports and signatures, pinned versions):
- LangGraph: a graph with typed state, nodes, edges and conditional edges
- LangGraph: pausing a run for human input and resuming it with a value
- LangGraph: a checkpointer that persists to SQLite, so a paused run survives a
  process restart (name the package and pin it)
- LangGraph: exporting the compiled graph as a Mermaid diagram
- For M6 only: FastAPI and its test client (pin what you install)
If the docs differ from this brief, the docs win. Say so in the report.

## M5. The intake pipeline as a graph

Goal: one document goes through an explicit graph, and a document that needs
review stops and waits for a person.

### The graph
- New module `pipeline.py`. Nodes are thin wrappers around the existing
  functions (`ocr.ocr_image`, `extract.check_ocr_readability`,
  `extract.extract_from_ocr_text`, `extract.extract_from_image`,
  `checks.run_checks`, `checks.compare_cross_path`, `store.save_extraction`).
  Do not copy or rewrite their logic.
- State (typed): doc_id, scan path, OCR text, gate result and reasons, the OCR
  extraction, the image extraction, check results per path, cross-path
  disagreements, review decision, final status.
- Flow:
  1. load document
  2. OCR
  3. readability gate. If it fails, skip the OCR-path model call.
  4. extract (OCR path, when not gated) and extract (image path)
  5. deterministic checks per path
  6. cross-path comparison, when both paths exist
  7. route: no flags on either path -> persist. Any flag -> human review.
  8. human review: the run pauses and exposes a payload (doc_id, scan path,
     both extractions, every review reason with its severity). It resumes with
     one decision: `approve`, `correct` (corrected fields plus a required
     note), or `reject`.
  9. persist
- Persistence: the SQLite checkpointer, so a paused document can be resumed
  from another process. One thread per document run.

### Severity (new)
Today the cross-path check sends all 12 baseline documents to review, four of
them only for "Level" vs "Level I". Every review reason now carries a severity:
- `critical`: amounts, totals, units, member id, dates, reference numbers,
  revenue codes, a missing required field, `scan_not_readable`,
  `extraction_error`.
- `minor`: descriptive text only (facility, patient name spelling, payer,
  line-item description).
Severity orders and labels the queue. It never auto-approves: a document with
only minor reasons still waits for a person. Keep the mapping in one place in
`checks.py`, with a test per code.

### Reviews never overwrite extractions
Rule 4 extends to people. Add a `reviews` table (doc_id, decision,
corrected_json, note, reviewer, reviewed_at). Raw extractions stay immutable
beside it. A second review of the same document adds a row; it never edits the
first.

### Running without spending API calls (new)
`pipeline.py --from-store` builds the runs from the extractions already saved
in the store: it skips OCR and the model calls and enters the graph at the
checks. This is the default way to fill the review queue for tests and for the
UI. A live run is opt-in (`--live`) and prints how many API calls it made.

### CLI
- `python pipeline.py --doc CLM-001 --from-store` and `--all --from-store`
- `python pipeline.py --doc CLM-001 --live`
- `--db-path`, `--scans-dir`, `--ocr-dir` work as in the existing scripts, so
  the hard set runs the same way
- `python review.py --list` shows paused documents, critical first
- `python review.py --doc CLM-006 --approve | --reject | --correct file.json --note "..." --reviewer "name"`

### The agent sees reviews
`get_document` returns the latest review beside the extraction (decision,
note, reviewer, time, corrected fields). It never merges them into one record,
and the agent says which values are the extraction and which are the
correction. Tools stay read-only.

### Diagram
Write the Mermaid diagram of the compiled graph to docs/GRAPH.md and embed it
in the README.

### Tests (offline, fake chat model, no key, no network)
- a clean document runs to the end with no pause
- a document with a failed check pauses, and the payload carries its reasons
  and severities
- a gated document makes zero OCR-path model calls and still reaches review
- `--from-store` makes zero model calls
- resume with `approve` writes a review row and finishes
- resume with `correct` stores the correction and leaves the raw extraction
  byte-for-byte unchanged
- resume with `correct` and no note is refused
- a paused run survives closing and reopening the checkpointer
- running a finished document again does not create duplicate rows
- for the same inputs, the graph produces the same check codes as calling the
  functions directly
- every check code has a severity

### Report
What you verified in the docs, the test output, the diagram, the review queue
for the baseline set and the hard set (how many critical, how many minor
only), and whether the README evaluation tables are affected. They should not be.

## M6. Local review queue UI

Goal: a reviewer clears the paused documents in a browser.

Do not start M6 until Jon approves the frontend approach. First reply with a
short proposal (server templates, or one static page with plain JS) and a
sketch of the review screen. No Node build step unless approved.

- FastAPI app in `review_app.py`, bound to 127.0.0.1 only. No auth: say in the
  UI and in the README that this is a local demo on synthetic data.
- Endpoints: list paused documents, get one review payload, serve the scan
  image, submit a decision, list past reviews. Submitting a decision resumes
  the graph. The UI never writes to the store directly.
- Screens:
  1. Queue: document id, type, critical and minor reason counts, how long it
     has waited. Critical first. An empty state when nothing is pending.
  2. Review: the scan on the left with zoom. On the right, each field with the
     OCR value and the image value side by side, disagreements highlighted,
     nulls shown as "not extracted" and never as 0 or blank. The reasons in
     plain words at the top, critical before minor. A gated document shows
     "scan not readable" and no OCR fields.
  3. Actions: Approve, Correct (edit fields, note required), Reject. Confirm
     before submitting. After submit, go to the next document.
  4. History: past decisions with reviewer, time, note, and what changed.
- A visible banner on every page: "Synthetic data. Local demo."
- Accessibility: labelled inputs, keyboard operable, visible focus.

### Tests (offline)
Each endpoint with the ASGI test client; a decision submitted through the API
resumes the graph and writes the review row; a correction without a note is
rejected with a clear message; the image endpoint serves only files inside the
scans folders (a path outside them is refused).

### Report
Screenshots of the four screens, the test output, and anything the UI needed
that the pipeline did not provide.

## After M6

Update the README: how to run the pipeline and the UI, the diagram, one
screenshot, and move "a human review queue" from "what a real system would
need" to what exists, stating what is still missing (auth, roles, multi-user,
audit export). Verify the new commands from a clean clone, as in M4.
