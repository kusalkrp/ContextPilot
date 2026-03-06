"""
Embedding client with Gemini primary and Ollama fallback.

Model fingerprint ensures index consistency:
  - On startup, the stored fingerprint (written to ~/.contextpilot/model_fingerprint)
    is compared to the current config.
  - If they differ, the user is warned that the index should be rebuilt.
  - All new embeddings are tagged with the current fingerprint.
"""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

import httpx
import structlog

from src.models.settings import settings

log = structlog.get_logger(__name__)

_MODEL_FINGERPRINT: str | None = None
_FINGERPRINT_FILE = Path.home() / ".contextpilot" / "model_fingerprint.json"


def get_model_fingerprint() -> str:
    global _MODEL_FINGERPRINT
    if _MODEL_FINGERPRINT is None:
        model_name = (
            settings.gemini_embedding_model
            if settings.embedding_model == "gemini"
            else settings.ollama_embedding_model
        )
        key = f"{settings.embedding_model}:{model_name}:{settings.embedding_dimensions}"
        _MODEL_FINGERPRINT = hashlib.sha256(key.encode()).hexdigest()[:16]
    return _MODEL_FINGERPRINT


def check_fingerprint_consistency() -> None:
    """
    Compare the current embedding model fingerprint against the stored one.
    Called once on startup. Logs a warning if mismatch detected.
    Does NOT block startup — allows the user to decide whether to rebuild.
    """
    current = get_model_fingerprint()
    _FINGERPRINT_FILE.parent.mkdir(parents=True, exist_ok=True)

    if not _FINGERPRINT_FILE.exists():
        # First run — write the fingerprint
        _write_fingerprint(current)
        log.info("Embedding model fingerprint stored", fingerprint=current)
        return

    stored_data = json.loads(_FINGERPRINT_FILE.read_text())
    stored = stored_data.get("fingerprint")

    if stored != current:
        log.warning(
            "Embedding model fingerprint mismatch — index may be inconsistent. "
            "Run 'contextpilot rebuild-index' to re-embed all stored events.",
            stored=stored,
            current=current,
            stored_model=stored_data.get("model"),
            current_model=f"{settings.embedding_model}:{settings.gemini_embedding_model if settings.embedding_model == 'gemini' else settings.ollama_embedding_model}",
        )
    else:
        log.debug("Embedding model fingerprint OK", fingerprint=current)


def _write_fingerprint(fingerprint: str) -> None:
    model_name = (
        settings.gemini_embedding_model
        if settings.embedding_model == "gemini"
        else settings.ollama_embedding_model
    )
    _FINGERPRINT_FILE.write_text(
        json.dumps(
            {
                "fingerprint": fingerprint,
                "model": f"{settings.embedding_model}:{model_name}",
                "dimensions": settings.embedding_dimensions,
            },
            indent=2,
        )
    )


async def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed a batch of texts. Returns a list of embedding vectors."""
    if settings.embedding_model == "gemini":
        return await _embed_gemini(texts)
    return await _embed_ollama(texts)


async def embed_query(text: str) -> list[float]:
    """Embed a single query string."""
    results = await embed_texts([text])
    return results[0]


async def _embed_gemini(texts: list[str]) -> list[list[float]]:
    import google.generativeai as genai  # type: ignore[import]

    genai.configure(api_key=settings.gemini_api_key)

    if len(texts) == 1:
        result = genai.embed_content(
            model=f"models/{settings.gemini_embedding_model}",
            content=texts[0],
            task_type="retrieval_document",
        )
        return [result["embedding"]]

    # Batch embed
    result = genai.embed_content(
        model=f"models/{settings.gemini_embedding_model}",
        content=texts,
        task_type="retrieval_document",
    )
    return result["embedding"]


async def _embed_ollama(texts: list[str]) -> list[list[float]]:
    """
    Ollama embedding via local HTTP API.
    Uses nomic-embed-text (768-dim, matches pgvector schema).

    To use: `ollama pull nomic-embed-text` then set EMBEDDING_MODEL=ollama in .env
    """
    async with httpx.AsyncClient(base_url=settings.ollama_base_url, timeout=30.0) as client:
        embeddings: list[list[float]] = []
        for text in texts:
            resp = await client.post(
                "/api/embeddings",
                json={"model": settings.ollama_embedding_model, "prompt": text},
            )
            resp.raise_for_status()
            data = resp.json()
            vec: list[float] = data["embedding"]
            if len(vec) != settings.embedding_dimensions:
                raise ValueError(
                    f"Ollama returned {len(vec)}-dim embedding but pgvector index "
                    f"expects {settings.embedding_dimensions}-dim. "
                    f"Check EMBEDDING_DIMENSIONS in .env."
                )
            embeddings.append(vec)
        return embeddings
