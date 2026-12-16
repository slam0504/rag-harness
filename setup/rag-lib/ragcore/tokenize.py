"""Deterministic text tokenization and FTS5 query escaping (pure stdlib, Python 3.9+)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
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
_CJK_CHAR_RE: re.Pattern[str] = re.compile(rf"^[{_CJK_RANGES}]$")
_CJK_RUN_RE: re.Pattern[str] = re.compile(rf"[{_CJK_RANGES}]{{2,}}")
_TABLE_SEP_CELL_RE: re.Pattern[str] = re.compile(r"^:?-{3,}:?$")


def is_cjk_char(ch: str) -> bool:
    """Return True if normalized `ch` is a single CJK ideograph character."""
    if not isinstance(ch, str) or not ch:
        return False
    normalized = unicodedata.normalize("NFKC", ch)
    return bool(_CJK_CHAR_RE.match(normalized))


def extract_cjk_phrases(text: str) -> list[str]:
    """Extract contiguous CJK character runs of length >= 2, deduplicated in order."""
    if not text:
        return []
    normalized = unicodedata.normalize("NFKC", text).lower()
    seen: set[str] = set()
    phrases: list[str] = []
    for run in _CJK_RUN_RE.findall(normalized):
        if run not in seen:
            seen.add(run)
            phrases.append(run)
    return phrases


def cjk_phrases_from_tokens(tokens: Sequence[str]) -> list[str]:
    """Reconstruct contiguous CJK phrases (length >= 2) from adjacent CJK tokens."""
    seen: set[str] = set()
    phrases: list[str] = []
    buf: list[str] = []

    def _flush() -> None:
        if len(buf) >= 2:
            phrase = "".join(buf)
            if phrase not in seen:
                seen.add(phrase)
                phrases.append(phrase)
        buf.clear()

    for tok in tokens:
        if isinstance(tok, str) and tok:
            norm = unicodedata.normalize("NFKC", tok).lower()
            if is_cjk_char(norm):
                buf.append(norm)
                continue
        _flush()
    _flush()
    return phrases


def _is_table_row_line(line: str) -> bool:
    """Return True if `line` is a Markdown table header/data row (not a separator row)."""
    stripped = line.strip()
    if "|" not in stripped:
        return False
    inner = stripped[1:] if stripped.startswith("|") else stripped
    if inner.endswith("|"):
        inner = inner[:-1]
    non_empty = [cell.strip() for cell in inner.split("|") if cell.strip()]
    if not non_empty:
        return False
    if all(_TABLE_SEP_CELL_RE.match(cell) for cell in non_empty):
        return False
    return True


def compute_cjk_phrase_boost(
    text: str,
    phrases: Sequence[str],
    tokens: Sequence[str] = (),
) -> float:
    """Compute layered CJK contiguous-phrase and same-row co-occurrence boost."""
    if not text:
        return 0.0
    norm_text = unicodedata.normalize("NFKC", text).lower()

    clean_phrases: list[str] = []
    seen_phrases: set[str] = set()
    for raw_p in phrases:
        if not isinstance(raw_p, str):
            continue
        norm_p = unicodedata.normalize("NFKC", raw_p).lower()
        if len(norm_p) >= 2 and all(is_cjk_char(ch) for ch in norm_p):
            if norm_p not in seen_phrases:
                seen_phrases.add(norm_p)
                clean_phrases.append(norm_p)

    cjk_chars: list[str] = []
    seen_chars: set[str] = set()
    for raw_tok in tokens:
        if not isinstance(raw_tok, str):
            continue
        norm_tok = unicodedata.normalize("NFKC", raw_tok).lower()
        if is_cjk_char(norm_tok) and norm_tok not in seen_chars:
            seen_chars.add(norm_tok)
            cjk_chars.append(norm_tok)
    if not tokens and clean_phrases:
        for phrase in clean_phrases:
            for ch in phrase:
                if ch not in seen_chars:
                    seen_chars.add(ch)
                    cjk_chars.append(ch)

    if len(cjk_chars) < 2 and not clean_phrases:
        return 0.0

    lines = norm_text.split("\n")
    phrase_score = 0.0
    if clean_phrases:
        matched_phrases = [p for p in clean_phrases if p in norm_text]
        if len(matched_phrases) == len(clean_phrases):
            if any(
                _is_table_row_line(ln) and all(p in ln for p in clean_phrases)
                for ln in lines
            ):
                phrase_score += 120.0
            elif any(all(p in ln for p in clean_phrases) for ln in lines):
                phrase_score += 110.0
            else:
                phrase_score += 100.0
            phrase_score += 4.0 * sum(len(p) for p in matched_phrases)
        elif matched_phrases:
            total_p_chars = sum(len(p) for p in clean_phrases)
            matched_p_chars = sum(len(p) for p in matched_phrases)
            phrase_score += 25.0 * (matched_p_chars / total_p_chars)

        bigrams: list[str] = []
        seen_bg: set[str] = set()
        for phrase in clean_phrases:
            if len(phrase) >= 3:
                for idx in range(len(phrase) - 1):
                    bg = phrase[idx : idx + 2]
                    if bg not in seen_bg:
                        seen_bg.add(bg)
                        bigrams.append(bg)
        if bigrams:
            matched_bg = sum(1 for bg in bigrams if bg in norm_text)
            phrase_score += 6.0 * (matched_bg / len(bigrams))

    cooccur_score = 0.0
    if len(cjk_chars) >= 2:
        max_table_cnt = 0
        max_line_cnt = 0
        for ln in lines:
            cnt = sum(1 for ch in cjk_chars if ch in ln)
            if cnt > max_line_cnt:
                max_line_cnt = cnt
            if _is_table_row_line(ln) and cnt > max_table_cnt:
                max_table_cnt = cnt
        total_cjk = len(cjk_chars)
        if max_table_cnt == total_cjk:
            cooccur_score += 60.0
        elif max_line_cnt == total_cjk:
            cooccur_score += 45.0
        elif max_table_cnt >= 2:
            cooccur_score += 15.0 * (max_table_cnt / total_cjk)
        elif max_line_cnt >= 2:
            cooccur_score += 8.0 * (max_line_cnt / total_cjk)

    return float(phrase_score + cooccur_score)


def compute_cjk_saturated_tf(
    token_counts: Mapping[str, int],
    query_tokens: Sequence[str],
) -> float:
    """Compute bounded, strictly increasing saturated term frequency in [0.0, 0.25)."""
    clean = [
        unicodedata.normalize("NFKC", t).lower()
        for t in query_tokens
        if isinstance(t, str) and t and t.strip()
    ]
    if not clean:
        return 0.0
    sat_sum = 0.0
    for tok in clean:
        cnt = int(token_counts.get(tok, 0))
        if cnt > 0:
            sat_sum += cnt / (cnt + 1.0)
    return 0.25 * (sat_sum / float(len(clean)))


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
