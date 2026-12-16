"""Shared query and provenance verification service facade for CLI and MCP (stdlib only)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import json
import os
import sqlite3
from typing import Any

from ragcore import indexer, provenance, retriever, sourceverify
from ragcore.contracts import (
    CHUNK_KIND_FENCED_ENTRY,
    ERR_INDEX_UNAVAILABLE,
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


def query(
    db_path: str | StorageBackend | None,
    text: str,
    filters: dict[str, Any] | None = None,
    limit: int = 10,
    docs_path: str | None = None,
    repo_path: str | None = None,
    read_only: bool = True,
    embedder: EmbeddingProvider | None = None,
    backend: StorageBackend | None = None,
) -> dict[str, Any]:
    """Query an index database or backend and enrich every hit with provenance checks."""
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

        capture_backend = _CaptureRawHitsBackend(active_backend)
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

        for hit in result.get("hits", ()):
            project = str(hit.get("project") or "")
            doc_id = str(hit.get("doc_id") or "")
            chunk_id = str(hit.get("chunk_id") or "")

            resolved_docs, resolved_repo = _resolve_paths_for_project(
                project, profiles_meta, docs_path, repo_path, path_cache
            )

            doc_key = (project, doc_id)
            if doc_key not in doc_cache:
                fetched = active_backend.get_document(project, doc_id)
                doc_cache[doc_key] = fetched if isinstance(fetched, dict) else None
            stored_doc = doc_cache[doc_key]

            chunk_info = capture_backend.captured.get(chunk_id)
            source_ids: list[str] | None = None
            doc_for_verify: Mapping[str, Any]

            if chunk_info is not None:
                chunk_kind, chunk_attrs = chunk_info
                base_doc = (
                    stored_doc
                    if stored_doc is not None
                    else {
                        "project": project,
                        "doc_id": doc_id,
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
                        "doc_id": doc_id,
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

        result["warnings"] = _dedupe_sort_warnings(warnings_raw)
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
            documents_out.append(
                {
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
            )
            warnings_raw.extend(ver["warnings"])

        warnings = _dedupe_sort_warnings(warnings_raw)
        has_violation = any(
            w["code"] in (STATE_SOURCE_HASH_MISMATCH, STATE_LINES_OUT_OF_RANGE)
            for w in warnings
        )
        return {
            "index": index_info,
            "documents": documents_out,
            "warnings": warnings,
            "ok": len(warnings) == 0,
            "has_violation": has_violation,
        }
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
