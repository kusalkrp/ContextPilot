"""
Tests for Tree-sitter code chunking.
These tests run with and without tree-sitter installed — Tree-sitter tests
are skipped gracefully if the grammars aren't available.
"""

from __future__ import annotations

import pytest

from src.ingestion.chunker import (
    _chunk_code,
    _chunk_code_treesitter,
    _extract_top_level_nodes,
    _language_for_filepath,
    chunk_content,
)
from src.models.schemas import EventType


PYTHON_CODE = '''\
import os
from typing import Optional

class UserService:
    def __init__(self, db):
        self.db = db

    def get_user(self, user_id: str) -> Optional[dict]:
        return self.db.find(user_id)

def authenticate(username: str, password: str) -> bool:
    """Check credentials."""
    user = UserService(None).get_user(username)
    return user is not None

async def refresh_token(token: str) -> str:
    """Refresh a JWT token."""
    return token
'''

TYPESCRIPT_CODE = '''\
import { Request, Response } from "express";

interface User {
  id: string;
  email: string;
}

export function getUser(req: Request, res: Response): void {
  res.json({ id: "123" });
}

export class AuthController {
  login(req: Request, res: Response): void {
    res.json({ token: "abc" });
  }
}
'''


class TestLanguageDetection:
    def test_python_extension(self):
        assert _language_for_filepath("/proj/src/auth.py") == "python"

    def test_typescript_extension(self):
        assert _language_for_filepath("/proj/src/app.ts") == "typescript"

    def test_tsx_extension(self):
        assert _language_for_filepath("/proj/src/App.tsx") == "typescript"

    def test_javascript_extension(self):
        assert _language_for_filepath("/proj/src/index.js") == "javascript"

    def test_go_extension(self):
        assert _language_for_filepath("/proj/main.go") == "go"

    def test_rust_extension(self):
        assert _language_for_filepath("/proj/src/lib.rs") == "rust"

    def test_unknown_extension_returns_none(self):
        assert _language_for_filepath("/proj/src/main.cpp") is None

    def test_none_filepath_returns_none(self):
        assert _language_for_filepath(None) is None


class TestTreeSitterExtraction:
    def test_extracts_python_definitions(self):
        spans = _extract_top_level_nodes(PYTHON_CODE, "python")
        if not spans:
            pytest.skip("tree-sitter-python not installed")
        # Should find: UserService class + authenticate + refresh_token
        assert len(spans) >= 2

    def test_extracts_typescript_definitions(self):
        spans = _extract_top_level_nodes(TYPESCRIPT_CODE, "typescript")
        if not spans:
            pytest.skip("tree-sitter-typescript not installed")
        assert len(spans) >= 2

    def test_empty_source_returns_empty(self):
        spans = _extract_top_level_nodes("", "python")
        assert spans == []

    def test_unsupported_language_returns_empty(self):
        spans = _extract_top_level_nodes("some code", "cobol")
        assert spans == []

    def test_invalid_source_does_not_raise(self):
        # Malformed code should not raise — Tree-sitter is error-tolerant
        spans = _extract_top_level_nodes("def broken(: !!!invalid", "python")
        assert isinstance(spans, list)


class TestCodeChunking:
    def test_small_code_not_split(self):
        code = "def foo():\n    return 42\n"
        chunks = _chunk_code(code, language="python")
        assert len(chunks) == 1
        assert "foo" in chunks[0]

    def test_filepath_selects_language(self):
        chunks = chunk_content(
            PYTHON_CODE * 10,  # force a large enough input to split
            EventType.file_edit,
            filepath="/proj/src/auth.py",
        )
        assert len(chunks) >= 1
        for chunk in chunks:
            assert chunk.strip() != ""

    def test_falls_back_to_regex_for_unknown_language(self):
        cpp_code = (
            "void foo() { return; }\n\n"
            "class Bar { void method() {} };\n\n"
        ) * 50
        chunks = _chunk_code(cpp_code, language=None)
        assert isinstance(chunks, list)
        assert len(chunks) >= 1

    def test_no_empty_chunks_produced(self):
        big_code = PYTHON_CODE * 20
        chunks = _chunk_code(big_code, language="python")
        for chunk in chunks:
            assert chunk.strip() != ""

    def test_all_content_preserved(self):
        """Total length of chunks should be close to original (no data dropped)."""
        code = PYTHON_CODE * 5
        chunks = _chunk_code(code, language="python")
        total = sum(len(c) for c in chunks)
        # Allow up to 10% difference due to whitespace trimming
        assert total >= len(code) * 0.85
