"""Tests for the embedder — fingerprint logic and Ollama dimension validation."""

import json
import os
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.ingestion.embedder import (
    _write_fingerprint,
    check_fingerprint_consistency,
    get_model_fingerprint,
)


class TestModelFingerprint:
    def test_fingerprint_is_16_chars(self):
        fp = get_model_fingerprint()
        assert len(fp) == 16

    def test_fingerprint_is_hex(self):
        fp = get_model_fingerprint()
        int(fp, 16)  # raises ValueError if not valid hex

    def test_fingerprint_stable_across_calls(self):
        fp1 = get_model_fingerprint()
        fp2 = get_model_fingerprint()
        assert fp1 == fp2


class TestFingerprintConsistency:
    def test_first_run_writes_file(self, tmp_path, monkeypatch):
        fingerprint_file = tmp_path / "model_fingerprint.json"
        monkeypatch.setattr("src.ingestion.embedder._FINGERPRINT_FILE", fingerprint_file)
        # Reset cached fingerprint so it recalculates
        monkeypatch.setattr("src.ingestion.embedder._MODEL_FINGERPRINT", None)

        check_fingerprint_consistency()

        assert fingerprint_file.exists()
        data = json.loads(fingerprint_file.read_text())
        assert "fingerprint" in data
        assert "model" in data

    def test_matching_fingerprint_no_warning(self, tmp_path, monkeypatch, caplog):
        import logging
        fingerprint_file = tmp_path / "model_fingerprint.json"
        monkeypatch.setattr("src.ingestion.embedder._FINGERPRINT_FILE", fingerprint_file)
        monkeypatch.setattr("src.ingestion.embedder._MODEL_FINGERPRINT", None)

        # Write current fingerprint first
        check_fingerprint_consistency()

        # Call again — should not warn
        monkeypatch.setattr("src.ingestion.embedder._MODEL_FINGERPRINT", None)
        with caplog.at_level(logging.WARNING):
            check_fingerprint_consistency()
        assert "mismatch" not in caplog.text.lower()

    def test_mismatched_fingerprint_logs_warning(self, tmp_path, monkeypatch, caplog):
        import logging
        fingerprint_file = tmp_path / "model_fingerprint.json"
        monkeypatch.setattr("src.ingestion.embedder._FINGERPRINT_FILE", fingerprint_file)

        # Write a stale fingerprint
        fingerprint_file.write_text(json.dumps({
            "fingerprint": "deadbeef00000000",
            "model": "ollama:old-model",
            "dimensions": 384,
        }))

        monkeypatch.setattr("src.ingestion.embedder._MODEL_FINGERPRINT", None)
        with caplog.at_level(logging.WARNING):
            check_fingerprint_consistency()
        assert "mismatch" in caplog.text.lower()


class TestOllamaDimensionValidation:
    @pytest.mark.asyncio
    async def test_wrong_dimension_raises(self, monkeypatch):
        monkeypatch.setattr("src.models.settings.settings.embedding_model", "ollama")
        monkeypatch.setattr("src.models.settings.settings.embedding_dimensions", 768)
        monkeypatch.setattr("src.models.settings.settings.ollama_embedding_model", "nomic-embed-text")
        monkeypatch.setattr("src.models.settings.settings.ollama_base_url", "http://localhost:11434")

        import httpx
        mock_resp = MagicMock()
        mock_resp.raise_for_status = MagicMock()
        mock_resp.json = MagicMock(return_value={"embedding": [0.1] * 384})  # wrong dim

        with patch("httpx.AsyncClient") as mock_client:
            mock_client.return_value.__aenter__ = AsyncMock(return_value=MagicMock(
                post=AsyncMock(return_value=mock_resp)
            ))
            mock_client.return_value.__aexit__ = AsyncMock(return_value=False)

            from src.ingestion.embedder import _embed_ollama
            with pytest.raises(ValueError, match="768"):
                await _embed_ollama(["test text"])
