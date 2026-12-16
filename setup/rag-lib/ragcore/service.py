"""Shared query and provenance verification service facade for CLI and MCP (stdlib only)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import json
import os
import sqlite3
from typing import Any

from ragcore import compact as compact_mod, contracts, indexer, provenance, retriever, sourceverify
from ragcore.contracts import (
    CHUNK_KIND_FENCED_ENTRY,
    ERR_INDEX_UNAVAILABLE,
    ERR_USAGE_ERROR,
    SCHEMA_VERSION,
    STATE_LINES_OUT_OF_RANGE,
    STATE_SOURCE_HASH_MISMATCH,
    Chunk,
    Document,
    EmbeddingProvider,
    RagError,
    RawHit,
    StorageBackend,
)
from ragcore.storage_memory import InMemoryBackend
from ragcore.storage_sqlite import ENGINE_MARKER, SqliteFtsStorage


def _safe_label(path_str: str) -> str:
    """Return a path-safe label with all directory and drive components stripped."""
    trimmed = (path_str or "").rstrip("/\\")
    if not trimmed:
        return "<index>"
    base = trimmed.replace("\\", "/").rsplit("/", 1)[-1]
    if len(base) >= 2 and base[1] == ":" and base[0].isalpha():
        base = base[2:]
    return base or "<index>"


def _open_backend(
    db_path: str | StorageBackend | None,
    *,
    read_only: bool,
    backend: StorageBackend | None,
) -> tuple[StorageBackend, bool, str]:
    """Resolve or open a storage backend, returning `(backend, owns_backend, label)`."""
    if backend is not None:
        if not isinstance(backend, StorageBackend):
            raise RagError(ERR_INDEX_UNAVAILABLE, "invalid storage backend")
        return backend, False, "<backend>"

    if isinstance(db_path, StorageBackend):
        return db_path, False, "<backend>"

    if not isinstance(db_path, str) or not db_path.strip():
        raise RagError(ERR_INDEX_UNAVAILABLE, "index database path is required")

    label = _safe_label(db_path)
    if db_path != ":memory:" and not os.path.isfile(db_path):
        raise RagError(ERR_INDEX_UNAVAILABLE, f"index database unavailable: {label}")

    storage = SqliteFtsStorage(db_path, read_only=read_only)
    return storage, True, label


def _unwrap_backend(backend: StorageBackend) -> StorageBackend:
    """Unwrap thin StorageBackend proxies exposing `_inner` without mutating state."""
    curr: Any = backend
    seen: set[int] = set()
    while (
        not isinstance(curr, (SqliteFtsStorage, InMemoryBackend))
        and hasattr(curr, "_inner")
        and id(curr) not in seen
    ):
        seen.add(id(curr))
        inner = getattr(curr, "_inner")
        if not isinstance(inner, StorageBackend):
            break
        curr = inner
    return curr


def _validate_backend_meta(
    backend: StorageBackend,
    meta_dict: Any,
    label: str,
) -> Mapping[str, Any]:
    if not isinstance(meta_dict, Mapping):
        raise RagError(ERR_INDEX_UNAVAILABLE, f"index metadata unavailable: {label}")
    unwrapped = _unwrap_backend(backend)
    if isinstance(unwrapped, SqliteFtsStorage) and meta_dict.get("engine") != ENGINE_MARKER:
        raise RagError(ERR_INDEX_UNAVAILABLE, f"invalid index database: {label}")
    return meta_dict


def _resolve_paths_for_project(
    project: str,
    profiles_meta: Mapping[str, Any],
    docs_path: str | None,
    repo_path: str | None,
    cache: dict[str, tuple[str | None, str | None]],
) -> tuple[str | None, str | None]:
    if project not in cache:
        raw_pmeta = profiles_meta.get(project)
        pmeta = raw_pmeta if isinstance(raw_pmeta, Mapping) else {}
        cache[project] = provenance.resolve_source_paths(
            pmeta, docs_path=docs_path, repo_path=repo_path
        )
    return cache[project]


class _CaptureRawHitsBackend(StorageBackend):
    """Lightweight StorageBackend proxy capturing RawHit metadata from search()."""

    def __init__(self, target: StorageBackend) -> None:
        self._target = target
        self.captured: dict[str, tuple[str, dict[str, Any]]] = {}

    @property
    def supports_vectors(self) -> bool:
        return bool(self._target.supports_vectors)

    def rebuild(
        self,
        chunks: Sequence[Chunk],
        docs: Sequence[Document],
        meta: dict[str, Any],
        vectors: list[list[float]] | None = None,
    ) -> None:
        self._target.rebuild(chunks, docs, meta, vectors=vectors)

    def search(
        self,
        tokens: Sequence[str],
        filters: dict[str, Any],
        limit: int,
        query_vector: list[float] | None = None,
    ) -> list[RawHit]:
        hits = self._target.search(
            tokens, filters, limit, query_vector=query_vector
        )
        for hit in hits:
            attrs = dict(hit.attrs) if isinstance(hit.attrs, Mapping) else {}
            self.captured[hit.chunk_id] = (hit.kind, attrs)
        return hits

    def lookup_chunks(
        self,
        project: str,
        *,
        doc_id: str | None = None,
        chunk_id: str | None = None,
        entry_id: str | None = None,
        chunk_ids: Sequence[str] | None = None,
    ) -> list[RawHit]:
        hits = self._target.lookup_chunks(
            project,
            doc_id=doc_id,
            chunk_id=chunk_id,
            entry_id=entry_id,
            chunk_ids=chunk_ids,
        )
        for hit in hits:
            attrs = dict(hit.attrs) if isinstance(hit.attrs, Mapping) else {}
            self.captured[hit.chunk_id] = (hit.kind, attrs)
        return hits

    def get_document(self, project: str, doc_id: str) -> dict[str, Any]:
        return self._target.get_document(project, doc_id)

    def meta(self) -> dict[str, Any]:
        return self._target.meta()

    def close(self) -> None:
        self._target.close()


def _dedupe_sort_warnings(
    raw_warnings: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    seen: set[tuple[str, str, str]] = set()
    unique: list[dict[str, str]] = []
    for item in raw_warnings:
        code = str(item.get("code") or "")
        doc_id = str(item.get("doc_id") or "")
        source_id = str(item.get("source_id") or "")
        key = (code, doc_id, source_id)
        if key in seen:
            continue
        seen.add(key)
        unique.append({"code": code, "doc_id": doc_id, "source_id": source_id})
    unique.sort(key=lambda w: (w["doc_id"], w["source_id"], w["code"]))
    return unique


def _prepare_entry_verification_target(
    doc: Mapping[str, Any],
    entry_sources: Sequence[Any],
) -> tuple[dict[str, Any], list[str]]:
    """Build `(doc_mapping, source_ids)` for fenced-entry `attrs['sources']`."""
    base_doc = copy.deepcopy(dict(doc))
    doc_sources = list(base_doc.get("sources") or ())
    source_ids: list[str] = []
    inline_count = 0

    for item in entry_sources:
        if isinstance(item, str):
            source_ids.append(item)
        elif isinstance(item, Mapping):
            inline_copy = copy.deepcopy(dict(item))
            inline_id = inline_copy.get("id")
            if not isinstance(inline_id, str) or not inline_id:
                inline_count += 1
                inline_id = f"__entry_inline_{inline_count}"
                inline_copy["id"] = inline_id
            doc_sources.append(inline_copy)
            source_ids.append(inline_id)

    base_doc["sources"] = doc_sources
    return base_doc, source_ids


def _verify_entry_sources(
    doc: Mapping[str, Any],
    entry_sources: Any,
    resolved_docs: str | None,
    resolved_repo: str | None,
    *,
    cache: sourceverify.GitSnapshotCache | None = None,
) -> dict[str, Any]:
    """Verify fenced-entry `attrs['sources']` without parent-ID shadowing."""
    parent_by_id: dict[str, Mapping[str, Any]] = {}
    for src in doc.get("sources") or ():
        if isinstance(src, Mapping):
            sid = src.get("id")
            if isinstance(sid, str) and sid and sid not in parent_by_id:
                parent_by_id[sid] = src

    synthetic_sources: list[dict[str, Any]] = []
    synthetic_ids: list[str] = []
    id_restore: dict[str, str] = {}
    invalid_reasons: dict[str, str] = {}
    seen_str_refs: set[str] = set()
    inline_unnamed_count = 0

    if not isinstance(entry_sources, (list, tuple)):
        synth_id = "__entry_invalid_sources_0"
        display_id = (
            entry_sources.strip()
            if isinstance(entry_sources, str) and entry_sources.strip()
            else "__invalid_sources__"
        )
        id_restore[synth_id] = display_id
        synthetic_ids.append(synth_id)
        invalid_reasons[synth_id] = "invalid-entry-sources"
    else:
        for idx, item in enumerate(entry_sources):
            if isinstance(item, str) and bool(item.strip()):
                ref_id = item.strip()
                if ref_id in seen_str_refs:
                    continue
                seen_str_refs.add(ref_id)
                synth_id = f"__entry_ref_{idx}_{ref_id}"
                id_restore[synth_id] = ref_id
                synthetic_ids.append(synth_id)
                if ref_id in parent_by_id:
                    src_copy = copy.deepcopy(dict(parent_by_id[ref_id]))
                    src_copy["id"] = synth_id
                    synthetic_sources.append(src_copy)
            elif (
                isinstance(item, Mapping)
                and isinstance(item.get("kind"), str)
                and bool(item.get("kind").strip())
            ):
                raw_id = item.get("id")
                if isinstance(raw_id, str) and raw_id:
                    display_id = raw_id
                else:
                    inline_unnamed_count += 1
                    display_id = f"__entry_inline_{inline_unnamed_count}"
                synth_id = f"__entry_inline_slot_{idx}"
                id_restore[synth_id] = display_id
                inline_copy = copy.deepcopy(dict(item))
                inline_copy["id"] = synth_id
                synthetic_sources.append(inline_copy)
                synthetic_ids.append(synth_id)
            else:
                synth_id = f"__entry_invalid_elem_{idx}"
                raw_id = item.get("id") if isinstance(item, Mapping) else None
                display_id = (
                    raw_id
                    if isinstance(raw_id, str) and raw_id.strip()
                    else f"__invalid_source_{idx + 1}"
                )
                id_restore[synth_id] = display_id
                synthetic_ids.append(synth_id)
                invalid_reasons[synth_id] = "invalid-entry-source"

    entry_ver = provenance.verify_document(
        {
            "project": doc.get("project", ""),
            "doc_id": doc.get("doc_id", ""),
            "sources": synthetic_sources,
        },
        resolved_docs,
        resolved_repo,
        source_ids=synthetic_ids,
        cache=cache,
    )
    for rec in entry_ver["sources"]:
        synth_key = str(rec.get("id") or "")
        if synth_key in invalid_reasons:
            ver_info = rec.get("verification")
            if isinstance(ver_info, dict):
                ver_info["reason"] = invalid_reasons[synth_key]
        rec["id"] = id_restore.get(synth_key, rec.get("id"))
    for w in entry_ver["warnings"]:
        w["source_id"] = id_restore.get(w["source_id"], w["source_id"])
    return entry_ver


def _resolve_expand_version_fingerprint(meta_dict: Mapping[str, Any]) -> str:
    """Return full input manifest fingerprint when available, else legacy chunk fingerprint."""
    manifest_fp = meta_dict.get("input_manifest_fingerprint")
    if isinstance(manifest_fp, str) and manifest_fp.strip():
        return manifest_fp.strip()
    return str(meta_dict.get("fingerprint", ""))


def _build_index_info(
    meta_dict: Mapping[str, Any],
    docs: Sequence[Mapping[str, Any]] = (),
    *,
    include_manifest: bool = False,
) -> dict[str, Any]:
    raw_projects = meta_dict.get("projects")
    if isinstance(raw_projects, list):
        projects = sorted(str(p) for p in raw_projects)
    else:
        projects = sorted(
            {str(d.get("project", "")) for d in docs if d.get("project")}
        )
    raw_sv = meta_dict.get("schema_version")
    schema_version = (
        int(raw_sv)
        if isinstance(raw_sv, int) and not isinstance(raw_sv, bool)
        else SCHEMA_VERSION
    )
    info: dict[str, Any] = {
        "fingerprint": str(meta_dict.get("fingerprint", "")),
        "schema_version": schema_version,
        "projects": projects,
    }
    if include_manifest:
        info["input_manifest_fingerprint"] = meta_dict.get("input_manifest_fingerprint")
    return info


def _list_documents(
    backend: StorageBackend,
    *,
    project: str | None,
    doc_id: str | None,
    label: str,
) -> list[dict[str, Any]]:
    unwrapped = _unwrap_backend(backend)
    filter_project = project if isinstance(project, str) and project else None
    filter_doc_id = doc_id if isinstance(doc_id, str) and doc_id else None

    if isinstance(unwrapped, SqliteFtsStorage):
        where_clauses: list[str] = []
        params: list[Any] = []
        if filter_project is not None:
            where_clauses.append("project = ?")
            params.append(filter_project)
        if filter_doc_id is not None:
            where_clauses.append("doc_id = ?")
            params.append(filter_doc_id)
        where_sql = f"WHERE {' AND '.join(where_clauses)} " if where_clauses else ""
        sql = (
            "SELECT project, doc_id, path, title, document_type, status, owner, "
            "sources_json, supersedes_json, fm_json "
            f"FROM docs {where_sql}"
            "ORDER BY project ASC, doc_id ASC"
        )
        try:
            rows = unwrapped.conn.execute(sql, params).fetchall()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE, f"index document query failed: {label}"
            ) from exc
        return [
            {
                "project": row["project"],
                "doc_id": row["doc_id"],
                "path": row["path"],
                "title": row["title"],
                "document_type": row["document_type"],
                "status": row["status"],
                "owner": row["owner"],
                "sources": json.loads(row["sources_json"]),
                "supersedes": json.loads(row["supersedes_json"]),
                "fm": json.loads(row["fm_json"]),
            }
            for row in rows
        ]

    if isinstance(unwrapped, InMemoryBackend):
        docs: list[dict[str, Any]] = []
        for (proj_key, doc_key) in sorted(unwrapped._docs.keys()):
            if filter_project is not None and proj_key != filter_project:
                continue
            if filter_doc_id is not None and doc_key != filter_doc_id:
                continue
            docs.append(copy.deepcopy(unwrapped._docs[(proj_key, doc_key)]))
        return docs

    if filter_project is not None and filter_doc_id is not None:
        doc = backend.get_document(filter_project, filter_doc_id)
        return [doc] if isinstance(doc, dict) else []

    raise RagError(
        ERR_INDEX_UNAVAILABLE, f"backend does not support document enumeration: {label}"
    )


def _list_fenced_entries(
    backend: StorageBackend,
    *,
    project: str,
    doc_id: str,
    label: str,
) -> list[tuple[str, int, dict[str, Any]]]:
    unwrapped = _unwrap_backend(backend)
    if isinstance(unwrapped, SqliteFtsStorage):
        try:
            rows = unwrapped.conn.execute(
                "SELECT chunk_id, ord, attrs_json FROM chunk_meta "
                "WHERE project = ? AND doc_id = ? AND kind = ? "
                "ORDER BY ord ASC",
                (project, doc_id, CHUNK_KIND_FENCED_ENTRY),
            ).fetchall()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE, f"index fenced-entry query failed: {label}"
            ) from exc
        entries: list[tuple[str, int, dict[str, Any]]] = []
        for row in rows:
            attrs = json.loads(row["attrs_json"])
            entries.append(
                (
                    str(row["chunk_id"]),
                    int(row["ord"]),
                    dict(attrs) if isinstance(attrs, Mapping) else {},
                )
            )
        return entries

    if isinstance(unwrapped, InMemoryBackend):
        chunks = [
            ic.chunk
            for ic in unwrapped._chunks
            if ic.project == project
            and ic.chunk.doc_id == doc_id
            and ic.chunk.kind == CHUNK_KIND_FENCED_ENTRY
        ]
        chunks.sort(key=lambda c: c.ord)
        return [
            (
                str(c.chunk_id),
                int(c.ord),
                copy.deepcopy(dict(c.attrs)) if isinstance(c.attrs, Mapping) else {},
            )
            for c in chunks
        ]

    return []


def _validate_query_options(
    *,
    text: str,
    filters: dict[str, Any] | None,
    compact: bool,
    doc_id: str | None,
    chunk_id: str | None,
    chunk_ids: Sequence[str] | None,
    entry_id: str | None,
    mode: str | None,
    preview_chars: int,
    expected_fingerprint: str | None,
) -> tuple[list[str] | None, bool]:
    if not isinstance(compact, bool):
        raise RagError(ERR_USAGE_ERROR, "compact must be a boolean")
    if mode is not None:
        if not isinstance(mode, str) or mode not in ("preview", "expand"):
            raise RagError(ERR_USAGE_ERROR, "mode must be 'preview' or 'expand'")
    if isinstance(preview_chars, bool) or not isinstance(preview_chars, int) or preview_chars < 1:
        raise RagError(ERR_USAGE_ERROR, "preview_chars must be a positive integer")
    if mode == "preview" and compact:
        raise RagError(
            ERR_USAGE_ERROR, "compact format cannot be combined with preview mode"
        )

    for opt_name, opt_val in (
        ("doc_id", doc_id),
        ("chunk_id", chunk_id),
        ("entry_id", entry_id),
    ):
        if opt_val is not None:
            if not isinstance(opt_val, str) or not opt_val.strip():
                raise RagError(ERR_USAGE_ERROR, f"{opt_name} must be a non-empty string")

    normalized_chunk_ids: list[str] | None = None
    if chunk_ids is not None:
        if isinstance(chunk_ids, (str, bytes)) or not isinstance(chunk_ids, Sequence):
            raise RagError(
                ERR_USAGE_ERROR, "chunk_ids must be a sequence of non-empty strings"
            )
        dedup: list[str] = []
        seen: set[str] = set()
        for item in chunk_ids:
            if not isinstance(item, str) or not item.strip():
                raise RagError(
                    ERR_USAGE_ERROR, "chunk_ids elements must be non-empty strings"
                )
            if item not in seen:
                seen.add(item)
                dedup.append(item)
        if not dedup:
            raise RagError(ERR_USAGE_ERROR, "chunk_ids must not be empty")
        normalized_chunk_ids = dedup

    if chunk_id is not None and normalized_chunk_ids is not None:
        raise RagError(ERR_USAGE_ERROR, "chunk_id and chunk_ids cannot be combined")

    has_exact_id = any(
        v is not None for v in (doc_id, chunk_id, normalized_chunk_ids, entry_id)
    )
    if expected_fingerprint is not None and mode != "expand":
        raise RagError(
            ERR_USAGE_ERROR, "expected_fingerprint is only valid with mode='expand'"
        )
    if mode == "expand":
        if not isinstance(expected_fingerprint, str) or not expected_fingerprint.strip():
            raise RagError(
                ERR_USAGE_ERROR,
                "expected_fingerprint is required when mode='expand'",
            )
        if not has_exact_id:
            raise RagError(
                ERR_USAGE_ERROR,
                "exact ID (doc_id, chunk_id, chunk_ids, or entry_id) is required when mode='expand'",
            )
        if isinstance(text, str) and text.strip():
            raise RagError(
                ERR_USAGE_ERROR, "text cannot be combined with mode='expand'"
            )
    if has_exact_id and isinstance(text, str) and text.strip():
        raise RagError(
            ERR_USAGE_ERROR, "text cannot be combined with exact ID lookup"
        )

    if has_exact_id or mode == "expand":
        proj = filters.get("project") if isinstance(filters, Mapping) else None
        if not isinstance(proj, str) or not proj.strip():
            raise RagError(
                ERR_USAGE_ERROR,
                "project filter is required for exact ID lookup or expand",
            )

    return normalized_chunk_ids, has_exact_id


def _format_preview_hit(
    hit: Mapping[str, Any],
    *,
    preview_chars: int,
    source_count: int,
    hit_warnings: list[dict[str, str]],
) -> dict[str, Any]:
    full_snippet = str(hit.get("snippet") or "")
    is_truncated = len(full_snippet) > preview_chars
    if is_truncated:
        if preview_chars > 3:
            preview_text = full_snippet[: preview_chars - 3] + "..."
        else:
            preview_text = full_snippet[:preview_chars]
    else:
        preview_text = full_snippet

    return {
        "rank": hit["rank"],
        "project": hit["project"],
        "doc_id": hit["doc_id"],
        "chunk_id": hit["chunk_id"],
        "title": hit["title"],
        "path": hit["path"],
        "document_type": hit["document_type"],
        "status": hit["status"],
        "presentation": hit["presentation"],
        "supersedes": hit["supersedes"],
        "superseded_by": hit["superseded_by"],
        "verification_state": hit["verification_state"],
        "citable": False,
        "preview": preview_text,
        "truncated": is_truncated,
        "snippet_chars": len(full_snippet),
        "source_count": source_count,
        "warnings": hit_warnings,
    }


def query(
    db_path: str | StorageBackend | None,
    text: str = "",
    filters: dict[str, Any] | None = None,
    limit: int = 10,
    docs_path: str | None = None,
    repo_path: str | None = None,
    read_only: bool = True,
    embedder: EmbeddingProvider | None = None,
    backend: StorageBackend | None = None,
    *,
    compact: bool = False,
    doc_id: str | None = None,
    chunk_id: str | None = None,
    chunk_ids: Sequence[str] | None = None,
    entry_id: str | None = None,
    mode: str | None = None,
    preview_chars: int = 160,
    expected_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Query an index database or backend and enrich every hit with provenance checks."""
    normalized_chunk_ids, has_exact_id = _validate_query_options(
        text=text,
        filters=filters,
        compact=compact,
        doc_id=doc_id,
        chunk_id=chunk_id,
        chunk_ids=chunk_ids,
        entry_id=entry_id,
        mode=mode,
        preview_chars=preview_chars,
        expected_fingerprint=expected_fingerprint,
    )

    active_backend, owns_backend, label = _open_backend(
        db_path, read_only=read_only, backend=backend
    )
    try:
        git_cache = sourceverify.GitSnapshotCache()
        if isinstance(limit, bool) or not isinstance(limit, int):
            raise RagError(ERR_USAGE_ERROR, "limit must be an integer")
        meta_dict = _validate_backend_meta(active_backend, active_backend.meta(), label)
        if mode == "expand":
            actual_fp = _resolve_expand_version_fingerprint(meta_dict)
            if actual_fp != expected_fingerprint:
                raise RagError(
                    ERR_INDEX_UNAVAILABLE,
                    f"index fingerprint mismatch: expected {expected_fingerprint}, got {actual_fp}",
                )

        raw_profiles_meta = meta_dict.get("profiles_meta")
        profiles_meta: Mapping[str, Any] = (
            raw_profiles_meta if isinstance(raw_profiles_meta, Mapping) else {}
        )

        capture_backend = _CaptureRawHitsBackend(active_backend)
        if has_exact_id:
            result = retriever.retrieve_by_ids(
                capture_backend,
                query_text=("" if text is None else str(text)),
                filters=filters,
                limit=limit,
                doc_id=doc_id,
                chunk_id=chunk_id,
                chunk_ids=normalized_chunk_ids,
                entry_id=entry_id,
                bypass_inactive_filter=True,
            )
        else:
            result = retriever.retrieve(
                capture_backend,
                text,
                filters=filters,
                limit=limit,
                embedder=embedder,
            )

        path_cache: dict[str, tuple[str | None, str | None]] = {}
        doc_cache: dict[tuple[str, str], dict[str, Any] | None] = {}
        warnings_raw: list[dict[str, str]] = []
        preview_hits: list[dict[str, Any]] = []

        for hit in result.get("hits", ()):
            project = str(hit.get("project") or "")
            doc_id_val = str(hit.get("doc_id") or "")
            chunk_id_val = str(hit.get("chunk_id") or "")

            resolved_docs, resolved_repo = _resolve_paths_for_project(
                project, profiles_meta, docs_path, repo_path, path_cache
            )

            doc_key = (project, doc_id_val)
            if doc_key not in doc_cache:
                fetched = active_backend.get_document(project, doc_id_val)
                doc_cache[doc_key] = fetched if isinstance(fetched, dict) else None
            stored_doc = doc_cache[doc_key]

            chunk_info = capture_backend.captured.get(chunk_id_val)
            source_ids: list[str] | None = None
            doc_for_verify: Mapping[str, Any]

            if chunk_info is not None:
                chunk_kind, chunk_attrs = chunk_info
                base_doc = (
                    stored_doc
                    if stored_doc is not None
                    else {
                        "project": project,
                        "doc_id": doc_id_val,
                        "sources": hit.get("sources") or [],
                    }
                )
                if (
                    chunk_kind == CHUNK_KIND_FENCED_ENTRY
                    and isinstance(chunk_attrs, Mapping)
                    and "sources" in chunk_attrs
                    and isinstance(chunk_attrs.get("sources"), (list, tuple))
                ):
                    doc_for_verify, source_ids = _prepare_entry_verification_target(
                        base_doc, chunk_attrs["sources"]
                    )
                else:
                    doc_for_verify = base_doc
            else:
                doc_for_verify = (
                    stored_doc
                    if stored_doc is not None
                    else {
                        "project": project,
                        "doc_id": doc_id_val,
                        "sources": hit.get("sources") or [],
                    }
                )

            ver = provenance.verify_document(
                doc_for_verify,
                resolved_docs,
                resolved_repo,
                source_ids=source_ids,
                cache=git_cache,
            )
            hit["path"] = str(
                provenance._sanitize_rel_path(
                    hit.get("path", ""), resolved_docs, resolved_repo
                )
                or ""
            )
            hit["sources"] = ver["sources"]
            hit["verification_state"] = ver["verification_state"]
            warnings_raw.extend(ver["warnings"])

            if mode == "preview":
                hit_warnings = _dedupe_sort_warnings(ver["warnings"])
                preview_hits.append(
                    _format_preview_hit(
                        hit,
                        preview_chars=preview_chars,
                        source_count=len(ver["sources"]),
                        hit_warnings=hit_warnings,
                    )
                )

        if mode == "preview":
            result["mode"] = "preview"
            result["citable"] = False
            result["index"]["input_manifest_fingerprint"] = meta_dict.get(
                "input_manifest_fingerprint"
            )
            result["expand_fingerprint"] = _resolve_expand_version_fingerprint(
                meta_dict
            )
            result["hits"] = preview_hits
        elif mode == "expand":
            result["mode"] = "expand"

        result["warnings"] = _dedupe_sort_warnings(warnings_raw)
        if compact:
            return compact_mod.compact_query_result(result)
        return result
    finally:
        git_cache.clear()
        if owns_backend:
            active_backend.close()


def verify(
    db_path: str | StorageBackend | None,
    doc_id: str | None = None,
    project: str | None = None,
    docs_path: str | None = None,
    repo_path: str | None = None,
    read_only: bool = True,
    backend: StorageBackend | None = None,
    *,
    include_citation_eligibility: bool = False,
) -> dict[str, Any]:
    """Verify declared provenance sources across indexed documents (read-only)."""
    active_backend, owns_backend, label = _open_backend(
        db_path, read_only=read_only, backend=backend
    )
    try:
        git_cache = sourceverify.GitSnapshotCache()
        meta_dict = _validate_backend_meta(active_backend, active_backend.meta(), label)
        raw_profiles_meta = meta_dict.get("profiles_meta")
        profiles_meta: Mapping[str, Any] = (
            raw_profiles_meta if isinstance(raw_profiles_meta, Mapping) else {}
        )

        supersede_indexes: dict[str, dict[str, Any]] = {}
        if include_citation_eligibility:
            docs_snap, entries_snap, _ = retriever._load_corpus_snapshot(
                _unwrap_backend(active_backend)
            )
            if docs_snap or entries_snap:
                docs_by_project: dict[str, list[Mapping[str, Any]]] = {}
                for (snap_project, _snap_doc_id), snap_doc in docs_snap.items():
                    docs_by_project.setdefault(snap_project, []).append(snap_doc)
                all_projects = set(docs_by_project.keys()) | set(
                    entries_snap.keys()
                )
                for sup_project in sorted(all_projects):
                    approved_st, draft_st, _inactive_sts = retriever._project_policy(
                        profiles_meta, sup_project
                    )
                    supersede_indexes[sup_project] = contracts.build_supersede_index(
                        docs_by_project.get(sup_project, ()),
                        entries_snap.get(sup_project, ()),
                        approved_status=approved_st,
                        inherit_entry_doc_status=False,
                        draft_status=draft_st,
                    )
            else:
                restored = retriever._restore_supersede_indexes(
                    meta_dict.get("supersede_index")
                )
                if restored is not None:
                    supersede_indexes = restored

        docs = _list_documents(
            active_backend,
            project=project,
            doc_id=doc_id,
            label=label,
        )
        index_info = _build_index_info(meta_dict, docs)

        path_cache: dict[str, tuple[str | None, str | None]] = {}
        documents_out: list[dict[str, Any]] = []
        warnings_raw: list[dict[str, str]] = []

        for doc in docs:
            doc_project = str(doc.get("project") or "")
            doc_doc_id = str(doc.get("doc_id") or "")
            resolved_docs, resolved_repo = _resolve_paths_for_project(
                doc_project, profiles_meta, docs_path, repo_path, path_cache
            )
            ver = provenance.verify_document(
                doc, resolved_docs, resolved_repo, cache=git_cache
            )
            doc_record: dict[str, Any] = {
                "project": doc_project,
                "doc_id": doc_doc_id,
                "path": str(
                    provenance._sanitize_rel_path(
                        doc.get("path", ""), resolved_docs, resolved_repo
                    )
                    or ""
                ),
                "title": str(doc.get("title") or ""),
                "document_type": str(doc.get("document_type") or ""),
                "status": str(doc.get("status") or ""),
                "sources": ver["sources"],
                "verification_state": ver["verification_state"],
            }
            warnings_raw.extend(ver["warnings"])

            if include_citation_eligibility:
                approved_status, draft_status, inactive_statuses = (
                    retriever._project_policy(profiles_meta, doc_project)
                )
                proj_sup_idx = supersede_indexes.get(doc_project, {})
                doc_status = str(doc.get("status") or "")
                raw_supersedes = doc.get("supersedes")
                doc_supersedes: Sequence[str] = (
                    raw_supersedes if isinstance(raw_supersedes, (list, tuple)) else ()
                )
                doc_eff_status, _doc_sups, doc_sby = contracts.resolve_chunk_supersede(
                    proj_sup_idx,
                    project=doc_project,
                    doc_id=doc_doc_id,
                    doc_status=doc_status,
                    doc_supersedes=doc_supersedes,
                )
                doc_elig = contracts.evaluate_citation_eligibility(
                    exists=True,
                    status=doc_eff_status,
                    approved_status=approved_status,
                    inactive_statuses=inactive_statuses,
                    superseded_by=doc_sby,
                    verification_state=ver["verification_state"],
                )

                entries_out: list[dict[str, Any]] = []
                for chunk_id, ord_val, attrs in _list_fenced_entries(
                    active_backend,
                    project=doc_project,
                    doc_id=doc_doc_id,
                    label=label,
                ):
                    entry_id = str(attrs.get("id") or attrs.get("entry_id") or "")
                    raw_entry_status = attrs.get("status")
                    base_entry_status = (
                        raw_entry_status
                        if isinstance(raw_entry_status, str) and raw_entry_status
                        else draft_status
                    )
                    effective_attrs = dict(attrs)
                    effective_attrs["status"] = base_entry_status
                    if entry_id and not isinstance(effective_attrs.get("id"), str):
                        effective_attrs["id"] = entry_id

                    entry_eff_status, _entry_sups, entry_sby = (
                        contracts.resolve_chunk_supersede(
                            proj_sup_idx,
                            project=doc_project,
                            doc_id=doc_doc_id,
                            doc_status=doc_status,
                            doc_supersedes=doc_supersedes,
                            chunk_kind=CHUNK_KIND_FENCED_ENTRY,
                            chunk_attrs=effective_attrs,
                        )
                    )
                    if "sources" in attrs:
                        entry_ver = _verify_entry_sources(
                            doc,
                            attrs["sources"],
                            resolved_docs,
                            resolved_repo,
                            cache=git_cache,
                        )
                    else:
                        entry_ver = copy.deepcopy(ver)

                    entry_elig = contracts.evaluate_citation_eligibility(
                        exists=True,
                        status=entry_eff_status,
                        approved_status=approved_status,
                        inactive_statuses=inactive_statuses,
                        superseded_by=entry_sby,
                        verification_state=entry_ver["verification_state"],
                    )
                    entries_out.append(
                        {
                            "entry_id": entry_id,
                            "chunk_id": chunk_id,
                            "ord": ord_val,
                            "status": entry_eff_status,
                            "superseded_by": entry_sby,
                            "sources": entry_ver["sources"],
                            "verification_state": entry_ver["verification_state"],
                            "citation_eligibility": entry_elig,
                        }
                    )
                    warnings_raw.extend(entry_ver["warnings"])

                doc_record["superseded_by"] = doc_sby
                doc_record["citation_eligibility"] = doc_elig
                doc_record["entries"] = entries_out

            documents_out.append(doc_record)

        warnings = _dedupe_sort_warnings(warnings_raw)
        has_violation = any(
            w["code"] in (STATE_SOURCE_HASH_MISMATCH, STATE_LINES_OUT_OF_RANGE)
            for w in warnings
        )
        result: dict[str, Any] = {
            "index": index_info,
            "documents": documents_out,
            "warnings": warnings,
            "ok": len(warnings) == 0,
            "has_violation": has_violation,
        }
        if include_citation_eligibility and isinstance(doc_id, str) and doc_id:
            req_project = project if isinstance(project, str) and project else None
            if not documents_out:
                req_elig = contracts.evaluate_citation_eligibility(exists=False)
                req_proj_val = req_project
            elif len(documents_out) == 1:
                req_elig = copy.deepcopy(documents_out[0]["citation_eligibility"])
                req_proj_val = documents_out[0]["project"]
            else:
                eligs = [d["citation_eligibility"] for d in documents_out]
                req_elig = {
                    "exists": True,
                    "approved": all(bool(e["approved"]) for e in eligs),
                    "effective": all(bool(e["effective"]) for e in eligs),
                    "source_verified": all(bool(e["source_verified"]) for e in eligs),
                    "citable": all(bool(e["citable"]) for e in eligs),
                    "reasons": sorted({r for e in eligs for r in e["reasons"]}),
                }
                req_proj_val = req_project
            result["requested"] = {
                "doc_id": doc_id,
                "project": req_proj_val,
                "citation_eligibility": req_elig,
            }
        return result
    finally:
        git_cache.clear()
        if owns_backend:
            active_backend.close()


def check_stale(
    db_path: str | StorageBackend | None,
    corpora: Sequence[tuple[dict[str, Any] | str, str]],
    *,
    read_only: bool = True,
    backend: StorageBackend | None = None,
) -> dict[str, Any]:
    """Check whether an existing index is stale relative to `corpora` (read-only)."""
    active_backend, owns_backend, label = _open_backend(
        db_path, read_only=read_only, backend=backend
    )
    try:
        meta_dict = _validate_backend_meta(active_backend, active_backend.meta(), label)
        staleness = indexer.check_index_staleness(meta_dict, corpora)
        return {
            "index": _build_index_info(meta_dict, include_manifest=True),
            "stale": staleness["stale"],
            "reasons": staleness["reasons"],
            "stored_input_manifest_fingerprint": staleness[
                "stored_input_manifest_fingerprint"
            ],
            "current_input_manifest_fingerprint": staleness[
                "current_input_manifest_fingerprint"
            ],
        }
    finally:
        if owns_backend:
            active_backend.close()
