"""Interactive CLI chat loop over the SQLite SNF billing document store (M3).

Maintains conversation history within one session via LangGraph's ``InMemorySaver``
and ``thread_id``. Loads ``GOOGLE_API_KEY`` and ``GEMINI_MODEL`` from ``.env``
(never hard-coded, never printed).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from agent import DEFAULT_AGENT_PATH, ask_agent, build_agent
from extract import build_chat_model, load_gemini_model_name
from store import DEFAULT_DB_PATH


def format_tool_calls(tool_calls: list[dict]) -> str:
    if not tool_calls:
        return "none"
    parts = []
    for tc in tool_calls:
        args_str = ", ".join(f"{k}={v!r}" for k, v in tc.get("args", {}).items())
        parts.append(f"{tc['name']}({args_str})")
    return " -> ".join(parts)


def run_chat_loop(
    *,
    db_path: Path = DEFAULT_DB_PATH,
    path: str = DEFAULT_AGENT_PATH,
    thread_id: str = "cli-session",
    show_tools: bool = True,
) -> None:
    model_name = load_gemini_model_name()
    model = build_chat_model(model_name=model_name)
    agent = build_agent(model=model, db_path=db_path, path=path)

    print(
        f"SNF Document Intake Chat (model={model_name}, db={db_path}, path={path})\n"
        "Type a question about the stored billing documents, or 'exit' to quit."
    )

    while True:
        try:
            user_input = input("\nYou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nGoodbye.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit", ":q"}:
            print("Goodbye.")
            break

        try:
            turn = ask_agent(agent, user_input, thread_id=thread_id)
        except Exception as exc:
            print(f"[error] {type(exc).__name__}: {exc}")
            print("Session history preserved; you can retry or ask another question.")
            continue
        if show_tools:
            print(f"[tools: {format_tool_calls(turn.tool_calls)}]")
        print(f"Agent> {turn.answer}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Interactive CLI agent over the SQLite SNF billing document store."
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite store (default: {DEFAULT_DB_PATH})",
    )
    parser.add_argument(
        "--path",
        choices=["ocr", "image", "all"],
        default=DEFAULT_AGENT_PATH,
        help=f"Extraction path slice to query (default: {DEFAULT_AGENT_PATH})",
    )
    parser.add_argument(
        "--thread-id",
        type=str,
        default="cli-session",
        help="Conversation thread ID for in-memory history (default: cli-session)",
    )
    parser.add_argument(
        "--hide-tools",
        action="store_true",
        help="Hide tool-call trace lines above agent answers.",
    )
    args = parser.parse_args()

    run_chat_loop(
        db_path=args.db_path,
        path=args.path,
        thread_id=args.thread_id,
        show_tools=not args.hide_tools,
    )


if __name__ == "__main__":
    main()
