"""BDD acceptance tests for input manifest fingerprint and read-only staleness check (RHO_S02)."""

from __future__ import annotations

import builtins
import copy
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from typing import Any
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import (  # noqa: E402
    cli,
    contracts,
    corpus,
    indexer,
    profile,
    provenance,
    service,
    sourceverify,
)
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.storage_sqlite import SqliteFtsStorage  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
RAG_CLI = os.path.join(RAG_LIB_DIR, "rag.py")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_PATH = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")

_FROZEN_PRE_M1_INDEX_JSON = (
    '{\n'
    '  "chunk_count": 27,\n'
    '  "doc_count": 6,\n'
    '  "fingerprint": "618e28f152ba794d2aba60bdeadbeabfa2f121e752e6d29ca78b842f8d827c28",\n'
    '  "projects": [\n'
    '    "acme-notes"\n'
    '  ],\n'
    '  "schema_version": 1,\n'
    '  "skipped": [\n'
    '    {\n'
    '      "path": "notes/README.md",\n'
    '      "reason": "NO_FRONTMATTER"\n'
    '    }\n'
    '  ]\n'
    '}\n'
)

_FROZEN_PRE_M1_QUERY_JSON = (
    '{\n'
    '  "hits": [\n'
    '    {\n'
    '      "chunk_id": "acme-notes:ACME-002#0",\n'
    '      "doc_id": "ACME-002",\n'
    '      "document_type": "adr",\n'
    '      "path": "notes/adr/ACME-002-fts5-engine.md",\n'
    '      "presentation": "active",\n'
    '      "project": "acme-notes",\n'
    '      "rank": 1,\n'
    '      "score": 2.882963,\n'
    '      "snippet": "# ACME-002：SQLite FTS5 離線檢索架構",\n'
    '      "sources": [\n'
    '        {\n'
    '          "commit": null,\n'
    '          "id": "S01",\n'
    '          "kind": "local_owner_doc",\n'
    '          "lines": "L10-L45",\n'
    '          "path": null,\n'
    '          "ref": "acme-fts5-benchmark.md",\n'
    '          "role": "benchmark",\n'
    '          "verification": {\n'
    '            "path": "acme-fts5-benchmark.md",\n'
    '            "reason": "docs-path-missing",\n'
    '            "state": "SOURCE_UNAVAILABLE"\n'
    '          }\n'
    '        }\n'
    '      ],\n'
    '      "status": "approved",\n'
    '      "superseded_by": [],\n'
    '      "supersedes": [\n'
    '        "ACME-001"\n'
    '      ],\n'
    '      "title": "改用 SQLite FTS5 作為離線檢索後端",\n'
    '      "verification_state": "SOURCE_UNAVAILABLE"\n'
    '    },\n'
    '    {\n'
    '      "chunk_id": "acme-notes:ACME-002#2",\n'
    '      "doc_id": "ACME-002",\n'
    '      "document_type": "adr",\n'
    '      "path": "notes/adr/ACME-002-fts5-engine.md",\n'
    '      "presentation": "active",\n'
    '      "project": "acme-notes",\n'
    '      "rank": 2,\n'
    '      "score": 1.99053,\n'
    '      "snippet": "```decision\\nid: \\"ACME-DEC-002\\"\\nstatement: \\"採用內建 SQLite FTS5 搭配單字 CJK 與 ASCII 混合切詞建置決定性離線索引\\"\\nstatus: \\"approved\\"\\nsuperseded_by: null\\nsources: [S01]\\nscope:\\n  area: \\"search-engine\\"\\n```",\n'
    '      "sources": [\n'
    '        {\n'
    '          "commit": null,\n'
    '          "id": "S01",\n'
    '          "kind": "local_owner_doc",\n'
    '          "lines": "L10-L45",\n'
    '          "path": null,\n'
    '          "ref": "acme-fts5-benchmark.md",\n'
    '          "role": "benchmark",\n'
    '          "verification": {\n'
    '            "path": "acme-fts5-benchmark.md",\n'
    '            "reason": "docs-path-missing",\n'
    '            "state": "SOURCE_UNAVAILABLE"\n'
    '          }\n'
    '        }\n'
    '      ],\n'
    '      "status": "approved",\n'
    '      "superseded_by": [],\n'
    '      "supersedes": [\n'
    '        "ACME-001",\n'
    '        "ACME-DEC-001"\n'
    '      ],\n'
    '      "title": "改用 SQLite FTS5 作為離線檢索後端",\n'
    '      "verification_state": "SOURCE_UNAVAILABLE"\n'
    '    }\n'
    '  ],\n'
    '  "index": {\n'
    '    "fingerprint": "618e28f152ba794d2aba60bdeadbeabfa2f121e752e6d29ca78b842f8d827c28",\n'
    '    "projects": [\n'
    '      "acme-notes"\n'
    '    ],\n'
    '    "schema_version": 1\n'
    '  },\n'
    '  "query": {\n'
    '    "filters": {\n'
    '      "document_type": null,\n'
    '      "include_inactive": false,\n'
    '      "project": null,\n'
    '      "status": null\n'
    '    },\n'
    '    "limit": 2,\n'
    '    "text": "FTS5"\n'
    '  },\n'
    '  "result": "HITS",\n'
    '  "warnings": [\n'
    '    {\n'
    '      "code": "SOURCE_UNAVAILABLE",\n'
    '      "doc_id": "ACME-002",\n'
    '      "source_id": "S01"\n'
    '    }\n'
    '  ]\n'
    '}\n'
)

_FROZEN_PRE_M1_VERIFY_JSON = (
    '{\n'
    '  "documents": [\n'
    '    {\n'
    '      "doc_id": "ACME-001",\n'
    '      "document_type": "adr",\n'
    '      "path": "notes/adr/ACME-001-legacy-search.md",\n'
    '      "project": "acme-notes",\n'
    '      "sources": [\n'
    '        {\n'
    '          "commit": null,\n'
    '          "id": "S01",\n'
    '          "kind": "local_owner_doc",\n'
    '          "lines": "L1-L20",\n'
    '          "path": null,\n'
    '          "ref": "acme-search-v1.md",\n'
    '          "role": "legacy-decision",\n'
    '          "verification": {\n'
    '            "path": "acme-search-v1.md",\n'
    '            "reason": "docs-path-missing",\n'
    '            "state": "SOURCE_UNAVAILABLE"\n'
    '          }\n'
    '        }\n'
    '      ],\n'
    '      "status": "superseded",\n'
    '      "title": "採用純文字掃描進行筆記檢索",\n'
    '      "verification_state": "SOURCE_UNAVAILABLE"\n'
    '    },\n'
    '    {\n'
    '      "doc_id": "ACME-002",\n'
    '      "document_type": "adr",\n'
    '      "path": "notes/adr/ACME-002-fts5-engine.md",\n'
    '      "project": "acme-notes",\n'
    '      "sources": [\n'
    '        {\n'
    '          "commit": null,\n'
    '          "id": "S01",\n'
    '          "kind": "local_owner_doc",\n'
    '          "lines": "L10-L45",\n'
    '          "path": null,\n'
    '          "ref": "acme-fts5-benchmark.md",\n'
    '          "role": "benchmark",\n'
    '          "verification": {\n'
    '            "path": "acme-fts5-benchmark.md",\n'
    '            "reason": "docs-path-missing",\n'
    '            "state": "SOURCE_UNAVAILABLE"\n'
    '          }\n'
    '        }\n'
    '      ],\n'
    '      "status": "approved",\n'
    '      "title": "改用 SQLite FTS5 作為離線檢索後端",\n'
    '      "verification_state": "SOURCE_UNAVAILABLE"\n'
    '    },\n'
    '    {\n'
    '      "doc_id": "ACME-003",\n'
    '      "document_type": "runbook",\n'
    '      "path": "notes/runbooks/ACME-003-reindex.md",\n'
    '      "project": "acme-notes",\n'
    '      "sources": [],\n'
    '      "status": "approved",\n'
    '      "title": "離線索引重建與一致性檢查手冊",\n'
    '      "verification_state": "not-applicable"\n'
    '    },\n'
    '    {\n'
    '      "doc_id": "ACME-004",\n'
    '      "document_type": "note",\n'
    '      "path": "notes/notes/ACME-004-cjk-tokenizer.md",\n'
    '      "project": "acme-notes",\n'
    '      "sources": [],\n'
    '      "status": "draft",\n'
    '      "title": "繁體中文與混合術語切詞筆記",\n'
    '      "verification_state": "not-applicable"\n'
    '    },\n'
    '    {\n'
    '      "doc_id": "ACME-005",\n'
    '      "document_type": "note",\n'
    '      "path": "notes/notes/ACME-005-old-cache.md",\n'
    '      "project": "acme-notes",\n'
    '      "sources": [],\n'
    '      "status": "deprecated",\n'
    '      "title": "舊版記憶體快取層停用公告",\n'
    '      "verification_state": "not-applicable"\n'
    '    },\n'
    '    {\n'
    '      "doc_id": "ACME-006",\n'
    '      "document_type": "adr",\n'
    '      "path": "notes/adr/ACME-006-decision-ledger.md",\n'
    '      "project": "acme-notes",\n'
    '      "sources": [\n'
    '        {\n'
    '          "commit": null,\n'
    '          "id": "S01",\n'
    '          "kind": "local_owner_doc",\n'
    '          "lines": "L1-L30",\n'
    '          "path": null,\n'
    '          "ref": "acme-ledger-notes.md",\n'
    '          "role": "ledger",\n'
    '          "verification": {\n'
    '            "path": "acme-ledger-notes.md",\n'
    '            "reason": "docs-path-missing",\n'
    '            "state": "SOURCE_UNAVAILABLE"\n'
    '          }\n'
    '        }\n'
    '      ],\n'
    '      "status": "approved",\n'
    '      "title": "工程決策條目總帳",\n'
    '      "verification_state": "SOURCE_UNAVAILABLE"\n'
    '    }\n'
    '  ],\n'
    '  "has_violation": false,\n'
    '  "index": {\n'
    '    "fingerprint": "618e28f152ba794d2aba60bdeadbeabfa2f121e752e6d29ca78b842f8d827c28",\n'
    '    "projects": [\n'
    '      "acme-notes"\n'
    '    ],\n'
    '    "schema_version": 1\n'
    '  },\n'
    '  "ok": false,\n'
    '  "warnings": [\n'
    '    {\n'
    '      "code": "SOURCE_UNAVAILABLE",\n'
    '      "doc_id": "ACME-001",\n'
    '      "source_id": "S01"\n'
    '    },\n'
    '    {\n'
    '      "code": "SOURCE_UNAVAILABLE",\n'
    '      "doc_id": "ACME-002",\n'
    '      "source_id": "S01"\n'
    '    },\n'
    '    {\n'
    '      "code": "SOURCE_UNAVAILABLE",\n'
    '      "doc_id": "ACME-006",\n'
    '      "source_id": "S01"\n'
    '    }\n'
    '  ]\n'
    '}\n'
)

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


def _sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _write_text(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


def _offline_env() -> dict[str, str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["RAG_HARNESS_OFFLINE"] = "1"
    return env


def _doc_201_content(
    *,
    doc_status: str = "draft",
    entry_status: str = "draft",
    supersedes: str = "[]",
    superseded_by: str = "null",
    source_summary: str = "Initial owner approval",
) -> str:
    return f"""---
title: "清單指紋測試文件一"
doc_id: "ACME-201"
document_type: "adr"
status: "{doc_status}"
owner: "acme-team"
supersedes: {supersedes}
sources:
  - id: "S01"
    kind: "owner_statement"
    date: "2026-10-01"
    channel: "meeting"
    role: "confirmed-decision"
    summary: "{source_summary}"
---

## 測試段落

manifest_probe_token 用於驗證輸入清單指紋。

```decision
id: "ACME-DEC-201"
statement: "manifest_probe_token 決定條目"
status: "{entry_status}"
superseded_by: {superseded_by}
sources: [S01]
scope:
  area: "manifest"
```
"""


def _doc_202_content() -> str:
    return """---
title: "清單指紋測試文件二"
doc_id: "ACME-202"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "owner_statement"
    date: "2026-10-02"
    channel: "review"
    role: "confirmed-decision"
    summary: "Baseline doc 202"
---

## 第二份文件

manifest_second_token 測試增刪檔案過期偵測。
"""


class TestRagInputManifest(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("AC-MISSING: SQLite FTS5 extension unavailable")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-manifest"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def _create_base_corpus(self, corpus_dir: str) -> tuple[str, str]:
        doc_201 = _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-201.md"),
            _doc_201_content(),
        )
        doc_202 = _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-202.md"),
            _doc_202_content(),
        )
        return doc_201, doc_202

    def _assert_default_outputs_match_frozen_pre_m1_baseline(
        self, label: str
    ) -> None:
        base_dir = os.path.join(self.work_dir, f"frozen_baseline_{label}")
        os.makedirs(base_dir, exist_ok=True)
        svc_db = os.path.join(base_dir, "svc.sqlite")
        cli_db = os.path.join(base_dir, "cli.sqlite")

        svc_index = indexer.build_index(
            svc_db, [(self.acme_profile, ACME_CORPUS_PATH)]
        )
        self.assertEqual(
            contracts.canonical_json(svc_index) + "\n",
            _FROZEN_PRE_M1_INDEX_JSON,
        )
        svc_query = service.query(svc_db, "FTS5", limit=2, read_only=True)
        self.assertEqual(
            contracts.canonical_json(svc_query) + "\n",
            _FROZEN_PRE_M1_QUERY_JSON,
        )
        svc_verify = service.verify(svc_db, read_only=True)
        self.assertEqual(
            contracts.canonical_json(svc_verify) + "\n",
            _FROZEN_PRE_M1_VERIFY_JSON,
        )

        env = _offline_env()
        idx_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "index",
                "--db",
                cli_db,
                "--corpus",
                f"{ACME_PROFILE_PATH}:{ACME_CORPUS_PATH}",
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(idx_proc.returncode, 0, idx_proc.stderr)
        self.assertEqual(idx_proc.stdout, _FROZEN_PRE_M1_INDEX_JSON)

        qry_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "query",
                "--db",
                cli_db,
                "--text",
                "FTS5",
                "--limit",
                "2",
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(qry_proc.returncode, 0, qry_proc.stderr)
        self.assertEqual(qry_proc.stdout, _FROZEN_PRE_M1_QUERY_JSON)

        vrf_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "verify",
                "--db",
                cli_db,
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        self.assertEqual(vrf_proc.returncode, 0, vrf_proc.stderr)
        self.assertEqual(vrf_proc.stdout, _FROZEN_PRE_M1_VERIFY_JSON)

    def test_default_outputs_match_frozen_pre_m1_baseline_snapshots(self) -> None:
        self._assert_default_outputs_match_frozen_pre_m1_baseline("standalone")

    def test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift(
        self,
    ) -> None:
        record_data_source(
            "RHO_S02_1",
            "test_rag_manifest.TestRagInputManifest::test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift",
            "fake",
            "Synthetic corpus with frontmatter and decision fenced-entry mutated across 7 drift scenarios",
        )

        # AC-ASSERT: RHO_S02_1 corpus 與 profile 須定義規則版本常數
        self.assertTrue(hasattr(corpus, "CORPUS_PARSER_VERSION"))
        self.assertTrue(hasattr(corpus, "CHUNKING_RULE_VERSION"))
        self.assertTrue(hasattr(profile, "PROFILE_RULE_VERSION"))

        corpus_dir = os.path.join(self.work_dir, "corpus")
        doc_201_path, doc_202_path = self._create_base_corpus(corpus_dir)
        prof = copy.deepcopy(self.acme_profile)

        db_path = os.path.join(self.work_dir, "manifest.sqlite")
        default_summary = indexer.build_index(db_path, [(prof, corpus_dir)])
        loaded = corpus.load_corpus(prof, corpus_dir)

        # AC-ASSERT: RHO_S02_1 預設 build_index 輸出鍵集合嚴格維持基線 6 鍵相容
        self.assertEqual(
            set(default_summary.keys()),
            {
                "projects",
                "doc_count",
                "chunk_count",
                "fingerprint",
                "schema_version",
                "skipped",
            },
        )
        self.assertEqual(
            set(loaded.keys()),
            {"documents", "chunks", "skipped"},
        )

        # AC-ASSERT: RHO_S02_1 保留既有片段文字 fingerprint 語意不變
        self.assertEqual(
            default_summary["fingerprint"],
            indexer.compute_corpus_fingerprint(loaded["chunks"]),
        )

        summary = indexer.build_index(
            db_path, [(prof, corpus_dir)], include_manifest=True
        )
        self.assertEqual(summary["fingerprint"], default_summary["fingerprint"])

        q_res = service.query(db_path, "manifest_probe_token")
        v_res = service.verify(db_path)
        # AC-ASSERT: RHO_S02_1 預設 query 與 verify 的 index 鍵集合與頂層／項目鍵集合嚴格相容
        self.assertEqual(
            set(q_res.keys()),
            {"query", "result", "index", "hits", "warnings"},
        )
        self.assertEqual(
            set(q_res["index"].keys()),
            {"fingerprint", "schema_version", "projects"},
        )
        self.assertTrue(q_res["hits"])
        self.assertEqual(
            set(q_res["hits"][0].keys()),
            {
                "rank",
                "score",
                "project",
                "doc_id",
                "chunk_id",
                "title",
                "path",
                "document_type",
                "status",
                "presentation",
                "snippet",
                "sources",
                "supersedes",
                "superseded_by",
                "verification_state",
            },
        )
        self.assertEqual(
            set(v_res.keys()),
            {"index", "documents", "warnings", "ok", "has_violation"},
        )
        self.assertEqual(
            set(v_res["index"].keys()),
            {"fingerprint", "schema_version", "projects"},
        )
        self.assertTrue(v_res["documents"])
        self.assertEqual(
            set(v_res["documents"][0].keys()),
            {
                "project",
                "doc_id",
                "path",
                "title",
                "document_type",
                "status",
                "sources",
                "verification_state",
            },
        )

        # AC-ASSERT: RHO_S02_1 summary 與 ro.meta() 包含 64 碼十六進位 input_manifest_fingerprint 且不含絕對路徑
        self.assertIn("input_manifest_fingerprint", summary)
        self.assertRegex(summary["input_manifest_fingerprint"], r"^[0-9a-f]{64}$")

        ro = SqliteFtsStorage(db_path, read_only=True)
        try:
            meta = ro.meta()
        finally:
            ro.close()
        self.assertEqual(
            meta.get("input_manifest_fingerprint"),
            summary["input_manifest_fingerprint"],
        )
        meta_json = contracts.canonical_json(meta)
        self.assertNotIn(self.work_dir, meta_json)
        self.assertNotIn(corpus_dir, meta_json)

        mem_backend = InMemoryBackend()
        mem_default_summary = indexer.build_index(
            None, [(prof, corpus_dir)], backend_factory=lambda: mem_backend
        )
        self.assertEqual(
            set(mem_default_summary.keys()),
            {
                "projects",
                "doc_count",
                "chunk_count",
                "fingerprint",
                "schema_version",
                "skipped",
            },
        )
        self.assertEqual(
            mem_backend.meta().get("input_manifest_fingerprint"),
            summary["input_manifest_fingerprint"],
        )
        mem_summary = indexer.build_index(
            None,
            [(prof, corpus_dir)],
            backend_factory=lambda: mem_backend,
            include_manifest=True,
        )
        self.assertEqual(
            mem_summary["input_manifest_fingerprint"],
            summary["input_manifest_fingerprint"],
        )
        self.assertEqual(
            mem_backend.meta().get("input_manifest_fingerprint"),
            summary["input_manifest_fingerprint"],
        )

        check_fn = getattr(service, "check_stale", None)
        self.assertIsNotNone(check_fn, "service.check_stale is required")

        # AC-ASSERT: RHO_S02_1 未變更語料時 check_stale 回報 stale=False 與空 reasons
        fresh = check_fn(db_path, [(prof, corpus_dir)], read_only=True)
        self.assertFalse(fresh["stale"])
        self.assertEqual(fresh["reasons"], [])

        def _assert_stale(res: dict[str, Any], label: str) -> None:
            # AC-ASSERT: RHO_S02_1 任一輸入或規則變異皆回報 stale=True 與固定排序之非空 reasons
            self.assertTrue(res["stale"], f"expected stale=True for {label}")
            self.assertTrue(res["reasons"], f"expected non-empty reasons for {label}")
            self.assertEqual(
                res["reasons"],
                sorted(res["reasons"]),
                f"expected sorted reasons for {label}",
            )

        # 1a) Document frontmatter status: draft -> approved
        _write_text(doc_201_path, _doc_201_content(doc_status="approved"))
        _assert_stale(
            check_fn(db_path, [(prof, corpus_dir)], read_only=True),
            "doc_status_change",
        )
        # 1b) Fenced-entry status: draft -> approved
        _write_text(doc_201_path, _doc_201_content(entry_status="approved"))
        _assert_stale(
            check_fn(db_path, [(prof, corpus_dir)], read_only=True),
            "entry_status_change",
        )
        _write_text(doc_201_path, _doc_201_content())

        # 2) Modify sources
        _write_text(
            doc_201_path,
            _doc_201_content(source_summary="Updated owner approval"),
        )
        _assert_stale(
            check_fn(db_path, [(prof, corpus_dir)], read_only=True),
            "sources_change",
        )
        _write_text(doc_201_path, _doc_201_content())

        # 3) Modify supersedes / superseded_by
        _write_text(
            doc_201_path,
            _doc_201_content(supersedes='["ACME-202"]', superseded_by='"ACME-DEC-202"'),
        )
        _assert_stale(
            check_fn(db_path, [(prof, corpus_dir)], read_only=True),
            "supersede_change",
        )
        _write_text(doc_201_path, _doc_201_content())

        # 4) Add a new file
        added_path = _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-203.md"),
            """---
title: "新增測試文件"
doc_id: "ACME-203"
document_type: "adr"
status: "approved"
owner: "acme-team"
---

## 新增文件

added_file_token。
""",
        )
        _assert_stale(
            check_fn(db_path, [(prof, corpus_dir)], read_only=True),
            "file_added",
        )
        os.unlink(added_path)

        # 5) Delete an existing file
        os.unlink(doc_202_path)
        _assert_stale(
            check_fn(db_path, [(prof, corpus_dir)], read_only=True),
            "file_deleted",
        )
        _write_text(doc_202_path, _doc_202_content())

        # 6) Chunking rule version change
        with mock.patch.object(corpus, "CHUNKING_RULE_VERSION", 999):
            _assert_stale(
                check_fn(db_path, [(prof, corpus_dir)], read_only=True),
                "chunking_rule_version_change",
            )

        # 7) Profile configuration change
        prof_modified = copy.deepcopy(prof)
        prof_modified["display_name"] = "Acme Notes Modified"
        _assert_stale(
            check_fn(db_path, [(prof_modified, corpus_dir)], read_only=True),
            "profile_change",
        )

        # 8) Single-read TOCTOU defense during build_index
        toctou_corpus = os.path.join(self.work_dir, "toctou_corpus")
        toctou_doc = _write_text(
            os.path.join(toctou_corpus, "notes", "adr", "ACME-201.md"),
            _doc_201_content(doc_status="draft"),
        )
        toctou_db = os.path.join(self.work_dir, "toctou.sqlite")
        target_real = os.path.realpath(toctou_doc)
        approved_bytes = _doc_201_content(doc_status="approved").encode("utf-8")
        real_open = builtins.open
        read_count = 0

        def _racy_open(
            file: Any, mode: str = "r", *args: Any, **kwargs: Any
        ) -> Any:
            nonlocal read_count
            handle = real_open(file, mode, *args, **kwargs)
            try:
                is_target = (
                    isinstance(file, (str, os.PathLike))
                    and os.path.realpath(os.fspath(file)) == target_real
                )
            except OSError:
                is_target = False
            if is_target and "r" in mode and "+" not in mode:
                read_count += 1
                if read_count == 1:
                    with handle:
                        orig = handle.read()
                    with real_open(target_real, "wb") as mut_handle:
                        mut_handle.write(approved_bytes)
                    if "b" in mode:
                        return io.BytesIO(orig)
                    return io.StringIO(orig)
            return handle

        with mock.patch("builtins.open", side_effect=_racy_open):
            indexer.build_index(toctou_db, [(prof, toctou_corpus)])

        # AC-ASSERT: RHO_S02_1 build_index 僅讀取目標語料檔 1 次且可偵測建置後磁碟改寫過期
        self.assertEqual(read_count, 1)
        toctou_verify = service.verify(toctou_db)
        self.assertEqual(toctou_verify["documents"][0]["status"], "draft")
        _assert_stale(
            check_fn(toctou_db, [(prof, toctou_corpus)], read_only=True),
            "post_first_read_mutation",
        )

        # AC-ASSERT: RHO_S02_1 預設 index/query/verify 與 CLI stdout 逐位元組符合修改前固定基準快照
        self._assert_default_outputs_match_frozen_pre_m1_baseline("rho_s02_1")

    def test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only(
        self,
    ) -> None:
        record_data_source(
            "RHO_S02_2",
            "test_rag_manifest.TestRagInputManifest::test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only",
            "fake",
            "Legacy SQLite index stripped of input_manifest keys and rag.py CLI --check-stale read-only subprocess",
        )

        corpus_dir = os.path.join(self.work_dir, "corpus")
        self._create_base_corpus(corpus_dir)

        prof = copy.deepcopy(self.acme_profile)
        prof_path = os.path.join(self.work_dir, "acme-copy.profile.json")
        _write_text(prof_path, json.dumps(prof, ensure_ascii=False, indent=2) + "\n")

        fresh_db = os.path.join(self.work_dir, "fresh.sqlite")
        legacy_db = os.path.join(self.work_dir, "legacy.sqlite")
        indexer.build_index(fresh_db, [(prof, corpus_dir)])
        shutil.copyfile(fresh_db, legacy_db)

        conn = sqlite3.connect(legacy_db)
        try:
            conn.execute(
                "DELETE FROM meta WHERE key IN ('input_manifest_fingerprint', 'input_manifest')"
            )
            conn.commit()
        finally:
            conn.close()

        before_legacy_sha = _sha256_file(legacy_db)
        before_fresh_sha = _sha256_file(fresh_db)

        check_fn = getattr(service, "check_stale", None)
        self.assertIsNotNone(check_fn, "service.check_stale is required")

        # AC-ASSERT: RHO_S02_2 服務層對缺少清單指紋的舊版索引回報 missing_input_manifest 且不寫入 DB
        svc_legacy = check_fn(legacy_db, [(prof, corpus_dir)], read_only=True)
        self.assertTrue(svc_legacy["stale"])
        self.assertIn("missing_input_manifest", svc_legacy["reasons"])
        self.assertEqual(_sha256_file(legacy_db), before_legacy_sha)

        env = _offline_env()

        legacy_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "verify",
                "--db",
                legacy_db,
                "--check-stale",
                "--corpus",
                f"{prof_path}:{corpus_dir}",
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        # AC-ASSERT: RHO_S02_2 CLI 對舊版索引 --check-stale 退出碼 0、回報 missing_input_manifest 且檔案 SHA-256 不變
        self.assertEqual(legacy_proc.returncode, 0, legacy_proc.stderr)
        legacy_payload = json.loads(legacy_proc.stdout)
        self.assertTrue(legacy_payload["staleness"]["stale"])
        self.assertIn(
            "missing_input_manifest", legacy_payload["staleness"]["reasons"]
        )
        self.assertEqual(_sha256_file(legacy_db), before_legacy_sha)

        fresh_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "verify",
                "--db",
                fresh_db,
                "--check-stale",
                "--corpus",
                f"{prof_path}:{corpus_dir}",
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        # AC-ASSERT: RHO_S02_2 CLI 對最新索引 --check-stale 退出碼 0、stale=False 且檔案 SHA-256 不變
        self.assertEqual(fresh_proc.returncode, 0, fresh_proc.stderr)
        fresh_payload = json.loads(fresh_proc.stdout)
        self.assertFalse(fresh_payload["staleness"]["stale"])
        self.assertEqual(fresh_payload["staleness"]["reasons"], [])
        self.assertEqual(_sha256_file(fresh_db), before_fresh_sha)

        err_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "verify",
                "--db",
                fresh_db,
                "--check-stale",
            ],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
        )
        # AC-ASSERT: RHO_S02_2 CLI 僅傳 --check-stale 未傳 --corpus 回傳退出碼 64 與單行無絕對路徑錯誤
        self.assertEqual(err_proc.returncode, 64)
        stderr_lines = err_proc.stderr.strip().splitlines()
        self.assertEqual(len(stderr_lines), 1)
        self.assertTrue(stderr_lines[0].startswith("USAGE_ERROR: "))
        self.assertNotIn(self.work_dir, err_proc.stderr)
        self.assertNotIn(REPO_ROOT, err_proc.stderr)
        self.assertIsNone(_ABS_PATH_CHECK_RE.search(err_proc.stderr))


if __name__ == "__main__":
    unittest.main()
