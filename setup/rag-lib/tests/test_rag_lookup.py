"""BDD acceptance tests for exact ID lookup, two-stage preview/expand, and CLI/MCP options (RHO_S06)."""

from __future__ import annotations

import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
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

from ragcore import contracts, indexer, profile, service  # noqa: E402
from ragcore.mcp_server import INVALID_PARAMS, ReadOnlyMcpServer  # noqa: E402
from ragcore.storage_memory import InMemoryBackend  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
RAG_CLI = os.path.join(RAG_LIB_DIR, "rag.py")
RAG_MCP = os.path.join(RAG_LIB_DIR, "rag_mcp.py")
MCP_SERVER_MODULE = os.path.join(RAG_LIB_DIR, "ragcore", "mcp_server.py")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_PATH = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")

_ABS_PATH_CHECK_RE = re.compile(
    r"(?:^|(?<=[\s'\"`=:(]))(?:[A-Za-z]:[\\/][^\s'\"`]+|/(?:[^\s/'\"`]+/)+[^\s/'\"`]*)"
)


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


def _write_text(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


def _sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _offline_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["RAG_HARNESS_OFFLINE"] = "1"
    return env


def _run_cli(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, RAG_CLI, *args],
        cwd=REPO_ROOT,
        env=_offline_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _call_mcp_stdio(
    db_path: str,
    requests: list[dict[str, Any]],
    *,
    docs_path: str | None = None,
    repo_path: str | None = None,
) -> tuple[list[dict[str, Any]], str]:
    payload = "".join(json.dumps(req, ensure_ascii=False) + "\n" for req in requests)
    stdin = io.StringIO(payload)
    stdout = io.StringIO()
    stderr = io.StringIO()
    server = ReadOnlyMcpServer(
        db_path, docs_path=docs_path, repo_path=repo_path, stderr=stderr
    )
    rc = server.serve_stdio(stdin=stdin, stdout=stdout)
    if rc != 0:
        raise AssertionError(f"ReadOnlyMcpServer.serve_stdio exited {rc}")
    lines = [line for line in stdout.getvalue().splitlines() if line.strip()]
    return [json.loads(line) for line in lines], stderr.getvalue()


class TestRagExactLookupAndTwoStage(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("AC-MISSING: SQLite FTS5 extension unavailable")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-lookup"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def _build_dual_project_fixture(self) -> dict[str, Any]:
        docs_dir = os.path.join(self.work_dir, "docs")
        alpha_doc_file = _write_text(
            os.path.join(docs_dir, "alpha-spec.md"),
            "alpha line 1\nalpha line 2\nalpha line 3\n",
        )
        beta_doc_file = _write_text(
            os.path.join(docs_dir, "beta-spec.md"),
            "beta line 1\nbeta line 2\nbeta line 3\n",
        )
        alpha_sha = _sha256_file(alpha_doc_file)
        beta_sha = _sha256_file(beta_doc_file)

        alpha_profile = copy.deepcopy(self.acme_profile)
        alpha_profile["project_id"] = "proj-alpha"
        alpha_profile["display_name"] = "Project Alpha"
        alpha_profile["owners"] = ["alpha-team"]
        alpha_profile["doc_id_pattern"] = "^SHARED-[0-9]{2}$"

        beta_profile = copy.deepcopy(self.acme_profile)
        beta_profile["project_id"] = "proj-beta"
        beta_profile["display_name"] = "Project Beta"
        beta_profile["owners"] = ["beta-team"]
        beta_profile["doc_id_pattern"] = "^SHARED-[0-9]{2}$"

        alpha_profile_path = _write_text(
            os.path.join(self.work_dir, "proj-alpha.profile.json"),
            json.dumps(alpha_profile, ensure_ascii=False, indent=2) + "\n",
        )
        beta_profile_path = _write_text(
            os.path.join(self.work_dir, "proj-beta.profile.json"),
            json.dumps(beta_profile, ensure_ascii=False, indent=2) + "\n",
        )

        alpha_corpus = os.path.join(self.work_dir, "corpus-alpha")
        beta_corpus = os.path.join(self.work_dir, "corpus-beta")

        alpha_shared_01_path = _write_text(
            os.path.join(alpha_corpus, "notes", "adr", "SHARED-01.md"),
            f"""---
title: "Alpha Shared Architecture"
doc_id: "SHARED-01"
document_type: "adr"
status: "approved"
owner: "alpha-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "alpha-spec.md"
    lines: "L1-L2"
    sha256: "{alpha_sha}"
    role: "alpha-verified"
  - id: "S02"
    kind: "local_owner_doc"
    ref: "alpha-missing.md"
    lines: "L1-L2"
    role: "alpha-missing"
---

## Alpha Section

lookup_preview_token primary section explaining alpha indexing details in full detail before ALPHA_UNIQUE_LONG_BODY_TAIL_MARKER.

```decision
id: "DEC-SHARED-01"
statement: "ALPHA_ONLY_DECISION uses alpha-spec"
status: "approved"
superseded_by: null
sources: [S01]
```
""",
        )

        _write_text(
            os.path.join(alpha_corpus, "notes", "notes", "SHARED-02.md"),
            f"""---
title: "Alpha Draft Exploration"
doc_id: "SHARED-02"
document_type: "note"
status: "draft"
owner: "alpha-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "alpha-spec.md"
    lines: "L1-L2"
    sha256: "{alpha_sha}"
    role: "alpha-draft-spec"
---

## Draft Body

lookup_preview_token draft exploration paragraph with enough characters to exceed preview limit safely.
""",
        )

        _write_text(
            os.path.join(alpha_corpus, "notes", "adr", "SHARED-03.md"),
            """---
title: "Alpha Legacy Approach"
doc_id: "SHARED-03"
document_type: "adr"
status: "approved"
owner: "alpha-team"
supersedes: []
sources:
  - id: "S02"
    kind: "local_owner_doc"
    ref: "alpha-missing.md"
    lines: "L1-L2"
    role: "legacy-missing"
---

## Legacy Body

lookup_preview_token legacy mechanism superseded by newer record with long descriptive tail text.
""",
        )

        _write_text(
            os.path.join(alpha_corpus, "notes", "adr", "SHARED-04.md"),
            f"""---
title: "Alpha Replacement Decision"
doc_id: "SHARED-04"
document_type: "adr"
status: "approved"
owner: "alpha-team"
supersedes: ["SHARED-03"]
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "alpha-spec.md"
    lines: "L1-L2"
    sha256: "{alpha_sha}"
    role: "replacement-spec"
---

## Replacement Body

Approved replacement without the preview probe token.
""",
        )

        _write_text(
            os.path.join(beta_corpus, "notes", "adr", "SHARED-01.md"),
            f"""---
title: "Beta Shared Operations"
doc_id: "SHARED-01"
document_type: "adr"
status: "approved"
owner: "beta-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "beta-spec.md"
    lines: "L1-L2"
    sha256: "{beta_sha}"
    role: "beta-verified"
---

## Beta Section

BETA_ONLY_CONTENT for cross-project isolation verification and lookup_preview_token isolation check.

```decision
id: "DEC-SHARED-01"
statement: "BETA_ONLY_DECISION uses beta-spec"
status: "approved"
superseded_by: null
sources: [S01]
```
""",
        )

        db_path = os.path.join(self.work_dir, "multi.sqlite")
        corpora = [(alpha_profile, alpha_corpus), (beta_profile, beta_corpus)]
        indexer.build_index(db_path, corpora)

        mem_backend = InMemoryBackend()
        indexer.build_index(None, corpora, backend_factory=lambda: mem_backend)

        return {
            "docs_dir": docs_dir,
            "db_path": db_path,
            "mem_backend": mem_backend,
            "alpha_profile": alpha_profile,
            "beta_profile": beta_profile,
            "alpha_profile_path": alpha_profile_path,
            "beta_profile_path": beta_profile_path,
            "alpha_corpus": alpha_corpus,
            "beta_corpus": beta_corpus,
            "alpha_shared_01_path": alpha_shared_01_path,
            "alpha_sha": alpha_sha,
        }

    def test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard(
        self,
    ) -> None:
        record_data_source(
            "RHO_S06_1",
            "test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard",
            "fake",
            "Dual-project synthetic corpus sharing doc_id/entry_id across SQLite and InMemory backends with draft/superseded/warnings and post-rebuild fingerprint drift",
        )

        fx = self._build_dual_project_fixture()
        db_path = fx["db_path"]
        mem_backend = fx["mem_backend"]
        docs_dir = fx["docs_dir"]

        # 1) Exact ID lookups (doc_id, entry_id, chunk_id) across SQLite and InMemory backends
        for label, target in (("sqlite", db_path), ("memory", mem_backend)):
            # AC-ASSERT: RHO_S06_1 doc_id 精確查詢不需切詞且嚴格隔離專案
            doc_res = service.query(
                target,
                "",
                filters={"project": "proj-alpha"},
                doc_id="SHARED-01",
                docs_path=docs_dir,
                read_only=True,
            )
            self.assertEqual(doc_res["result"], contracts.RESULT_HITS, label)
            self.assertGreaterEqual(len(doc_res["hits"]), 2, label)
            self.assertTrue(
                all(
                    h["project"] == "proj-alpha" and h["doc_id"] == "SHARED-01"
                    for h in doc_res["hits"]
                ),
                label,
            )
            self.assertFalse(
                any("BETA_ONLY" in h["snippet"] for h in doc_res["hits"]), label
            )

            # AC-ASSERT: RHO_S06_1 entry_id 精確查詢只回傳指定專案之目標 fenced-entry
            entry_res = service.query(
                target,
                "",
                filters={"project": "proj-beta"},
                entry_id="DEC-SHARED-01",
                docs_path=docs_dir,
                read_only=True,
            )
            self.assertEqual(entry_res["result"], contracts.RESULT_HITS, label)
            self.assertEqual(len(entry_res["hits"]), 1, label)
            self.assertEqual(entry_res["hits"][0]["project"], "proj-beta", label)
            self.assertEqual(
                entry_res["hits"][0]["chunk_id"], "proj-beta:SHARED-01#1", label
            )
            self.assertIn("BETA_ONLY_DECISION", entry_res["hits"][0]["snippet"], label)

            # AC-ASSERT: RHO_S06_1 chunk_id 精確查詢單一區塊並於跨專案或未知 ID 回傳 NO_HITS
            chunk_res = service.query(
                target,
                "",
                filters={"project": "proj-alpha"},
                chunk_id="proj-alpha:SHARED-01#0",
                docs_path=docs_dir,
                read_only=True,
            )
            self.assertEqual(chunk_res["result"], contracts.RESULT_HITS, label)
            self.assertEqual(len(chunk_res["hits"]), 1, label)
            self.assertEqual(
                chunk_res["hits"][0]["chunk_id"], "proj-alpha:SHARED-01#0", label
            )
            self.assertIn(
                "ALPHA_UNIQUE_LONG_BODY_TAIL_MARKER",
                chunk_res["hits"][0]["snippet"],
                label,
            )

            cross_res = service.query(
                target,
                "",
                filters={"project": "proj-beta"},
                chunk_id="proj-alpha:SHARED-01#0",
                docs_path=docs_dir,
                read_only=True,
            )
            self.assertEqual(cross_res["result"], contracts.RESULT_NO_HITS, label)
            self.assertEqual(cross_res["hits"], [], label)

            for unknown_kwargs in (
                {"doc_id": "SHARED-99"},
                {"entry_id": "NOPE"},
                {"chunk_id": "proj-alpha:NOPE#0"},
            ):
                unknown_res = service.query(
                    target,
                    "",
                    filters={"project": "proj-alpha"},
                    docs_path=docs_dir,
                    read_only=True,
                    **unknown_kwargs,
                )
                self.assertEqual(unknown_res["result"], contracts.RESULT_NO_HITS, label)
                self.assertEqual(unknown_res["hits"], [], label)

            # AC-ASSERT: RHO_S06_1 缺少 project 時執行精確 ID 查詢或 expand 必須拋出 USAGE_ERROR
            for missing_proj_kwargs in (
                {"doc_id": "SHARED-01"},
                {"entry_id": "DEC-SHARED-01"},
                {"chunk_id": "proj-alpha:SHARED-01#0"},
                {
                    "chunk_ids": ["proj-alpha:SHARED-01#0"],
                    "mode": "expand",
                    "expected_fingerprint": "0" * 64,
                },
            ):
                with self.assertRaises(contracts.RagError, msg=label) as ctx:
                    service.query(
                        target,
                        "",
                        docs_path=docs_dir,
                        read_only=True,
                        **missing_proj_kwargs,
                    )
                self.assertEqual(ctx.exception.code, contracts.ERR_USAGE_ERROR, label)

        # Verify SQLite and InMemory exact lookup outputs match
        sqlite_exact = service.query(
            db_path,
            "",
            filters={"project": "proj-alpha"},
            doc_id="SHARED-01",
            docs_path=docs_dir,
            read_only=True,
        )
        mem_exact = service.query(
            mem_backend,
            "",
            filters={"project": "proj-alpha"},
            doc_id="SHARED-01",
            docs_path=docs_dir,
            read_only=True,
        )
        self.assertEqual(
            contracts.canonical_json(sqlite_exact),
            contracts.canonical_json(mem_exact),
        )

        # 2) Two-stage mode="preview" (non-citable, warnings/status/supersede/fingerprint preserved)
        full_res = service.query(
            db_path,
            "lookup_preview_token",
            filters={"project": "proj-alpha", "include_inactive": True},
            limit=10,
            docs_path=docs_dir,
            read_only=True,
        )
        prev = service.query(
            db_path,
            "lookup_preview_token",
            filters={"project": "proj-alpha", "include_inactive": True},
            limit=10,
            docs_path=docs_dir,
            mode="preview",
            preview_chars=40,
            read_only=True,
        )

        # AC-ASSERT: RHO_S06_1 preview 強制標記 citable=False、保留頂層警告與索引指紋並完整傳遞命中狀態與取代關係
        self.assertEqual(prev.get("mode"), "preview")
        self.assertIs(prev.get("citable"), False)
        self.assertTrue(prev["index"]["fingerprint"])
        self.assertEqual(
            prev["index"]["fingerprint"], full_res["index"]["fingerprint"]
        )
        self.assertRegex(
            str(prev["index"].get("input_manifest_fingerprint", "")),
            r"^[0-9a-f]{64}$",
        )
        self.assertEqual(
            prev.get("expand_fingerprint"),
            prev["index"]["input_manifest_fingerprint"],
        )
        self.assertEqual(prev["warnings"], full_res["warnings"])
        self.assertTrue(prev["warnings"])
        self.assertEqual(len(prev["hits"]), len(full_res["hits"]))

        presentations = {h["presentation"] for h in prev["hits"]}
        self.assertTrue({"active", "draft", "superseded"}.issubset(presentations))

        for f_hit, p_hit in zip(full_res["hits"], prev["hits"]):
            self.assertIs(p_hit.get("citable"), False)
            self.assertNotIn("snippet", p_hit)
            self.assertNotIn("sources", p_hit)
            self.assertIsInstance(p_hit.get("preview"), str)
            self.assertLessEqual(len(p_hit["preview"]), 40)
            self.assertIs(p_hit.get("truncated"), len(f_hit["snippet"]) > 40)
            self.assertEqual(p_hit.get("snippet_chars"), len(f_hit["snippet"]))
            self.assertEqual(p_hit.get("source_count"), len(f_hit["sources"]))
            self.assertIn("warnings", p_hit)
            self.assertIsInstance(p_hit["warnings"], list)
            self.assertEqual(p_hit["verification_state"], f_hit["verification_state"])
            self.assertEqual(p_hit["status"], f_hit["status"])
            self.assertEqual(p_hit["presentation"], f_hit["presentation"])
            self.assertEqual(p_hit["supersedes"], f_hit["supersedes"])
            self.assertEqual(p_hit["superseded_by"], f_hit["superseded_by"])
            if f_hit["verification_state"] == contracts.STATE_SOURCE_UNAVAILABLE:
                self.assertTrue(p_hit["warnings"])
                self.assertTrue(
                    any(
                        w.get("code") == contracts.STATE_SOURCE_UNAVAILABLE
                        for w in p_hit["warnings"]
                    )
                )
            else:
                self.assertEqual(p_hit["warnings"], [])

        self.assertLess(
            len(contracts.canonical_json(prev).encode("utf-8")),
            len(contracts.canonical_json(full_res).encode("utf-8")),
        )

        # InMemoryBackend parity for preview
        mem_prev = service.query(
            mem_backend,
            "lookup_preview_token",
            filters={"project": "proj-alpha", "include_inactive": True},
            limit=10,
            docs_path=docs_dir,
            mode="preview",
            preview_chars=40,
            read_only=True,
        )
        self.assertEqual(
            contracts.canonical_json(prev),
            contracts.canonical_json(mem_prev),
        )

        # 3) mode="expand" and index rebuild fingerprint drift guard
        target_cid = "proj-alpha:SHARED-01#0"
        chunk_text_fp = prev["index"]["fingerprint"]
        expected_fp = prev["expand_fingerprint"]
        self.assertNotEqual(expected_fp, chunk_text_fp)

        # AC-ASSERT: RHO_S06_1 索引未變時 expand 依預期指紋正確展開原文、完整來源與警告
        exp = service.query(
            db_path,
            "",
            filters={"project": "proj-alpha"},
            chunk_ids=[target_cid],
            mode="expand",
            expected_fingerprint=expected_fp,
            docs_path=docs_dir,
            read_only=True,
        )
        self.assertEqual(exp["result"], contracts.RESULT_HITS)
        self.assertEqual(len(exp["hits"]), 1)
        self.assertEqual(exp["hits"][0]["chunk_id"], target_cid)
        self.assertIn("ALPHA_UNIQUE_LONG_BODY_TAIL_MARKER", exp["hits"][0]["snippet"])
        self.assertEqual(len(exp["hits"][0]["sources"]), 2)
        self.assertIn(
            {"code": "SOURCE_UNAVAILABLE", "doc_id": "SHARED-01", "source_id": "S02"},
            exp["warnings"],
        )

        mem_exp = service.query(
            mem_backend,
            "",
            filters={"project": "proj-alpha"},
            chunk_ids=[target_cid],
            mode="expand",
            expected_fingerprint=expected_fp,
            docs_path=docs_dir,
            read_only=True,
        )
        self.assertEqual(
            contracts.canonical_json(exp),
            contracts.canonical_json(mem_exp),
        )

        # AC-ASSERT: RHO_S06_1 具 input_manifest_fingerprint 時誤傳片段文字 fingerprint 必遭 expand 攔截
        with self.assertRaises(contracts.RagError) as partial_fp_ctx:
            service.query(
                db_path,
                "",
                filters={"project": "proj-alpha"},
                chunk_ids=[target_cid],
                mode="expand",
                expected_fingerprint=chunk_text_fp,
                docs_path=docs_dir,
                read_only=True,
            )
        self.assertEqual(
            partial_fp_ctx.exception.code, contracts.ERR_INDEX_UNAVAILABLE
        )
        self.assertEqual(partial_fp_ctx.exception.exit_code, 2)

        # AC-ASSERT: RHO_S06_1 無正文變更僅修改 frontmatter（status/sources/supersedes）或 Profile 政策重建後，chunk fingerprint 不變但 expand 必攔截語意漂移
        with open(fx["alpha_shared_01_path"], "r", encoding="utf-8") as handle:
            pristine_shared_01 = handle.read()

        semantic_drift_cases = [
            (
                "frontmatter_status",
                pristine_shared_01.replace(
                    'status: "approved"\nowner: "alpha-team"',
                    'status: "draft"\nowner: "alpha-team"',
                    1,
                ),
                None,
            ),
            (
                "frontmatter_sources",
                pristine_shared_01.replace(
                    'role: "alpha-verified"',
                    'role: "alpha-verified-v2"',
                    1,
                ),
                None,
            ),
            (
                "frontmatter_supersedes",
                pristine_shared_01.replace(
                    "supersedes: []\nsources:",
                    'supersedes: ["SHARED-02"]\nsources:',
                    1,
                ),
                None,
            ),
            (
                "profile_approved_status",
                None,
                {"approved_status": "deprecated"},
            ),
        ]
        for drift_label, mutated_md, profile_patch in semantic_drift_cases:
            drift_alpha_corpus = os.path.join(
                self.work_dir, f"drift_corpus_{drift_label}"
            )
            shutil.copytree(fx["alpha_corpus"], drift_alpha_corpus)
            if mutated_md is not None:
                self.assertNotEqual(mutated_md, pristine_shared_01, drift_label)
                _write_text(
                    os.path.join(drift_alpha_corpus, "notes", "adr", "SHARED-01.md"),
                    mutated_md,
                )
            drift_profile = copy.deepcopy(fx["alpha_profile"])
            if profile_patch is not None:
                drift_profile.update(profile_patch)

            drift_mem = InMemoryBackend()
            indexer.build_index(
                None,
                [
                    (drift_profile, drift_alpha_corpus),
                    (fx["beta_profile"], fx["beta_corpus"]),
                ],
                backend_factory=lambda b=drift_mem: b,
            )
            drift_meta = drift_mem.meta()
            self.assertEqual(drift_meta["fingerprint"], chunk_text_fp, drift_label)
            self.assertNotEqual(
                drift_meta["input_manifest_fingerprint"], expected_fp, drift_label
            )

            with self.assertRaises(contracts.RagError, msg=drift_label) as sem_ctx:
                service.query(
                    drift_mem,
                    "",
                    filters={"project": "proj-alpha"},
                    chunk_ids=[target_cid],
                    mode="expand",
                    expected_fingerprint=expected_fp,
                    docs_path=docs_dir,
                    read_only=True,
                )
            self.assertEqual(
                sem_ctx.exception.code, contracts.ERR_INDEX_UNAVAILABLE, drift_label
            )
            self.assertEqual(sem_ctx.exception.exit_code, 2, drift_label)

        # AC-ASSERT: RHO_S06_1 舊版無 input_manifest_fingerprint 之索引自動退回比對 chunk fingerprint
        legacy_mem = InMemoryBackend()
        indexer.build_index(
            None,
            [
                (fx["alpha_profile"], fx["alpha_corpus"]),
                (fx["beta_profile"], fx["beta_corpus"]),
            ],
            backend_factory=lambda: legacy_mem,
        )
        legacy_mem._meta.pop("input_manifest_fingerprint", None)
        legacy_prev = service.query(
            legacy_mem,
            "lookup_preview_token",
            filters={"project": "proj-alpha", "include_inactive": True},
            limit=10,
            docs_path=docs_dir,
            mode="preview",
            preview_chars=40,
            read_only=True,
        )
        self.assertIsNone(legacy_prev["index"].get("input_manifest_fingerprint"))
        self.assertEqual(
            legacy_prev.get("expand_fingerprint"), legacy_prev["index"]["fingerprint"]
        )
        legacy_exp = service.query(
            legacy_mem,
            "",
            filters={"project": "proj-alpha"},
            chunk_ids=[target_cid],
            mode="expand",
            expected_fingerprint=legacy_prev["expand_fingerprint"],
            docs_path=docs_dir,
            read_only=True,
        )
        self.assertEqual(legacy_exp["result"], contracts.RESULT_HITS)
        self.assertEqual(legacy_exp["hits"][0]["chunk_id"], target_cid)
        legacy_bad_fp = (
            "0" * 64 if legacy_prev["expand_fingerprint"] != "0" * 64 else "f" * 64
        )
        with self.assertRaises(contracts.RagError) as legacy_err_ctx:
            service.query(
                legacy_mem,
                "",
                filters={"project": "proj-alpha"},
                chunk_ids=[target_cid],
                mode="expand",
                expected_fingerprint=legacy_bad_fp,
                docs_path=docs_dir,
                read_only=True,
            )
        self.assertEqual(
            legacy_err_ctx.exception.code, contracts.ERR_INDEX_UNAVAILABLE
        )
        self.assertEqual(legacy_err_ctx.exception.exit_code, 2)

        # Mutate corpus and rebuild index so fingerprint drifts
        with open(fx["alpha_shared_01_path"], "r", encoding="utf-8") as handle:
            original_md = handle.read()
        _write_text(
            fx["alpha_shared_01_path"],
            original_md.replace(
                "ALPHA_UNIQUE_LONG_BODY_TAIL_MARKER",
                "ALPHA_REBUILT_CORPUS_BODY_TAIL_MARKER",
            ),
        )
        rebuilt = indexer.build_index(
            db_path,
            [
                (fx["alpha_profile"], fx["alpha_corpus"]),
                (fx["beta_profile"], fx["beta_corpus"]),
            ],
        )
        self.assertNotEqual(rebuilt["fingerprint"], expected_fp)

        # AC-ASSERT: RHO_S06_1 索引重建致指紋漂移後 expand 拋出 INDEX_UNAVAILABLE（exit_code=2）
        with self.assertRaises(contracts.RagError) as drift_ctx:
            service.query(
                db_path,
                "",
                filters={"project": "proj-alpha"},
                chunk_ids=[target_cid],
                mode="expand",
                expected_fingerprint=expected_fp,
                docs_path=docs_dir,
                read_only=True,
            )
        self.assertEqual(drift_ctx.exception.code, contracts.ERR_INDEX_UNAVAILABLE)
        self.assertEqual(drift_ctx.exception.exit_code, 2)
        self.assertIn("fingerprint", drift_ctx.exception.message.lower())

    def test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling(
        self,
    ) -> None:
        record_data_source(
            "RHO_S06_2",
            "test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling",
            "fake",
            "Subprocess rag.py CLI and in-memory stdio ReadOnlyMcpServer with baseline parity, optional params, and invalid input rejection",
        )

        # 1) Static read-only contract and tools/list schema check
        # AC-ASSERT: RHO_S06_2 MCP 原始碼維持唯讀契約且不含任何寫入禁用字串
        forbidden_tokens = (
            "build_index",
            "rebuild",
            "writeback",
            "stage_draft",
            "check_draft",
            "sqlite3.connect",
        )
        for mod_path in (MCP_SERVER_MODULE, RAG_MCP):
            with open(mod_path, "r", encoding="utf-8") as handle:
                src_text = handle.read()
            for tok in forbidden_tokens:
                self.assertNotIn(tok, src_text, f"{tok} found in {mod_path}")

        acme_db = os.path.join(self.work_dir, "acme_baseline.sqlite")
        indexer.build_index(acme_db, [(self.acme_profile, ACME_CORPUS_PATH)])
        acme_sha_before = _sha256_file(acme_db)

        fx = self._build_dual_project_fixture()
        multi_db = fx["db_path"]
        docs_dir = fx["docs_dir"]
        multi_sha_before = _sha256_file(multi_db)

        resps, mcp_err = _call_mcp_stdio(
            acme_db,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {"protocolVersion": "2025-06-18"},
                },
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            ],
        )
        self.assertEqual(mcp_err, "")
        tools = resps[1]["result"]["tools"]
        # AC-ASSERT: RHO_S06_2 tools/list 嚴格維持兩工具 ["rag_query", "rag_verify"] 且 readOnlyHint 為 True
        self.assertEqual([t["name"] for t in tools], ["rag_query", "rag_verify"])
        for tool in tools:
            self.assertIs(tool.get("annotations", {}).get("readOnlyHint"), True)

        # 2) Default CLI & default MCP parity with service baseline byte-for-byte
        expected_q_json = contracts.canonical_json(
            service.query(acme_db, "FTS5", limit=2, read_only=True)
        )
        expected_v_json = contracts.canonical_json(
            service.verify(acme_db, read_only=True)
        )

        cli_q = _run_cli(["query", "--db", acme_db, "--text", "FTS5", "--limit", "2"])
        self.assertEqual(cli_q.returncode, 0, cli_q.stderr)
        self.assertEqual(cli_q.stderr, "")
        self.assertEqual(cli_q.stdout, expected_q_json + "\n")

        cli_v = _run_cli(["verify", "--db", acme_db])
        self.assertEqual(cli_v.returncode, 0, cli_v.stderr)
        self.assertEqual(cli_v.stderr, "")
        self.assertEqual(cli_v.stdout, expected_v_json + "\n")

        mcp_base_resps, mcp_base_err = _call_mcp_stdio(
            acme_db,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {"text": "FTS5", "limit": 2},
                    },
                },
                {
                    "jsonrpc": "2.0",
                    "id": 11,
                    "method": "tools/call",
                    "params": {"name": "rag_verify", "arguments": {}},
                },
            ],
        )
        self.assertEqual(mcp_base_err, "")
        # AC-ASSERT: RHO_S06_2 預設 CLI 與 MCP 查詢及驗證輸出與服務層基線逐位元組相等
        self.assertIs(mcp_base_resps[0]["result"]["isError"], False)
        self.assertEqual(
            mcp_base_resps[0]["result"]["content"][0]["text"], expected_q_json
        )
        self.assertIs(mcp_base_resps[1]["result"]["isError"], False)
        self.assertEqual(
            mcp_base_resps[1]["result"]["content"][0]["text"], expected_v_json
        )

        # 3) Optional parameters end-to-end parity across CLI and MCP
        def _assert_cli_mcp_query_parity(
            cli_args: list[str], mcp_args: dict[str, Any], label: str
        ) -> dict[str, Any]:
            proc = _run_cli(["query", "--db", multi_db, *cli_args])
            self.assertEqual(proc.returncode, 0, f"{label}: {proc.stderr}")
            self.assertEqual(proc.stderr, "", label)
            m_resps, m_err = _call_mcp_stdio(
                multi_db,
                [
                    {
                        "jsonrpc": "2.0",
                        "id": 1,
                        "method": "tools/call",
                        "params": {"name": "rag_query", "arguments": mcp_args},
                    }
                ],
            )
            self.assertEqual(m_err, "", label)
            self.assertIs(m_resps[0]["result"]["isError"], False, label)
            mcp_text = m_resps[0]["result"]["content"][0]["text"]
            self.assertEqual(proc.stdout, mcp_text + "\n", label)
            return json.loads(mcp_text)

        # AC-ASSERT: RHO_S06_2 CLI 與 MCP --compact / compact=True 一致且可無損還原預設輸出
        default_alpha_payload = _assert_cli_mcp_query_parity(
            [
                "--text",
                "lookup_preview_token",
                "--project",
                "proj-alpha",
                "--docs-path",
                docs_dir,
            ],
            {
                "text": "lookup_preview_token",
                "project": "proj-alpha",
                "docs_path": docs_dir,
            },
            "default_alpha",
        )
        compact_alpha_payload = _assert_cli_mcp_query_parity(
            [
                "--text",
                "lookup_preview_token",
                "--project",
                "proj-alpha",
                "--docs-path",
                docs_dir,
                "--compact",
            ],
            {
                "text": "lookup_preview_token",
                "project": "proj-alpha",
                "docs_path": docs_dir,
                "compact": True,
            },
            "compact_alpha",
        )
        self.assertEqual(compact_alpha_payload.get("compact_format"), 1)
        from ragcore import compact as compact_mod

        self.assertEqual(
            contracts.canonical_json(
                compact_mod.expand_compact_query_result(compact_alpha_payload)
            ),
            contracts.canonical_json(default_alpha_payload),
        )

        # AC-ASSERT: RHO_S06_2 CLI 與 MCP --doc-id / --chunk-id / --entry-id 精確查詢一致
        doc_payload = _assert_cli_mcp_query_parity(
            ["--project", "proj-alpha", "--doc-id", "SHARED-01", "--docs-path", docs_dir],
            {"project": "proj-alpha", "doc_id": "SHARED-01", "docs_path": docs_dir},
            "doc_id",
        )
        self.assertTrue(
            all(
                h["project"] == "proj-alpha" and h["doc_id"] == "SHARED-01"
                for h in doc_payload["hits"]
            )
        )

        chunk_payload = _assert_cli_mcp_query_parity(
            [
                "--project",
                "proj-alpha",
                "--chunk-id",
                "proj-alpha:SHARED-01#0",
                "--docs-path",
                docs_dir,
            ],
            {
                "project": "proj-alpha",
                "chunk_id": "proj-alpha:SHARED-01#0",
                "docs_path": docs_dir,
            },
            "chunk_id",
        )
        self.assertEqual(len(chunk_payload["hits"]), 1)
        self.assertEqual(chunk_payload["hits"][0]["chunk_id"], "proj-alpha:SHARED-01#0")

        entry_payload = _assert_cli_mcp_query_parity(
            [
                "--project",
                "proj-beta",
                "--entry-id",
                "DEC-SHARED-01",
                "--docs-path",
                docs_dir,
            ],
            {"project": "proj-beta", "entry_id": "DEC-SHARED-01", "docs_path": docs_dir},
            "entry_id",
        )
        self.assertEqual(len(entry_payload["hits"]), 1)
        self.assertEqual(entry_payload["hits"][0]["project"], "proj-beta")
        self.assertIn("BETA_ONLY_DECISION", entry_payload["hits"][0]["snippet"])

        # AC-ASSERT: RHO_S06_2 CLI 與 MCP --mode preview / expand 一致並於指紋不符時回傳 INDEX_UNAVAILABLE
        prev_payload = _assert_cli_mcp_query_parity(
            [
                "--text",
                "lookup_preview_token",
                "--project",
                "proj-alpha",
                "--docs-path",
                docs_dir,
                "--mode",
                "preview",
                "--preview-chars",
                "40",
            ],
            {
                "text": "lookup_preview_token",
                "project": "proj-alpha",
                "docs_path": docs_dir,
                "mode": "preview",
                "preview_chars": 40,
            },
            "preview",
        )
        self.assertEqual(prev_payload["mode"], "preview")
        self.assertIs(prev_payload["citable"], False)
        self.assertEqual(
            prev_payload.get("expand_fingerprint"),
            prev_payload["index"]["input_manifest_fingerprint"],
        )

        fp = prev_payload["expand_fingerprint"]
        exp_payload = _assert_cli_mcp_query_parity(
            [
                "--project",
                "proj-alpha",
                "--chunk-id",
                "proj-alpha:SHARED-01#0",
                "--docs-path",
                docs_dir,
                "--mode",
                "expand",
                "--expected-fingerprint",
                fp,
            ],
            {
                "project": "proj-alpha",
                "chunk_id": "proj-alpha:SHARED-01#0",
                "docs_path": docs_dir,
                "mode": "expand",
                "expected_fingerprint": fp,
            },
            "expand",
        )
        self.assertEqual(len(exp_payload["hits"]), 1)
        self.assertIn(
            "ALPHA_UNIQUE_LONG_BODY_TAIL_MARKER", exp_payload["hits"][0]["snippet"]
        )

        # Fingerprint mismatch on expand
        bad_fp = "f" * 64 if fp != "f" * 64 else "0" * 64
        cli_drift = _run_cli(
            [
                "query",
                "--db",
                multi_db,
                "--project",
                "proj-alpha",
                "--chunk-id",
                "proj-alpha:SHARED-01#0",
                "--mode",
                "expand",
                "--expected-fingerprint",
                bad_fp,
            ]
        )
        self.assertEqual(cli_drift.returncode, 2)
        drift_lines = cli_drift.stderr.strip().splitlines()
        self.assertEqual(len(drift_lines), 1)
        self.assertTrue(drift_lines[0].startswith("INDEX_UNAVAILABLE: "))
        self.assertNotIn(self.work_dir, cli_drift.stderr)
        self.assertNotIn(REPO_ROOT, cli_drift.stderr)
        self.assertIsNone(_ABS_PATH_CHECK_RE.search(cli_drift.stderr))

        mcp_drift_resps, _ = _call_mcp_stdio(
            multi_db,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 21,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {
                            "project": "proj-alpha",
                            "chunk_id": "proj-alpha:SHARED-01#0",
                            "mode": "expand",
                            "expected_fingerprint": bad_fp,
                        },
                    },
                }
            ],
        )
        self.assertIs(mcp_drift_resps[0]["result"]["isError"], True)
        mcp_drift_err = mcp_drift_resps[0]["result"]["content"][0]["text"]
        self.assertIn("INDEX_UNAVAILABLE:", mcp_drift_err)
        self.assertNotIn(self.work_dir, mcp_drift_err)
        self.assertNotIn(REPO_ROOT, mcp_drift_err)
        self.assertIsNone(_ABS_PATH_CHECK_RE.search(mcp_drift_err))

        # AC-ASSERT: RHO_S06_2 rag_verify / rag.py verify 支援 citation_eligibility 與唯讀 check_stale
        cli_cit = _run_cli(
            [
                "verify",
                "--db",
                multi_db,
                "--project",
                "proj-alpha",
                "--doc-id",
                "SHARED-01",
                "--docs-path",
                docs_dir,
                "--citation-eligibility",
            ]
        )
        self.assertEqual(cli_cit.returncode, 0, cli_cit.stderr)
        mcp_cit_resps, _ = _call_mcp_stdio(
            multi_db,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 22,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_verify",
                        "arguments": {
                            "project": "proj-alpha",
                            "doc_id": "SHARED-01",
                            "docs_path": docs_dir,
                            "include_citation_eligibility": True,
                        },
                    },
                }
            ],
        )
        self.assertIs(mcp_cit_resps[0]["result"]["isError"], False)
        mcp_cit_text = mcp_cit_resps[0]["result"]["content"][0]["text"]
        self.assertEqual(cli_cit.stdout, mcp_cit_text + "\n")
        cit_payload = json.loads(mcp_cit_text)
        self.assertIn("citation_eligibility", cit_payload["documents"][0])
        self.assertIn("entries", cit_payload["documents"][0])

        corpora_specs = [
            f"{fx['alpha_profile_path']}:{fx['alpha_corpus']}",
            f"{fx['beta_profile_path']}:{fx['beta_corpus']}",
        ]
        cli_stale = _run_cli(
            [
                "verify",
                "--db",
                multi_db,
                "--docs-path",
                docs_dir,
                "--check-stale",
                "--corpus",
                corpora_specs[0],
                "--corpus",
                corpora_specs[1],
            ]
        )
        self.assertEqual(cli_stale.returncode, 0, cli_stale.stderr)
        mcp_stale_resps, _ = _call_mcp_stdio(
            multi_db,
            [
                {
                    "jsonrpc": "2.0",
                    "id": 23,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_verify",
                        "arguments": {
                            "docs_path": docs_dir,
                            "check_stale": True,
                            "corpora": corpora_specs,
                        },
                    },
                }
            ],
        )
        self.assertIs(mcp_stale_resps[0]["result"]["isError"], False)
        mcp_stale_text = mcp_stale_resps[0]["result"]["content"][0]["text"]
        self.assertEqual(cli_stale.stdout, mcp_stale_text + "\n")
        stale_payload = json.loads(mcp_stale_text)
        self.assertFalse(stale_payload["staleness"]["stale"])
        self.assertEqual(stale_payload["staleness"]["reasons"], [])

        # 4) Invalid params / unknown keys / wrong types rejected cleanly without path leaks
        # AC-ASSERT: RHO_S06_2 CLI 非法參數回傳退出碼 64 與單行無絕對路徑 USAGE_ERROR
        invalid_cli_cases = [
            ["query", "--db", multi_db, "--text", "lookup_preview_token", "--unknown-flag"],
            ["query", "--db", multi_db, "--text", "lookup_preview_token", "--mode", "bogus"],
            ["query", "--db", multi_db, "--doc-id", "SHARED-01"],
            [
                "query",
                "--db",
                multi_db,
                "--project",
                "proj-alpha",
                "--chunk-id",
                "proj-alpha:SHARED-01#0",
                "--mode",
                "expand",
            ],
            ["query", "--db", multi_db],
        ]
        for bad_args in invalid_cli_cases:
            bad_proc = _run_cli(bad_args)
            self.assertEqual(bad_proc.returncode, 64, f"args={bad_args!r}")
            err_lines = bad_proc.stderr.strip().splitlines()
            self.assertEqual(len(err_lines), 1, f"args={bad_args!r}")
            self.assertTrue(
                err_lines[0].startswith("USAGE_ERROR: "), f"args={bad_args!r}"
            )
            self.assertNotIn(self.work_dir, bad_proc.stderr)
            self.assertNotIn(REPO_ROOT, bad_proc.stderr)
            self.assertIsNone(_ABS_PATH_CHECK_RE.search(bad_proc.stderr))

        # AC-ASSERT: RHO_S06_2 MCP 非物件 params 回傳 -32602，工具未知欄位／錯型別／缺必填回傳 isError 且無路徑外洩
        mcp_err_requests = [
            {
                "jsonrpc": "2.0",
                "id": 100,
                "method": "tools/call",
                "params": ["not-an-object"],
            },
            {
                "jsonrpc": "2.0",
                "id": 101,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {"text": "x", "unknown_key": 1},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 102,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {"text": "x", "compact": "yes"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 103,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {"text": "x", "limit": "bad"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 104,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {"text": "x", "mode": "bogus"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 105,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {"doc_id": "SHARED-01"},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 106,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {
                        "project": "proj-alpha",
                        "chunk_id": "proj-alpha:SHARED-01#0",
                        "mode": "expand",
                    },
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 107,
                "method": "tools/call",
                "params": {
                    "name": "rag_query",
                    "arguments": {},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 108,
                "method": "tools/call",
                "params": {
                    "name": "rag_verify",
                    "arguments": {"include_citation_eligibility": 123},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 109,
                "method": "tools/call",
                "params": {
                    "name": "rag_verify",
                    "arguments": {"unknown_key": 1},
                },
            },
            {
                "jsonrpc": "2.0",
                "id": 110,
                "method": "tools/call",
                "params": {
                    "name": "rag_verify",
                    "arguments": {"check_stale": True},
                },
            },
        ]
        mcp_err_resps, mcp_err_stderr = _call_mcp_stdio(multi_db, mcp_err_requests)
        self.assertEqual(mcp_err_stderr, "")
        self.assertEqual(len(mcp_err_resps), len(mcp_err_requests))

        self.assertEqual(mcp_err_resps[0]["error"]["code"], INVALID_PARAMS)
        for resp in mcp_err_resps[1:]:
            self.assertIs(resp["result"]["isError"], True, resp)
            err_text = resp["result"]["content"][0]["text"]
            self.assertIn("USAGE_ERROR:", err_text, resp)
            self.assertNotIn(self.work_dir, err_text)
            self.assertNotIn(REPO_ROOT, err_text)
            self.assertIsNone(_ABS_PATH_CHECK_RE.search(err_text))

        # Read-only proof: DB files unchanged and no sqlite sidecars created
        self.assertEqual(_sha256_file(acme_db), acme_sha_before)
        self.assertEqual(_sha256_file(multi_db), multi_sha_before)
        for db_file in (acme_db, multi_db):
            for suffix in ("-wal", "-shm", "-journal"):
                self.assertFalse(os.path.exists(db_file + suffix))


if __name__ == "__main__":
    unittest.main()
