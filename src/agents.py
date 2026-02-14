from __future__ import annotations

import os
from typing import Any, Dict, List, Literal, Optional, TypedDict

from dotenv import load_dotenv
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, StateGraph

from .report import ResearchReport
from .tools import Source, gather_sources, source_quality_heuristic


class ResearchState(TypedDict, total=False):
    topic: str
    sources: List[Source]
    retrieval_notes: str
    analysis_summary: str
    contradictions: List[str]
    insights: List[str]
    factcheck_notes: List[str]
    report: ResearchReport


def _llm() -> ChatOpenAI:
    load_dotenv(override=False)
    model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")

    # OpenRouter is OpenAI-compatible but requires a different base URL.
    # We auto-detect OpenRouter keys (sk-or-...) to reduce config friction.
    api_key = os.getenv("OPENROUTER_API_KEY") or os.getenv("OPENAI_API_KEY")

    base_url = (
        os.getenv("OPENAI_API_BASE")
        or os.getenv("OPENAI_BASE_URL")
        or os.getenv("OPENROUTER_BASE_URL")
    )
    if not base_url and api_key and api_key.startswith("sk-or-"):
        base_url = "https://openrouter.ai/api/v1"

    default_headers: Optional[Dict[str, str]] = None
    http_referer = os.getenv("OPENROUTER_HTTP_REFERER")
    app_title = os.getenv("OPENROUTER_X_TITLE")
    if http_referer or app_title:
        default_headers = {}
        if http_referer:
            default_headers["HTTP-Referer"] = http_referer
        if app_title:
            default_headers["X-Title"] = app_title

    return ChatOpenAI(
        model=model,
        temperature=0.2,
        api_key=api_key,
        base_url=base_url,
        default_headers=default_headers,
    )


def contextual_retriever_agent(state: ResearchState) -> ResearchState:
    topic = state["topic"]
    max_sources = int(os.getenv("MAX_SOURCES", "10"))
    sources = gather_sources(topic, max_sources=max_sources)

    # Provide small retrieval notes (non-LLM) so the graph works even if LLM fails.
    notes = [
        f"Retrieved {len(sources)} sources for query: '{topic}'.",
        "Sources include optional web search (if configured), arXiv papers, and Wikipedia fallback.",
    ]
    return {"sources": sources, "retrieval_notes": "\n".join(notes)}


def critical_analysis_agent(state: ResearchState) -> ResearchState:
    llm = _llm()
    topic = state["topic"]
    sources = state.get("sources", [])

    source_block = "\n".join(
        [
            f"- {s.title} ({s.source_type}) {s.url}\n  Snippet: {(s.snippet or '')[:300]}"
            for s in sources
        ]
    )

    system = SystemMessage(
        content=(
            "You are the Critical Analysis Agent. "
            "Summarize evidence, highlight contradictions, and call out weak sourcing. "
            "Be precise and avoid making claims not supported by the provided sources." 
        )
    )

    user = HumanMessage(
        content=(
            f"Topic: {topic}\n\n"
            f"Sources (may be partial snippets):\n{source_block}\n\n"
            "Return JSON with keys: summary (string), contradictions (array of strings). "
            "Contradictions can include: conflicting results, outdated info, missing data, or method limitations."
        )
    )

    resp = llm.invoke([system, user])
    # Keep parsing resilient without extra deps
    text = resp.content if isinstance(resp.content, str) else str(resp.content)

    # Very light JSON extraction: if model doesn't return JSON, we still keep text.
    import json

    summary = text
    contradictions: List[str] = []
    try:
        data = json.loads(text)
        summary = data.get("summary", summary)
        contradictions = data.get("contradictions", contradictions) or []
    except Exception:
        contradictions = [
            "Model did not return strict JSON; treat summary as free-form and re-run if needed."
        ]

    return {"analysis_summary": summary, "contradictions": contradictions}


def insight_generation_agent(state: ResearchState) -> ResearchState:
    llm = _llm()
    topic = state["topic"]
    summary = state.get("analysis_summary", "")
    contradictions = state.get("contradictions", [])

    system = SystemMessage(
        content=(
            "You are the Insight Generation Agent. "
            "Propose plausible hypotheses and trends grounded in the analysis. "
            "Be explicit about uncertainty and suggest testable next steps." 
        )
    )

    user = HumanMessage(
        content=(
            f"Topic: {topic}\n\n"
            f"Analysis summary:\n{summary}\n\n"
            f"Contradictions/uncertainties:\n{contradictions}\n\n"
            "Return JSON with keys: insights (array of strings), next_steps (array of strings)."
        )
    )

    resp = llm.invoke([system, user])
    text = resp.content if isinstance(resp.content, str) else str(resp.content)

    import json

    insights: List[str] = []
    next_steps: List[str] = []
    try:
        data = json.loads(text)
        insights = data.get("insights", []) or []
        next_steps = data.get("next_steps", []) or []
    except Exception:
        insights = [text]
        next_steps = ["Re-run with stricter JSON output / add more sources."]

    return {"insights": insights, "report_next_steps": next_steps}  # type: ignore[typeddict-item]


def fact_checker_agent(state: ResearchState) -> ResearchState:
    """Extra agent: assigns a lightweight credibility score and flags citation gaps."""
    sources = state.get("sources", [])
    notes: List[str] = []
    for s in sources:
        q = source_quality_heuristic(s)
        notes.append(f"{q['score']}/6 — {s.title} — " + "; ".join(q["notes"]))

    # Also flag if too few primary sources
    papers = [s for s in sources if s.source_type == "paper"]
    if len(papers) < 2:
        notes.append("Risk: fewer than 2 research-paper sources; findings may be weak.")

    return {"factcheck_notes": notes}


def report_builder_agent(state: ResearchState) -> ResearchState:
    llm = _llm()
    topic = state["topic"]
    sources = state.get("sources", [])
    retrieval_notes = state.get("retrieval_notes", "")
    analysis_summary = state.get("analysis_summary", "")
    contradictions = state.get("contradictions", [])
    insights = state.get("insights", [])
    factcheck_notes = state.get("factcheck_notes", [])
    next_steps = state.get("report_next_steps", [])  # type: ignore[typeddict-item]

    source_list = "\n".join([f"- {s.title} ({s.source_type}) {s.url}" for s in sources])
    system = SystemMessage(
        content=(
            "You are the Report Builder Agent. "
            "Create a structured report that is faithful to the provided evidence. "
            "Avoid inventing citations. Keep it concise but complete." 
        )
    )
    user = HumanMessage(
        content=(
            f"Topic: {topic}\n\n"
            f"Retrieval notes:\n{retrieval_notes}\n\n"
            f"Sources:\n{source_list}\n\n"
            f"Analysis summary:\n{analysis_summary}\n\n"
            f"Contradictions:\n{contradictions}\n\n"
            f"Insights:\n{insights}\n\n"
            f"Fact-check notes:\n{factcheck_notes}\n\n"
            "Return JSON with keys: executive_summary (string), key_findings (array), "
            "contradictions_and_risks (array), hypotheses_and_trends (array), recommended_next_steps (array), "
            "methods_and_caveats (array)."
        )
    )

    resp = llm.invoke([system, user])
    text = resp.content if isinstance(resp.content, str) else str(resp.content)

    import json

    executive_summary = text
    key_findings: List[str] = []
    contradictions_and_risks: List[str] = []
    hypotheses_and_trends: List[str] = []
    recommended_next_steps: List[str] = []
    methods_and_caveats: List[str] = []

    try:
        data = json.loads(text)
        executive_summary = data.get("executive_summary", "")
        key_findings = data.get("key_findings", []) or []
        contradictions_and_risks = data.get("contradictions_and_risks", []) or []
        hypotheses_and_trends = data.get("hypotheses_and_trends", []) or []
        recommended_next_steps = data.get("recommended_next_steps", []) or []
        methods_and_caveats = data.get("methods_and_caveats", []) or []
    except Exception:
        methods_and_caveats = [
            "Model did not return strict JSON; report builder returned free-form text.",
            "Re-run with more constrained prompting if you need strict structure.",
        ]

    report = ResearchReport(
        topic=topic,
        executive_summary=executive_summary.strip() or "(missing)",
        key_findings=key_findings,
        contradictions_and_risks=contradictions_and_risks or contradictions,
        hypotheses_and_trends=hypotheses_and_trends or insights,
        recommended_next_steps=recommended_next_steps or list(next_steps) if isinstance(next_steps, list) else [],
        sources=sources,
        methods_and_caveats=methods_and_caveats
        + (["LLM output may be imperfect; validate important claims."] if methods_and_caveats else ["LLM output may be imperfect; validate important claims."]),
    )

    return {"report": report}


def build_graph():
    graph = StateGraph(ResearchState)

    graph.add_node("retriever", contextual_retriever_agent)
    graph.add_node("analysis", critical_analysis_agent)
    graph.add_node("insights", insight_generation_agent)
    graph.add_node("factcheck", fact_checker_agent)
    graph.add_node("report", report_builder_agent)

    graph.set_entry_point("retriever")
    graph.add_edge("retriever", "analysis")
    graph.add_edge("analysis", "insights")
    graph.add_edge("insights", "factcheck")
    graph.add_edge("factcheck", "report")
    graph.add_edge("report", END)

    return graph.compile()
