"""
Type-aware chunker with Tree-sitter for code boundary detection.

Strategy per content type:
  Source code  → Tree-sitter function/class boundaries (falls back to regex)
  Terminal     → Command + output as atomic unit, max 300 tokens
  Docs / URL   → Sentence boundary chunking, 512 tokens with overlap
  Git/debug    → No chunking (always small)

Supported languages for Tree-sitter: Python, TypeScript, JavaScript, Go, Rust
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Callable

from src.models.schemas import EventType

CHARS_PER_TOKEN = 4


# ── Language detection ────────────────────────────────────────────────────────

EXTENSION_TO_LANGUAGE: dict[str, str] = {
    ".py": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".go": "go",
    ".rs": "rust",
}


def _language_for_filepath(filepath: str | None) -> str | None:
    if not filepath:
        return None
    for ext, lang in EXTENSION_TO_LANGUAGE.items():
        if filepath.endswith(ext):
            return lang
    return None


# ── Tree-sitter setup ─────────────────────────────────────────────────────────

# Node types that represent top-level function/class definitions per language
_DEFINITION_NODE_TYPES: dict[str, set[str]] = {
    "python": {"function_definition", "async_function_definition", "class_definition", "decorated_definition"},
    "typescript": {"function_declaration", "method_definition", "class_declaration", "arrow_function", "export_statement"},
    "javascript": {"function_declaration", "method_definition", "class_declaration", "arrow_function", "export_statement"},
    "go": {"function_declaration", "method_declaration", "type_declaration"},
    "rust": {"function_item", "impl_item", "struct_item", "enum_item", "trait_item"},
}


@lru_cache(maxsize=8)
def _get_parser(language: str):
    """
    Load and cache a Tree-sitter parser for the given language.
    Returns None if Tree-sitter or the language grammar is not installed.
    """
    try:
        import tree_sitter_languages  # type: ignore[import]
        parser = tree_sitter_languages.get_parser(language)
        return parser
    except Exception:
        pass
    try:
        # Fallback: try loading via tree_sitter directly
        from tree_sitter import Language, Parser  # type: ignore[import]
        import importlib
        lang_module = importlib.import_module(f"tree_sitter_{language}")
        lang = Language(lang_module.language())
        parser = Parser(lang)
        return parser
    except Exception:
        return None


def _extract_top_level_nodes(source: str, language: str) -> list[tuple[int, int]]:
    """
    Use Tree-sitter to find byte offsets of top-level definition nodes.
    Returns list of (start_byte, end_byte) tuples.
    """
    parser = _get_parser(language)
    if parser is None:
        return []

    try:
        tree = parser.parse(source.encode("utf-8"))
        root = tree.root_node
        target_types = _DEFINITION_NODE_TYPES.get(language, set())
        spans: list[tuple[int, int]] = []

        for node in root.children:
            if node.type in target_types:
                spans.append((node.start_byte, node.end_byte))
            # Handle export wrapping (TS/JS): export function foo() {}
            elif node.type == "export_statement":
                for child in node.children:
                    if child.type in target_types:
                        spans.append((node.start_byte, node.end_byte))
                        break

        return spans
    except Exception:
        return []


# ── Public API ────────────────────────────────────────────────────────────────

def chunk_content(
    content: str,
    event_type: EventType,
    filepath: str | None = None,
) -> list[str]:
    if event_type in (EventType.git_branch, EventType.debug_start, EventType.ai_chat_open):
        return [content]

    if event_type in (EventType.terminal_command, EventType.terminal_output):
        return _chunk_terminal(content)

    if event_type in (EventType.file_open, EventType.file_edit):
        language = _language_for_filepath(filepath)
        return _chunk_code(content, language=language)

    if event_type == EventType.browser_tab:
        return _chunk_prose(content, max_tokens=512)

    return [content]


# ── Code chunking ─────────────────────────────────────────────────────────────

def _chunk_code(content: str, language: str | None = None, max_tokens: int = 400) -> list[str]:
    max_chars = max_tokens * CHARS_PER_TOKEN

    if len(content) <= max_chars:
        return [content]

    # Try Tree-sitter first
    if language:
        chunks = _chunk_code_treesitter(content, language, max_chars)
        if chunks:
            return chunks

    # Regex fallback for unsupported languages
    return _chunk_code_regex(content, max_chars)


def _chunk_code_treesitter(content: str, language: str, max_chars: int) -> list[str]:
    """Split code at Tree-sitter definition boundaries."""
    spans = _extract_top_level_nodes(content, language)
    if not spans:
        return []

    encoded = content.encode("utf-8")
    chunks: list[str] = []
    current_start = 0
    current_text = ""

    for start_byte, end_byte in spans:
        node_text = encoded[start_byte:end_byte].decode("utf-8", errors="replace")

        # If adding this node would exceed max_chars, flush current chunk
        if current_text and len(current_text) + len(node_text) > max_chars:
            chunks.append(current_text.strip())
            current_text = node_text
        else:
            current_text += ("\n" if current_text else "") + node_text

        current_start = end_byte

    if current_text.strip():
        chunks.append(current_text.strip())

    # Capture any content before the first definition (imports, module-level code)
    if spans:
        preamble = encoded[: spans[0][0]].decode("utf-8", errors="replace").strip()
        if preamble:
            chunks.insert(0, preamble)

    return [c for c in chunks if c.strip()]


def _chunk_code_regex(content: str, max_chars: int) -> list[str]:
    """Regex heuristic fallback — splits at blank lines before definitions."""
    boundary = re.compile(
        r"\n(?=\s*(?:def |class |async def |function |const |export |func |impl |pub fn ))",
        re.MULTILINE,
    )
    parts = boundary.split(content)
    chunks: list[str] = []
    current = ""

    for part in parts:
        if len(current) + len(part) <= max_chars:
            current += part
        else:
            if current:
                chunks.append(current.strip())
            current = part

    if current.strip():
        chunks.append(current.strip())

    return chunks or [content[:max_chars]]


# ── Terminal chunking ─────────────────────────────────────────────────────────

def _chunk_terminal(content: str) -> list[str]:
    max_chars = 300 * CHARS_PER_TOKEN
    if len(content) <= max_chars:
        return [content]
    return [content[-max_chars:]]


# ── Prose chunking ────────────────────────────────────────────────────────────

def _chunk_prose(content: str, max_tokens: int = 512, overlap_tokens: int = 50) -> list[str]:
    max_chars = max_tokens * CHARS_PER_TOKEN
    overlap_chars = overlap_tokens * CHARS_PER_TOKEN

    if len(content) <= max_chars:
        return [content]

    sentences = re.split(r"(?<=[.!?])\s+", content)
    chunks: list[str] = []
    current = ""

    for sentence in sentences:
        if len(current) + len(sentence) <= max_chars:
            current += (" " if current else "") + sentence
        else:
            if current:
                chunks.append(current.strip())
            overlap = current[-overlap_chars:] if overlap_chars < len(current) else current
            current = (overlap + " " + sentence).strip()

    if current.strip():
        chunks.append(current.strip())

    return [c for c in chunks if c.strip()] or [content[:max_chars]]
