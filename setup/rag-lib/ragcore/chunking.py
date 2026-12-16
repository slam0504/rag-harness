"""Deterministic Markdown document chunking (pure stdlib, Python 3.9+)."""

from __future__ import annotations

from collections.abc import Sequence
import re
from typing import Any

from ragcore.contracts import (
    CHUNK_KIND_FENCED_ENTRY,
    CHUNK_KIND_SECTION,
    Chunk,
    Document,
    ERR_CORPUS_PARSE_ERROR,
    RagError,
    make_chunk_id,
)

from . import yamlsubset

_HEADING2_RE = re.compile(r"^##(?!#)(?:\s+(.*)|\s*)$")
_FENCE_OPEN_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
_FENCE_CLOSE_RE = re.compile(r"^ {0,3}(`{3,}|~{3,})\s*$")
_TABLE_SEP_CELL_RE = re.compile(r"^:?-{3,}:?$")


def _parse_fence_open(line: str) -> tuple[str, int, str] | None:
    """Return `(fence_char, fence_len, lang)` if line opens a fenced block, else None."""
    match = _FENCE_OPEN_RE.match(line)
    if not match:
        return None
    marker, info = match.group(1), match.group(2).strip()
    fence_char = marker[0]
    # CommonMark: info strings for backtick fences cannot contain backticks.
    if fence_char == "`" and "`" in info:
        return None
    lang = info.split()[0] if info else ""
    return fence_char, len(marker), lang


def _is_fence_close(line: str, fence_char: str, fence_len: int) -> bool:
    """Return True if line closes the active fenced block."""
    match = _FENCE_CLOSE_RE.match(line)
    if not match:
        return False
    marker = match.group(1)
    return marker[0] == fence_char and len(marker) >= fence_len


def _pack_prose_atoms(
    atoms: Sequence[str],
    *,
    heading: str,
    max_chars: int,
    attach_heading: bool,
) -> list[str]:
    """Pack indivisible prose atoms into chunks on paragraph boundaries."""
    if not atoms:
        return []
    prepared = list(atoms)
    if attach_heading and heading:
        prepared[0] = f"{heading}\n\n{prepared[0]}"

    packed: list[str] = []
    current_parts: list[str] = []
    current_len = 0

    for atom in prepared:
        if not current_parts:
            current_parts = [atom]
            current_len = len(atom)
        elif current_len + 2 + len(atom) <= max_chars:
            current_parts.append(atom)
            current_len += 2 + len(atom)
        else:
            packed.append("\n\n".join(current_parts))
            current_parts = [atom]
            current_len = len(atom)

    if current_parts:
        packed.append("\n\n".join(current_parts))
    return packed


def _split_table_row(line: str) -> list[str] | None:
    """Split a Markdown table row on unescaped `|`, or return None if not a table row."""
    stripped = line.strip()
    if not stripped or "|" not in stripped:
        return None
    parts: list[str] = []
    buf: list[str] = []
    has_unescaped_pipe = False
    idx = 0
    length = len(stripped)
    while idx < length:
        ch = stripped[idx]
        if ch == "\\" and idx + 1 < length:
            buf.append(ch)
            buf.append(stripped[idx + 1])
            idx += 2
            continue
        if ch == "|":
            has_unescaped_pipe = True
            parts.append("".join(buf))
            buf.clear()
        else:
            buf.append(ch)
        idx += 1
    parts.append("".join(buf))

    if not has_unescaped_pipe:
        return None
    if parts and parts[0] == "":
        parts = parts[1:]
    if parts and parts[-1] == "":
        parts = parts[:-1]
    if not parts:
        return None
    return [cell.strip() for cell in parts]


def _extract_table_segments(text: str) -> list[tuple[Any, ...]] | None:
    """Extract prose and GFM table segments from a paragraph without blank lines."""
    lines = text.split("\n")
    segments: list[tuple[Any, ...]] = []
    prose_buf: list[str] = []
    found_table = False
    i = 0
    total = len(lines)

    while i < total:
        if i + 2 < total:
            header_cells = _split_table_row(lines[i])
            if (
                header_cells is not None
                and len(header_cells) >= 1
                and not all(_TABLE_SEP_CELL_RE.match(c) for c in header_cells)
            ):
                sep_cells = _split_table_row(lines[i + 1])
                if (
                    sep_cells is not None
                    and len(sep_cells) == len(header_cells)
                    and all(_TABLE_SEP_CELL_RE.match(c) for c in sep_cells)
                ):
                    j = i + 2
                    while j < total and _split_table_row(lines[j]) is not None:
                        j += 1
                    if j > i + 2:
                        found_table = True
                        if prose_buf:
                            prose_text = "\n".join(prose_buf).strip()
                            prose_buf.clear()
                            if prose_text:
                                segments.append(("prose", prose_text))
                        segments.append(
                            ("table", lines[i], lines[i + 1], lines[i + 2 : j])
                        )
                        i = j
                        continue
        prose_buf.append(lines[i])
        i += 1

    if not found_table:
        return None
    if prose_buf:
        prose_text = "\n".join(prose_buf).strip()
        if prose_text:
            segments.append(("prose", prose_text))
    return segments


def _split_oversized_table(
    header_line: str,
    sep_line: str,
    data_rows: Sequence[str],
    *,
    first_budget: int,
    max_chars: int,
) -> list[str]:
    """Slice table data rows into header-preserving chunks within character budgets."""
    table_prefix = f"{header_line}\n{sep_line}"
    slices: list[str] = []
    cur_rows: list[str] = []
    budget = max(1, first_budget)

    for row in data_rows:
        if not cur_rows:
            cur_rows = [row]
        elif len("\n".join([table_prefix, *cur_rows, row])) <= budget:
            cur_rows.append(row)
        else:
            slices.append("\n".join([table_prefix, *cur_rows]))
            cur_rows = [row]
            budget = max_chars

    if cur_rows:
        slices.append("\n".join([table_prefix, *cur_rows]))
    return slices


def chunk_document(
    doc: Document,
    body: str,
    max_chars: int = 1200,
    fenced_entry_langs: tuple[str, ...] | list[str] = (),
    *,
    split_tables: bool = False,
) -> list[Chunk]:
    """Split a Markdown body deterministically into `section` and `fenced-entry` chunks.

    Rules:
      - Splits sections on level-2 (`## `) headings outside fenced blocks, preserving `heading`.
      - Never splits inside any fenced block, even if it exceeds `max_chars`.
      - Fenced blocks whose language is in `fenced_entry_langs` become independent
        `fenced-entry` chunks with `attrs` parsed via `yamlsubset.parse()`.
      - Oversized prose sections split strictly on blank-line (`\\n\\n`) paragraph boundaries.
      - Assigns sequential `ord` from 0 and `chunk_id` = `<project>:<doc_id>#<ord>`.
    """
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        raise ValueError(f"max_chars must be a positive integer, got {max_chars!r}")
    if not isinstance(split_tables, bool):
        raise ValueError(f"split_tables must be a boolean, got {split_tables!r}")

    entry_langs = {
        lang.strip()
        for lang in fenced_entry_langs
        if isinstance(lang, str) and lang.strip()
    }

    normalized = body.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    # Each section is `(heading, items)` where each item is either:
    #   ("atom", text)
    #   ("entry", block_text, attrs)
    sections: list[tuple[str, list[tuple[Any, ...]]]] = []
    current_heading = ""
    current_items: list[tuple[Any, ...]] = []
    para_buf: list[str] = []

    def flush_para() -> None:
        if para_buf:
            text = "\n".join(para_buf).strip()
            para_buf.clear()
            if text:
                current_items.append(("atom", text))

    def flush_section() -> None:
        flush_para()
        if current_heading or current_items:
            sections.append((current_heading, list(current_items)))
            current_items.clear()

    idx = 0
    total_lines = len(lines)
    while idx < total_lines:
        line = lines[idx]
        fence = _parse_fence_open(line)
        if fence is not None:
            flush_para()
            fence_char, fence_len, lang = fence
            start_idx = idx
            idx += 1
            closed = False
            while idx < total_lines:
                if _is_fence_close(lines[idx], fence_char, fence_len):
                    closed = True
                    break
                idx += 1

            if not closed:
                if lang in entry_langs:
                    raise RagError(
                        ERR_CORPUS_PARSE_ERROR,
                        f"unterminated {lang} fenced block in {doc.path}",
                    )
                block_text = "\n".join(lines[start_idx:total_lines]).rstrip()
                if block_text:
                    current_items.append(("fence", block_text))
                break

            block_text = "\n".join(lines[start_idx : idx + 1])
            if lang in entry_langs:
                inner_text = "\n".join(lines[start_idx + 1 : idx])
                try:
                    attrs = yamlsubset.parse(inner_text)
                except yamlsubset.YamlError as exc:
                    raise RagError(
                        ERR_CORPUS_PARSE_ERROR,
                        f"invalid {lang} fenced block in {doc.path}: line {exc.line}: {exc.message}",
                    ) from exc
                if not isinstance(attrs, dict):
                    raise RagError(
                        ERR_CORPUS_PARSE_ERROR,
                        f"invalid {lang} fenced block in {doc.path}: expected mapping",
                    )
                current_items.append(("entry", block_text, attrs))
            else:
                current_items.append(("fence", block_text))
            idx += 1
            continue

        if _HEADING2_RE.match(line):
            flush_section()
            current_heading = line.strip()
            idx += 1
            continue

        if line.strip() == "":
            flush_para()
        else:
            para_buf.append(line)
        idx += 1

    flush_section()

    chunks: list[Chunk] = []
    ord_idx = 0

    for heading, items in sections:
        emitted_in_section = 0
        heading_attached = False
        prose_items: list[tuple[str, str]] = []

        def flush_prose() -> None:
            nonlocal ord_idx, emitted_in_section, heading_attached
            if not prose_items:
                return
            attach = bool(heading) and not heading_attached and emitted_in_section == 0
            if not split_tables:
                chunk_texts = _pack_prose_atoms(
                    [item_text for _kind, item_text in prose_items],
                    heading=heading,
                    max_chars=max_chars,
                    attach_heading=attach,
                )
            else:
                chunk_texts = []
                pending_atoms: list[str] = []
                need_heading = attach and bool(heading)
                for item_kind, item_text in prose_items:
                    first_overhead = (
                        (len(heading) + 2)
                        if (need_heading and not pending_atoms)
                        else 0
                    )
                    if (
                        item_kind == "atom"
                        and len(item_text) + first_overhead > max_chars
                    ):
                        segments = _extract_table_segments(item_text)
                        if segments is not None:
                            for seg in segments:
                                if seg[0] == "prose":
                                    pending_atoms.append(seg[1])
                                else:
                                    _, header_line, sep_line, data_rows = seg
                                    full_table = "\n".join(
                                        [header_line, sep_line, *data_rows]
                                    )
                                    curr_overhead = (
                                        (len(heading) + 2)
                                        if (need_heading and not pending_atoms)
                                        else 0
                                    )
                                    if (
                                        len(data_rows) >= 2
                                        and len(full_table) + curr_overhead > max_chars
                                    ):
                                        if pending_atoms:
                                            chunk_texts.extend(
                                                _pack_prose_atoms(
                                                    pending_atoms,
                                                    heading=heading,
                                                    max_chars=max_chars,
                                                    attach_heading=need_heading,
                                                )
                                            )
                                            pending_atoms.clear()
                                            need_heading = False
                                            curr_overhead = 0
                                        slices = _split_oversized_table(
                                            header_line,
                                            sep_line,
                                            data_rows,
                                            first_budget=max_chars - curr_overhead,
                                            max_chars=max_chars,
                                        )
                                        if need_heading and slices:
                                            slices[0] = f"{heading}\n\n{slices[0]}"
                                            need_heading = False
                                        chunk_texts.extend(slices)
                                    else:
                                        pending_atoms.append(full_table)
                            continue
                    pending_atoms.append(item_text)
                if pending_atoms:
                    chunk_texts.extend(
                        _pack_prose_atoms(
                            pending_atoms,
                            heading=heading,
                            max_chars=max_chars,
                            attach_heading=need_heading,
                        )
                    )

            for text in chunk_texts:
                chunks.append(
                    Chunk(
                        chunk_id=make_chunk_id(doc.project, doc.doc_id, ord_idx),
                        doc_id=doc.doc_id,
                        ord=ord_idx,
                        kind=CHUNK_KIND_SECTION,
                        heading=heading,
                        text=text,
                        attrs={},
                    )
                )
                ord_idx += 1
                emitted_in_section += 1
            if attach:
                heading_attached = True
            prose_items.clear()

        for item in items:
            if item[0] in ("atom", "fence"):
                prose_items.append((item[0], item[1]))
            else:
                flush_prose()
                _, block_text, attrs = item
                chunks.append(
                    Chunk(
                        chunk_id=make_chunk_id(doc.project, doc.doc_id, ord_idx),
                        doc_id=doc.doc_id,
                        ord=ord_idx,
                        kind=CHUNK_KIND_FENCED_ENTRY,
                        heading=heading,
                        text=block_text,
                        attrs=attrs,
                    )
                )
                ord_idx += 1
                emitted_in_section += 1

        flush_prose()

        if heading and emitted_in_section == 0:
            chunks.append(
                Chunk(
                    chunk_id=make_chunk_id(doc.project, doc.doc_id, ord_idx),
                    doc_id=doc.doc_id,
                    ord=ord_idx,
                    kind=CHUNK_KIND_SECTION,
                    heading=heading,
                    text=heading,
                    attrs={},
                )
            )
            ord_idx += 1

    return chunks
