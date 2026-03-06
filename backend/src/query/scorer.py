"""
Hybrid scoring for context retrieval.

Four-signal formula:
  score = 0.4 * cosine + 0.3 * recency_decay(t) + 0.2 * path_sim + 0.1 * session_match

Weights rationale:
  - cosine (40%):   semantic relevance is primary signal
  - recency (30%):  dev context is highly time-sensitive — last 2h >> last 2 weeks
  - path_sim (20%): events from same file/directory are more relevant to current work
  - session (10%):  same work session = higher contextual coherence
"""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any


def recency_decay(created_at: datetime, half_life_hours: float = 48.0) -> float:
    """
    Exponential decay: score = e^(-lambda * age_hours)
    Half-life of 48h means events 2 days old score ~0.5, events 2 weeks old score ~0.07.
    """
    now = datetime.now(timezone.utc)
    age_hours = (now - created_at).total_seconds() / 3600.0
    lam = math.log(2) / half_life_hours
    return math.exp(-lam * age_hours)


def path_similarity(event_path: str | None, query_path: str | None) -> float:
    """
    Path proximity score. Exact match = 1.0, same directory = 0.7, same repo = 0.3, none = 0.0.
    """
    if not event_path or not query_path:
        return 0.0
    if event_path == query_path:
        return 1.0

    # Normalize to forward slashes
    ep = event_path.replace("\\", "/")
    qp = query_path.replace("\\", "/")

    ep_parts = ep.split("/")
    qp_parts = qp.split("/")

    # Count matching path components from root
    common = 0
    for a, b in zip(ep_parts, qp_parts):
        if a == b:
            common += 1
        else:
            break

    depth = max(len(ep_parts), len(qp_parts))
    if depth == 0:
        return 0.0

    ratio = common / depth
    if ratio >= 0.8:
        return 0.7
    if ratio >= 0.5:
        return 0.3
    return 0.0


def session_match(event_session_id: str, query_session_id: str | None) -> float:
    if not query_session_id:
        return 0.0
    return 1.0 if event_session_id == query_session_id else 0.0


def compute_hybrid_score(
    row: dict[str, Any],
    query_filepath: str | None = None,
    query_session_id: str | None = None,
) -> float:
    cosine = float(row.get("cosine_score", 0.0))
    created_at: datetime = row["created_at"]
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)

    recency = recency_decay(created_at)
    path = path_similarity(row.get("filepath"), query_filepath)
    session = session_match(str(row.get("session_id", "")), query_session_id)

    return 0.4 * cosine + 0.3 * recency + 0.2 * path + 0.1 * session


def rerank(
    rows: list[dict[str, Any]],
    query_filepath: str | None = None,
    query_session_id: str | None = None,
    top_k: int = 10,
) -> list[dict[str, Any]]:
    scored = []
    for row in rows:
        score = compute_hybrid_score(row, query_filepath, query_session_id)
        scored.append({**row, "hybrid_score": score})
    scored.sort(key=lambda r: r["hybrid_score"], reverse=True)
    return scored[:top_k]
