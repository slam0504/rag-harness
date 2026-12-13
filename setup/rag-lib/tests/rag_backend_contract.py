"""Shared StorageBackend contract test mixin (stdlib only, Python 3.9+)."""

from __future__ import annotations

from typing import Any

from ragcore.contracts import (
    CHUNK_KIND_FENCED_ENTRY,
    CHUNK_KIND_SECTION,
    SCHEMA_VERSION,
    Chunk,
    Document,
    RawHit,
    StorageBackend,
    make_chunk_id,
    raw_hit_sort_key,
)
from ragcore.storage_sqlite import ENGINE_MARKER
from ragcore.tokenize import tokenize


def build_contract_corpus() -> tuple[list[Document], list[Chunk], dict[str, Any]]:
    """Build deterministic multi-project documents, chunks, and metadata for contract tests."""
    docs = [
        Document(
            project="beta",
            doc_id="b-01",
            path="docs/beta-01.md",
            title="Beta Tiebreaker",
            document_type="guide",
            status="approved",
            owner="ops",
            sources=[{"id": "S1", "kind": "owner_statement", "ref": "ops"}],
            supersedes=[],
            fm={"doc_id": "b-01", "status": "approved"},
        ),
        Document(
            project="acme",
            doc_id="a-02",
            path="docs/acme-02.md",
            title="Acme Draft Notes",
            document_type="decision",
            status="draft",
            owner="fin",
            sources=[],
            supersedes=[],
            fm={"doc_id": "a-02", "status": "draft"},
        ),
        Document(
            project="acme",
            doc_id="a-01",
            path="docs/acme-01.md",
            title="Acme Claim Rules",
            document_type="policy",
            status="approved",
            owner="fin",
            sources=[],
            supersedes=["a-00"],
            fm={"doc_id": "a-01", "status": "approved"},
        ),
        Document(
            project="acme",
            doc_id="a-00",
            path="docs/acme-00.md",
            title="Acme Legacy Rules",
            document_type="policy",
            status="superseded",
            owner="fin",
            sources=[],
            supersedes=[],
            fm={"doc_id": "a-00", "status": "superseded"},
        ),
    ]

    chunks = [
        # Tie-breaker chunks: identical body so scores tie across project/doc_id/ord.
        Chunk(
            chunk_id=make_chunk_id("beta", "b-01", 0),
            doc_id="b-01",
            ord=0,
            kind=CHUNK_KIND_SECTION,
            heading="",
            text="tiebreak alpha",
            attrs={},
        ),
        Chunk(
            chunk_id=make_chunk_id("acme", "a-02", 1),
            doc_id="a-02",
            ord=1,
            kind=CHUNK_KIND_SECTION,
            heading="",
            text="tiebreak alpha",
            attrs={},
        ),
        Chunk(
            chunk_id=make_chunk_id("acme", "a-02", 0),
            doc_id="a-02",
            ord=0,
            kind=CHUNK_KIND_SECTION,
            heading="",
            text="tiebreak alpha",
            attrs={},
        ),
        # High-frequency chunk for score ordering.
        Chunk(
            chunk_id=make_chunk_id("acme", "a-01", 0),
            doc_id="a-01",
            ord=0,
            kind=CHUNK_KIND_SECTION,
            heading="歸檔規定",
            text="申請歸檔應檢附單據與核准記錄，覆蓋舊版歸檔流程。",
            attrs={},
        ),
        Chunk(
            chunk_id=make_chunk_id("acme", "a-01", 1),
            doc_id="a-01",
            ord=1,
            kind=CHUNK_KIND_SECTION,
            heading="",
            text="tiebreak alpha",
            attrs={},
        ),
        # Contains only single chars "請" and not "款" to verify 2-char CJK precision.
        Chunk(
            chunk_id=make_chunk_id("acme", "a-00", 0),
            doc_id="a-00",
            ord=0,
            kind=CHUNK_KIND_SECTION,
            heading="舊版",
            text="請問承辦人員。",
            attrs={},
        ),
        # Fenced-entry with entry-level status overriding doc status.
        Chunk(
            chunk_id=make_chunk_id("acme", "a-02", 2),
            doc_id="a-02",
            ord=2,
            kind=CHUNK_KIND_FENCED_ENTRY,
            heading="Entry R1",
            text="覆蓋測試條目與核銷標準。",
            attrs={"id": "acme-R001", "status": "approved"},
        ),
        # Higher term frequency chunk for "signal".
        Chunk(
            chunk_id=make_chunk_id("beta", "b-01", 1),
            doc_id="b-01",
            ord=1,
            kind=CHUNK_KIND_SECTION,
            heading="",
            text="signal signal signal",
            attrs={},
        ),
        Chunk(
            chunk_id=make_chunk_id("acme", "a-01", 2),
            doc_id="a-01",
            ord=2,
            kind=CHUNK_KIND_SECTION,
            heading="",
            text="signal",
            attrs={},
        ),
    ]

    meta = {
        "profile": "contract-test",
        "fingerprint": "abc123",
        "projects": ["acme", "beta"],
    }
    return docs, chunks, meta


class StorageBackendContractMixin:
    """Contract assertions that every StorageBackend implementation must satisfy."""

    def make_backend(self) -> StorageBackend:
        raise NotImplementedError

    def _populated_backend(self) -> StorageBackend:
        backend = self.make_backend()
        docs, chunks, meta = build_contract_corpus()
        backend.rebuild(chunks, docs, meta)
        return backend

    def test_filter_project_status_document_type_single_and_combined(self) -> None:
        backend = self._populated_backend()
        try:
            tokens = tokenize("tiebreak alpha")
            all_hits = backend.search(tokens, {}, limit=20)
            self.assertEqual(
                [(h.project, h.doc_id, h.ord) for h in all_hits],
                [
                    ("acme", "a-01", 1),
                    ("acme", "a-02", 0),
                    ("acme", "a-02", 1),
                    ("beta", "b-01", 0),
                ],
            )

            proj_hits = backend.search(tokens, {"project": "beta"}, limit=20)
            self.assertEqual([(h.project, h.doc_id) for h in proj_hits], [("beta", "b-01")])

            status_hits = backend.search(tokens, {"status": "draft"}, limit=20)
            self.assertEqual(
                [(h.project, h.doc_id, h.ord) for h in status_hits],
                [("acme", "a-02", 0), ("acme", "a-02", 1)],
            )

            dtype_hits = backend.search(tokens, {"document_type": "policy"}, limit=20)
            self.assertEqual(
                [(h.project, h.doc_id, h.ord) for h in dtype_hits],
                [("acme", "a-01", 1)],
            )

            combined = backend.search(
                tokens,
                {"project": "acme", "status": "approved", "document_type": "policy"},
                limit=20,
            )
            self.assertEqual(
                [(h.project, h.doc_id, h.ord) for h in combined],
                [("acme", "a-01", 1)],
            )

            excluded = backend.search(
                tokens,
                {"exclude_statuses": ["draft", "superseded"]},
                limit=20,
            )
            self.assertEqual(
                [(h.project, h.doc_id, h.ord) for h in excluded],
                [("acme", "a-01", 1), ("beta", "b-01", 0)],
            )

            # Fenced entry attrs.status="approved" overrides parent doc status="draft".
            entry_hits = backend.search(
                tokenize("覆蓋"),
                {"project": "acme", "status": "approved"},
                limit=20,
            )
            self.assertEqual(
                {h.chunk_id for h in entry_hits},
                {"acme:a-01#0", "acme:a-02#2"},
            )
            self.assertEqual(entry_hits, sorted(entry_hits, key=raw_hit_sort_key))
        finally:
            backend.close()

    def test_sort_key_order_deterministic(self) -> None:
        backend = self._populated_backend()
        try:
            # Score ordering: beta:b-01#1 has 3x "signal" vs acme:a-01#2 has 1x.
            scored = backend.search(["signal"], {}, limit=10)
            self.assertEqual(
                [(h.project, h.doc_id, h.ord) for h in scored],
                [("beta", "b-01", 1), ("acme", "a-01", 2)],
            )
            self.assertEqual(scored, sorted(scored, key=raw_hit_sort_key))

            # Equal score tie-break: (-score, project, doc_id, ord).
            tied = backend.search(tokenize("tiebreak alpha"), {}, limit=10)
            self.assertEqual(tied, sorted(tied, key=raw_hit_sort_key))
            self.assertEqual(
                [h.chunk_id for h in tied],
                ["acme:a-01#1", "acme:a-02#0", "acme:a-02#1", "beta:b-01#0"],
            )

            limited = backend.search(tokenize("tiebreak alpha"), {}, limit=2)
            self.assertEqual(
                [h.chunk_id for h in limited],
                ["acme:a-01#1", "acme:a-02#0"],
            )
        finally:
            backend.close()

    def test_empty_query_and_no_hits_return_empty_list(self) -> None:
        backend = self._populated_backend()
        try:
            self.assertEqual(backend.search([], {}, limit=10), [])
            self.assertEqual(backend.search(["", "   "], {}, limit=10), [])
            self.assertEqual(backend.search(["alpha"], {}, limit=0), [])
            self.assertEqual(backend.search(["alpha"], {}, limit=-5), [])
            self.assertEqual(backend.search(["nonexistent_xyz"], {}, limit=10), [])
        finally:
            backend.close()

    def test_special_characters_query_no_exception(self) -> None:
        backend = self._populated_backend()
        try:
            special_tokens = ["NEAR", "AND", "OR", "NOT", "*", '"', "(", ")", ":"]
            for tok in special_tokens:
                res = backend.search([tok], {}, limit=10)
                self.assertIsInstance(res, list)
                for item in res:
                    self.assertIsInstance(item, RawHit)

            combined = backend.search(special_tokens, {}, limit=10)
            self.assertIsInstance(combined, list)

            tokenized_special = tokenize('歸檔 "NEAR" AND (foo:bar*)')
            res_cjk = backend.search(tokenized_special, {}, limit=10)
            self.assertIsInstance(res_cjk, list)
        finally:
            backend.close()

    def test_two_char_traditional_chinese_hits_accurately(self) -> None:
        backend = self._populated_backend()
        try:
            hits_claim = backend.search(tokenize("歸檔"), {}, limit=10)
            self.assertEqual([h.chunk_id for h in hits_claim], ["acme:a-01#0"])

            hits_override = backend.search(tokenize("覆蓋"), {}, limit=10)
            self.assertEqual(
                {h.chunk_id for h in hits_override},
                {"acme:a-01#0", "acme:a-02#2"},
            )
            self.assertEqual(hits_override, sorted(hits_override, key=raw_hit_sort_key))
        finally:
            backend.close()

    def test_rebuild_idempotent_results(self) -> None:
        backend = self.make_backend()
        try:
            docs, chunks, meta = build_contract_corpus()
            backend.rebuild(chunks, docs, meta)
            first_hits = backend.search(tokenize("tiebreak alpha"), {}, limit=10)
            first_cjk = backend.search(tokenize("覆蓋"), {}, limit=10)
            first_meta = backend.meta()
            first_doc = backend.get_document("acme", "a-01")

            backend.rebuild(list(reversed(chunks)), list(reversed(docs)), meta)
            second_hits = backend.search(tokenize("tiebreak alpha"), {}, limit=10)
            second_cjk = backend.search(tokenize("覆蓋"), {}, limit=10)
            second_meta = backend.meta()
            second_doc = backend.get_document("acme", "a-01")

            self.assertEqual(first_hits, second_hits)
            self.assertEqual(first_cjk, second_cjk)
            self.assertEqual(first_meta, second_meta)
            self.assertEqual(first_doc, second_doc)
        finally:
            backend.close()

    def test_get_document_and_meta(self) -> None:
        backend = self._populated_backend()
        try:
            doc = backend.get_document("beta", "b-01")
            self.assertIsNotNone(doc)
            assert doc is not None
            self.assertEqual(doc["project"], "beta")
            self.assertEqual(doc["doc_id"], "b-01")
            self.assertEqual(doc["document_type"], "guide")
            self.assertEqual(doc["sources"], [{"id": "S1", "kind": "owner_statement", "ref": "ops"}])
            self.assertIsNone(backend.get_document("beta", "missing"))
            self.assertIsNone(backend.get_document("missing", "b-01"))

            meta = backend.meta()
            self.assertEqual(ENGINE_MARKER, "rag-harness")
            self.assertEqual(meta["engine"], ENGINE_MARKER)
            self.assertEqual(meta["schema_version"], SCHEMA_VERSION)
            self.assertEqual(meta["profile"], "contract-test")
            self.assertEqual(meta["projects"], ["acme", "beta"])
        finally:
            backend.close()

    def test_underscore_token_boundary_preserved(self) -> None:
        backend = self.make_backend()
        try:
            docs = [
                Document(
                    project="acme",
                    doc_id="0",
                    path="docs/0.md",
                    title="Doc 0",
                    document_type="guide",
                    status="approved",
                    owner="ops",
                ),
                Document(
                    project="acme",
                    doc_id="1",
                    path="docs/1.md",
                    title="Doc 1",
                    document_type="guide",
                    status="approved",
                    owner="ops",
                ),
            ]
            chunks = [
                Chunk(
                    chunk_id=make_chunk_id("acme", "0", 0),
                    doc_id="0",
                    ord=0,
                    kind=CHUNK_KIND_SECTION,
                    heading="",
                    text="foo_bar",
                    attrs={},
                ),
                Chunk(
                    chunk_id=make_chunk_id("acme", "1", 0),
                    doc_id="1",
                    ord=0,
                    kind=CHUNK_KIND_SECTION,
                    heading="",
                    text="foo bar",
                    attrs={},
                ),
            ]
            backend.rebuild(chunks, docs, {"profile": "underscore-test"})

            hits_underscore = backend.search(tokenize("foo_bar"), {}, limit=10)
            self.assertEqual([h.doc_id for h in hits_underscore], ["0"])

            hits_foo = backend.search(tokenize("foo"), {}, limit=10)
            self.assertEqual([h.doc_id for h in hits_foo], ["1"])

            hits_space = backend.search(tokenize("foo bar"), {}, limit=10)
            self.assertEqual([h.doc_id for h in hits_space], ["1"])
        finally:
            backend.close()
