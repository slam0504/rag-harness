"""End-to-end behavioral acceptance suite for AC-1 through AC-6 (M11)."""

from __future__ import annotations

import io
import os
import shutil
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import corpus, indexer, profile, service  # noqa: E402
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.tokenize import tokenize  # noqa: E402


class TestRagAcceptanceCriteria(unittest.TestCase):
    """Behavioral verification for AC-1 ~ AC-6 across the public rag-harness suite."""

    def _run_unittest_targets(self, targets: list[str]) -> unittest.TestResult:
        loader = unittest.TestLoader()
        suite = unittest.TestSuite()
        for target in targets:
            suite.addTests(loader.loadTestsFromName(target))
        stream = io.StringIO()
        runner = unittest.TextTestRunner(stream=stream, verbosity=1)
        result = runner.run(suite)
        self.assertGreater(
            result.testsRun, 0, msg=f"no tests loaded for {targets!r}"
        )
        self.assertTrue(
            result.wasSuccessful(),
            msg=f"acceptance sub-suite failed for {targets!r}:\n{stream.getvalue()}",
        )
        return result

    def test_ac1_starter_cohesion_and_quickstart(self) -> None:
        """AC-1: Cohesive ragcore modules pass and starter example indexes/queries cleanly."""
        self._run_unittest_targets(
            ["test_rag_scaffold", "test_rag_yamlsubset", "test_rag_minischema"]
        )

        starter_profile = profile.load_profile("starter")
        starter_root = os.path.join(REPO_ROOT, "examples", "knowledge")
        loaded = corpus.load_corpus(starter_profile, starter_root)
        self.assertEqual(
            [d.doc_id for d in loaded["documents"]],
            ["starter-001", "starter-002", "starter-003"],
        )

        inactive_set = set(starter_profile.get("inactive_statuses", ()))
        active_doc_ids = {
            d.doc_id for d in loaded["documents"] if d.status not in inactive_set
        }
        query_token = ""
        for chunk in loaded["chunks"]:
            if chunk.doc_id in active_doc_ids:
                toks = tokenize(chunk.text)
                if toks:
                    query_token = toks[0]
                    break
        self.assertTrue(query_token, "expected at least one queryable token in starter corpus")

        work_dir = _rag_testutil.scratch_dir("ac1-starter")
        if os.path.exists(work_dir):
            shutil.rmtree(work_dir)
        os.makedirs(work_dir, exist_ok=True)
        try:
            if _rag_testutil.fts5_available():
                db_path = os.path.join(work_dir, "starter.sqlite")
                summary = indexer.build_index(
                    db_path, [(starter_profile, starter_root)]
                )
                self.assertEqual(summary["doc_count"], 3)
                res = service.query(db_path, query_token, limit=10, read_only=True)
            else:
                mem = InMemoryBackend()
                summary = indexer.build_index(
                    None,
                    [(starter_profile, starter_root)],
                    backend_factory=lambda: mem,
                )
                self.assertEqual(summary["doc_count"], 3)
                res = service.query(mem, query_token, limit=10)
            self.assertEqual(res["result"], "HITS")
            self.assertGreaterEqual(len(res["hits"]), 1)
        finally:
            if os.path.exists(work_dir):
                shutil.rmtree(work_dir)

    def test_ac2_generic_core_and_profiles(self) -> None:
        """AC-2: Core contracts and built-in/custom profiles pass behavioral tests."""
        self._run_unittest_targets(["test_rag_contracts", "test_rag_profile"])

    def test_ac3_reproducible_rag_and_pluggable_backends(self) -> None:
        """AC-3: Pluggable backends/embedders and cross-dir determinism pass."""
        self._run_unittest_targets(["test_rag_storage", "test_rag_determinism"])

    def test_ac4_provenance_and_hash_mismatch(self) -> None:
        """AC-4: Provenance verification and SOURCE_HASH_MISMATCH warnings pass."""
        self._run_unittest_targets(["test_rag_provenance"])

    def test_ac5_cli_and_readonly_mcp_server(self) -> None:
        """AC-5: CLI and read-only stdio MCP server share service and pass."""
        self._run_unittest_targets(["test_rag_cli", "test_rag_mcp"])

    def test_ac6_teamwork_integration_and_draft_guard(self) -> None:
        """AC-6: Draft writeback W001-W008 guardrails and teamwork adapter pass."""
        self._run_unittest_targets(["test_rag_writeback", "test_rag_teamwork"])


if __name__ == "__main__":
    unittest.main()
