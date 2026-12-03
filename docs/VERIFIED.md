# Verified LangChain & Gemini Details

Verified on: **2026-12-01**
Environment: Windows, Python **3.12.10** (`.venv`)

## Documentation pages read

- https://docs.langchain.com/oss/python/langchain/agents
- https://docs.langchain.com/oss/python/langchain/structured-output
- https://docs.langchain.com/oss/python/integrations/chat/google_generative_ai
- https://docs.langchain.com/oss/python/migrate/langchain-v1
- https://ai.google.dev/gemini-api/docs/models

## Verified & pinned package versions (`pyproject.toml`)

Installed into `.venv` and inspected directly on 2026-12-01:

| Package | Pinned Version | Role |
| --- | --- | --- |
| `langchain` | `1.5.2` | Core LangChain v1 (`langchain.agents.create_agent`) |
| `langchain-google-genai` | `4.5.4` | `ChatGoogleGenerativeAI` backed by `google-genai` |
| `langchain-core` | `1.8.5` | Messages, standard content blocks, fake chat models |
| `langgraph` | `1.2.25` | Runtime graph & `InMemorySaver` checkpointer |
| `langgraph-checkpoint` | `4.3.2` | Checkpoint interface for multi-turn agent state |
| `google-genai` | `3.6.1` | Underlying Google Gemini SDK (transitive dep of `langchain-google-genai`) |
| `pydantic` | `2.14.4` | Extraction schemas |
| `python-dotenv` | `1.2.4` | Local `.env` loading |
| `reportlab` | `5.1.3` | Synthetic PDF generation (M1) |
| `pypdfium2` | `5.15.2` | Pure-wheel PDF-to-image rendering (no Poppler install needed) |
| `pillow` | `13.0.0` | Scanned image degradation & PNG handling (M1) |
| `numpy` | `2.5.5` | Synthetic scan noise & contrast jitter (M1) |
| `pytesseract` | `0.3.13` | Python wrapper for Tesseract OCR (M1) |
| `pytest` | `9.2.0` | Offline test suite (`dev` extra) |

## Verified LangChain 1.x API details

### 1. Agents (`langchain.agents.create_agent`)
- `from langchain.agents import create_agent` replaces the older `langgraph.prebuilt.create_react_agent`.
- Verified signature in `langchain==1.5.2`:
  ```python
  create_agent(
      model: str | BaseChatModel,
      tools: Sequence[BaseTool | Callable[..., Any] | dict[str, Any]] | None = None,
      *,
      system_prompt: str | SystemMessage | None = None,
      middleware: Sequence[AgentMiddleware] = (),
      response_format: ResponseFormat | type | dict | None = None,
      checkpointer: Checkpointer | None = None,
      ...
  ) -> CompiledStateGraph
  ```
- `system_prompt` and `checkpointer` are **keyword-only** parameters.
- `model` accepts either a `BaseChatModel` instance (e.g., `ChatGoogleGenerativeAI(...)` or a fake chat model in tests) or a provider string such as `"google_genai:<model>"`.
- Conversation history for `chat.py` (M3) is maintained using `InMemorySaver()` from `langgraph.checkpoint.memory` paired with `config={"configurable": {"thread_id": "..."}}` (or by passing accumulated `messages`).

### 2. Structured output
- **Direct model extraction (M2)**: `ChatGoogleGenerativeAI.with_structured_output(Schema)` accepts a Pydantic `BaseModel` subclass (or dict/JSON schema).
  - Verified signature in `langchain-google-genai==4.5.4`:
    ```python
    with_structured_output(
        self,
        schema: dict | type[BaseModel],
        method: Literal["function_calling", "json_mode", "json_schema"] | None = "json_schema",
        *,
        include_raw: bool = False,
        **kwargs: Any,
    )
    ```
  - The default `method` is `"json_schema"` (Gemini native structured output), with `"function_calling"` and `"json_mode"` also available.
- **Agent-level structured output**: `create_agent(..., response_format=Schema)` (or explicit `ProviderStrategy(Schema)` / `ToolStrategy(Schema)` from `langchain.agents.structured_output`), returned in `result["structured_response"]`.

### 3. `ChatGoogleGenerativeAI` (`langchain-google-genai==4.5.4`)
- Uses Google's consolidated `google-genai` SDK (`google-genai>=3.3.0`, installed `3.6.1`) rather than the legacy `google-generativeai` library.
- API key precedence: reads `GOOGLE_API_KEY` first, with `GEMINI_API_KEY` as fallback. Matches Rule 2 (`GOOGLE_API_KEY`).
- Temperature default: for Gemini 3 and later models (`_is_gemini_3_or_later`), if `temperature` is not explicitly set, `ChatGoogleGenerativeAI` leaves `temperature = None` (server default) instead of forcing `0.7`.
- Multimodal image input (M2 direct-image path): LangChain v1 standard content blocks are supported via `HumanMessage(content=[{"type": "text", "text": "..."}, {"type": "image", "base64": b64, "mime_type": "image/png"}])` (legacy `image_url` data URIs also remain supported).

### 4. LangChain v1 migration & offline testing
- Requires Python 3.10+ (project targets 3.11+, verified on 3.12.10).
- Legacy chains/agents moved to `langchain-classic` (not needed for this project).
- Chat model `.invoke()` returns `AIMessage`.
- Offline testing (Rule 3): `langchain_core.language_models.fake_chat_models` provides `GenericFakeChatModel` and `FakeListChatModel`. Note: `GenericFakeChatModel` inherits `BaseChatModel.bind_tools` without overriding it, so `with_structured_output()` raises `NotImplementedError` unless subclassed with `def bind_tools(self, tools, **kwargs): return self`.

## Current Gemini model names (verified 2026-12-01)

Model names are never hard-coded in source code (Rule 2: read from `GEMINI_MODEL`).

**Source checked:** HTTP `GET https://ai.google.dev/gemini-api/docs/models` on `2026-12-01` (returned `200 OK` after redirecting to `https://aistudio.google.com/docs/models`; verified with both plain HTTP GET and browser `Accept: text/html` headers). Every model ID below appears **verbatim** on that page.

### Text / multimodal models (verbatim from `https://aistudio.google.com/docs/models`)

| Model ID (verbatim) | Status / Notes from page | Where seen on page |
| --- | --- | --- |
| `gemini-4-carbon` | Gemini 4 Carbon — 1M context, Text/Image/Audio/Video/PDF | `## Gemini 4`, `## All Gemini 4 models` |
| `gemini-4-neon` | Gemini 4 Neon — 1M context, Text/Image/Audio/Video/PDF | `## Gemini 4`, `## All Gemini 4 models` |
| `gemini-4-hydrogen` | Gemini 4 Hydrogen — 1M context, Text/Image/Audio/Video/PDF | `## Gemini 4`, `## All Gemini 4 models` |
| `gemini-4-argon` | Gemini 4 Argon — 1M context, Text/Image/Audio/Video/PDF | `## Gemini 4`, `## All Gemini 4 models` |
| `gemini-3.8-flash` | Stable — previous-generation Flash model | `## Gemini 3`, `## All Gemini 3 models` |
| `gemini-3.6-flash` | Stable — previous-generation Flash model | `## Gemini 3`, `## All Gemini 3 models` |
| `gemini-3.5-flash-lite` | Stable — fastest, most cost-effective 3.5 model | `## Gemini 3`, `## All Gemini 3 models` |
| `gemini-3.1-flash-lite` | Stable | `## Gemini 3`, `## All Gemini 3 models` |
| `gemini-3.1-pro-preview` | Preview (`Gemini 3.1 Pro`) | `## All Gemini 3 models` |
| `gemini-3-flash-preview` | Preview (`Gemini 3 Flash`) | `## Gemini 3`, `## All Gemini 3 models` |
| `gemini-2.5-flash-lite` | **Not deprecated**; access limited to users who actively used 2.5 models in the past; continues to be served via API until further notice | `## Gemini 2.5 Flash-Lite` |

### Gemini 2.5 status (verbatim details from `https://aistudio.google.com/docs/models`)

- **`gemini-2.5-flash`** (seen under `## Gemini 2.5 Flash`): deprecated and no longer available to select in Google AI Studio. API requests to `gemini-2.5-flash` automatically route to its replacement, `gemini-3.5-flash-lite`.
- **`gemini-2.5-pro`** (seen under `## Gemini 2.5 Pro`): deprecated and no longer available to select in Google AI Studio. API requests to `gemini-2.5-pro` automatically route to its replacement, `gemini-3.8-flash`.
- **`gemini-2.5-flash-lite`** (seen under `## Gemini 2.5 Flash-Lite`): **not deprecated** and continues to be served via the API until further notice, though access to 2.5 models is limited to users who have actively used them in the past. For new projects, the page recommends `Gemini 4 Hydrogen` or `3.5 Flash-Lite`.
- Specialized 2.5 media/audio endpoints still listed in the 2.5 tables: `gemini-2.5-flash-image` (`## Gemini 2.5 Flash`), `gemini-2.5-flash-native-audio-preview-12-2025` (`## Gemini 2.5 Flash`), `gemini-2.5-flash-preview-tts` (`## Gemini 2.5 Flash`), and `gemini-2.5-pro-preview-tts` (`## Gemini 2.5 Pro`).
- Shut-down models listed under `## Previous models`: `gemini-2.0-flash`, `gemini-2.0-flash-lite`, `gemini-3.1-flash-lite-preview`, `gemini-3-pro-preview`, `gemini-2.5-computer-use-preview-10-2025`, `gemini-robotics-er-1.6-preview`.

### Not verified

- **Live API key model availability / rate limits / pricing**: No live request has been made to `GET https://generativelanguage.googleapis.com/v1beta/models` with `GOOGLE_API_KEY` (per Rule 3, no live API calls in M1). Which of the listed IDs are enabled for a specific API key or free/paid tier is **not verified** until M2 live runs.
- **Per-model structured output & vision limits**: Individual model sub-pages (`/docs/models/<id>`) were not fetched in M1; specific `with_structured_output` or image-input quirks per model ID are **not verified** until M2.

## Differences & notes relative to `docs/BRIEF.md`

No breaking conflicts with `docs/BRIEF.md`: `create_agent`, `ChatGoogleGenerativeAI`, `GOOGLE_API_KEY`, and structured output all work in LangChain 1.5.2 + `langchain-google-genai` 4.5.4. Notable details from the current docs/packages:

1. **`with_structured_output` default method**: `langchain-google-genai==4.5.4` defaults to `method="json_schema"` (native Gemini JSON schema output via `google-genai`) rather than function calling.
2. **Gemini 3+/4 temperature handling**: `ChatGoogleGenerativeAI` leaves `temperature=None` by default for Gemini 3+ models unless explicitly passed.
3. **`create_agent` keyword-only arguments & checkpointer**: `system_prompt` and `checkpointer` are keyword-only in `langchain==1.5.2`, and `InMemorySaver` is imported from `langgraph.checkpoint.memory`.
4. **Standard v1 multimodal content blocks**: Prefer `{"type": "image", "base64": ..., "mime_type": "image/png"}` over older provider-specific `image_url` payloads when building M2's direct-to-Gemini image path.

## Local environment notes (2026-12-01)

- **Python**: `3.12.10` with local `.venv` (no `uv` on `PATH`).
- **Tesseract OCR**: Installing `UB-Mannheim.TesseractOCR` / `tesseract-ocr.tesseract` via `winget` required UAC admin elevation in this non-elevated terminal. Per `docs/BRIEF.md` ("Docker unless Tesseract cannot be installed locally"), `Dockerfile.tesseract` builds a local `snf-tesseract:local` image (Debian Bookworm + `tesseract-ocr` `5.3.0`), and `ocr.py` automatically prefers a local Tesseract binary whenever installed and falls back to Docker otherwise.

---

## LangGraph verification for M5 (verified 2026-12-02)

### Documentation pages verified (`200 OK` on 2026-12-02)

- https://docs.langchain.com/oss/python/langgraph/graph-api
- https://docs.langchain.com/oss/python/langgraph/use-graph-api
- https://docs.langchain.com/oss/python/langgraph/interrupts
- https://docs.langchain.com/oss/python/langgraph/persistence

### Pinned package versions (`pyproject.toml`)

| Package | Pinned Version | Role |
| --- | --- | --- |
| `langgraph` | `1.2.25` | `StateGraph`, `START`, `END`, `interrupt`, `Command` |
| `langgraph-checkpoint` | `4.3.2` | Checkpointer base interface |
| `langgraph-checkpoint-sqlite` | `3.1.3` | `SqliteSaver` persistent SQLite checkpointer (installed & verified 2026-12-02; transitive deps: `aiosqlite==0.22.1`, `sqlite-vec==0.1.9`) |

*(FastAPI and its ASGI test client were installed and verified for M6 below.)*

---

## FastAPI verification for M6 (verified 2026-12-02)

### Documentation pages referenced
- https://fastapi.tiangolo.com/tutorial/testing/
- https://fastapi.tiangolo.com/tutorial/static-files/

### Pinned package versions (`pyproject.toml`)

| Package | Pinned Version | Role |
| --- | --- | --- |
| `fastapi` | `0.165.0` | Local review API (`review_app.py`) |
| `uvicorn` | `0.55.0` | Local ASGI server bound to `127.0.0.1` only |
| `starlette` | `1.10.0` | Underlying ASGI framework & `TestClient` (transitive dep of `fastapi`) |

### Verified imports & signatures (inspected in `.venv` on 2026-12-02)

- `from fastapi import FastAPI, HTTPException`
- `from fastapi.responses import FileResponse` — `FileResponse(path, status_code=200, media_type=None, ...)`
- `from fastapi.staticfiles import StaticFiles` — `StaticFiles(*, directory=None, html=False, check_dir=True, follow_symlink=False)`
- `from fastapi.testclient import TestClient` — `TestClient(app, base_url="http://testserver", raise_server_exceptions=True, ...)` (uses installed `httpx==0.29.0`)
- Note: `FastAPI` 0.165.0 enables `strict_content_type=True` by default, so JS `fetch()` POST calls must send `"Content-Type": "application/json"`.

### Verified imports & signatures (inspected in `.venv` on 2026-12-02)

1. **Graph with typed state, nodes, edges, and conditional edges**:
   ```python
   from langgraph.graph import StateGraph, START, END
   ```
   - `StateGraph(state_schema: type[StateT], context_schema=None, *, input_schema=None, output_schema=None)`
   - `builder.add_node(node: str | StateNode, action: StateNode | None = None, ...)`
   - `builder.add_edge(start_key: str | list[str], end_key: str)`
   - `builder.add_conditional_edges(source: str, path: Callable, path_map: dict[Hashable, str] | list[str] | None = None)`
   - `builder.compile(checkpointer=None, *, cache=None, store=None, interrupt_before=None, interrupt_after=None, debug=False, name=None, transformers=None) -> CompiledStateGraph`

2. **Pausing for human input and resuming with a value**:
   ```python
   from langgraph.types import Command, interrupt
   ```
   - `interrupt(value: Any, *, response_schema: dict[str, Any] | type | None = None) -> Any`
     - Called inside a node; pauses execution, checkpoints state, and surfaces `value` in `result["__interrupt__"]` (list of `Interrupt(value=..., id=...)`) and `graph.get_state(config).interrupts`.
     - When resumed, LangGraph re-executes the interrupted node from the beginning and returns the resume payload from `interrupt(...)`, so any code before `interrupt(...)` in that node must be idempotent.
   - `Command(*, graph=None, update=None, resume: dict[str, Any] | Any | None = None, goto=())`
     - Resume a paused thread with `graph.invoke(Command(resume=payload), config={"configurable": {"thread_id": ...}})`.

3. **SQLite persistence across process restarts**:
   ```python
   from langgraph.checkpoint.sqlite import SqliteSaver
   ```
   - `SqliteSaver(conn: sqlite3.Connection, *, serde=None)`
   - `SqliteSaver.from_conn_string(conn_string: str) -> Iterator[SqliteSaver]` (context manager creating `checkpoints` and `writes` tables in the SQLite file).
   - `graph.get_state(config: RunnableConfig, *, subgraphs: bool = False) -> StateSnapshot`
     - Verified on `langgraph==1.2.25` + `langgraph-checkpoint-sqlite==3.1.3`: while paused, `snap.next` is `('<node_name>',)` and `snap.interrupts` contains `(Interrupt(value=..., id=...),)`; after resuming to completion, both `snap.next` and `snap.interrupts` are `()`.
   - Keep all graph state values plain JSON-serializable types (`dict`, `list`, `str`, `int`, `float`, `bool`, `None`) for clean msgpack checkpoint serialization across restarts.

4. **Mermaid diagram export**:
   - `graph.get_graph(config=None, *, xray: int | bool = False) -> Graph`
   - `graph.get_graph().draw_mermaid(*, with_styles: bool = True, curve_style=CurveStyle.LINEAR, node_colors=None, wrap_label_n_words: int = 9, frontmatter_config=None) -> str`

### Differences vs. `docs/BRIEF_M5_M6.md`

No conflicts with `docs/BRIEF_M5_M6.md`. All four LangGraph capabilities (`StateGraph` + conditional edges, `interrupt()` + `Command(resume=...)`, `SqliteSaver` in `langgraph-checkpoint-sqlite==3.1.3`, and `get_graph().draw_mermaid()`) work as described.


