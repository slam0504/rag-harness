"""BDD acceptance tests for citation eligibility gates (RHO_S03)."""

from __future__ import annotations

import copy
import hashlib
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
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.storage_sqlite import SqliteFtsStorage  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
TW_ADAPTER = os.path.join(RAG_LIB_DIR, "teamwork", "tw_adapter.py")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_PATH = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")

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

_FROZEN_PRE_M2_BUILDER_JSON = (
    '{\n'
    '  "ok": true,\n'
    '  "payload": {\n'
    '    "checked": [\n'
    '      {\n'
    '        "doc_id": "ACME-002",\n'
    '        "ok": true,\n'
    '        "project": "acme-notes",\n'
    '        "status": "approved",\n'
    '        "superseded_by": [],\n'
    '        "verification_state": "SOURCE_UNAVAILABLE"\n'
    '      },\n'
    '      {\n'
    '        "doc_id": "ACME-004",\n'
    '        "ok": true,\n'
    '        "project": "acme-notes",\n'
    '        "status": "draft",\n'
    '        "superseded_by": [],\n'
    '        "verification_state": "not-applicable"\n'
    '      }\n'
    '    ],\n'
    '    "failures": []\n'
    '  },\n'
    '  "role": "builder"\n'
    '}\n'
)

_FROZEN_PRE_M2_AUDITOR_JSON = (
    '{\n'
    '  "ok": true,\n'
    '  "payload": {\n'
    '    "checked": [\n'
    '      {\n'
    '        "doc_id": "ACME-002",\n'
    '        "ok": true,\n'
    '        "project": "acme-notes",\n'
    '        "status": "approved",\n'
    '        "superseded_by": [],\n'
    '        "verification_state": "SOURCE_UNAVAILABLE"\n'
    '      },\n'
    '      {\n'
    '        "doc_id": "ACME-004",\n'
    '        "ok": true,\n'
    '        "project": "acme-notes",\n'
    '        "status": "draft",\n'
    '        "superseded_by": [],\n'
    '        "verification_state": "not-applicable"\n'
    '      }\n'
    '    ],\n'
    '    "citations": [\n'
    '      "ACME-002",\n'
    '      "ACME-004"\n'
    '    ],\n'
    '    "failures": []\n'
    '  },\n'
    '  "role": "auditor"\n'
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


def _run_adapter(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, TW_ADAPTER, *args],
        cwd=REPO_ROOT,
        env=_offline_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


class TestRagCitationEligibility(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("AC-MISSING: SQLite FTS5 extension unavailable")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-citation"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def _create_source_files(self, docs_dir: str) -> dict[str, str]:
        valid_path = _write_text(
            os.path.join(docs_dir, "valid.md"),
            "line 1\nline 2\nline 3\nline 4\nline 5\n",
        )
        tampered_path = _write_text(
            os.path.join(docs_dir, "tampered.md"),
            "tampered line 1\ntampered line 2\n",
        )
        short_path = _write_text(
            os.path.join(docs_dir, "short.md"),
            "only line 1\nonly line 2\n",
        )
        return {
            "valid_sha": _sha256_file(valid_path),
            "tampered_sha": _sha256_file(tampered_path),
            "short_sha": _sha256_file(short_path),
        }

    def test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation(
        self,
    ) -> None:
        record_data_source(
            "RHO_S03_1",
            "test_rag_citation.TestRagCitationEligibility::test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation",
            "fake",
            "Synthetic corpus with doc/entry status isolation, supersede edges, and independent per-entry source verification across SQLite and InMemory backends",
        )

        # AC-ASSERT: RHO_S03_1 預設 verify() 與未知 doc_id 維持修改前基準快照完全相容
        acme_db = os.path.join(self.work_dir, "acme_baseline.sqlite")
        indexer.build_index(acme_db, [(self.acme_profile, ACME_CORPUS_PATH)])
        default_acme_verify = service.verify(acme_db, read_only=True)
        self.assertEqual(
            contracts.canonical_json(default_acme_verify) + "\n",
            _FROZEN_PRE_M1_VERIFY_JSON,
        )
        unknown_default = service.verify(
            acme_db, doc_id="ACME-999", read_only=True
        )
        self.assertIs(unknown_default["ok"], True)
        self.assertEqual(unknown_default["documents"], [])
        self.assertEqual(unknown_default["warnings"], [])
        self.assertIs(unknown_default["has_violation"], False)
        self.assertNotIn("requested", unknown_default)

        # AC-ASSERT: RHO_S03_1 contracts 須提供引用資格原因常數與 evaluate_citation_eligibility
        expected_reason_constants = {
            "CITATION_REASON_NOT_FOUND": "not_found",
            "CITATION_REASON_NOT_APPROVED": "not_approved",
            "CITATION_REASON_SUPERSEDED": "superseded",
            "CITATION_REASON_INACTIVE": "inactive",
            "CITATION_REASON_SOURCE_UNAVAILABLE": "source_unavailable",
            "CITATION_REASON_SOURCE_HASH_MISMATCH": "source_hash_mismatch",
            "CITATION_REASON_LINES_OUT_OF_RANGE": "lines_out_of_range",
        }
        for const_name, const_val in expected_reason_constants.items():
            self.assertTrue(
                hasattr(contracts, const_name),
                f"missing contracts.{const_name}",
            )
            self.assertEqual(getattr(contracts, const_name), const_val)

        self.assertTrue(
            hasattr(contracts, "evaluate_citation_eligibility"),
            "missing contracts.evaluate_citation_eligibility",
        )
        eval_fn = contracts.evaluate_citation_eligibility

        # AC-ASSERT: RHO_S03_1 evaluate_citation_eligibility 對不存在、核准、草稿、停用、取代與出處異常回報固定結構與排序 reasons
        self.assertEqual(
            eval_fn(exists=False),
            {
                "exists": False,
                "approved": False,
                "effective": False,
                "source_verified": False,
                "citable": False,
                "reasons": ["not_found"],
            },
        )
        self.assertEqual(
            eval_fn(exists=True, status="approved", verification_state="verified"),
            {
                "exists": True,
                "approved": True,
                "effective": True,
                "source_verified": True,
                "citable": True,
                "reasons": [],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True,
                status="approved",
                verification_state="not-applicable",
            ),
            {
                "exists": True,
                "approved": True,
                "effective": True,
                "source_verified": True,
                "citable": True,
                "reasons": [],
            },
        )
        self.assertEqual(
            eval_fn(exists=True, status="draft", verification_state="verified"),
            {
                "exists": True,
                "approved": False,
                "effective": False,
                "source_verified": True,
                "citable": False,
                "reasons": ["not_approved"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True,
                status="approved",
                superseded_by=["ACME-999"],
                verification_state="verified",
            ),
            {
                "exists": True,
                "approved": True,
                "effective": False,
                "source_verified": True,
                "citable": False,
                "reasons": ["superseded"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True, status="superseded", verification_state="verified"
            ),
            {
                "exists": True,
                "approved": False,
                "effective": False,
                "source_verified": True,
                "citable": False,
                "reasons": ["not_approved", "superseded"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True, status="deprecated", verification_state="verified"
            ),
            {
                "exists": True,
                "approved": False,
                "effective": False,
                "source_verified": True,
                "citable": False,
                "reasons": ["inactive", "not_approved"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True,
                status="approved",
                verification_state="SOURCE_UNAVAILABLE",
            ),
            {
                "exists": True,
                "approved": True,
                "effective": True,
                "source_verified": False,
                "citable": False,
                "reasons": ["source_unavailable"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True,
                status="approved",
                verification_state="SOURCE_HASH_MISMATCH",
            ),
            {
                "exists": True,
                "approved": True,
                "effective": True,
                "source_verified": False,
                "citable": False,
                "reasons": ["source_hash_mismatch"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True,
                status="approved",
                verification_state="LINES_OUT_OF_RANGE",
            ),
            {
                "exists": True,
                "approved": True,
                "effective": True,
                "source_verified": False,
                "citable": False,
                "reasons": ["lines_out_of_range"],
            },
        )
        self.assertEqual(
            eval_fn(
                exists=True,
                status="draft",
                superseded_by=["ACME-999"],
                verification_state="SOURCE_HASH_MISMATCH",
            )["reasons"],
            ["not_approved", "source_hash_mismatch", "superseded"],
        )

        # Build synthetic corpus testing entry-level status isolation, source isolation, and supersede edges
        docs_dir = os.path.join(self.work_dir, "docs")
        hashes = self._create_source_files(docs_dir)
        corpus_dir = os.path.join(self.work_dir, "corpus")
        wrong_sha = "0" * 64

        # ACME-301: approved + verified doc containing approved, explicit draft, omitted-status (defaults to draft), and superseded entries
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-301.md"),
            f"""---
title: "條目狀態隔離測試"
doc_id: "ACME-301"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "spec"
---

## 決策條目

```decision
id: "ACME-DEC-301"
statement: "已核准條目"
status: "approved"
superseded_by: null
sources: [S01]
```

```decision
id: "ACME-DEC-302"
statement: "顯式草稿條目"
status: "draft"
superseded_by: null
sources: [S01]
```

```decision
id: "ACME-DEC-303"
statement: "省略狀態之條目應預設為草稿而非繼承文件核准狀態"
superseded_by: null
sources: [S01]
```

```decision
id: "ACME-DEC-304"
statement: "已被取代條目"
status: "superseded"
superseded_by: "ACME-DEC-301"
sources: [S01]
```

```decision
id: "ACME-DEC-305"
statement: "指向省略狀態條目之已核准條目不應被草稿取代"
status: "approved"
superseded_by: "ACME-DEC-303"
sources: [S01]
```

```decision
id: "ACME-DEC-306"
statement: "顯式標註 superseded 但指向省略狀態條目時亦不應給與取代對象"
status: "superseded"
superseded_by: "ACME-DEC-303"
sources: [S01]
```
""",
        )

        # ACME-302: independent per-entry source verification across S01..S04 and inline entry source
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-302.md"),
            f"""---
title: "條目出處獨立驗證測試"
doc_id: "ACME-302"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "valid-spec"
  - id: "S02"
    kind: "local_owner_doc"
    ref: "missing.md"
    lines: "L1-L2"
    role: "missing-spec"
  - id: "S03"
    kind: "local_owner_doc"
    ref: "tampered.md"
    lines: "L1-L2"
    sha256: "{wrong_sha}"
    role: "mismatch-spec"
  - id: "S04"
    kind: "local_owner_doc"
    ref: "short.md"
    lines: "L1-L50"
    sha256: "{hashes['short_sha']}"
    role: "oob-spec"
---

## 獨立出處條目

```decision
id: "ACME-DEC-310"
statement: "僅使用 S01 之可引用條目"
status: "approved"
superseded_by: null
sources: [S01]
```

```decision
id: "ACME-DEC-311"
statement: "僅使用 S02 之失聯出處條目"
status: "approved"
superseded_by: null
sources: [S02]
```

```decision
id: "ACME-DEC-312"
statement: "僅使用 S03 之雜湊不符條目"
status: "approved"
superseded_by: null
sources: [S03]
```

```decision
id: "ACME-DEC-313"
statement: "僅使用 S04 之行號越界條目"
status: "approved"
superseded_by: null
sources: [S04]
```

```decision
id: "ACME-DEC-314"
statement: "使用內嵌出處之可引用條目"
status: "approved"
superseded_by: null
sources:
  - id: "SINLINE"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L2"
    sha256: "{hashes['valid_sha']}"
    role: "inline-spec"
```
""",
        )

        # ACME-303 superseded by ACME-304; ACME-305 deprecated
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-303.md"),
            f"""---
title: "被取代文件"
doc_id: "ACME-303"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L2"
    sha256: "{hashes['valid_sha']}"
    role: "spec"
---

## 內容

已被取代文件。
""",
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-304.md"),
            f"""---
title: "取代 ACME-303 之新文件"
doc_id: "ACME-304"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: ["ACME-303"]
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L2"
    sha256: "{hashes['valid_sha']}"
    role: "spec"
---

## 內容

正式取代 ACME-303。
""",
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "notes", "ACME-305.md"),
            """---
title: "已停用筆記"
doc_id: "ACME-305"
document_type: "note"
status: "deprecated"
owner: "acme-team"
supersedes: []
---

## 內容

已停用。
""",
        )

        # ACME-306: B1 inline entry source ID collision with parent document source ID
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-306.md"),
            f"""---
title: "條目內嵌出處同 ID 遮蔽回歸測試"
doc_id: "ACME-306"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "parent-valid-spec"
---

## 碰撞條目

```decision
id: "ACME-DEC-315"
statement: "碰撞唯一標記 INLINERHOCOLLIDE315 之內嵌出處"
status: "approved"
superseded_by: null
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "missing-inline-collision.md"
    lines: "L1-L2"
    role: "inline-missing-spec"
```
""",
        )

        # ACME-307: B3 malformed entry sources regression (non-list scalar/null and invalid list elements)
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-307.md"),
            f"""---
title: "條目畸形出處欄位回歸測試"
doc_id: "ACME-307"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "parent-valid-spec"
---

## 畸形出處條目

```decision
id: "ACME-DEC-316"
statement: "出處列表含數值元素之條目"
status: "approved"
superseded_by: null
sources: [123]
```

```decision
id: "ACME-DEC-317"
statement: "出處列表含布林元素之條目"
status: "approved"
superseded_by: null
sources: [false]
```

```decision
id: "ACME-DEC-318"
statement: "出處為純量字串之條目"
status: "approved"
superseded_by: null
sources: MISSING
```

```decision
id: "ACME-DEC-319"
statement: "出處為空值 null 之條目"
status: "approved"
superseded_by: null
sources: null
```
""",
        )

        prof = copy.deepcopy(self.acme_profile)
        sqlite_db = os.path.join(self.work_dir, "synth.sqlite")
        mem_backend = InMemoryBackend()
        indexer.build_index(sqlite_db, [(prof, corpus_dir)])
        indexer.build_index(
            None, [(prof, corpus_dir)], backend_factory=lambda: mem_backend
        )

        # Default verify on synthetic DB must NOT include opt-in eligibility keys
        default_synth = service.verify(sqlite_db, docs_path=docs_dir, read_only=True)
        for doc_rec in default_synth["documents"]:
            self.assertNotIn("superseded_by", doc_rec)
            self.assertNotIn("citation_eligibility", doc_rec)
            self.assertNotIn("entries", doc_rec)

        sqlite_res = service.verify(
            sqlite_db,
            docs_path=docs_dir,
            read_only=True,
            include_citation_eligibility=True,
        )
        mem_res = service.verify(
            None,
            docs_path=docs_dir,
            read_only=True,
            backend=mem_backend,
            include_citation_eligibility=True,
        )

        # AC-ASSERT: RHO_S03_1 SqliteFtsStorage 與 InMemoryBackend 的 include_citation_eligibility=True 輸出必須完全一致
        self.assertEqual(
            contracts.canonical_json(sqlite_res),
            contracts.canonical_json(mem_res),
        )

        docs_by_id = {d["doc_id"]: d for d in sqlite_res["documents"]}

        # AC-ASSERT: RHO_S03_1 已核准文件內含草稿或未標註狀態條目時，文件本身可引用而條目維持獨立資格判定
        doc_301 = docs_by_id["ACME-301"]
        self.assertEqual(doc_301["superseded_by"], [])
        self.assertIs(doc_301["citation_eligibility"]["citable"], True)
        self.assertEqual(doc_301["citation_eligibility"]["reasons"], [])

        entries_301 = doc_301["entries"]
        self.assertEqual(
            [e["ord"] for e in entries_301],
            sorted(e["ord"] for e in entries_301),
        )
        expected_entry_keys = {
            "entry_id",
            "chunk_id",
            "ord",
            "status",
            "superseded_by",
            "sources",
            "verification_state",
            "citation_eligibility",
        }
        for entry in entries_301:
            self.assertEqual(set(entry.keys()), expected_entry_keys)

        e301_map = {e["entry_id"]: e for e in entries_301}
        self.assertIs(e301_map["ACME-DEC-301"]["citation_eligibility"]["citable"], True)
        self.assertEqual(e301_map["ACME-DEC-301"]["citation_eligibility"]["reasons"], [])

        self.assertIs(e301_map["ACME-DEC-302"]["citation_eligibility"]["approved"], False)
        self.assertIs(e301_map["ACME-DEC-302"]["citation_eligibility"]["citable"], False)
        self.assertIn(
            "not_approved", e301_map["ACME-DEC-302"]["citation_eligibility"]["reasons"]
        )

        # Omitted entry status defaults to draft, never inherits parent doc approved
        self.assertEqual(e301_map["ACME-DEC-303"]["status"], "draft")
        self.assertIs(e301_map["ACME-DEC-303"]["citation_eligibility"]["approved"], False)
        self.assertIs(e301_map["ACME-DEC-303"]["citation_eligibility"]["citable"], False)
        self.assertIn(
            "not_approved", e301_map["ACME-DEC-303"]["citation_eligibility"]["reasons"]
        )

        # Superseded entry
        self.assertEqual(e301_map["ACME-DEC-304"]["superseded_by"], ["ACME-DEC-301"])
        self.assertIs(e301_map["ACME-DEC-304"]["citation_eligibility"]["effective"], False)
        self.assertIs(e301_map["ACME-DEC-304"]["citation_eligibility"]["citable"], False)
        self.assertIn(
            "superseded", e301_map["ACME-DEC-304"]["citation_eligibility"]["reasons"]
        )

        # B2 regression: omitted-status entry (ACME-DEC-303) is draft and must NOT gain active replacement credit
        for res_by_backend in (sqlite_res, mem_res):
            res_docs = {d["doc_id"]: d for d in res_by_backend["documents"]}
            res_e301 = {e["entry_id"]: e for e in res_docs["ACME-301"]["entries"]}
            self.assertEqual(res_e301["ACME-DEC-305"]["superseded_by"], [])
            self.assertIs(res_e301["ACME-DEC-305"]["citation_eligibility"]["citable"], True)
            self.assertEqual(res_e301["ACME-DEC-305"]["citation_eligibility"]["reasons"], [])
            self.assertEqual(res_e301["ACME-DEC-306"]["superseded_by"], [])
            self.assertIs(res_e301["ACME-DEC-306"]["citation_eligibility"]["citable"], False)

            # B1 regression: inline entry mapping with same ID "S01" must NOT be shadowed by parent S01
            doc_306 = res_docs["ACME-306"]
            self.assertEqual(doc_306["verification_state"], "verified")
            e306_map = {e["entry_id"]: e for e in doc_306["entries"]}
            collide_entry = e306_map["ACME-DEC-315"]
            self.assertEqual(collide_entry["sources"][0]["id"], "S01")
            self.assertEqual(collide_entry["verification_state"], "SOURCE_UNAVAILABLE")
            self.assertIs(collide_entry["citation_eligibility"]["source_verified"], False)
            self.assertIs(collide_entry["citation_eligibility"]["citable"], False)
            self.assertEqual(
                collide_entry["citation_eligibility"]["reasons"],
                ["source_unavailable"],
            )

            # B3 regression: malformed entry sources must NOT inherit parent verified S01
            doc_307 = res_docs["ACME-307"]
            self.assertEqual(doc_307["verification_state"], "verified")
            e307_map = {e["entry_id"]: e for e in doc_307["entries"]}
            for bad_eid in (
                "ACME-DEC-316",
                "ACME-DEC-317",
                "ACME-DEC-318",
                "ACME-DEC-319",
            ):
                bad_entry = e307_map[bad_eid]
                self.assertEqual(
                    bad_entry["verification_state"],
                    "SOURCE_UNAVAILABLE",
                    f"{bad_eid} must be SOURCE_UNAVAILABLE",
                )
                self.assertIs(
                    bad_entry["citation_eligibility"]["source_verified"],
                    False,
                    f"{bad_eid} source_verified must be False",
                )
                self.assertIs(
                    bad_entry["citation_eligibility"]["citable"],
                    False,
                    f"{bad_eid} citable must be False",
                )
                self.assertIn(
                    "source_unavailable",
                    bad_entry["citation_eligibility"]["reasons"],
                    f"{bad_eid} reasons must contain source_unavailable",
                )

        # C-OPTIN-BASELINE: default service.query preserves pre-M2 baseline behavior on ACME-DEC-315
        # (opt-in service.verify(..., include_citation_eligibility=True) and --strict-citation enforce _verify_entry_sources isolation)
        for q_res in (
            service.query(
                sqlite_db,
                "INLINERHOCOLLIDE315",
                docs_path=docs_dir,
                read_only=True,
            ),
            service.query(
                None,
                "INLINERHOCOLLIDE315",
                docs_path=docs_dir,
                read_only=True,
                backend=mem_backend,
            ),
        ):
            self.assertEqual(len(q_res["hits"]), 1)
            q_hit = q_res["hits"][0]
            self.assertEqual(q_hit["sources"][0]["id"], "S01")
            self.assertEqual(q_hit["sources"][0]["ref"], "valid.md")
            self.assertEqual(q_hit["verification_state"], "verified")

        # AC-ASSERT: RHO_S03_1 同一文件內各條目各自獨立核對自身完整 sources，不受兄弟條目與文件其餘來源狀態污染
        doc_302 = docs_by_id["ACME-302"]
        e302_map = {e["entry_id"]: e for e in doc_302["entries"]}

        self.assertEqual(e302_map["ACME-DEC-310"]["verification_state"], "verified")
        self.assertIs(e302_map["ACME-DEC-310"]["citation_eligibility"]["citable"], True)
        self.assertEqual(e302_map["ACME-DEC-310"]["citation_eligibility"]["reasons"], [])

        self.assertEqual(
            e302_map["ACME-DEC-311"]["verification_state"], "SOURCE_UNAVAILABLE"
        )
        self.assertIs(
            e302_map["ACME-DEC-311"]["citation_eligibility"]["source_verified"], False
        )
        self.assertIs(e302_map["ACME-DEC-311"]["citation_eligibility"]["citable"], False)
        self.assertEqual(
            e302_map["ACME-DEC-311"]["citation_eligibility"]["reasons"],
            ["source_unavailable"],
        )

        self.assertEqual(
            e302_map["ACME-DEC-312"]["verification_state"], "SOURCE_HASH_MISMATCH"
        )
        self.assertIs(
            e302_map["ACME-DEC-312"]["citation_eligibility"]["source_verified"], False
        )
        self.assertIs(e302_map["ACME-DEC-312"]["citation_eligibility"]["citable"], False)
        self.assertEqual(
            e302_map["ACME-DEC-312"]["citation_eligibility"]["reasons"],
            ["source_hash_mismatch"],
        )

        self.assertEqual(
            e302_map["ACME-DEC-313"]["verification_state"], "LINES_OUT_OF_RANGE"
        )
        self.assertIs(
            e302_map["ACME-DEC-313"]["citation_eligibility"]["source_verified"], False
        )
        self.assertIs(e302_map["ACME-DEC-313"]["citation_eligibility"]["citable"], False)
        self.assertEqual(
            e302_map["ACME-DEC-313"]["citation_eligibility"]["reasons"],
            ["lines_out_of_range"],
        )

        self.assertEqual(e302_map["ACME-DEC-314"]["verification_state"], "verified")
        self.assertIs(e302_map["ACME-DEC-314"]["citation_eligibility"]["citable"], True)
        self.assertEqual(e302_map["ACME-DEC-314"]["citation_eligibility"]["reasons"], [])

        # Superseded and deprecated documents
        doc_303 = docs_by_id["ACME-303"]
        self.assertEqual(doc_303["superseded_by"], ["ACME-304"])
        self.assertIs(doc_303["citation_eligibility"]["effective"], False)
        self.assertIs(doc_303["citation_eligibility"]["citable"], False)
        self.assertIn("superseded", doc_303["citation_eligibility"]["reasons"])

        doc_305 = docs_by_id["ACME-305"]
        self.assertIs(doc_305["citation_eligibility"]["effective"], False)
        self.assertIs(doc_305["citation_eligibility"]["citable"], False)
        self.assertIn("inactive", doc_305["citation_eligibility"]["reasons"])

        # AC-ASSERT: RHO_S03_1 include_citation_eligibility=True 查詢不存在 doc_id 時回傳 ok=True、空 documents 與 requested.not_found
        for res_missing in (
            service.verify(
                sqlite_db,
                doc_id="ACME-999",
                project="acme-notes",
                read_only=True,
                include_citation_eligibility=True,
            ),
            service.verify(
                None,
                doc_id="ACME-999",
                project="acme-notes",
                read_only=True,
                backend=mem_backend,
                include_citation_eligibility=True,
            ),
        ):
            self.assertIs(res_missing["ok"], True)
            self.assertEqual(res_missing["documents"], [])
            self.assertEqual(
                res_missing["requested"],
                {
                    "doc_id": "ACME-999",
                    "project": "acme-notes",
                    "citation_eligibility": {
                        "exists": False,
                        "approved": False,
                        "effective": False,
                        "source_verified": False,
                        "citable": False,
                        "reasons": ["not_found"],
                    },
                },
            )

    def test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode(
        self,
    ) -> None:
        record_data_source(
            "RHO_S03_2",
            "test_rag_citation.TestRagCitationEligibility::test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode",
            "fake",
            "Frozen pre-M2 baseline snapshots for tw_adapter builder/auditor and strict-citation gate CLI subprocess checks",
        )

        # AC-ASSERT: RHO_S03_2 預設 builder 與 auditor 輸出逐位元組符合修改前固定基準快照
        acme_db = os.path.join(self.work_dir, "acme_tw_baseline.sqlite")
        indexer.build_index(acme_db, [(self.acme_profile, ACME_CORPUS_PATH)])
        baseline_report = _write_text(
            os.path.join(self.work_dir, "baseline_report.md"),
            "Report cites [doc:ACME-002] and [doc:ACME-004].\n",
        )

        def_builder = _run_adapter(
            [
                "builder",
                "--db",
                acme_db,
                "--doc-id",
                "ACME-002",
                "--doc-id",
                "ACME-004",
            ]
        )
        self.assertEqual(def_builder.returncode, 0, def_builder.stderr)
        self.assertEqual(def_builder.stdout, _FROZEN_PRE_M2_BUILDER_JSON)

        def_auditor = _run_adapter(
            [
                "auditor",
                "--db",
                acme_db,
                "--report",
                baseline_report,
            ]
        )
        self.assertEqual(def_auditor.returncode, 0, def_auditor.stderr)
        self.assertEqual(def_auditor.stdout, _FROZEN_PRE_M2_AUDITOR_JSON)

        # Build synthetic corpus for --strict-citation tests
        docs_dir = os.path.join(self.work_dir, "docs")
        hashes = self._create_source_files(docs_dir)
        corpus_dir = os.path.join(self.work_dir, "corpus")

        # ACME-401: approved + verified doc (all entries approved + verified)
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-401.md"),
            f"""---
title: "完全可引用文件"
doc_id: "ACME-401"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "spec"
---

## 決策

```decision
id: "ACME-DEC-401"
statement: "核准且來源已驗證之條目"
status: "approved"
superseded_by: null
sources: [S01]
```
""",
        )

        # ACME-402: approved + verified doc containing one approved entry (ACME-DEC-OK) and one draft entry (ACME-DEC-DRAFT)
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-402.md"),
            f"""---
title: "混合條目總帳文件"
doc_id: "ACME-402"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "spec"
---

## 條目總帳

```decision
id: "ACME-DEC-OK"
statement: "核准且已驗證之獨立條目"
status: "approved"
superseded_by: null
sources: [S01]
```

```decision
id: "ACME-DEC-DRAFT"
statement: "尚未核准之草稿條目"
status: "draft"
superseded_by: null
sources: [S01]
```
""",
        )

        # ACME-403: draft document
        _write_text(
            os.path.join(corpus_dir, "notes", "notes", "ACME-403.md"),
            f"""---
title: "草稿文件"
doc_id: "ACME-403"
document_type: "note"
status: "draft"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L2"
    sha256: "{hashes['valid_sha']}"
    role: "spec"
---

## 草稿內容

草稿。
""",
        )

        # ACME-404: approved document with missing local_owner_doc source
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-404.md"),
            """---
title: "出處檔案遺失之文件"
doc_id: "ACME-404"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S02"
    kind: "local_owner_doc"
    ref: "missing.md"
    lines: "L1-L2"
    role: "spec"
---

## 內容

缺少來源檔案。
""",
        )

        # ACME-405: approved doc with valid S01 containing approved entry ACME-DEC-COLLIDE whose inline S01 points to missing file
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-405.md"),
            f"""---
title: "內嵌出處同 ID 遮蔽防護文件"
doc_id: "ACME-405"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "parent-valid-spec"
---

## 條目

```decision
id: "ACME-DEC-COLLIDE"
statement: "與父文件 S01 同 ID 但指向遺失檔案之內嵌出處條目"
status: "approved"
superseded_by: null
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "missing-inline-collision.md"
    lines: "L1-L2"
    role: "inline-missing-spec"
```
""",
        )

        # ACME-406: approved doc with valid S01 containing approved entries with malformed sources (B3 regression)
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-406.md"),
            f"""---
title: "畸形出處條目嚴格引用阻擋文件"
doc_id: "ACME-406"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "valid.md"
    lines: "L1-L3"
    sha256: "{hashes['valid_sha']}"
    role: "parent-valid-spec"
---

## 畸形出處條目

```decision
id: "ACME-DEC-MAL-NUM"
statement: "畸形數值出處條目"
status: "approved"
superseded_by: null
sources: [123]
```

```decision
id: "ACME-DEC-MAL-BOOL"
statement: "畸形布林出處條目"
status: "approved"
superseded_by: null
sources: [false]
```

```decision
id: "ACME-DEC-MAL-SCALAR"
statement: "畸形純量出處條目"
status: "approved"
superseded_by: null
sources: MISSING
```

```decision
id: "ACME-DEC-MAL-NULL"
statement: "畸形空值出處條目"
status: "approved"
superseded_by: null
sources: null
```
""",
        )

        strict_db = os.path.join(self.work_dir, "strict.sqlite")
        indexer.build_index(strict_db, [(self.acme_profile, corpus_dir)])

        def _assert_strict_json(
            proc: subprocess.CompletedProcess[str],
            *,
            role: str,
            expected_rc: int,
            expected_ok: bool,
        ) -> dict[str, Any]:
            self.assertEqual(
                proc.returncode,
                expected_rc,
                f"role={role} rc={proc.returncode} stdout={proc.stdout} stderr={proc.stderr}",
            )
            data = json.loads(proc.stdout)
            self.assertEqual(set(data.keys()), {"role", "ok", "payload"})
            self.assertEqual(data["role"], role)
            self.assertIs(data["ok"], expected_ok)
            self.assertEqual(proc.stdout, contracts.canonical_json(data) + "\n")
            return data

        report_401 = _write_text(
            os.path.join(self.work_dir, "report_401.md"),
            "報告引用 [doc:ACME-401]。\n",
        )
        report_dec_ok = _write_text(
            os.path.join(self.work_dir, "report_dec_ok.md"),
            "報告僅引用核准條目 [doc:ACME-DEC-OK]。\n",
        )
        report_403 = _write_text(
            os.path.join(self.work_dir, "report_403.md"),
            "報告引用草稿 [doc:ACME-403]。\n",
        )
        report_404 = _write_text(
            os.path.join(self.work_dir, "report_404.md"),
            "報告引用出處失聯文件 [doc:ACME-404]。\n",
        )
        report_402 = _write_text(
            os.path.join(self.work_dir, "report_402.md"),
            "報告引用含草稿條目之總帳 [doc:ACME-402]。\n",
        )
        report_dec_draft = _write_text(
            os.path.join(self.work_dir, "report_dec_draft.md"),
            "報告引用草稿條目 [doc:ACME-DEC-DRAFT]。\n",
        )
        report_405 = _write_text(
            os.path.join(self.work_dir, "report_405.md"),
            "報告引用含同 ID 遺失內嵌條目之文件 [doc:ACME-405]。\n",
        )
        report_dec_collide = _write_text(
            os.path.join(self.work_dir, "report_dec_collide.md"),
            "報告引用同 ID 遺失內嵌條目 [doc:ACME-DEC-COLLIDE]。\n",
        )
        report_406 = _write_text(
            os.path.join(self.work_dir, "report_406.md"),
            "報告引用含畸形出處條目之文件 [doc:ACME-406]。\n",
        )
        report_dec_mal_num = _write_text(
            os.path.join(self.work_dir, "report_dec_mal_num.md"),
            "報告引用畸形數值出處條目 [doc:ACME-DEC-MAL-NUM]。\n",
        )
        report_dec_mal_bool = _write_text(
            os.path.join(self.work_dir, "report_dec_mal_bool.md"),
            "報告引用畸形布林出處條目 [doc:ACME-DEC-MAL-BOOL]。\n",
        )
        report_dec_mal_scalar = _write_text(
            os.path.join(self.work_dir, "report_dec_mal_scalar.md"),
            "報告引用畸形純量出處條目 [doc:ACME-DEC-MAL-SCALAR]。\n",
        )
        report_dec_mal_null = _write_text(
            os.path.join(self.work_dir, "report_dec_mal_null.md"),
            "報告引用畸形空值出處條目 [doc:ACME-DEC-MAL-NULL]。\n",
        )

        # AC-ASSERT: RHO_S03_2 --strict-citation 核准且來源已驗證文件與獨立核准條目應通過（exit 0）
        b_ok_doc = _assert_strict_json(
            _run_adapter(
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-401",
                    "--docs-path",
                    docs_dir,
                ]
            ),
            role="builder",
            expected_rc=0,
            expected_ok=True,
        )
        self.assertEqual(b_ok_doc["payload"]["failures"], [])

        a_ok_doc = _assert_strict_json(
            _run_adapter(
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_401,
                    "--docs-path",
                    docs_dir,
                ]
            ),
            role="auditor",
            expected_rc=0,
            expected_ok=True,
        )
        self.assertEqual(a_ok_doc["payload"]["failures"], [])

        b_ok_entry = _assert_strict_json(
            _run_adapter(
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-OK",
                    "--docs-path",
                    docs_dir,
                ]
            ),
            role="builder",
            expected_rc=0,
            expected_ok=True,
        )
        self.assertEqual(b_ok_entry["payload"]["failures"], [])

        a_ok_entry = _assert_strict_json(
            _run_adapter(
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_ok,
                    "--docs-path",
                    docs_dir,
                ]
            ),
            role="auditor",
            expected_rc=0,
            expected_ok=True,
        )
        self.assertEqual(a_ok_entry["payload"]["failures"], [])

        # AC-ASSERT: RHO_S03_2 --strict-citation 對草稿文件回報 DOC_NOT_APPROVED（exit 1）
        for role_name, args in (
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-403",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_403,
                    "--docs-path",
                    docs_dir,
                ],
            ),
        ):
            res = _assert_strict_json(
                _run_adapter(args),
                role=role_name,
                expected_rc=1,
                expected_ok=False,
            )
            self.assertIn(
                "DOC_NOT_APPROVED",
                {f["code"] for f in res["payload"]["failures"]},
            )

        # AC-ASSERT: RHO_S03_2 --strict-citation 對 SOURCE_UNAVAILABLE 文件回報 SOURCE_UNAVAILABLE（exit 1）
        for role_name, args in (
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-404",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_404,
                    "--docs-path",
                    docs_dir,
                ],
            ),
        ):
            res = _assert_strict_json(
                _run_adapter(args),
                role=role_name,
                expected_rc=1,
                expected_ok=False,
            )
            self.assertIn(
                "SOURCE_UNAVAILABLE",
                {f["code"] for f in res["payload"]["failures"]},
            )

        # AC-ASSERT: RHO_S03_2 --strict-citation 對內含草稿條目之核准文件與直接引用草稿條目皆回報 ENTRY_NOT_CITABLE（exit 1）
        for role_name, args in (
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-402",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_402,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-DRAFT",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_draft,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-405",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_405,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-COLLIDE",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_collide,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-406",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_406,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-MAL-NUM",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_mal_num,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-MAL-BOOL",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_mal_bool,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-MAL-SCALAR",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_mal_scalar,
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "builder",
                [
                    "builder",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--doc-id",
                    "ACME-DEC-MAL-NULL",
                    "--docs-path",
                    docs_dir,
                ],
            ),
            (
                "auditor",
                [
                    "auditor",
                    "--strict-citation",
                    "--db",
                    strict_db,
                    "--report",
                    report_dec_mal_null,
                    "--docs-path",
                    docs_dir,
                ],
            ),
        ):
            res = _assert_strict_json(
                _run_adapter(args),
                role=role_name,
                expected_rc=1,
                expected_ok=False,
            )
            self.assertIn(
                "ENTRY_NOT_CITABLE",
                {f["code"] for f in res["payload"]["failures"]},
            )

        # AC-ASSERT: RHO_S03_2 --strict-citation 缺少資料庫路徑時維持單行 INDEX_UNAVAILABLE 錯誤且不洩漏絕對路徑
        missing_db = os.path.join(self.work_dir, "does-not-exist.sqlite")
        err_proc = _run_adapter(
            [
                "builder",
                "--strict-citation",
                "--db",
                missing_db,
                "--doc-id",
                "ACME-401",
            ]
        )
        self.assertEqual(err_proc.returncode, 2)
        err_lines = err_proc.stderr.strip().splitlines()
        self.assertEqual(len(err_lines), 1)
        self.assertTrue(err_lines[0].startswith("INDEX_UNAVAILABLE: "))
        self.assertNotIn(self.work_dir, err_proc.stderr)
        self.assertNotIn(REPO_ROOT, err_proc.stderr)
        self.assertIsNone(_ABS_PATH_CHECK_RE.search(err_proc.stderr))


if __name__ == "__main__":
    unittest.main()
