"""
LangGraph session reconstruction agent.

4-node graph:
  fetch_recent_events → cluster_by_task → summarize_clusters → synthesize_summary → cache_result

Uses diskcache instead of Redis for caching summaries.
Cost: ~$0.001–0.002 per reconstruction using Gemini Flash.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, TypedDict

import structlog
from langchain_google_genai import ChatGoogleGenerativeAI  # type: ignore[import]
from langgraph.graph import END, StateGraph  # type: ignore[import]

from src.models.schemas import ContextChunk
from src.models.settings import settings
from src.store.diskcache_store import cache_session_summary, get_cached_summary
from src.store.event_store import get_store

log = structlog.get_logger(__name__)


class ReconstructionState(TypedDict):
    project_id: str
    lookback_hours: int
    events: list[ContextChunk]
    clusters: list[list[ContextChunk]]
    cluster_summaries: list[str]
    final_summary: str
    key_files: list[str]
    last_task: str
    session_id: str | None


# ── LLM ───────────────────────────────────────────────────────────────────────

def _get_llm() -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model="gemini-1.5-flash",
        google_api_key=settings.gemini_api_key,
        temperature=0.1,
    )


# ── Graph Nodes ───────────────────────────────────────────────────────────────

async def fetch_recent_events(state: ReconstructionState) -> ReconstructionState:
    store = get_store()
    events = await store.get_session_events(
        state["project_id"], lookback_hours=state["lookback_hours"]
    )
    return {**state, "events": events}  # type: ignore[return-value]


async def cluster_by_task(state: ReconstructionState) -> ReconstructionState:
    events = state["events"]
    if not events:
        return {**state, "clusters": []}  # type: ignore[return-value]

    clusters: list[list[ContextChunk]] = []
    current_cluster: list[ContextChunk] = [events[0]]

    for prev, curr in zip(events, events[1:]):
        time_gap = (curr.created_at - prev.created_at).total_seconds() / 60.0
        if time_gap > 30:
            clusters.append(current_cluster)
            current_cluster = []
        current_cluster.append(curr)

    if current_cluster:
        clusters.append(current_cluster)

    return {**state, "clusters": clusters}  # type: ignore[return-value]


async def summarize_clusters(state: ReconstructionState) -> ReconstructionState:
    clusters = state["clusters"]
    if not clusters:
        return {**state, "cluster_summaries": []}  # type: ignore[return-value]

    llm = _get_llm()
    summaries: list[str] = []

    for cluster in clusters:
        events_text = "\n".join(
            f"[{e.event_type.value}] {e.filepath or ''}: {e.content[:200]}"
            for e in cluster[:20]
        )
        prompt = (
            "You are summarizing a developer's recent work session for context injection.\n"
            "Summarize what the developer was working on in 2-3 sentences. Be specific about:\n"
            "- What files/components they were editing\n"
            "- What terminal commands they ran\n"
            "- What task they appeared to be working on\n\n"
            f"Events:\n{events_text}\n\nSummary:"
        )
        try:
            response = await llm.ainvoke(prompt)
            summaries.append(str(response.content))
        except Exception as exc:
            log.warning("Cluster summarization failed", error=str(exc))
            summaries.append("(summarization unavailable)")

    return {**state, "cluster_summaries": summaries}  # type: ignore[return-value]


async def synthesize_summary(state: ReconstructionState) -> ReconstructionState:
    summaries = state["cluster_summaries"]
    events = state["events"]

    if not summaries:
        return {  # type: ignore[return-value]
            **state,
            "final_summary": "No recent activity found.",
            "key_files": [],
            "last_task": "None",
        }

    key_files = list(dict.fromkeys(e.filepath for e in events if e.filepath))[:10]

    llm = _get_llm()
    combined = "\n\n".join(f"Session {i+1}:\n{s}" for i, s in enumerate(summaries))
    prompt = (
        "Synthesize these developer work session summaries into a single coherent narrative. "
        "Answer: What was the developer working on? What's the state of their work? "
        "What should they focus on next?\n\n"
        f"{combined}\n\nNarrative summary (3-5 sentences):"
    )

    try:
        response = await llm.ainvoke(prompt)
        final_summary = str(response.content)
        last_task = summaries[-1][:200] if summaries else "Unknown"
    except Exception as exc:
        log.error("Synthesis failed", error=str(exc))
        final_summary = summaries[-1] if summaries else "Unable to generate summary."
        last_task = "Unknown"

    return {  # type: ignore[return-value]
        **state,
        "final_summary": final_summary,
        "key_files": key_files,
        "last_task": last_task,
    }


async def cache_result(state: ReconstructionState) -> ReconstructionState:
    payload = {
        "summary": state["final_summary"],
        "key_files": state["key_files"],
        "last_task": state["last_task"],
        "project_id": state["project_id"],
        "cached": True,
    }
    await cache_session_summary(f"project:{state['project_id']}", payload)
    return state  # type: ignore[return-value]


# ── Graph Assembly ────────────────────────────────────────────────────────────

def build_reconstruction_graph() -> Any:
    graph = StateGraph(ReconstructionState)
    graph.add_node("fetch_recent_events", fetch_recent_events)
    graph.add_node("cluster_by_task", cluster_by_task)
    graph.add_node("summarize_clusters", summarize_clusters)
    graph.add_node("synthesize_summary", synthesize_summary)
    graph.add_node("cache_result", cache_result)

    graph.set_entry_point("fetch_recent_events")
    graph.add_edge("fetch_recent_events", "cluster_by_task")
    graph.add_edge("cluster_by_task", "summarize_clusters")
    graph.add_edge("summarize_clusters", "synthesize_summary")
    graph.add_edge("synthesize_summary", "cache_result")
    graph.add_edge("cache_result", END)

    return graph.compile()


_graph = build_reconstruction_graph()


async def reconstruct_session(project_id: str, lookback_hours: int = 8) -> dict:
    # Check diskcache first (< 5ms path)
    cached = await get_cached_summary(f"project:{project_id}")
    if cached:
        log.debug("Session summary cache hit", project_id=project_id)
        return cached

    log.info("Running session reconstruction", project_id=project_id)
    initial_state: ReconstructionState = {
        "project_id": project_id,
        "lookback_hours": lookback_hours,
        "events": [],
        "clusters": [],
        "cluster_summaries": [],
        "final_summary": "",
        "key_files": [],
        "last_task": "",
        "session_id": None,
    }
    final_state = await _graph.ainvoke(initial_state)
    return {
        "summary": final_state["final_summary"],
        "key_files": final_state["key_files"],
        "last_task": final_state["last_task"],
        "project_id": project_id,
        "cached": False,
    }
