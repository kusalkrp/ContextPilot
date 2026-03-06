"""
Cloudflare R2 sync client (S3-compatible API).
Handles upload and download of the encrypted context index blob.

The server never sees plaintext — encryption/decryption happens locally.
Only Pro/Team users can use sync (gated in the API layer).
"""

from __future__ import annotations

import io
import json
import gzip
import structlog

import httpx

from src.models.settings import settings
from src.sync.crypto import decrypt, encrypt, get_or_create_sync_key

log = structlog.get_logger(__name__)

BLOB_KEY_TEMPLATE = "context-index/{user_id}/index.bin"


async def upload_index(user_id: str, events_json: list[dict]) -> None:
    """
    Serialize, compress, encrypt, and upload the index to R2.
    The plaintext never leaves the local machine.
    """
    key = get_or_create_sync_key()

    # Serialize + compress
    raw = json.dumps(events_json).encode()
    compressed = gzip.compress(raw, compresslevel=6)

    # Encrypt locally
    ciphertext = encrypt(compressed, key)

    blob_key = BLOB_KEY_TEMPLATE.format(user_id=user_id)
    await _r2_put(blob_key, ciphertext)
    log.info("Index uploaded", user_id=user_id, size_bytes=len(ciphertext))


async def download_index(user_id: str) -> list[dict]:
    """
    Download, decrypt, and decompress the index from R2.
    Returns an empty list if no index exists yet.
    """
    key = get_or_create_sync_key()
    blob_key = BLOB_KEY_TEMPLATE.format(user_id=user_id)

    try:
        ciphertext = await _r2_get(blob_key)
    except FileNotFoundError:
        log.info("No remote index found", user_id=user_id)
        return []

    compressed = decrypt(ciphertext, key)
    raw = gzip.decompress(compressed)
    return json.loads(raw)


async def _r2_put(key: str, data: bytes) -> None:
    """PUT object to Cloudflare R2 via S3-compatible presigned URL or direct API."""
    url = f"{settings.r2_endpoint}/{settings.r2_bucket}/{key}"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.put(
            url,
            content=data,
            headers={
                "Content-Type": "application/octet-stream",
                "X-Api-Key": settings.r2_api_token,
            },
        )
        resp.raise_for_status()


async def _r2_get(key: str) -> bytes:
    """GET object from Cloudflare R2."""
    url = f"{settings.r2_endpoint}/{settings.r2_bucket}/{key}"
    async with httpx.AsyncClient(timeout=60.0) as client:
        resp = await client.get(
            url,
            headers={"X-Api-Key": settings.r2_api_token},
        )
        if resp.status_code == 404:
            raise FileNotFoundError(key)
        resp.raise_for_status()
        return resp.content
