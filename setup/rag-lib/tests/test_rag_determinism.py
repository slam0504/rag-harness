"""Determinism, byte-for-byte reproducibility, and hygiene tests (M5)."""

from __future__ import annotations

import os
import re
import shutil
import sqlite3
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import contracts, corpus, indexer, profile, retriever  # noqa: E402
from ragcore.storage_sqlite import SqliteFtsStorage  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
BETA_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "beta-ops.profile.json"
)
ACME_CORPUS_ROOT = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")


def _dump_db_tables(db_path: str) -> dict[str, list[tuple[object, ...]]]:
    conn = sqlite3.connect(db_path)
    try:
        meta_rows = conn.execute(
            "SELECT key, value FROM meta ORDER BY key ASC"
        ).fetchall()
        doc_rows = conn.execute(
            """
            SELECT project, doc_id, path, title, document_type, status, owner,
                   sources_json, supersedes_json, fm_json
            FROM docs
            ORDER BY project ASC, doc_id ASC
            """
        ).fetchall()
        chunk_meta_rows = conn.execute(
            """
            SELECT chunk_id, project, doc_id, ord, kind, heading, text, attrs_json
            FROM chunk_meta
            ORDER BY project ASC, doc_id ASC, ord ASC
            """
        ).fetchall()
        fts_rows = conn.execute(
            "SELECT chunk_id, tokens_text FROM chunks ORDER BY chunk_id ASC"
        ).fetchall()
        return {
            "meta": [tuple(r) for r in meta_rows],
            "docs": [tuple(r) for r in doc_rows],
            "chunk_meta": [tuple(r) for r in chunk_meta_rows],
            "chunks": [tuple(r) for r in fts_rows],
        }
    finally:
        conn.close()


def _write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


class TestDeterminismAcrossDirectories(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-determinism"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)
        self.beta_profile = profile.load_profile(BETA_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_same_corpus_in_two_directories_produces_identical_db_and_json(self) -> None:
        dir_a = os.path.join(self.work_dir, "location_alpha")
        dir_b = os.path.join(self.work_dir, "location_beta", "nested", "sub")
        shutil.copytree(ACME_CORPUS_ROOT, dir_a)
        shutil.copytree(ACME_CORPUS_ROOT, dir_b)

        db_a = os.path.join(self.work_dir, "db_alpha.sqlite")
        db_b = os.path.join(self.work_dir, "sub_out", "db_beta.sqlite")

        summary_a = indexer.build_index(db_a, [(self.acme_profile, dir_a)])
        summary_b = indexer.build_index(db_b, [(self.acme_profile, dir_b)])

        self.assertEqual(summary_a, summary_b)
        self.assertEqual(summary_a["fingerprint"], summary_b["fingerprint"])
        self.assertEqual(len(summary_a["fingerprint"]), 64)

        # Verify compute_corpus_fingerprint is order-independent
        loaded = corpus.load_corpus(self.acme_profile, dir_a)
        fp_fwd = indexer.compute_corpus_fingerprint(loaded["chunks"])
        fp_rev = indexer.compute_corpus_fingerprint(list(reversed(loaded["chunks"])))
        self.assertEqual(fp_fwd, summary_a["fingerprint"])
        self.assertEqual(fp_rev, summary_a["fingerprint"])

        # Compare sorted full-table dumps across both DBs
        dump_a = _dump_db_tables(db_a)
        dump_b = _dump_db_tables(db_b)
        self.assertEqual(dump_a, dump_b)

        # Ensure neither DB dump contains source directory markers or abs paths
        dump_json = contracts.canonical_json(dump_a)
        for marker in ("location_alpha", "location_beta", self.work_dir, REPO_ROOT):
            self.assertNotIn(marker, dump_json)

        # Query both DBs and verify byte-for-byte identical canonical_json outputs
        queries = [
            ("SQLite FTS5", None, 10),
            ("繁體中文 切詞", None, 10),
            ("測試暫存", {"include_inactive": False}, 10),
            ("測試暫存", {"include_inactive": True}, 10),
            ("檢索", {"project": "acme-notes", "document_type": "adr", "include_inactive": True}, 10),
            ("nonexistent_query_term", None, 5),
        ]
        ro_a = SqliteFtsStorage(db_a, read_only=True)
        ro_b = SqliteFtsStorage(db_b, read_only=True)
        try:
            for qtext, flt, lim in queries:
                res_a = retriever.retrieve(ro_a, qtext, filters=flt, limit=lim)
                res_b = retriever.retrieve(ro_b, qtext, filters=flt, limit=lim)
                bytes_a = contracts.canonical_json(res_a).encode("utf-8")
                bytes_b = contracts.canonical_json(res_b).encode("utf-8")
                self.assertEqual(bytes_a, bytes_b, f"mismatch on query={qtext!r}, flt={flt!r}")
        finally:
            ro_a.close()
            ro_b.close()

    def test_multi_corpus_order_independence(self) -> None:
        acme_root = os.path.join(self.work_dir, "acme")
        shutil.copytree(ACME_CORPUS_ROOT, acme_root)
        beta_root = os.path.join(self.work_dir, "beta")
        _write_text(
            os.path.join(beta_root, "ops-kb", "BETA-OPS-01.md"),
            (
                "---\n"
                "title: \"Ops Playbook\"\n"
                "doc_id: \"BETA-OPS-01\"\n"
                "document_type: \"playbook\"\n"
                "status: \"published\"\n"
                "owner: \"beta-sre\"\n"
                "service: \"indexer\"\n"
                "---\n\n"
                "## Runbook\n\n"
                "SQLite index rebuild verification procedure.\n"
            ),
        )

        db1 = os.path.join(self.work_dir, "order1.sqlite")
        db2 = os.path.join(self.work_dir, "order2.sqlite")
        s1 = indexer.build_index(
            db1, [(self.acme_profile, acme_root), (self.beta_profile, beta_root)]
        )
        s2 = indexer.build_index(
            db2, [(self.beta_profile, beta_root), (self.acme_profile, acme_root)]
        )
        self.assertEqual(s1, s2)
        self.assertEqual(_dump_db_tables(db1), _dump_db_tables(db2))

        ro1 = SqliteFtsStorage(db1, read_only=True)
        ro2 = SqliteFtsStorage(db2, read_only=True)
        try:
            j1 = contracts.canonical_json(retriever.retrieve(ro1, "SQLite", limit=10))
            j2 = contracts.canonical_json(retriever.retrieve(ro2, "SQLite", limit=10))
            self.assertEqual(j1.encode("utf-8"), j2.encode("utf-8"))
        finally:
            ro1.close()
            ro2.close()


class TestM5HygieneAndErrorSanitization(unittest.TestCase):
    def setUp(self) -> None:
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-m5-hygiene"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_m5_files_utf8_lf_no_bom_no_urls_or_emails(self) -> None:
        targets = [
            os.path.join(RAG_LIB_DIR, "ragcore", "indexer.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "retriever.py"),
            os.path.join(TESTS_DIR, "test_rag_index_retrieve.py"),
            os.path.join(TESTS_DIR, "test_rag_determinism.py"),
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
                self.assertIsNone(
                    url_re.search(line), f"URL literal in {path}:{lineno}"
                )
                self.assertIsNone(
                    email_re.search(line), f"Email literal in {path}:{lineno}"
                )

    def test_indexer_and_retriever_errors_never_leak_absolute_paths(self) -> None:
        acme_profile = profile.load_profile(ACME_PROFILE_PATH)
        secret_dir = os.path.join(self.work_dir, "private_marker_dir")
        os.makedirs(secret_dir, exist_ok=True)
        bad_target = os.path.join(secret_dir, "not_engine.sqlite")
        _write_text(bad_target, "plain text")

        with self.assertRaises(contracts.RagError) as ctx1:
            indexer.build_index(bad_target, [(acme_profile, ACME_CORPUS_ROOT)])
        self.assertEqual(ctx1.exception.code, contracts.ERR_CONFIG_ERROR)
        for text in (ctx1.exception.message, ctx1.exception.format_stderr()):
            self.assertNotIn(self.work_dir, text)
            self.assertNotIn("private_marker_dir", text)
            self.assertNotIn("\n", text)

        missing_root = os.path.join(secret_dir, "missing_corpus")
        good_db = os.path.join(secret_dir, "good.sqlite")
        with self.assertRaises(contracts.RagError) as ctx2:
            indexer.build_index(good_db, [(acme_profile, missing_root)])
        for text in (ctx2.exception.message, ctx2.exception.format_stderr()):
            self.assertNotIn(self.work_dir, text)
            self.assertNotIn("private_marker_dir", text)

        missing_db = os.path.join(secret_dir, "missing.sqlite")
        with self.assertRaises(contracts.RagError) as ctx3:
            SqliteFtsStorage(missing_db, read_only=True)
        self.assertEqual(ctx3.exception.code, contracts.ERR_INDEX_UNAVAILABLE)
        for text in (ctx3.exception.message, ctx3.exception.format_stderr()):
            self.assertNotIn(self.work_dir, text)
            self.assertNotIn("private_marker_dir", text)

        # Closed backend passed to retrieve fails without leaking abs path
        indexer.build_index(good_db, [(acme_profile, ACME_CORPUS_ROOT)])
        ro = SqliteFtsStorage(good_db, read_only=True)
        ro.close()
        with self.assertRaises(contracts.RagError) as ctx4:
            retriever.retrieve(ro, "FTS5")
        self.assertEqual(ctx4.exception.code, contracts.ERR_INDEX_UNAVAILABLE)
        for text in (ctx4.exception.message, ctx4.exception.format_stderr()):
            self.assertNotIn(self.work_dir, text)
            self.assertNotIn("private_marker_dir", text)


if __name__ == "__main__":
    unittest.main()
