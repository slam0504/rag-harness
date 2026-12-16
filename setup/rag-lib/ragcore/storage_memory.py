"""In-memory lexical and vector storage backend (pure stdlib, Python 3.9+)."""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
import copy
from dataclasses import dataclass
import math
from typing import Any
import unicodedata

from ragcore.contracts import (
    SCHEMA_VERSION,
    Chunk,
    Document,
    RawHit,
    StorageBackend,
    raw_hit_sort_key,
)
from ragcore.tokenize import (
    cjk_phrases_from_tokens,
    compute_cjk_phrase_boost,
    compute_cjk_saturated_tf,
    is_cjk_char,
    tokenize,
)

ENGINE_MARKER: str = "rag-harness"


@dataclass(frozen=True)
class _IndexedChunk:
    project: str
    chunk: Chunk
    tf: Counter[str]
    vector: list[float] | None


def _extract_chunk_project(chunk: Chunk, docs_by_doc_id: Mapping[str, list[str]]) -> str:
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


def _cosine_similarity(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def _normalize_exclude_statuses(raw: Any) -> set[str]:
    if not raw:
        return set()
    if isinstance(raw, str):
        return {raw} if raw else set()
    if isinstance(raw, (list, tuple, set, frozenset)):
        return {item for item in raw if isinstance(item, str) and item}
    return set()


def _effective_status(doc: Mapping[str, Any], chunk: Chunk) -> str:
    if chunk.kind == "fenced-entry":
        raw_status = chunk.attrs.get("status")
        if isinstance(raw_status, str) and raw_status:
            return raw_status
    return str(doc.get("status", ""))


class InMemoryBackend(StorageBackend):
    """In-memory storage backend supporting term-frequency and cosine vector scoring."""

    supports_vectors: bool = True

    def __init__(self) -> None:
        self._docs: dict[tuple[str, str], dict[str, Any]] = {}
        self._chunks: list[_IndexedChunk] = []
        self._meta: dict[str, Any] = {}

    def rebuild(
        self,
        chunks: Sequence[Chunk],
        docs: Sequence[Document],
        meta: dict[str, Any],
        vectors: list[list[float]] | None = None,
    ) -> None:
        """Replace stored documents, chunks, optional vectors, and metadata."""
        if vectors is not None and len(vectors) != len(chunks):
            raise ValueError(
                f"vectors length ({len(vectors)}) must match chunks length ({len(chunks)})"
            )

        sorted_docs = sorted(docs, key=lambda d: (d.project, d.doc_id))
        new_docs: dict[tuple[str, str], dict[str, Any]] = {}
        docs_by_doc_id: dict[str, list[str]] = {}
        for doc in sorted_docs:
            docs_by_doc_id.setdefault(doc.doc_id, []).append(doc.project)
            new_docs[(doc.project, doc.doc_id)] = {
                "project": doc.project,
                "doc_id": doc.doc_id,
                "path": doc.path,
                "title": doc.title,
                "document_type": doc.document_type,
                "status": doc.status,
                "owner": doc.owner,
                "sources": copy.deepcopy(doc.sources),
                "supersedes": copy.deepcopy(doc.supersedes),
                "fm": copy.deepcopy(doc.fm),
            }

        indexed: list[_IndexedChunk] = []
        for idx, chunk in enumerate(chunks):
            project = _extract_chunk_project(chunk, docs_by_doc_id)
            vec = list(vectors[idx]) if vectors is not None else None
            tokens = tokenize(_searchable_chunk_text(chunk))
            indexed.append(
                _IndexedChunk(
                    project=project,
                    chunk=chunk,
                    tf=Counter(tokens),
                    vector=vec,
                )
            )
        indexed.sort(key=lambda item: (item.project, item.chunk.doc_id, item.chunk.ord))

        persisted_meta = copy.deepcopy(dict(meta))
        persisted_meta["engine"] = ENGINE_MARKER
        persisted_meta.setdefault("schema_version", SCHEMA_VERSION)

        self._docs = new_docs
        self._chunks = indexed
        self._meta = persisted_meta

    def search(
        self,
        tokens: Sequence[str],
        filters: dict[str, Any],
        limit: int,
        query_vector: list[float] | None = None,
    ) -> list[RawHit]:
        """Search chunks by term frequency (implicit AND) and optional cosine similarity."""
        if limit <= 0:
            return []

        clean_tokens = [
            tok.lower()
            for tok in tokens
            if isinstance(tok, str) and tok and tok.strip()
        ]
        if not clean_tokens and not query_vector:
            return []

        flt = filters or {}
        filter_project = flt.get("project")
        filter_status = flt.get("status")
        filter_doc_type = flt.get("document_type")
        exclude_statuses = _normalize_exclude_statuses(flt.get("exclude_statuses"))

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

        hits: list[RawHit] = []
        for item in self._chunks:
            doc = self._docs.get((item.project, item.chunk.doc_id))
            if doc is None:
                continue

            if isinstance(filter_project, str) and filter_project:
                if doc["project"] != filter_project:
                    continue
            if isinstance(filter_doc_type, str) and filter_doc_type:
                if doc["document_type"] != filter_doc_type:
                    continue

            eff_status = _effective_status(doc, item.chunk)
            if isinstance(filter_status, str) and filter_status:
                if eff_status != filter_status:
                    continue
            if exclude_statuses and eff_status in exclude_statuses:
                continue

            if clean_tokens:
                if not all(tok in item.tf for tok in clean_tokens):
                    continue
                cos = (
                    _cosine_similarity(query_vector, item.vector)
                    if query_vector and item.vector is not None
                    else 0.0
                )
                if needs_cjk_boost:
                    lexical_score = compute_cjk_phrase_boost(
                        _searchable_chunk_text(item.chunk), phrases, cjk_tokens
                    ) + compute_cjk_saturated_tf(item.tf, clean_tokens)
                else:
                    lexical_score = float(sum(item.tf[tok] for tok in clean_tokens))
                score = lexical_score + cos
            else:
                if not query_vector or item.vector is None:
                    continue
                score = _cosine_similarity(query_vector, item.vector)
                if score <= 0.0:
                    continue

            score = 0.0 if score == 0.0 else float(score)
            hits.append(
                RawHit(
                    score=score,
                    project=item.project,
                    doc_id=item.chunk.doc_id,
                    ord=item.chunk.ord,
                    chunk_id=item.chunk.chunk_id,
                    kind=item.chunk.kind,
                    heading=item.chunk.heading,
                    text=item.chunk.text,
                    attrs=copy.deepcopy(item.chunk.attrs),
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
        chunk_id_set: set[str] | None = None
        if chunk_ids is not None:
            chunk_id_set = {str(cid) for cid in chunk_ids}
            if not chunk_id_set:
                return []

        hits: list[RawHit] = []
        for item in self._chunks:
            if item.project != project:
                continue
            if (item.project, item.chunk.doc_id) not in self._docs:
                continue
            if doc_id is not None and item.chunk.doc_id != doc_id:
                continue
            if chunk_id is not None and item.chunk.chunk_id != chunk_id:
                continue
            if chunk_id_set is not None and item.chunk.chunk_id not in chunk_id_set:
                continue
            if entry_id is not None:
                if item.chunk.kind != "fenced-entry":
                    continue
                if (item.chunk.attrs.get("id") or item.chunk.attrs.get("entry_id")) != entry_id:
                    continue
            hits.append(
                RawHit(
                    score=1.0,
                    project=item.project,
                    doc_id=item.chunk.doc_id,
                    ord=item.chunk.ord,
                    chunk_id=item.chunk.chunk_id,
                    kind=item.chunk.kind,
                    heading=item.chunk.heading,
                    text=item.chunk.text,
                    attrs=copy.deepcopy(item.chunk.attrs),
                )
            )
        hits.sort(key=raw_hit_sort_key)
        return hits

    def get_document(self, project: str, doc_id: str) -> dict[str, Any] | None:
        """Fetch stored document record dict for `(project, doc_id)`, or None."""
        doc = self._docs.get((project, doc_id))
        return copy.deepcopy(doc) if doc is not None else None

    def meta(self) -> dict[str, Any]:
        """Return persisted index metadata dictionary."""
        return copy.deepcopy(self._meta)

    def close(self) -> None:
        """No-op resource cleanup for in-memory backend."""
        return None
