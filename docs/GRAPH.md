# SNF Document Intake Graph (M5)

Exported directly from the compiled LangGraph `StateGraph` via `graph.get_graph().draw_mermaid()`.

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
