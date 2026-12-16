"""Deterministic retrieval with dual-layer supersede resolution and status filtering."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import json
import sqlite3
from typing import Any

from ragcore.contracts import (
    CHUNK_KIND_FENCED_ENTRY,
    ERR_INDEX_UNAVAILABLE,
    ERR_USAGE_ERROR,
    PRESENTATION_SUPERSEDED,
    RESULT_HITS,
    RESULT_NO_HITS,
    SCHEMA_VERSION,
    EmbeddingProvider,
    RagError,
    RawHit,
    StorageBackend,
    build_supersede_index,
    raw_hit_sort_key,
    resolve_chunk_supersede,
    resolve_presentation,
)
from ragcore.storage_memory import InMemoryBackend
from ragcore.storage_sqlite import SqliteFtsStorage
from ragcore.tokenize import extract_cjk_phrases, tokenize

_DEFAULT_INACTIVE_STATUSES: tuple[str, ...] = (
    "superseded",
    "deprecated",
    "historical",
)


def _normalize_filters(filters: Mapping[str, Any] | None) -> dict[str, Any]:
    flt = filters or {}
    project = flt.get("project")
    status = flt.get("status")
    document_type = flt.get("document_type")
    return {
        "project": project if isinstance(project, str) and project else None,
        "status": status if isinstance(status, str) and status else None,
        "document_type": (
            document_type if isinstance(document_type, str) and document_type else None
        ),
        "include_inactive": bool(flt.get("include_inactive", False)),
    }


def _project_policy(
    profiles_meta: Mapping[str, Any], project: str
) -> tuple[str, str, tuple[str, ...]]:
    pmeta = profiles_meta.get(project)
    if not isinstance(pmeta, Mapping):
        return "approved", "draft", _DEFAULT_INACTIVE_STATUSES

    approved = pmeta.get("approved_status")
    approved_status = approved if isinstance(approved, str) and approved else "approved"

    draft = pmeta.get("draft_status")
    draft_status = draft if isinstance(draft, str) and draft else "draft"

    raw_inactive = pmeta.get("inactive_statuses")
    if isinstance(raw_inactive, (list, tuple, set)):
        inactive_statuses = tuple(
            item for item in raw_inactive if isinstance(item, str) and item
        )
    else:
        inactive_statuses = _DEFAULT_INACTIVE_STATUSES

    return approved_status, draft_status, inactive_statuses


def _entry_record_from_attrs(
    project: str, doc_id: str, attrs: Mapping[str, Any]
) -> dict[str, Any] | None:
    entry_id = attrs.get("id") or attrs.get("entry_id")
    if not isinstance(entry_id, str) or not entry_id:
        return None
    return {
        "project": project,
        "doc_id": doc_id,
        "id": entry_id,
        "status": attrs.get("status"),
        "superseded_by": attrs.get("superseded_by"),
    }


def _load_corpus_snapshot(
    backend: StorageBackend,
) -> tuple[
    dict[tuple[str, str], dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    int | None,
]:
    if isinstance(backend, SqliteFtsStorage):
        conn = backend.conn
        try:
            doc_rows = conn.execute(
                """
                SELECT project, doc_id, path, title, document_type, status, owner,
                       sources_json, supersedes_json, fm_json
                FROM docs
                ORDER BY project ASC, doc_id ASC
                """
            ).fetchall()
            entry_rows = conn.execute(
                """
                SELECT project, doc_id, attrs_json
                FROM chunk_meta
                WHERE kind = ?
                ORDER BY project ASC, doc_id ASC, ord ASC
                """,
                (CHUNK_KIND_FENCED_ENTRY,),
            ).fetchall()
            count_row = conn.execute("SELECT COUNT(*) FROM chunk_meta").fetchone()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE, "index database query failed"
            ) from exc

        docs_by_key: dict[tuple[str, str], dict[str, Any]] = {}
        for row in doc_rows:
            docs_by_key[(row["project"], row["doc_id"])] = {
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

        entries_by_project: dict[str, list[dict[str, Any]]] = {}
        for row in entry_rows:
            attrs = json.loads(row["attrs_json"])
            if isinstance(attrs, Mapping):
                rec = _entry_record_from_attrs(row["project"], row["doc_id"], attrs)
                if rec is not None:
                    entries_by_project.setdefault(row["project"], []).append(rec)

        total_chunks = int(count_row[0]) if count_row is not None else 0
        return docs_by_key, entries_by_project, total_chunks

    if isinstance(backend, InMemoryBackend):
        docs_by_key = {
            key: copy.deepcopy(doc) for key, doc in backend._docs.items()
        }
        entries_by_project = {}
        for item in backend._chunks:
            if item.chunk.kind == CHUNK_KIND_FENCED_ENTRY:
                rec = _entry_record_from_attrs(
                    item.project, item.chunk.doc_id, item.chunk.attrs
                )
                if rec is not None:
                    entries_by_project.setdefault(item.project, []).append(rec)
        return docs_by_key, entries_by_project, len(backend._chunks)

    return {}, {}, None


def _build_project_supersede_indexes(
    docs_by_key: Mapping[tuple[str, str], Mapping[str, Any]],
    entries_by_project: Mapping[str, Sequence[Mapping[str, Any]]],
    profiles_meta: Mapping[str, Any],
) -> dict[str, dict[str, Any]]:
    docs_by_project: dict[str, list[Mapping[str, Any]]] = {}
    for (project, _doc_id), doc in docs_by_key.items():
        docs_by_project.setdefault(project, []).append(doc)

    all_projects = set(docs_by_project.keys()) | set(entries_by_project.keys())
    indexes: dict[str, dict[str, Any]] = {}
    for project in sorted(all_projects):
        approved_status, _draft_status, _inactive = _project_policy(
            profiles_meta, project
        )
        indexes[project] = build_supersede_index(
            docs_by_project.get(project, ()),
            entries_by_project.get(project, ()),
            approved_status=approved_status,
        )
    return indexes


def _restore_project_supersede_map(
    project: str,
    raw_map: Any,
) -> dict[tuple[str, str], set[str]]:
    restored: dict[tuple[str, str], set[str]] = {}
    if not isinstance(raw_map, Mapping):
        return restored
    for target_id, raw_values in raw_map.items():
        if not isinstance(target_id, str) or not target_id:
            continue
        if isinstance(raw_values, (list, tuple, set)):
            vals = {item for item in raw_values if isinstance(item, str) and item}
            if vals:
                restored[(project, target_id)] = vals
    return restored


def _restore_supersede_indexes(
    raw_supersede_index: Any,
) -> dict[str, dict[str, Any]] | None:
    if isinstance(raw_supersede_index, str):
        try:
            raw_supersede_index = json.loads(raw_supersede_index)
        except ValueError:
            return None
    if not isinstance(raw_supersede_index, Mapping):
        return None

    indexes: dict[str, dict[str, Any]] = {}
    for project in sorted(raw_supersede_index.keys()):
        if not isinstance(project, str) or not project:
            continue
        proj_data = raw_supersede_index.get(project)
        if not isinstance(proj_data, Mapping):
            continue
        indexes[project] = {
            "reverse_doc_supersedes": _restore_project_supersede_map(
                project, proj_data.get("doc_superseded_by")
            ),
            "entry_direct_superseded_by": _restore_project_supersede_map(
                project, proj_data.get("entry_superseded_by")
            ),
            "entry_reverse_supersedes": _restore_project_supersede_map(
                project, proj_data.get("entry_supersedes")
            ),
        }
    return indexes


def _resolve_hit_sources(
    doc: Mapping[str, Any], raw_hit: RawHit
) -> list[dict[str, Any]]:
    doc_sources = doc.get("sources") or []
    if raw_hit.kind == CHUNK_KIND_FENCED_ENTRY and "sources" in raw_hit.attrs:
        entry_sources = raw_hit.attrs.get("sources")
        if isinstance(entry_sources, (list, tuple)):
            by_id = {
                s["id"]: s
                for s in doc_sources
                if isinstance(s, Mapping) and isinstance(s.get("id"), str)
            }
            resolved: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for item in entry_sources:
                if isinstance(item, str) and item in by_id and item not in seen_ids:
                    seen_ids.add(item)
                    resolved.append(copy.deepcopy(dict(by_id[item])))
                elif isinstance(item, Mapping):
                    resolved.append(copy.deepcopy(dict(item)))
            return resolved
    return [copy.deepcopy(dict(s)) for s in doc_sources if isinstance(s, Mapping)]


def _is_inactive(
    effective_status: str,
    superseded_by: Sequence[str],
    inactive_statuses: Sequence[str],
) -> bool:
    return (
        bool(superseded_by)
        or effective_status in inactive_statuses
        or effective_status == PRESENTATION_SUPERSEDED
    )


def _enrich_and_filter_hits(
    raw_hits: Sequence[RawHit],
    docs_by_key: dict[tuple[str, str], dict[str, Any]],
    entries_by_project: dict[str, list[dict[str, Any]]],
    supersede_indexes: dict[str, dict[str, Any]],
    profiles_meta: Mapping[str, Any],
    backend: StorageBackend,
    *,
    include_inactive: bool,
    limit: int,
    rebuild_missing_supersede: bool = True,
    document_type_filter: str | None = None,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    ordered_raw = sorted(raw_hits, key=raw_hit_sort_key)

    # Fetch hit documents via public StorageBackend API; only rebuild supersede
    # indexes from hits when falling back on backends lacking meta["supersede_index"].
    missing_projects: set[str] = set()
    known_entries: dict[str, set[tuple[str, str]]] = {}
    if rebuild_missing_supersede:
        for proj, proj_entries in entries_by_project.items():
            known_entries[proj] = {
                (str(item.get("doc_id", "")), str(item.get("id", "")))
                for item in proj_entries
            }

    for raw_hit in ordered_raw:
        key = (raw_hit.project, raw_hit.doc_id)
        if key not in docs_by_key:
            doc = backend.get_document(raw_hit.project, raw_hit.doc_id)
            if doc is None:
                raise RagError(
                    ERR_INDEX_UNAVAILABLE,
                    f"missing document record for {raw_hit.project}:{raw_hit.doc_id}",
                )
            docs_by_key[key] = doc
            if rebuild_missing_supersede:
                missing_projects.add(raw_hit.project)
        if rebuild_missing_supersede and raw_hit.kind == CHUNK_KIND_FENCED_ENTRY:
            rec = _entry_record_from_attrs(
                raw_hit.project, raw_hit.doc_id, raw_hit.attrs
            )
            if rec is not None:
                ekey = (str(rec["doc_id"]), str(rec["id"]))
                proj_known = known_entries.setdefault(raw_hit.project, set())
                if ekey not in proj_known:
                    proj_known.add(ekey)
                    entries_by_project.setdefault(raw_hit.project, []).append(rec)
                    missing_projects.add(raw_hit.project)

    if rebuild_missing_supersede and missing_projects:
        rebuilt = _build_project_supersede_indexes(
            docs_by_key, entries_by_project, profiles_meta
        )
        supersede_indexes.update(rebuilt)

    hits: list[dict[str, Any]] = []
    for raw_hit in ordered_raw:
        doc = docs_by_key[(raw_hit.project, raw_hit.doc_id)]
        if (
            document_type_filter is not None
            and str(doc.get("document_type", "")) != document_type_filter
        ):
            continue
        approved_status, draft_status, inactive_statuses = _project_policy(
            profiles_meta, raw_hit.project
        )
        s_idx = supersede_indexes.get(raw_hit.project, {})

        eff_status, supersedes, superseded_by = resolve_chunk_supersede(
            s_idx,
            project=raw_hit.project,
            doc_id=raw_hit.doc_id,
            doc_status=str(doc.get("status", "")),
            doc_supersedes=doc.get("supersedes") or (),
            chunk_kind=raw_hit.kind,
            chunk_attrs=raw_hit.attrs,
        )
        if status_filter is not None and eff_status != status_filter:
            continue
        if not include_inactive and _is_inactive(
            eff_status, superseded_by, inactive_statuses
        ):
            continue

        presentation = resolve_presentation(
            eff_status,
            superseded_by,
            approved_status=approved_status,
            draft_status=draft_status,
            inactive_statuses=inactive_statuses,
        )
        raw_score = float(raw_hit.score)
        score = 0.0 if raw_score == 0.0 else raw_score
        snippet = raw_hit.text if raw_hit.text else raw_hit.heading

        hits.append(
            {
                "rank": len(hits) + 1,
                "score": score,
                "project": raw_hit.project,
                "doc_id": raw_hit.doc_id,
                "chunk_id": raw_hit.chunk_id,
                "title": str(doc.get("title", "")),
                "path": str(doc.get("path", "")),
                "document_type": str(doc.get("document_type", "")),
                "status": eff_status,
                "presentation": presentation,
                "snippet": snippet,
                "sources": _resolve_hit_sources(doc, raw_hit),
                "supersedes": supersedes,
                "superseded_by": superseded_by,
            }
        )
        if len(hits) >= limit:
            break

    return hits


def _prepare_supersede_context(
    backend: StorageBackend,
    meta_dict: Mapping[str, Any],
    profiles_meta: Mapping[str, Any],
) -> tuple[
    dict[tuple[str, str], dict[str, Any]],
    dict[str, list[dict[str, Any]]],
    dict[str, dict[str, Any]],
    int | None,
    bool,
]:
    restored_supersede = _restore_supersede_indexes(meta_dict.get("supersede_index"))
    if restored_supersede is not None:
        return {}, {}, restored_supersede, None, False
    docs_by_key, entries_by_project, total_chunks = _load_corpus_snapshot(backend)
    supersede_indexes = _build_project_supersede_indexes(
        docs_by_key, entries_by_project, profiles_meta
    )
    return docs_by_key, entries_by_project, supersede_indexes, total_chunks, True


def _build_query_response(
    *,
    text: str,
    normalized_filters: dict[str, Any],
    limit: int,
    meta_dict: Mapping[str, Any],
    supersede_indexes: Mapping[str, Any],
    docs_by_key: Mapping[tuple[str, str], Any],
    hits: list[dict[str, Any]],
) -> dict[str, Any]:
    raw_projects = meta_dict.get("projects")
    if isinstance(raw_projects, list):
        projects = sorted(str(p) for p in raw_projects)
    else:
        projects = sorted(
            set(supersede_indexes.keys()) | {proj for proj, _doc_id in docs_by_key}
        )

    raw_schema_version = meta_dict.get("schema_version")
    schema_version = (
        int(raw_schema_version)
        if isinstance(raw_schema_version, int)
        and not isinstance(raw_schema_version, bool)
        else SCHEMA_VERSION
    )

    return {
        "query": {
            "text": text,
            "filters": normalized_filters,
            "limit": limit,
        },
        "result": RESULT_HITS if hits else RESULT_NO_HITS,
        "index": {
            "fingerprint": str(meta_dict.get("fingerprint", "")),
            "schema_version": schema_version,
            "projects": projects,
        },
        "hits": hits,
    }


def retrieve(
    backend: StorageBackend,
    query_text: str,
    filters: dict[str, Any] | None = None,
    limit: int = 10,
    embedder: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    """Search index backend, apply supersede/inactive resolution, and return contract dict."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise RagError(ERR_USAGE_ERROR, "limit must be an integer")

    text = "" if query_text is None else str(query_text)
    normalized_filters = _normalize_filters(filters)
    include_inactive = bool(normalized_filters["include_inactive"])

    meta_dict = backend.meta()
    raw_profiles_meta = meta_dict.get("profiles_meta")
    profiles_meta: Mapping[str, Any] = (
        raw_profiles_meta if isinstance(raw_profiles_meta, Mapping) else {}
    )

    (
        docs_by_key,
        entries_by_project,
        supersede_indexes,
        total_chunks,
        rebuild_missing_supersede,
    ) = _prepare_supersede_context(backend, meta_dict, profiles_meta)

    tokens = tokenize(text)
    query_vector: list[float] | None = None
    if backend.supports_vectors and embedder is not None:
        embedded = embedder.embed([text])
        query_vector = embedded[0] if embedded else None

    backend_filters: dict[str, Any] = {}
    for key in ("project", "status", "document_type"):
        val = normalized_filters[key]
        if val is not None:
            backend_filters[key] = val
    cjk_phrases = extract_cjk_phrases(text)
    if cjk_phrases:
        backend_filters["cjk_phrases"] = cjk_phrases

    hits: list[dict[str, Any]] = []
    if limit > 0:
        if total_chunks is not None:
            cand_limit = limit if include_inactive else max(limit, total_chunks)
            raw_hits = backend.search(
                tokens, backend_filters, cand_limit, query_vector=query_vector
            )
            hits = _enrich_and_filter_hits(
                raw_hits,
                docs_by_key,
                entries_by_project,
                supersede_indexes,
                profiles_meta,
                backend,
                include_inactive=include_inactive,
                limit=limit,
                rebuild_missing_supersede=rebuild_missing_supersede,
            )
        else:
            cand_limit = limit if include_inactive else max(limit * 4, 64)
            while True:
                raw_hits = backend.search(
                    tokens, backend_filters, cand_limit, query_vector=query_vector
                )
                hits = _enrich_and_filter_hits(
                    raw_hits,
                    docs_by_key,
                    entries_by_project,
                    supersede_indexes,
                    profiles_meta,
                    backend,
                    include_inactive=include_inactive,
                    limit=limit,
                    rebuild_missing_supersede=rebuild_missing_supersede,
                )
                if (
                    include_inactive
                    or len(hits) >= limit
                    or len(raw_hits) < cand_limit
                    or cand_limit >= 100000
                ):
                    break
                cand_limit = min(cand_limit * 2, 100000)

    return _build_query_response(
        text=text,
        normalized_filters=normalized_filters,
        limit=limit,
        meta_dict=meta_dict,
        supersede_indexes=supersede_indexes,
        docs_by_key=docs_by_key,
        hits=hits,
    )


def retrieve_by_ids(
    backend: StorageBackend,
    *,
    query_text: str = "",
    filters: dict[str, Any] | None = None,
    limit: int = 10,
    doc_id: str | None = None,
    chunk_id: str | None = None,
    chunk_ids: Sequence[str] | None = None,
    entry_id: str | None = None,
    bypass_inactive_filter: bool = False,
) -> dict[str, Any]:
    """Lookup chunks by exact identifiers scoped to a project without tokenization."""
    if isinstance(limit, bool) or not isinstance(limit, int):
        raise RagError(ERR_USAGE_ERROR, "limit must be an integer")
    if limit < 0:
        raise RagError(ERR_USAGE_ERROR, "limit must be non-negative")

    text = "" if query_text is None else str(query_text)
    normalized_filters = _normalize_filters(filters)
    project = normalized_filters["project"]
    if not isinstance(project, str) or not project.strip():
        raise RagError(ERR_USAGE_ERROR, "project is required for exact ID lookup")

    meta_dict = backend.meta()
    raw_profiles_meta = meta_dict.get("profiles_meta")
    profiles_meta: Mapping[str, Any] = (
        raw_profiles_meta if isinstance(raw_profiles_meta, Mapping) else {}
    )

    (
        docs_by_key,
        entries_by_project,
        supersede_indexes,
        _total_chunks,
        rebuild_missing_supersede,
    ) = _prepare_supersede_context(backend, meta_dict, profiles_meta)

    hits: list[dict[str, Any]] = []
    if limit > 0:
        raw_hits = backend.lookup_chunks(
            project,
            doc_id=doc_id,
            chunk_id=chunk_id,
            entry_id=entry_id,
            chunk_ids=chunk_ids,
        )
        include_inactive = (
            True
            if bypass_inactive_filter
            else bool(normalized_filters["include_inactive"])
        )
        hits = _enrich_and_filter_hits(
            raw_hits,
            docs_by_key,
            entries_by_project,
            supersede_indexes,
            profiles_meta,
            backend,
            include_inactive=include_inactive,
            limit=limit,
            rebuild_missing_supersede=rebuild_missing_supersede,
            document_type_filter=normalized_filters["document_type"],
            status_filter=normalized_filters["status"],
        )

    return _build_query_response(
        text=text,
        normalized_filters=normalized_filters,
        limit=limit,
        meta_dict=meta_dict,
        supersede_indexes=supersede_indexes,
        docs_by_key=docs_by_key,
        hits=hits,
    )
