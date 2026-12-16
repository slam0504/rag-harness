"""End-to-end behavioral acceptance suite for AC-1 through AC-6 (M11)."""

from __future__ import annotations

import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from typing import Any
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import compact, contracts, corpus, indexer, profile, service  # noqa: E402
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.tokenize import tokenize  # noqa: E402


def record_data_source(case_id: str, test_id: str, mode: str, detail: str) -> None:
    """Append a data-source usage record to $AC_RUN_DIR/data-sources.jsonl when set."""
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    row = {"case": case_id, "test": test_id, "mode": mode, "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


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

    def _run_deterministic_e2e_workflow(self, work_dir: str) -> dict[str, bytes]:
        """Run an isolated end-to-end build/query/verify/preview-expand workflow."""
        owner_docs_dir = os.path.join(work_dir, "owner_docs")
        os.makedirs(owner_docs_dir, exist_ok=True)
        spec_path = os.path.join(owner_docs_dir, "spec.txt")
        with open(spec_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("alpha line 1\nbeta line 2\ngamma line 3\n")
        spec_sha = hashlib.sha256(Path(spec_path).read_bytes()).hexdigest()

        profile_dict: dict[str, Any] = {
            "profile_version": 1,
            "project_id": "rho-e2e",
            "display_name": "RHO E2E",
            "knowledge_roots": ["."],
            "doc_globs": ["**/*.md"],
            "exclude_globs": [],
            "owners": ["platform"],
            "doc_id_pattern": "^rho-[0-9]{3}$",
            "document_types": ["guide"],
            "statuses": ["approved", "draft", "superseded"],
            "inactive_statuses": ["superseded"],
            "approved_status": "approved",
            "draft_status": "draft",
            "required_frontmatter": [
                "doc_id",
                "title",
                "document_type",
                "status",
                "owner",
            ],
            "hashable_source_kinds": ["local_owner_doc", "git_snapshot"],
            "chunking": {
                "max_chars": 220,
                "fenced_entry_langs": ["decision"],
                "split_tables": True,
            },
        }
        profile_path = os.path.join(work_dir, "rho.profile.json")
        with open(profile_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(profile_dict, ensure_ascii=False, indent=2) + "\n")

        kb_root = os.path.join(work_dir, "corpus")
        kb_sub = os.path.join(kb_root, "kb")
        os.makedirs(kb_sub, exist_ok=True)

        bad_sha = "0" * 64
        doc1_text = (
            "---\n"
            'title: "權限核對規則主文件"\n'
            'doc_id: "rho-001"\n'
            'document_type: "guide"\n'
            'status: "approved"\n'
            'owner: "platform"\n'
            "supersedes: []\n"
            "sources:\n"
            '  - id: "S01"\n'
            '    kind: "local_owner_doc"\n'
            '    ref: "spec.txt"\n'
            '    lines: "L1-L2"\n'
            f'    sha256: "{spec_sha}"\n'
            '    role: "normative"\n'
            "---\n\n"
            "## 規範表格\n\n"
            "| 項目 | 說明 |\n"
            "| --- | --- |\n"
            "| R01 | 權限核對規則與驗證範圍必須保持一致且可重現 |\n"
            "| R02 | 第二列補充說明用於確保表格總長度超過兩百二十字元切分上限並保留表頭 |\n"
            "| R03 | 第三列補充說明用於確保表格總長度超過兩百二十字元切分上限並保留表頭 |\n"
            "| R04 | 第四列補充說明用於確保表格總長度超過兩百二十字元切分上限並保留表頭 |\n"
            "| R05 | 第五列補充說明用於確保表格總長度超過兩百二十字元切分上限並保留表頭 |\n"
            "| R06 | 第六列補充說明用於確保表格總長度超過兩百二十字元切分上限並保留表頭 |\n"
            "| R07 | 第七列補充說明用於確保表格總長度超過兩百二十字元切分上限並保留表頭 |\n\n"
            "## 決策條目\n\n"
            "```decision\n"
            'id: "rho-D001"\n'
            'statement: "已核准條目：執行權限核對規則前須完成來源雜湊驗證。"\n'
            'status: "approved"\n'
            "superseded_by: null\n"
            'sources: ["S01"]\n'
            "```\n\n"
            "```decision\n"
            'id: "rho-D002"\n'
            'statement: "草稿條目：權限核對規則待補充外部憑證與核准程序。"\n'
            'status: "draft"\n'
            "superseded_by: null\n"
            "sources:\n"
            '  - id: "S_BAD"\n'
            '    kind: "local_owner_doc"\n'
            '    ref: "missing.txt"\n'
            '    path: "missing.txt"\n'
            f'    sha256: "{bad_sha}"\n'
            '    lines: "L1-L1"\n'
            '    role: "normative"\n'
            "```\n"
        )
        with open(
            os.path.join(kb_sub, "doc1.md"), "w", encoding="utf-8", newline="\n"
        ) as handle:
            handle.write(doc1_text)

        doc2_text = (
            "---\n"
            'title: "分散字元對照文件"\n'
            'doc_id: "rho-002"\n'
            'document_type: "guide"\n'
            'status: "approved"\n'
            'owner: "platform"\n'
            "supersedes: []\n"
            "sources:\n"
            '  - id: "S01"\n'
            '    kind: "local_owner_doc"\n'
            '    ref: "spec.txt"\n'
            '    lines: "L1-L2"\n'
            f'    sha256: "{spec_sha}"\n'
            '    role: "normative"\n'
            "---\n\n"
            "## 分散字元對照\n\n"
            "授權設定與資源分配說明。\n\n"
            "限制條件與邊界檢核摘要。\n\n"
            "核心流程與前置檢查項目。\n\n"
            "對照欄位與格式紀錄說明。\n\n"
            "規範條款與作業標準描述。\n\n"
            "則例補充與附錄參考項目。\n"
        )
        with open(
            os.path.join(kb_sub, "doc2.md"), "w", encoding="utf-8", newline="\n"
        ) as handle:
            handle.write(doc2_text)

        loaded = corpus.load_corpus(profile_dict, kb_root)
        table_chunks = [
            ch
            for ch in loaded["chunks"]
            if ch.doc_id == "rho-001" and "| R0" in ch.text
        ]
        self.assertGreaterEqual(len(table_chunks), 2)
        for tch in table_chunks:
            self.assertIn("| 項目 | 說明 |", tch.text)

        use_sqlite = _rag_testutil.fts5_available()
        db_path = os.path.join(work_dir, "e2e.sqlite")
        if use_sqlite:
            summary = indexer.build_index(
                db_path,
                [(profile_dict, kb_root)],
                include_manifest=True,
            )
            target: Any = db_path
        else:
            mem = InMemoryBackend()
            summary = indexer.build_index(
                None,
                [(profile_dict, kb_root)],
                backend_factory=lambda: mem,
                include_manifest=True,
            )
            target = mem

        self.assertEqual(summary["doc_count"], 2)
        self.assertEqual(len(summary["input_manifest_fingerprint"]), 64)

        db_sha_before: str | None = None
        if use_sqlite:
            db_sha_before = hashlib.sha256(Path(db_path).read_bytes()).hexdigest()

        query_filters = {"project": "rho-e2e", "include_inactive": True}
        res_default = service.query(
            target,
            "權限核對規則",
            filters=query_filters,
            limit=10,
            docs_path=owner_docs_dir,
            read_only=True,
        )
        self.assertEqual(res_default["result"], "HITS")
        self.assertEqual(res_default["hits"][0]["doc_id"], "rho-001")
        self.assertIn("rho-002", [h["doc_id"] for h in res_default["hits"]])

        res_compact = service.query(
            target,
            "權限核對規則",
            filters=query_filters,
            limit=10,
            docs_path=owner_docs_dir,
            read_only=True,
            compact=True,
        )
        self.assertEqual(res_compact["compact_format"], 1)
        default_json = contracts.canonical_json(res_default)
        compact_json = contracts.canonical_json(res_compact)
        self.assertLess(len(compact_json.encode("utf-8")), len(default_json.encode("utf-8")))
        expanded_compact = compact.expand_compact_query_result(res_compact)
        # AC-ASSERT: RHO_S07_2 Compact query output roundtrips byte-for-byte to default canonical_json
        self.assertEqual(contracts.canonical_json(expanded_compact), default_json)

        res_stale = service.check_stale(
            target,
            [(profile_dict, kb_root)],
            read_only=True,
        )
        self.assertIs(res_stale["stale"], False)
        self.assertEqual(res_stale["reasons"], [])

        res_verify = service.verify(
            target,
            project="rho-e2e",
            docs_path=owner_docs_dir,
            read_only=True,
            include_citation_eligibility=True,
        )
        docs_by_id = {d["doc_id"]: d for d in res_verify["documents"]}
        doc1_rec = docs_by_id["rho-001"]
        self.assertIs(doc1_rec["citation_eligibility"]["citable"], True)
        entries_by_id = {e["entry_id"]: e for e in doc1_rec["entries"]}
        self.assertIs(entries_by_id["rho-D001"]["citation_eligibility"]["citable"], True)
        d002_elig = entries_by_id["rho-D002"]["citation_eligibility"]
        # AC-ASSERT: RHO_S07_2 Citation eligibility isolates approved document from draft or unverified entry
        self.assertIs(d002_elig["citable"], False)
        self.assertIn("not_approved", d002_elig["reasons"])
        self.assertIn("source_unavailable", d002_elig["reasons"])

        res_preview = service.query(
            target,
            "",
            filters=query_filters,
            limit=10,
            docs_path=owner_docs_dir,
            read_only=True,
            doc_id="rho-001",
            mode="preview",
            preview_chars=48,
        )
        self.assertIs(res_preview["citable"], False)
        self.assertEqual(
            res_preview["expand_fingerprint"],
            summary["input_manifest_fingerprint"],
        )
        preview_chunk_ids = [h["chunk_id"] for h in res_preview["hits"]]
        res_expand = service.query(
            target,
            "",
            filters=query_filters,
            limit=10,
            docs_path=owner_docs_dir,
            read_only=True,
            chunk_ids=preview_chunk_ids,
            mode="expand",
            expected_fingerprint=res_preview["expand_fingerprint"],
        )
        self.assertEqual(
            [h["chunk_id"] for h in res_expand["hits"]],
            preview_chunk_ids,
        )

        if use_sqlite:
            self.assertEqual(
                hashlib.sha256(Path(db_path).read_bytes()).hexdigest(),
                db_sha_before,
            )

        return {
            "summary": contracts.canonical_json(summary).encode("utf-8"),
            "default_query": default_json.encode("utf-8"),
            "compact_query": compact_json.encode("utf-8"),
            "expanded_compact": contracts.canonical_json(expanded_compact).encode("utf-8"),
            "check_stale": contracts.canonical_json(res_stale).encode("utf-8"),
            "verify_eligibility": contracts.canonical_json(res_verify).encode("utf-8"),
            "preview": contracts.canonical_json(res_preview).encode("utf-8"),
            "expand": contracts.canonical_json(res_expand).encode("utf-8"),
        }

    def test_RHO_S07_2_contracts_docs_hygiene_and_end_to_end_deterministic_extensions(
        self,
    ) -> None:
        """RHO_S07_2: CONTRACTS.md/README.md docs, hygiene audit, and dual E2E determinism."""
        # Step A — Record BDD data source
        record_data_source(
            "RHO_S07_2",
            "test_rag_acceptance.TestRagAcceptanceCriteria::test_RHO_S07_2_contracts_docs_hygiene_and_end_to_end_deterministic_extensions",
            "fake",
            "Verify CONTRACTS.md and README.md optional extensions documentation, full-repo audit_hygiene.py, and dual independent end-to-end builds exercising default query, compact roundtrip, check_stale, citation_eligibility, CJK/split_tables, exact ID, and preview/expand determinism",
        )

        # Step B — Full-repository audit_hygiene.py check
        hygiene_env = dict(os.environ)
        hygiene_env["PYTHONDONTWRITEBYTECODE"] = "1"
        proc = subprocess.run(
            [
                sys.executable,
                os.path.join(TESTS_DIR, "audit_hygiene.py"),
                "--root",
                REPO_ROOT,
            ],
            cwd=REPO_ROOT,
            env=hygiene_env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        # AC-ASSERT: RHO_S07_2 Full repository passes audit_hygiene.py with zero violations
        self.assertEqual(
            proc.returncode,
            0,
            f"audit_hygiene.py failed (rc={proc.returncode}): {proc.stdout}\n{proc.stderr}",
        )
        self.assertIn("OK: hygiene audit passed", proc.stdout)

        # Step C — Dual independent end-to-end builds and workflow determinism
        work_a = _rag_testutil.scratch_dir("rho-s07-2-a")
        work_b = _rag_testutil.scratch_dir("rho-s07-2-b")
        for wdir in (work_a, work_b):
            if os.path.exists(wdir):
                shutil.rmtree(wdir)
            os.makedirs(wdir, exist_ok=True)
        try:
            run_a_outputs = self._run_deterministic_e2e_workflow(work_a)
            run_b_outputs = self._run_deterministic_e2e_workflow(work_b)
        finally:
            for wdir in (work_a, work_b):
                if os.path.exists(wdir):
                    shutil.rmtree(wdir)

        # AC-ASSERT: RHO_S07_2 Dual independent builds produce byte-identical canonical_json across all workflows
        self.assertEqual(run_a_outputs, run_b_outputs)

        # Step D — CONTRACTS.md and README.md optional extension documentation assertions
        contracts_path = os.path.join(REPO_ROOT, "setup", "rag-lib", "CONTRACTS.md")
        contracts_text = Path(contracts_path).read_text(encoding="utf-8")
        required_contracts_tokens = (
            "input_manifest_fingerprint",
            "check_stale",
            "--check-stale",
            "citation_eligibility",
            "--citation-eligibility",
            "--strict-citation",
            "GitSnapshotCache",
            "split_tables",
            "CHUNKING_RULE_VERSION",
            "PROFILE_RULE_VERSION",
            "compact_format",
            "source_table",
            "sources_ref",
            "--compact",
            "lookup_chunks",
            "--entry-id",
            "chunk_ids",
            "expand_fingerprint",
            "expected_fingerprint",
            "preview_chars",
        )
        for token in required_contracts_tokens:
            self.assertIn(
                token,
                contracts_text,
                f"CONTRACTS.md missing required extension token: {token}",
            )
        # AC-ASSERT: RHO_S07_2 CONTRACTS.md documents all optional extensions, signatures, and legacy expand_fingerprint fallback
        self.assertTrue(
            "舊版索引" in contracts_text or "舊索引" in contracts_text,
            "CONTRACTS.md must document legacy index expand_fingerprint fallback limitation",
        )

        readme_path = os.path.join(REPO_ROOT, "README.md")
        readme_text = Path(readme_path).read_text(encoding="utf-8")
        required_readme_tokens = (
            "--include-manifest",
            "--check-stale",
            "--citation-eligibility",
            "--strict-citation",
            "split_tables",
            "--compact",
            "--entry-id",
            "--mode preview",
            "--mode expand",
            "--expected-fingerprint",
            "skills/shared/delegation.md",
        )
        # AC-ASSERT: RHO_S07_2 README.md documents CLI, profile, strict-citation, two-stage lookup, and delegation split usage
        for token in required_readme_tokens:
            self.assertIn(
                token,
                readme_text,
                f"README.md missing required extension token: {token}",
            )


if __name__ == "__main__":
    unittest.main()
