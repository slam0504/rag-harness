"""Unit and contract tests for M4 tokenize, embedding, and storage backends."""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import sqlite3
import sys
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

RAG_LIB_DIR = os.path.join(_rag_testutil.add_libs_to_path(), "setup", "rag-lib")

import rag_backend_contract  # noqa: E402
from ragcore import storage_sqlite  # noqa: E402
from ragcore.contracts import (  # noqa: E402
    ERR_FTS5_UNAVAILABLE,
    ERR_INDEX_UNAVAILABLE,
    EXIT_UNAVAILABLE,
    Chunk,
    Document,
    RagError,
    make_chunk_id,
)
from ragcore.embedding import MockEmbeddingProvider, NullEmbeddingProvider  # noqa: E402
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.storage_sqlite import SqliteFtsStorage  # noqa: E402
from ragcore.tokenize import indexed_text, to_match_expression, tokenize  # noqa: E402


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


class TestSqliteFtsStorageContract(
    rag_backend_contract.StorageBackendContractMixin,
    unittest.TestCase,
):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("storage-sqlite-contract"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.db_path = os.path.join(self.work_dir, "index.sqlite")

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def make_backend(self) -> SqliteFtsStorage:
        return SqliteFtsStorage(self.db_path)


class TestInMemoryBackendContract(
    rag_backend_contract.StorageBackendContractMixin,
    unittest.TestCase,
):
    def make_backend(self) -> InMemoryBackend:
        return InMemoryBackend()


class TestTokenize(unittest.TestCase):
    def test_nfkc_lowercase_cjk_and_ascii(self) -> None:
        self.assertEqual(tokenize(""), [])
        self.assertEqual(
            tokenize("ＭＯＤ０１_Test 歸檔覆蓋"),
            ["mod01_test", "歸", "檔", "覆", "蓋"],
        )
        # CJK Extension A and Extension B characters split one char per token.
        self.assertEqual(tokenize("\u3400\U00020000abc"), ["\u3400", "\U00020000", "abc"])

    def test_indexed_text_and_match_expression(self) -> None:
        self.assertEqual(indexed_text("歸檔 MOD01"), "歸 檔 mod01")
        self.assertEqual(to_match_expression([]), "")
        self.assertEqual(to_match_expression(["", "   "]), "")
        self.assertEqual(
            to_match_expression(["NEAR", "AND", "OR", "NOT", "*", '"', "(", ")", ":"]),
            '"NEAR" "AND" "OR" "NOT" "*" """" "(" ")" ":"',
        )
        self.assertEqual(to_match_expression(['a"b']), '"a""b"')


class TestEmbeddingProviders(unittest.TestCase):
    def test_mock_embedding_determinism_and_normalization(self) -> None:
        p1 = MockEmbeddingProvider(dim=16)
        p2 = MockEmbeddingProvider(dim=16)
        self.assertEqual(p1.name, "mock-hash-v1")
        self.assertEqual(p1.dim, 16)

        v1 = p1.embed(["歸檔 覆蓋 mod01", "", "   ", "..."])
        v2 = p2.embed(["歸檔 覆蓋 mod01", "", "   ", "..."])
        self.assertEqual(v1, v2)
        self.assertEqual(len(v1), 4)
        self.assertEqual(len(v1[0]), 16)
        norm = math.sqrt(sum(x * x for x in v1[0]))
        self.assertAlmostEqual(norm, 1.0, places=6)
        self.assertEqual(v1[1], [0.0] * 16)
        self.assertEqual(v1[2], [0.0] * 16)
        self.assertEqual(v1[3], [0.0] * 16)

        with self.assertRaises(ValueError):
            MockEmbeddingProvider(dim=0)
        with self.assertRaises(ValueError):
            MockEmbeddingProvider(dim=True)  # type: ignore[arg-type]

    def test_null_embedding_provider(self) -> None:
        null = NullEmbeddingProvider()
        self.assertEqual(null.name, "null")
        self.assertEqual(null.dim, 0)
        self.assertEqual(null.embed([]), [])
        self.assertEqual(null.embed(["one", "two"]), [[], []])


class TestInMemoryVectorSearch(unittest.TestCase):
    def test_vector_similarity_and_mismatch_validation(self) -> None:
        embedder = MockEmbeddingProvider(dim=16)
        backend = InMemoryBackend()
        self.assertTrue(backend.supports_vectors)

        docs = [
            Document(
                project="acme",
                doc_id="d1",
                path="d1.md",
                title="D1",
                document_type="guide",
                status="approved",
                owner="ops",
            ),
            Document(
                project="acme",
                doc_id="d2",
                path="d2.md",
                title="D2",
                document_type="guide",
                status="approved",
                owner="ops",
            ),
        ]
        chunks = [
            Chunk(
                chunk_id=make_chunk_id("acme", "d1", 0),
                doc_id="d1",
                ord=0,
                kind="section",
                heading="",
                text="歸檔 規則 alpha",
            ),
            Chunk(
                chunk_id=make_chunk_id("acme", "d2", 0),
                doc_id="d2",
                ord=0,
                kind="section",
                heading="",
                text="歸檔 審核 流程 beta gamma",
            ),
        ]
        vectors = embedder.embed([c.text for c in chunks])
        backend.rebuild(chunks, docs, {"profile": "acme"}, vectors=vectors)

        q = "歸檔 審核 流程"
        qvec = embedder.embed([q])[0]
        # Vector-only search (empty tokens + query_vector) ranks d2 highest.
        vec_hits = backend.search([], {}, limit=5, query_vector=qvec)
        self.assertEqual([h.doc_id for h in vec_hits], ["d2", "d1"])

        # Combined lexical + vector search ranks d2 highest.
        combo_hits = backend.search(tokenize("歸檔"), {}, limit=5, query_vector=qvec)
        self.assertEqual([h.doc_id for h in combo_hits], ["d2", "d1"])

        with self.assertRaises(ValueError):
            backend.rebuild(chunks, docs, {}, vectors=[vectors[0]])


class TestSqliteReadOnlyAndErrors(unittest.TestCase):
    def setUp(self) -> None:
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("storage-sqlite-ro"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_read_only_queries_succeed_and_writes_fail(self) -> None:
        db_path = os.path.join(self.work_dir, "sub #1?測試.sqlite")
        docs, chunks, meta = rag_backend_contract.build_contract_corpus()
        writer = SqliteFtsStorage(db_path)
        self.assertFalse(writer.supports_vectors)
        writer.rebuild(chunks, docs, meta)
        writer.close()

        before_sha = _sha256_file(db_path)
        ro = SqliteFtsStorage(db_path, read_only=True)
        try:
            hits = ro.search(tokenize("歸檔"), {}, limit=5)
            self.assertEqual([h.chunk_id for h in hits], ["acme:a-01#0"])
            self.assertIsNotNone(ro.get_document("acme", "a-01"))
            self.assertEqual(storage_sqlite.ENGINE_MARKER, "rag-harness")
            self.assertEqual(ro.meta()["engine"], storage_sqlite.ENGINE_MARKER)

            with self.assertRaises(sqlite3.OperationalError):
                ro.rebuild(chunks, docs, meta)
            with self.assertRaises(sqlite3.OperationalError):
                ro.conn.execute("INSERT INTO meta(key, value) VALUES ('x', '1')")
        finally:
            ro.close()

        after_sha = _sha256_file(db_path)
        self.assertEqual(before_sha, after_sha)

    def test_missing_db_read_only_raises_index_unavailable_without_abs_path(self) -> None:
        missing = os.path.join(self.work_dir, "does-not-exist.sqlite")
        with self.assertRaises(RagError) as ctx:
            SqliteFtsStorage(missing, read_only=True)
        err = ctx.exception
        self.assertEqual(err.code, ERR_INDEX_UNAVAILABLE)
        self.assertEqual(err.exit_code, EXIT_UNAVAILABLE)
        self.assertNotIn(self.work_dir, err.message)
        self.assertNotIn(self.work_dir, err.format_stderr())

    def test_fts5_unavailable_raises_contract_error(self) -> None:
        fake_conn = mock.MagicMock()
        fake_conn.execute.side_effect = sqlite3.OperationalError("no such module: fts5")
        with mock.patch.object(storage_sqlite.sqlite3, "connect", return_value=fake_conn):
            with self.assertRaises(RagError) as ctx:
                SqliteFtsStorage(":memory:")
        self.assertEqual(ctx.exception.code, ERR_FTS5_UNAVAILABLE)
        self.assertEqual(ctx.exception.exit_code, EXIT_UNAVAILABLE)

    def test_rebuild_rolls_back_atomically_on_error(self) -> None:
        db_path = os.path.join(self.work_dir, "atomic.sqlite")
        docs, chunks, meta = rag_backend_contract.build_contract_corpus()
        store = SqliteFtsStorage(db_path)
        try:
            store.rebuild(chunks, docs, meta)
            prior_meta = store.meta()
            prior_doc = store.get_document("acme", "a-01")
            prior_hits = store.search(tokenize("歸檔"), {}, limit=5)

            dup_id = make_chunk_id("acme", "a-01", 0)
            dup_chunks = [
                Chunk(
                    chunk_id=dup_id,
                    doc_id="a-01",
                    ord=0,
                    kind="section",
                    heading="",
                    text="replacement first",
                ),
                Chunk(
                    chunk_id=dup_id,
                    doc_id="a-01",
                    ord=1,
                    kind="section",
                    heading="",
                    text="replacement duplicate",
                ),
            ]
            with self.assertRaises(sqlite3.IntegrityError):
                store.rebuild(dup_chunks, docs, {"profile": "broken"})
            # Prior data and metadata remain intact after rollback.
            self.assertEqual(store.meta(), prior_meta)
            self.assertEqual(store.get_document("acme", "a-01"), prior_doc)
            self.assertEqual(store.search(tokenize("歸檔"), {}, limit=5), prior_hits)
            self.assertEqual(store.search(tokenize("replacement"), {}, limit=5), [])
        finally:
            store.close()


class TestM4FileHygiene(unittest.TestCase):
    def test_m4_files_encoding_lf_and_no_urls_or_emails(self) -> None:
        targets = [
            os.path.join(RAG_LIB_DIR, "ragcore", "tokenize.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "embedding.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "storage_sqlite.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "storage_memory.py"),
            os.path.join(RAG_LIB_DIR, "tests", "rag_backend_contract.py"),
            os.path.join(RAG_LIB_DIR, "tests", "test_rag_storage.py"),
        ]
        url_re = re.compile("https?" + "://")
        email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")
        for path in targets:
            with open(path, "rb") as handle:
                raw = handle.read()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r", raw, f"CR found in {path}")
            text = raw.decode("utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                self.assertIsNone(url_re.search(line), f"URL literal in {path}:{lineno}")
                self.assertIsNone(email_re.search(line), f"Email literal in {path}:{lineno}")


if __name__ == "__main__":
    unittest.main()
