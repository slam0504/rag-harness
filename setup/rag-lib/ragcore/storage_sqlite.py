"""SQLite FTS5 storage backend implementation (pure stdlib, Python 3.9+)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import json
import os
import sqlite3
from typing import Any
import unicodedata
import urllib.parse

from ragcore.contracts import (
    ERR_FTS5_UNAVAILABLE,
    ERR_INDEX_UNAVAILABLE,
    SCHEMA_VERSION,
    Chunk,
    Document,
    RagError,
    RawHit,
    StorageBackend,
    raw_hit_sort_key,
)
from ragcore.tokenize import (
    cjk_phrases_from_tokens,
    compute_cjk_phrase_boost,
    compute_cjk_saturated_tf,
    indexed_text,
    is_cjk_char,
    to_match_expression,
    tokenize,
)

ENGINE_MARKER: str = "rag-harness"

_EFFECTIVE_STATUS_SQL: str = (
    "CASE WHEN cm.kind = 'fenced-entry' "
    "AND json_extract(cm.attrs_json, '$.status') IS NOT NULL "
    "AND json_extract(cm.attrs_json, '$.status') != '' "
    "THEN json_extract(cm.attrs_json, '$.status') "
    "ELSE d.status END"
)


def _safe_label(path_str: str) -> str:
    """Return a path-safe label with all directory and drive components stripped."""
    trimmed = (path_str or "").rstrip("/\\")
    if not trimmed:
        return "<index>"
    base = trimmed.replace("\\", "/").rsplit("/", 1)[-1]
    if len(base) >= 2 and base[1] == ":" and base[0].isalpha():
        base = base[2:]
    return base or "<index>"


def _probe_fts5() -> None:
    """Verify SQLite FTS5 extension is usable in this Python runtime."""
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(content)")
    except sqlite3.Error as exc:
        raise RagError(
            ERR_FTS5_UNAVAILABLE,
            "SQLite FTS5 extension is unavailable",
        ) from exc
    finally:
        probe.close()


def _extract_chunk_project(chunk: Chunk, docs_by_doc_id: Mapping[str, list[str]]) -> str:
    """Determine owning project for a chunk from `<project>:<doc_id>#<ord>` or docs map."""
    if ":" in chunk.chunk_id:
        project_part, _sep, _rest = chunk.chunk_id.partition(":")
        if project_part:
            return project_part
    candidates = docs_by_doc_id.get(chunk.doc_id, [])
    if len(candidates) == 1:
        return candidates[0]
    raise ValueError(f"cannot determine project for chunk {chunk.chunk_id!r}")


def _searchable_chunk_text(chunk: Chunk) -> str:
    if chunk.heading:
        return f"{chunk.heading}\n{chunk.text}"
    return chunk.text


def _dump_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


def _normalize_exclude_statuses(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, str):
        return [raw] if raw else []
    if isinstance(raw, (list, tuple, set, frozenset)):
        return sorted({item for item in raw if isinstance(item, str) and item})
    return []


class SqliteFtsStorage(StorageBackend):
    """SQLite FTS5 lexical search storage backend."""

    supports_vectors: bool = False

    def __init__(self, db_path: str, read_only: bool = False) -> None:
        self._db_path: str = db_path
        self._read_only: bool = bool(read_only)
        self._conn: sqlite3.Connection | None = None

        _probe_fts5()

        if self._read_only:
            if not db_path or db_path == ":memory:" or not os.path.isfile(db_path):
                raise RagError(
                    ERR_INDEX_UNAVAILABLE,
                    f"index database unavailable: {_safe_label(db_path)}",
                )
            abs_path = os.path.abspath(db_path)
            uri = "file:" + urllib.parse.quote(abs_path, safe="/") + "?mode=ro"
            try:
                conn = sqlite3.connect(uri, uri=True)
            except sqlite3.Error as exc:
                raise RagError(
                    ERR_INDEX_UNAVAILABLE,
                    f"failed to open index database: {_safe_label(db_path)}",
                ) from exc
            conn.row_factory = sqlite3.Row
            self._conn = conn
        else:
            if db_path != ":memory:":
                parent = os.path.dirname(os.path.abspath(db_path))
                if parent:
                    os.makedirs(parent, exist_ok=True)
            try:
                conn = sqlite3.connect(db_path)
            except sqlite3.Error as exc:
                raise RagError(
                    ERR_INDEX_UNAVAILABLE,
                    f"failed to open index database: {_safe_label(db_path)}",
                ) from exc
            conn.row_factory = sqlite3.Row
            self._conn = conn
            self._init_schema()

    @property
    def conn(self) -> sqlite3.Connection:
        """Return active SQLite connection."""
        return self._require_conn()

    def _require_conn(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RagError(
                ERR_INDEX_UNAVAILABLE,
                f"index database connection closed: {_safe_label(self._db_path)}",
            )
        return self._conn

    def _init_schema(self) -> None:
        conn = self._require_conn()
        with conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS docs (
                    project TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    path TEXT NOT NULL,
                    title TEXT NOT NULL,
                    document_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    owner TEXT NOT NULL,
                    sources_json TEXT NOT NULL,
                    supersedes_json TEXT NOT NULL,
                    fm_json TEXT NOT NULL,
                    PRIMARY KEY (project, doc_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS chunk_meta (
                    chunk_id TEXT PRIMARY KEY,
                    project TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    ord INTEGER NOT NULL,
                    kind TEXT NOT NULL,
                    heading TEXT NOT NULL,
                    text TEXT NOT NULL,
                    attrs_json TEXT NOT NULL
                )
                """
            )
            try:
                conn.execute(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(
                        chunk_id UNINDEXED,
                        tokens_text,
                        tokenize="unicode61 tokenchars '_'"
                    )
                    """
                )
            except sqlite3.Error as exc:
                raise RagError(
                    ERR_FTS5_UNAVAILABLE,
                    "SQLite FTS5 virtual table creation failed",
                ) from exc

    def rebuild(
        self,
        chunks: Sequence[Chunk],
        docs: Sequence[Document],
        meta: dict[str, Any],
        vectors: list[list[float]] | None = None,
    ) -> None:
        """Atomically replace all stored metadata, documents, and FTS5 chunks."""
        del vectors  # Lexical backend ignores vectors.
        conn = self._require_conn()

        sorted_docs = sorted(docs, key=lambda d: (d.project, d.doc_id))
        docs_by_doc_id: dict[str, list[str]] = {}
        for doc in sorted_docs:
            docs_by_doc_id.setdefault(doc.doc_id, []).append(doc.project)

        chunk_entries: list[tuple[str, Chunk]] = []
        for chunk in chunks:
            project = _extract_chunk_project(chunk, docs_by_doc_id)
            chunk_entries.append((project, chunk))
        chunk_entries.sort(key=lambda pair: (pair[0], pair[1].doc_id, pair[1].ord))

        persisted_meta = dict(meta)
        persisted_meta["engine"] = ENGINE_MARKER
        persisted_meta.setdefault("schema_version", SCHEMA_VERSION)

        meta_rows = [
            (str(key), _dump_json(persisted_meta[key]))
            for key in sorted(persisted_meta)
        ]
        doc_rows = [
            (
                doc.project,
                doc.doc_id,
                doc.path,
                doc.title,
                doc.document_type,
                doc.status,
                doc.owner,
                _dump_json(doc.sources),
                _dump_json(doc.supersedes),
                _dump_json(doc.fm),
            )
            for doc in sorted_docs
        ]
        chunk_meta_rows = [
            (
                chunk.chunk_id,
                project,
                chunk.doc_id,
                chunk.ord,
                chunk.kind,
                chunk.heading,
                chunk.text,
                _dump_json(chunk.attrs),
            )
            for project, chunk in chunk_entries
        ]
        fts_rows = [
            (chunk.chunk_id, indexed_text(_searchable_chunk_text(chunk)))
            for _project, chunk in chunk_entries
        ]

        with conn:
            conn.execute("DELETE FROM chunks")
            conn.execute("DELETE FROM chunk_meta")
            conn.execute("DELETE FROM docs")
            conn.execute("DELETE FROM meta")
            conn.executemany(
                "INSERT INTO meta(key, value) VALUES (?, ?)",
                meta_rows,
            )
            conn.executemany(
                """
                INSERT INTO docs(
                    project, doc_id, path, title, document_type, status, owner,
                    sources_json, supersedes_json, fm_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                doc_rows,
            )
            conn.executemany(
                """
                INSERT INTO chunk_meta(
                    chunk_id, project, doc_id, ord, kind, heading, text, attrs_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                chunk_meta_rows,
            )
            conn.executemany(
                "INSERT INTO chunks(chunk_id, tokens_text) VALUES (?, ?)",
                fts_rows,
            )

    def search(
        self,
        tokens: Sequence[str],
        filters: dict[str, Any],
        limit: int,
        query_vector: list[float] | None = None,
    ) -> list[RawHit]:
        """Search indexed chunks via FTS5 BM25 and SQL metadata filters."""
        del query_vector  # Lexical backend ignores query vectors.
        if limit <= 0 or not tokens:
            return []
        match_expr = to_match_expression(tokens)
        if not match_expr:
            return []

        conn = self._require_conn()
        where_clauses = ["chunks MATCH ?"]
        params: list[Any] = [match_expr]

        flt = filters or {}
        project = flt.get("project")
        if isinstance(project, str) and project:
            where_clauses.append("d.project = ?")
            params.append(project)

        status = flt.get("status")
        if isinstance(status, str) and status:
            where_clauses.append(f"{_EFFECTIVE_STATUS_SQL} = ?")
            params.append(status)

        document_type = flt.get("document_type")
        if isinstance(document_type, str) and document_type:
            where_clauses.append("d.document_type = ?")
            params.append(document_type)

        exclude_statuses = _normalize_exclude_statuses(flt.get("exclude_statuses"))
        if exclude_statuses:
            placeholders = ", ".join("?" for _ in exclude_statuses)
            where_clauses.append(f"{_EFFECTIVE_STATUS_SQL} NOT IN ({placeholders})")
            params.extend(exclude_statuses)

        clean_tokens = [
            tok.lower()
            for tok in tokens
            if isinstance(tok, str) and tok and tok.strip()
        ]
        cjk_tokens = list(
            dict.fromkeys(
                unicodedata.normalize("NFKC", tok).lower()
                for tok in clean_tokens
                if is_cjk_char(tok)
            )
        )
        raw_phrases = flt.get("cjk_phrases")
        if isinstance(raw_phrases, (list, tuple)):
            phrases = [p for p in raw_phrases if isinstance(p, str) and p]
        else:
            phrases = cjk_phrases_from_tokens(clean_tokens)
        needs_cjk_boost = (len(cjk_tokens) >= 2) or bool(phrases)

        limit_clause = ""
        if not needs_cjk_boost:
            params.append(int(limit))
            limit_clause = " LIMIT ?"

        sql = (
            "SELECT "
            "-bm25(chunks) AS score, "
            "cm.project, cm.doc_id, cm.ord, cm.chunk_id, "
            "cm.kind, cm.heading, cm.text, cm.attrs_json "
            "FROM chunks "
            "JOIN chunk_meta AS cm ON cm.chunk_id = chunks.chunk_id "
            "JOIN docs AS d ON d.project = cm.project AND d.doc_id = cm.doc_id "
            f"WHERE {' AND '.join(where_clauses)} "
            "ORDER BY score DESC, cm.project ASC, cm.doc_id ASC, cm.ord ASC"
            f"{limit_clause}"
        )

        try:
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE,
                f"index search failed: {_safe_label(self._db_path)}",
            ) from exc

        hits: list[RawHit] = []
        for row in rows:
            if needs_cjk_boost:
                heading = row["heading"]
                body_text = row["text"]
                searchable_text = f"{heading}\n{body_text}" if heading else body_text
                score = compute_cjk_phrase_boost(
                    searchable_text, phrases, cjk_tokens
                ) + compute_cjk_saturated_tf(
                    Counter(tokenize(searchable_text)), clean_tokens
                )
            else:
                raw_score = float(row["score"])
                score = 0.0 if raw_score == 0.0 else raw_score
            if score == 0.0:
                score = 0.0
            hits.append(
                RawHit(
                    score=score,
                    project=row["project"],
                    doc_id=row["doc_id"],
                    ord=int(row["ord"]),
                    chunk_id=row["chunk_id"],
                    kind=row["kind"],
                    heading=row["heading"],
                    text=row["text"],
                    attrs=json.loads(row["attrs_json"]),
                )
            )
        hits.sort(key=raw_hit_sort_key)
        return hits[: int(limit)]

    def lookup_chunks(
        self,
        project: str,
        *,
        doc_id: str | None = None,
        chunk_id: str | None = None,
        entry_id: str | None = None,
        chunk_ids: Sequence[str] | None = None,
    ) -> list[RawHit]:
        """Lookup indexed chunks by exact identifiers scoped to `project` without tokenization."""
        if not isinstance(project, str) or not project:
            return []
        if chunk_ids is not None and len(chunk_ids) == 0:
            return []

        conn = self._require_conn()
        where_clauses = ["cm.project = ?"]
        params: list[Any] = [project]

        if doc_id is not None:
            where_clauses.append("cm.doc_id = ?")
            params.append(doc_id)
        if chunk_id is not None:
            where_clauses.append("cm.chunk_id = ?")
            params.append(chunk_id)
        if chunk_ids is not None:
            dedup_ids = list(dict.fromkeys(str(cid) for cid in chunk_ids))
            if not dedup_ids:
                return []
            placeholders = ", ".join("?" for _ in dedup_ids)
            where_clauses.append(f"cm.chunk_id IN ({placeholders})")
            params.extend(dedup_ids)
        if entry_id is not None:
            where_clauses.append("cm.kind = 'fenced-entry'")

        sql = (
            "SELECT "
            "cm.project, cm.doc_id, cm.ord, cm.chunk_id, "
            "cm.kind, cm.heading, cm.text, cm.attrs_json "
            "FROM chunk_meta AS cm "
            "JOIN docs AS d ON d.project = cm.project AND d.doc_id = cm.doc_id "
            f"WHERE {' AND '.join(where_clauses)} "
            "ORDER BY cm.project ASC, cm.doc_id ASC, cm.ord ASC"
        )
        try:
            rows = conn.execute(sql, params).fetchall()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE,
                f"index lookup failed: {_safe_label(self._db_path)}",
            ) from exc

        hits: list[RawHit] = []
        for row in rows:
            attrs = json.loads(row["attrs_json"])
            if entry_id is not None:
                if not isinstance(attrs, Mapping):
                    continue
                if (attrs.get("id") or attrs.get("entry_id")) != entry_id:
                    continue
            hits.append(
                RawHit(
                    score=1.0,
                    project=row["project"],
                    doc_id=row["doc_id"],
                    ord=int(row["ord"]),
                    chunk_id=row["chunk_id"],
                    kind=row["kind"],
                    heading=row["heading"],
                    text=row["text"],
                    attrs=attrs if isinstance(attrs, dict) else {},
                )
            )
        hits.sort(key=raw_hit_sort_key)
        return hits

    def get_document(self, project: str, doc_id: str) -> dict[str, Any] | None:
        """Fetch stored document metadata dict for `(project, doc_id)`, or None."""
        conn = self._require_conn()
        try:
            row = conn.execute(
                """
                SELECT project, doc_id, path, title, document_type, status, owner,
                       sources_json, supersedes_json, fm_json
                FROM docs
                WHERE project = ? AND doc_id = ?
                """,
                (project, doc_id),
            ).fetchone()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE,
                f"index document lookup failed: {_safe_label(self._db_path)}",
            ) from exc
        if row is None:
            return None
        return {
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

    def meta(self) -> dict[str, Any]:
        """Return persisted index metadata dictionary."""
        conn = self._require_conn()
        try:
            rows = conn.execute("SELECT key, value FROM meta ORDER BY key ASC").fetchall()
        except sqlite3.DatabaseError as exc:
            raise RagError(
                ERR_INDEX_UNAVAILABLE,
                f"index metadata unavailable: {_safe_label(self._db_path)}",
            ) from exc
        result: dict[str, Any] = {}
        for row in rows:
            raw_val = row["value"]
            try:
                result[row["key"]] = json.loads(raw_val)
            except ValueError:
                result[row["key"]] = raw_val
        return result

    def close(self) -> None:
        """Close the SQLite connection if open."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None
