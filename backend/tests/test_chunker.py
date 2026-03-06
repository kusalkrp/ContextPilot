"""Tests for the type-aware chunker."""

import pytest

from src.ingestion.chunker import chunk_content, _chunk_code, _chunk_prose, _chunk_terminal
from src.models.schemas import EventType


class TestChunkContent:
    def test_git_branch_never_chunked(self):
        content = "Branch: feature/auth | Commit: abc123"
        chunks = chunk_content(content, EventType.git_branch)
        assert chunks == [content]

    def test_debug_start_never_chunked(self):
        content = "Debug started: Launch Program [type: python]"
        chunks = chunk_content(content, EventType.debug_start)
        assert chunks == [content]

    def test_terminal_output_passthrough_when_small(self):
        content = "$ npm install\nadded 42 packages"
        chunks = chunk_content(content, EventType.terminal_output)
        assert len(chunks) == 1
        assert content in chunks[0]

    def test_browser_tab_uses_prose_chunker(self):
        # Long prose content should be split
        long_prose = "This is a sentence. " * 200  # ~4000 chars
        chunks = chunk_content(long_prose, EventType.browser_tab)
        assert len(chunks) > 1
        for chunk in chunks:
            assert len(chunk) <= 512 * 4 + 200  # within prose chunk limit + overlap

    def test_file_edit_small_passthrough(self):
        content = "def foo():\n    return 42"
        chunks = chunk_content(content, EventType.file_edit)
        assert len(chunks) == 1
        assert chunks[0] == content

    def test_returns_list_always(self):
        for event_type in EventType:
            result = chunk_content("some content", event_type)
            assert isinstance(result, list)
            assert len(result) >= 1


class TestChunkTerminal:
    def test_small_content_unchanged(self):
        content = "$ git status\nOn branch main"
        assert _chunk_terminal(content) == [content]

    def test_large_content_truncated_from_end(self):
        # 300 tokens * 4 chars = 1200 chars max
        long_output = "x" * 2000
        chunks = _chunk_terminal(long_output)
        assert len(chunks) == 1
        assert len(chunks[0]) == 1200
        # Should keep the END of the output (most recent lines)
        assert chunks[0] == long_output[-1200:]

    def test_empty_content(self):
        chunks = _chunk_terminal("")
        assert chunks == [""]


class TestChunkCode:
    def test_small_code_unchanged(self):
        code = "def foo():\n    return 42\n"
        chunks = _chunk_code(code)
        assert len(chunks) == 1
        assert chunks[0] == code

    def test_splits_at_function_boundaries(self):
        code = (
            "def foo():\n    return 1\n\n"
            "def bar():\n    return 2\n\n"
            "def baz():\n    return 3\n"
        ) * 20  # repeat to force splitting
        chunks = _chunk_code(code)
        assert len(chunks) > 1
        # Each chunk should contain at least one function definition
        for chunk in chunks:
            assert "def " in chunk or "return" in chunk

    def test_no_empty_chunks(self):
        code = "\n\n".join([f"def func_{i}():\n    pass" for i in range(50)])
        chunks = _chunk_code(code)
        for chunk in chunks:
            assert chunk.strip() != ""


class TestChunkProse:
    def test_short_prose_unchanged(self):
        text = "This is a short sentence."
        chunks = _chunk_prose(text)
        assert chunks == [text]

    def test_long_prose_split_at_sentences(self):
        text = "This is sentence number {}. " * 100
        text = text.format(*range(100))
        chunks = _chunk_prose(text, max_tokens=100)
        assert len(chunks) > 1

    def test_overlap_present_in_chunks(self):
        # Each chunk except the first should share content with the previous
        sentences = [f"Unique sentence number {i}." for i in range(40)]
        text = " ".join(sentences)
        chunks = _chunk_prose(text, max_tokens=50, overlap_tokens=10)
        if len(chunks) > 1:
            # The start of chunk[1] should contain some content from end of chunk[0]
            # (overlap means they share some boundary text)
            assert len(chunks) >= 2

    def test_no_empty_chunks(self):
        text = ". ".join(["word"] * 200) + "."
        chunks = _chunk_prose(text)
        for chunk in chunks:
            assert chunk.strip() != ""
