from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List

from .tools import Source


@dataclass
class ResearchReport:
    topic: str
    executive_summary: str
    key_findings: List[str]
    contradictions_and_risks: List[str]
    hypotheses_and_trends: List[str]
    recommended_next_steps: List[str]
    sources: List[Source]
    methods_and_caveats: List[str]


def to_markdown(report: ResearchReport) -> str:
    def bullets(items: List[str]) -> str:
        if not items:
            return "- (none)"
        return "\n".join([f"- {x}" for x in items])

    sources_md = "\n".join(
        [
            f"- [{s.title}]({s.url}) ({s.source_type}{', ' + s.published if s.published else ''})"
            for s in report.sources
        ]
    )
    if not sources_md:
        sources_md = "- (none)"

    md = f"""# Deep Research Report: {report.topic}

## Executive summary
{report.executive_summary}

## Key findings
{bullets(report.key_findings)}

## Contradictions, uncertainties, and risks
{bullets(report.contradictions_and_risks)}

## Hypotheses and trends
{bullets(report.hypotheses_and_trends)}

## Recommended next steps
{bullets(report.recommended_next_steps)}

## Methods and caveats
{bullets(report.methods_and_caveats)}

## Sources
{sources_md}
"""
    return md


def to_dict(report: ResearchReport) -> Dict[str, Any]:
    return {
        "topic": report.topic,
        "executive_summary": report.executive_summary,
        "key_findings": report.key_findings,
        "contradictions_and_risks": report.contradictions_and_risks,
        "hypotheses_and_trends": report.hypotheses_and_trends,
        "recommended_next_steps": report.recommended_next_steps,
        "methods_and_caveats": report.methods_and_caveats,
        "sources": [
            {
                "title": s.title,
                "url": s.url,
                "source_type": s.source_type,
                "published": s.published,
                "snippet": s.snippet,
            }
            for s in report.sources
        ],
    }
