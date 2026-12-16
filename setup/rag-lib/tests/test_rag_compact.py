"""BDD acceptance tests for reversible compact query format (RHO_S05)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import contracts, indexer, profile, service  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_PATH = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")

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


def _source_block(entries: list[dict[str, str]]) -> str:
    lines = ["sources:"]
    for src in entries:
        lines.append(f'  - id: "{src["id"]}"')
        lines.append('    kind: "local_owner_doc"')
        lines.append(f'    ref: "{src["ref"]}"')
        lines.append(f'    lines: "{src["lines"]}"')
        if "sha256" in src:
            lines.append(f'    sha256: "{src["sha256"]}"')
        lines.append(f'    role: "{src["role"]}"')
    return "\n".join(lines)


class TestRagCompactFormat(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("AC-MISSING: SQLite FTS5 extension unavailable")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-compact"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte(
        self,
    ) -> None:
        record_data_source(
            "RHO_S05_1",
            "test_rag_compact.TestRagCompactFormat::test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte",
            "fake",
            "Acme baseline query snapshot plus synthetic corpus with interleaved identical/reordered sources, draft/superseded states, source warnings, and NO_HITS",
        )

        # 1) Default query baseline snapshot remains unchanged
        acme_db = os.path.join(self.work_dir, "acme_baseline.sqlite")
        empty_docs = os.path.join(self.work_dir, "missing_docs")
        empty_repo = os.path.join(self.work_dir, "missing_repo")
        indexer.build_index(acme_db, [(self.acme_profile, ACME_CORPUS_PATH)])

        baseline_res = service.query(
            acme_db,
            "FTS5",
            limit=2,
            docs_path=empty_docs,
            repo_path=empty_repo,
            read_only=True,
        )
        # AC-ASSERT: RHO_S05_1 預設查詢不含精簡鍵且與凍結基準快照逐位元組一致
        self.assertNotIn("compact_format", baseline_res)
        self.assertNotIn("source_table", baseline_res)
        self.assertEqual(
            contracts.canonical_json(baseline_res) + "\n",
            _FROZEN_PRE_M1_QUERY_JSON,
        )

        # 2) Build synthetic corpus with interleaved duplicate/reordered sources,
        #    draft/superseded states, and all three source anomalies
        docs_dir = os.path.join(self.work_dir, "docs")
        valid_a = _write_text(
            os.path.join(docs_dir, "valid_a.md"),
            "alpha line 1\nalpha line 2\nalpha line 3\nalpha line 4\n",
        )
        tampered = _write_text(
            os.path.join(docs_dir, "tampered.md"),
            "tampered line 1\ntampered line 2\n",
        )
        short_doc = _write_text(
            os.path.join(docs_dir, "short.md"),
            "short line 1\nshort line 2\n",
        )
        sha_valid_a = _sha256_file(valid_a)
        sha_short = _sha256_file(short_doc)
        wrong_sha = "0" * 64

        src_s01 = {
            "id": "S01",
            "ref": "valid_a.md",
            "lines": "L1-L3",
            "sha256": sha_valid_a,
            "role": "primary-spec",
        }
        src_s02 = {
            "id": "S02",
            "ref": "tampered.md",
            "lines": "L1-L2",
            "sha256": wrong_sha,
            "role": "hash-check-spec",
        }
        src_s03 = {
            "id": "S03",
            "ref": "missing_ref.md",
            "lines": "L1-L2",
            "role": "unavailable-spec",
        }
        src_s04 = {
            "id": "S04",
            "ref": "short.md",
            "lines": "L1-L40",
            "sha256": sha_short,
            "role": "oob-spec",
        }

        corpus_dir = os.path.join(self.work_dir, "corpus")
        filler = " ".join(f"padword{i}" for i in range(25))

        def _make_doc(
            doc_id: str,
            status: str,
            sources: list[dict[str, str]],
            token_count: int,
            *,
            supersedes: str = "[]",
        ) -> str:
            tokens = " ".join(["compact_probe_token"] * token_count)
            return (
                "---\n"
                f'title: "精簡格式測試 {doc_id}"\n'
                f'doc_id: "{doc_id}"\n'
                'document_type: "adr"\n'
                f'status: "{status}"\n'
                'owner: "acme-team"\n'
                f"supersedes: {supersedes}\n"
                f"{_source_block(sources)}\n"
                "---\n\n"
                "## 測試內容\n\n"
                f"{tokens} {filler}\n"
            )

        # ACME-101 (highest TF) and ACME-103 (lower TF) share [S01, S02],
        # interleaved by ACME-102 (middle TF) with reversed [S02, S01].
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-101.md"),
            _make_doc("ACME-101", "approved", [src_s01, src_s02], 12),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-102.md"),
            _make_doc("ACME-102", "approved", [src_s02, src_s01], 6),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-103.md"),
            _make_doc("ACME-103", "approved", [src_s01, src_s02], 3),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-104.md"),
            _make_doc("ACME-104", "draft", [src_s03, src_s04], 2),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-105.md"),
            _make_doc("ACME-105", "approved", [src_s01, src_s02], 1),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-106.md"),
            _make_doc(
                "ACME-106",
                "approved",
                [src_s03],
                1,
                supersedes='["ACME-105"]',
            ),
        )

        db_path = os.path.join(self.work_dir, "compact.sqlite")
        indexer.build_index(db_path, [(self.acme_profile, corpus_dir)])

        query_filters = {"include_inactive": True}
        default_res = service.query(
            db_path,
            "compact_probe_token",
            filters=query_filters,
            limit=10,
            docs_path=docs_dir,
            repo_path=empty_repo,
            read_only=True,
            compact=False,
        )
        compact_res = service.query(
            db_path,
            "compact_probe_token",
            filters=query_filters,
            limit=10,
            docs_path=docs_dir,
            repo_path=empty_repo,
            read_only=True,
            compact=True,
        )

        # Verify test corpus covers interleaved order, draft, superseded, and all 3 warning codes
        doc_ids_order = [hit["doc_id"] for hit in default_res["hits"]]
        self.assertIn("ACME-101", doc_ids_order)
        self.assertIn("ACME-102", doc_ids_order)
        self.assertIn("ACME-103", doc_ids_order)
        idx_101 = doc_ids_order.index("ACME-101")
        idx_102 = doc_ids_order.index("ACME-102")
        idx_103 = doc_ids_order.index("ACME-103")
        self.assertGreater(abs(idx_101 - idx_103), 1)
        self.assertLess(idx_101, idx_102)
        self.assertLess(idx_102, idx_103)

        hits_by_doc = {hit["doc_id"]: hit for hit in default_res["hits"]}
        self.assertEqual(hits_by_doc["ACME-104"]["presentation"], "draft")
        self.assertEqual(hits_by_doc["ACME-105"]["presentation"], "superseded")
        self.assertEqual(hits_by_doc["ACME-105"]["superseded_by"], ["ACME-106"])
        warning_codes = {w["code"] for w in default_res["warnings"]}
        self.assertEqual(
            warning_codes,
            {
                contracts.STATE_SOURCE_UNAVAILABLE,
                contracts.STATE_SOURCE_HASH_MISMATCH,
                contracts.STATE_LINES_OUT_OF_RANGE,
            },
        )

        # AC-ASSERT: RHO_S05_1 精簡格式具 compact_format=1、首次出現順序 source_table、保持 hits 順序且交錯去重區分順序
        self.assertEqual(compact_res.get("compact_format"), 1)
        self.assertIsInstance(compact_res.get("source_table"), list)
        self.assertEqual(len(compact_res["hits"]), len(default_res["hits"]))

        expected_next_ref = 0
        seen_refs: set[int] = set()
        for d_hit, c_hit in zip(default_res["hits"], compact_res["hits"]):
            self.assertEqual(c_hit["chunk_id"], d_hit["chunk_id"])
            self.assertEqual(c_hit["doc_id"], d_hit["doc_id"])
            self.assertEqual(c_hit["rank"], d_hit["rank"])
            self.assertNotIn("sources", c_hit)
            ref = c_hit["sources_ref"]
            self.assertIsInstance(ref, int)
            self.assertNotIsInstance(ref, bool)
            self.assertGreaterEqual(ref, 0)
            self.assertLess(ref, len(compact_res["source_table"]))
            if ref not in seen_refs:
                self.assertEqual(ref, expected_next_ref)
                seen_refs.add(ref)
                expected_next_ref += 1

        c_by_doc = {hit["doc_id"]: hit for hit in compact_res["hits"]}
        self.assertEqual(c_by_doc["ACME-101"]["sources_ref"], c_by_doc["ACME-103"]["sources_ref"])
        self.assertEqual(c_by_doc["ACME-101"]["sources_ref"], c_by_doc["ACME-105"]["sources_ref"])
        self.assertNotEqual(c_by_doc["ACME-101"]["sources_ref"], c_by_doc["ACME-102"]["sources_ref"])

        # AC-ASSERT: RHO_S05_1 重複來源案例精簡序列化位元組數嚴格小於預設結果
        default_bytes = contracts.canonical_json(default_res).encode("utf-8")
        compact_bytes = contracts.canonical_json(compact_res).encode("utf-8")
        self.assertLess(len(compact_bytes), len(default_bytes))

        # 3) Byte-for-byte lossless compact/expand roundtrip (including NO_HITS)
        from ragcore import compact as compact_mod

        # AC-ASSERT: RHO_S05_1 compact_query_result 決定性一致且 expand_compact_query_result 逐位元組 100% 還原
        recompacted = compact_mod.compact_query_result(default_res)
        self.assertEqual(
            contracts.canonical_json(recompacted),
            contracts.canonical_json(compact_res),
        )
        expanded = compact_mod.expand_compact_query_result(compact_res)
        self.assertEqual(
            contracts.canonical_json(expanded).encode("utf-8"),
            default_bytes,
        )

        # AC-ASSERT: RHO_S05_1 NO_HITS 空結果精簡後 source_table 與 hits 皆為空陣列且展開逐位元組相等
        default_no_hits = service.query(
            db_path,
            "nonexistent_compact_xyz_token",
            limit=10,
            docs_path=docs_dir,
            repo_path=empty_repo,
            read_only=True,
            compact=False,
        )
        compact_no_hits = service.query(
            db_path,
            "nonexistent_compact_xyz_token",
            limit=10,
            docs_path=docs_dir,
            repo_path=empty_repo,
            read_only=True,
            compact=True,
        )
        self.assertEqual(compact_no_hits["result"], contracts.RESULT_NO_HITS)
        self.assertEqual(compact_no_hits.get("compact_format"), 1)
        self.assertEqual(compact_no_hits["source_table"], [])
        self.assertEqual(compact_no_hits["hits"], [])
        self.assertEqual(
            contracts.canonical_json(compact_mod.expand_compact_query_result(compact_no_hits)).encode("utf-8"),
            contracts.canonical_json(default_no_hits).encode("utf-8"),
        )


if __name__ == "__main__":
    unittest.main()
