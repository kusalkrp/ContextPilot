"""
Query engine — wraps hybrid retrieval + reranking for the /query/context endpoint.
Target latency: < 150ms (Gemini embedding ~80ms + LanceDB ~20ms + rerank ~5ms).
"""

from __future__ import annotations

import structlog

from src.ingestion.embedder import embed_query
from src.models.schemas import QueryRequest, QueryResponse, RankedContextChunk
from src.query.scorer import rerank
from src.store.event_store import get_store

log = structlog.get_logger(__name__)


async def query_context(request: QueryRequest) -> QueryResponse:
    # 1. Embed the query
    try:
        query_embedding = await embed_query(request.query)
    except Exception as exc:
        log.error("Embedding query failed", error=str(exc))
        return QueryResponse(chunks=[], confidence=0.0)

    # 2. Hybrid retrieval from LanceDB
    store = get_store()
    raw_rows = await store.hybrid_query(
        query_embedding=query_embedding,
        project_id=request.project_id,
        filepath=request.filepath,
        lookback_days=request.lookback_days,
        limit=request.limit,
    )

    # 3. Rerank with four-signal scorer (cosine + recency + path + session)
    reranked = rerank(
        raw_rows,
        query_filepath=request.filepath,
        query_session_id=None,
        top_k=request.limit,
    )

    # 4. Build response
    chunks: list[RankedContextChunk] = []
    for row in reranked:
        chunks.append(
            RankedContextChunk(
                id=str(row["id"]),
                event_type=row["event_type"],
                source=row["source"],
                filepath=row.get("filepath"),
                git_branch=row.get("git_branch"),
                content=row["content"],
                session_id=str(row["session_id"]),
                project_id=row["project_id"],
                created_at=row["created_at"],
                score=row["hybrid_score"],
                cosine_score=float(row.get("cosine_score", 0)),
            )
        )

    confidence = chunks[0].score if chunks else 0.0
    return QueryResponse(chunks=chunks, confidence=confidence)
