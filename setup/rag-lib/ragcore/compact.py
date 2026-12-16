"""Reversible compact query format with source-table deduplication (pure stdlib)."""

from __future__ import annotations

from collections.abc import Mapping
import copy
from typing import Any

from ragcore.contracts import ERR_USAGE_ERROR, RagError, canonical_json

COMPACT_FORMAT_VERSION: int = 1


def compact_query_result(result: Mapping[str, Any]) -> dict[str, Any]:
    """Convert a standard query result into reversible compact format.

    Deduplicates identical ``hit["sources"]`` arrays (preserving element order)
    into a top-level ``source_table`` indexed by first appearance, replacing each
    hit's ``sources`` with ``sources_ref`` while preserving hit order and all
    other fields.
    """
    if not isinstance(result, Mapping):
        raise RagError(ERR_USAGE_ERROR, "invalid query result for compact format")
    if "compact_format" in result or "source_table" in result:
        raise RagError(ERR_USAGE_ERROR, "query result is already compacted")
    raw_hits = result.get("hits")
    if not isinstance(raw_hits, (list, tuple)):
        raise RagError(ERR_USAGE_ERROR, "invalid query result for compact format")

    source_table: list[list[dict[str, Any]]] = []
    key_to_ref: dict[str, int] = {}
    compact_hits: list[dict[str, Any]] = []

    for hit in raw_hits:
        if not isinstance(hit, Mapping):
            raise RagError(ERR_USAGE_ERROR, "invalid hit entry for compact format")
        if "sources_ref" in hit or "sources" not in hit:
            raise RagError(ERR_USAGE_ERROR, "invalid hit sources for compact format")
        raw_sources = hit["sources"]
        if not isinstance(raw_sources, (list, tuple)):
            raise RagError(ERR_USAGE_ERROR, "hit sources must be a list")

        sources_copy: list[dict[str, Any]] = []
        for src in raw_sources:
            if not isinstance(src, Mapping):
                raise RagError(ERR_USAGE_ERROR, "each source entry must be a mapping")
            sources_copy.append(copy.deepcopy(dict(src)))

        src_key = canonical_json(sources_copy)
        if src_key in key_to_ref:
            ref = key_to_ref[src_key]
        else:
            ref = len(source_table)
            key_to_ref[src_key] = ref
            source_table.append(sources_copy)

        c_hit = {k: copy.deepcopy(v) for k, v in hit.items() if k != "sources"}
        c_hit["sources_ref"] = ref
        compact_hits.append(c_hit)

    compacted = {k: copy.deepcopy(v) for k, v in result.items()}
    compacted["hits"] = compact_hits
    compacted["compact_format"] = COMPACT_FORMAT_VERSION
    compacted["source_table"] = source_table
    return compacted


def expand_compact_query_result(compact_result: Mapping[str, Any]) -> dict[str, Any]:
    """Restore a compacted query result back to the standard query result structure."""
    if not isinstance(compact_result, Mapping):
        raise RagError(ERR_USAGE_ERROR, "invalid compact query result")

    ver = compact_result.get("compact_format")
    if isinstance(ver, bool) or not isinstance(ver, int) or ver != COMPACT_FORMAT_VERSION:
        raise RagError(ERR_USAGE_ERROR, "unsupported compact format version")

    raw_table = compact_result.get("source_table")
    raw_hits = compact_result.get("hits")
    if not isinstance(raw_table, list) or not isinstance(raw_hits, list):
        raise RagError(ERR_USAGE_ERROR, "invalid compact query result structure")

    normalized_table: list[list[dict[str, Any]]] = []
    for entry in raw_table:
        if not isinstance(entry, list):
            raise RagError(ERR_USAGE_ERROR, "source_table entries must be lists")
        entry_copy: list[dict[str, Any]] = []
        for src in entry:
            if not isinstance(src, Mapping):
                raise RagError(ERR_USAGE_ERROR, "source_table elements must be mappings")
            entry_copy.append(copy.deepcopy(dict(src)))
        normalized_table.append(entry_copy)

    expanded_hits: list[dict[str, Any]] = []
    for c_hit in raw_hits:
        if not isinstance(c_hit, Mapping):
            raise RagError(ERR_USAGE_ERROR, "invalid compact hit entry")
        if "sources" in c_hit or "sources_ref" not in c_hit:
            raise RagError(ERR_USAGE_ERROR, "compact hit must contain sources_ref")
        ref = c_hit["sources_ref"]
        if isinstance(ref, bool) or not isinstance(ref, int) or ref < 0 or ref >= len(normalized_table):
            raise RagError(ERR_USAGE_ERROR, "compact hit sources_ref out of range")

        restored_hit = {k: copy.deepcopy(v) for k, v in c_hit.items() if k != "sources_ref"}
        restored_hit["sources"] = copy.deepcopy(normalized_table[ref])
        expanded_hits.append(restored_hit)

    restored = {
        k: copy.deepcopy(v)
        for k, v in compact_result.items()
        if k not in ("compact_format", "source_table")
    }
    restored["hits"] = expanded_hits
    return restored
