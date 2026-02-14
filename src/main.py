from __future__ import annotations

import json
import os
from pathlib import Path

from dotenv import load_dotenv
from rich.console import Console
from rich.panel import Panel

from .agents import build_graph
from .report import to_markdown, to_dict


def run(topic: str) -> None:
    load_dotenv(override=False)

    console = Console()
    console.print(Panel.fit(f"Topic: {topic}", title="Multi-Agent Deep Researcher"))

    app = build_graph()
    result = app.invoke({"topic": topic})

    report = result.get("report")
    if not report:
        console.print("No report produced.")
        return

    out_dir = Path("outputs")
    out_dir.mkdir(parents=True, exist_ok=True)

    md_path = out_dir / "report.md"
    json_path = out_dir / "report.json"

    md_path.write_text(to_markdown(report), encoding="utf-8")
    json_path.write_text(json.dumps(to_dict(report), indent=2), encoding="utf-8")

    console.print(Panel.fit(f"Wrote {md_path} and {json_path}", title="Done"))


if __name__ == "__main__":
    # Example topic you can replace:
    run(os.getenv("TOPIC", "Impact of retrieval-augmented generation (RAG) on hallucination rates"))
