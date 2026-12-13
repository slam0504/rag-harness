"""Deterministic text tokenization and FTS5 query escaping (pure stdlib, Python 3.9+)."""

from __future__ import annotations

from collections.abc import Sequence
import re
import unicodedata

# CJK Unified Ideographs (BMP + Extension A..H + Compatibility Ideographs).
_CJK_RANGES: str = (
    "\u3400-\u4dbf"
    "\u4e00-\u9fff"
    "\uf900-\ufaff"
    "\U00020000-\U0002a6df"
    "\U0002a700-\U0002b73f"
    "\U0002b740-\U0002b81f"
    "\U0002b820-\U0002ceaf"
    "\U0002ceb0-\U0002ebef"
    "\U0002f800-\U0002fa1f"
    "\U00030000-\U0003134f"
    "\U00031350-\U000323af"
)

_TOKEN_RE: re.Pattern[str] = re.compile(rf"[a-z0-9_]+|[{_CJK_RANGES}]")


def tokenize(text: str) -> list[str]:
    """Normalize text (NFKC, lowercase) and split into CJK chars and ASCII word tokens."""
    if not text:
        return []
    normalized = unicodedata.normalize("NFKC", text).lower()
    return _TOKEN_RE.findall(normalized)


def indexed_text(text: str) -> str:
    """Join `tokenize(text)` with spaces for SQLite FTS5 indexing."""
    return " ".join(tokenize(text))


def to_match_expression(tokens: Sequence[str]) -> str:
    """Build a safe FTS5 implicit-AND MATCH expression from tokens.

    Every non-empty token is wrapped in double quotes with internal `"` escaped
    as `""` so FTS5 operators/punctuation (`NEAR`, `AND`, `OR`, `NOT`, `*`,
    `"`, `(`, `)`, `:`) never trigger FTS5 syntax errors.
    """
    parts: list[str] = []
    for token in tokens:
        if not isinstance(token, str) or not token or not token.strip():
            continue
        escaped = token.replace('"', '""')
        parts.append(f'"{escaped}"')
    return " ".join(parts)
