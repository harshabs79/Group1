from __future__ import annotations

import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import requests


@dataclass(frozen=True)
class Source:
    title: str
    url: str
    source_type: str  # "paper" | "news" | "wiki" | "api" | etc
    published: Optional[str] = None
    snippet: Optional[str] = None


class RateLimit:
    """Tiny helper to be polite to public endpoints."""

    def __init__(self, min_interval_s: float = 0.8):
        self.min_interval_s = min_interval_s
        self._last = 0.0

    def sleep_if_needed(self) -> None:
        now = time.time()
        wait = self.min_interval_s - (now - self._last)
        if wait > 0:
            time.sleep(wait)
        self._last = time.time()


_rate = RateLimit()


def _http_get_json(url: str, params: Optional[dict] = None, timeout_s: int = 25) -> Any:
    _rate.sleep_if_needed()
    r = requests.get(url, params=params, timeout=timeout_s, headers={"User-Agent": "multi-agent-researcher/1.0"})
    r.raise_for_status()
    return r.json()


def _http_get_text(url: str, params: Optional[dict] = None, timeout_s: int = 25) -> str:
    _rate.sleep_if_needed()
    r = requests.get(url, params=params, timeout=timeout_s, headers={"User-Agent": "multi-agent-researcher/1.0"})
    r.raise_for_status()
    return r.text


def arxiv_search(query: str, max_results: int = 5) -> List[Source]:
    """Retrieves papers from arXiv using its public API (Atom feed)."""
    # arXiv API returns Atom XML; keep this dependency-light with a minimal parse.
    import xml.etree.ElementTree as ET

    url = "https://export.arxiv.org/api/query"
    params = {
        "search_query": f"all:{query}",
        "start": 0,
        "max_results": max_results,
        "sortBy": "relevance",
        "sortOrder": "descending",
    }
    xml_text = _http_get_text(url, params=params)
    root = ET.fromstring(xml_text)

    ns = {"a": "http://www.w3.org/2005/Atom"}
    sources: List[Source] = []
    for entry in root.findall("a:entry", ns):
        title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip().replace("\n", " ")
        summary = (entry.findtext("a:summary", default="", namespaces=ns) or "").strip().replace("\n", " ")
        updated = (entry.findtext("a:updated", default=None, namespaces=ns) or None)
        link = None
        for l in entry.findall("a:link", ns):
            if l.attrib.get("rel") == "alternate":
                link = l.attrib.get("href")
                break
        if not link:
            link = entry.findtext("a:id", default="", namespaces=ns)

        if title and link:
            sources.append(
                Source(
                    title=title,
                    url=link,
                    source_type="paper",
                    published=updated,
                    snippet=summary[:600] if summary else None,
                )
            )

    return sources


def wikipedia_search(query: str, max_results: int = 5) -> List[Source]:
    """Fallback retriever without API keys (MediaWiki search API)."""
    url = "https://en.wikipedia.org/w/api.php"
    data = _http_get_json(
        url,
        params={
            "action": "query",
            "list": "search",
            "srsearch": query,
            "utf8": 1,
            "format": "json",
            "srlimit": max_results,
        },
    )

    sources: List[Source] = []
    for item in data.get("query", {}).get("search", []):
        title = item.get("title")
        pageid = item.get("pageid")
        snippet = (item.get("snippet") or "").replace("<span class=\"searchmatch\">", "").replace("</span>", "")
        if not title or not pageid:
            continue
        url = f"https://en.wikipedia.org/?curid={pageid}"
        sources.append(Source(title=title, url=url, source_type="wiki", snippet=snippet[:600]))

    return sources


def tavily_web_search(query: str, max_results: int = 5) -> List[Source]:
    """Optional web search if TAVILY_API_KEY is present."""
    api_key = os.getenv("TAVILY_API_KEY")
    if not api_key:
        return []

    url = "https://api.tavily.com/search"
    payload = {
        "api_key": api_key,
        "query": query,
        "max_results": max_results,
        "include_answer": False,
        "include_raw_content": False,
    }

    _rate.sleep_if_needed()
    r = requests.post(url, json=payload, timeout=25, headers={"User-Agent": "multi-agent-researcher/1.0"})
    r.raise_for_status()
    data = r.json()

    sources: List[Source] = []
    for item in data.get("results", [])[:max_results]:
        sources.append(
            Source(
                title=item.get("title") or "(untitled)",
                url=item.get("url") or "",
                source_type="news" if "news" in (item.get("url") or "") else "web",
                snippet=(item.get("content") or "")[:600] or None,
            )
        )
    return [s for s in sources if s.url]


def gather_sources(query: str, max_sources: int = 10) -> List[Source]:
    """Multi-source retriever that tries: Tavily (optional) + arXiv + Wikipedia."""
    sources: List[Source] = []

    # 1) Optional web
    sources.extend(tavily_web_search(query, max_results=min(5, max_sources)))

    # 2) Papers
    remaining = max_sources - len(sources)
    if remaining > 0:
        sources.extend(arxiv_search(query, max_results=min(5, remaining)))

    # 3) Fallback encyclopedia
    remaining = max_sources - len(sources)
    if remaining > 0:
        sources.extend(wikipedia_search(query, max_results=min(5, remaining)))

    # Deduplicate by URL
    seen = set()
    deduped: List[Source] = []
    for s in sources:
        if s.url in seen:
            continue
        seen.add(s.url)
        deduped.append(s)

    return deduped[:max_sources]


def source_quality_heuristic(s: Source) -> Dict[str, Any]:
    """Simple non-LLM heuristic scoring. Keeps demo deterministic and explainable."""
    score = 0
    notes: List[str] = []

    if s.source_type == "paper":
        score += 3
        notes.append("Research paper (arXiv).")
    if s.source_type == "wiki":
        score += 1
        notes.append("Tertiary source (Wikipedia).")
    if s.source_type in {"web", "news"}:
        score += 1
        notes.append("Web source; validate publisher and date.")

    if s.published:
        score += 1
        notes.append("Has a timestamp.")

    if s.url.startswith("https://"):
        score += 1

    return {"score": score, "notes": notes}
