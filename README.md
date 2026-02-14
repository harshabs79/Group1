# Multi-Agent AI Deep Researcher (Sample)

A sample Python project demonstrating a **multi-agent research assistant** for multi-hop, multi-source investigations.

## Agents

- **Contextual Retriever Agent**: pulls sources from:
  - Optional web search via Tavily (if `TAVILY_API_KEY` is set)
  - arXiv public API (papers)
  - Wikipedia API fallback
- **Critical Analysis Agent**: summarizes evidence and flags contradictions/uncertainties.
- **Insight Generation Agent**: proposes hypotheses/trends + testable next steps.
- **Fact Checker Agent (extra)**: lightweight credibility scoring + citation gap flags.
- **Report Builder Agent**: compiles everything into a structured report.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

Set at least one of:
- `OPENROUTER_API_KEY` (for OpenRouter)
- `OPENAI_API_KEY` (for direct OpenAI)

Notes for OpenRouter:
- If your key starts with `sk-or-...`, the code auto-routes requests to `https://openrouter.ai/api/v1`.
- Optional headers: `OPENROUTER_HTTP_REFERER` and `OPENROUTER_X_TITLE`.
- You can set `OPENAI_MODEL` to an OpenRouter model id (often provider-qualified, e.g. `openai/gpt-4o-mini`).

Optional:
- `TAVILY_API_KEY` (enables broader web search)

## Run

```bash
python -m src.main
```

Or customize topic:

```bash
TOPIC="AI agents for deep research: best practices and failure modes" python -m src.main
```

## Outputs

The run writes:
- `outputs/report.md`
- `outputs/report.json`

## Notes / Extending

- Add more retrievers in `src/tools.py` (NewsAPI, Semantic Scholar, GitHub, internal docs, etc.)
- Add new agents by creating a node in `src/agents.py` and wiring edges in `build_graph()`
