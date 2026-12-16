"""BDD acceptance tests for CJK phrase/same-row boost and opt-in oversized table chunking (RHO_S04)."""

from __future__ import annotations

import copy
import inspect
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

from ragcore import (  # noqa: E402
    chunking,
    contracts,
    corpus,
    indexer,
    profile,
    retriever,
    service,
    tokenize,
)
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.storage_sqlite import SqliteFtsStorage  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_PATH = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")
_BASELINE_ACME_FINGERPRINT = (
    "618e28f152ba794d2aba60bdeadbeabfa2f121e752e6d29ca78b842f8d827c28"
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


def _make_cjk_doc(
    *,
    doc_id: str,
    title: str,
    document_type: str,
    heading: str,
    body: str,
) -> str:
    return (
        "---\n"
        f'title: "{title}"\n'
        f'doc_id: "{doc_id}"\n'
        f'document_type: "{document_type}"\n'
        'status: "approved"\n'
        'owner: "acme-team"\n'
        "supersedes: []\n"
        "sources: []\n"
        "---\n\n"
        f"{heading}\n\n"
        f"{body.strip()}\n"
    )


def _scattered_high_tf_body() -> str:
    # Each paragraph contains only one character from "離線索引重建" and "自動",
    # repeated across 4 rounds so raw single-char BM25 / TF exceeds phrase docs.
    round_paras = [
        "離散節點。",
        "線路配置。",
        "索取參數。",
        "引用模組。",
        "重複測試。",
        "建立環境。",
        "自由欄位。",
        "動作觸發。",
    ]
    blocks: list[str] = []
    for _round_idx in range(4):
        blocks.extend(round_paras)
    return "\n\n".join(blocks)


def _oversized_table_parts() -> tuple[str, str, list[str], str]:
    oversized_header = "| 項目代號 | 檢核規則說明 | 狀態 |"
    oversized_sep = "| --- | --- | --- |"
    oversized_rows = [
        f"| ROW-{idx:02d} | 驗證離線索引重建規則第 {idx:02d} 項與預算科目核銷稽核欄位完整性測試說明 | 啟用 |"
        for idx in range(1, 13)
    ]
    oversized_table = "\n".join([oversized_header, oversized_sep, *oversized_rows])
    return oversized_header, oversized_sep, oversized_rows, oversized_table


def _table_and_fence_body() -> tuple[str, list[str], str]:
    small_table = (
        "| 代號 | 名稱 |\n"
        "| --- | --- |\n"
        "| S1 | 預算科目核銷 |\n"
        "| S2 | 權限稽核紀錄 |"
    )

    _hdr, _sep, oversized_rows, oversized_table = _oversized_table_parts()

    oversized_prose = (
        "本段為超長單一純文字說明段落，主要描述離線索引重建流程、預算科目核銷檢核標準、"
        "權限稽核紀錄保存規範與語料切詞一致性檢查機制。"
    ) * 7

    pipe_prose = "\n".join(
        f"第 {idx:02d} 行 | 管線符號說明 | 無分隔列之一般段落測試文字與預算科目核銷紀錄項目"
        for idx in range(1, 11)
    )

    oversized_decision = (
        "```decision\n"
        'id: "ACME-DEC-599"\n'
        'statement: "| 階段一 | 離線索引重建與預算科目核銷規則確認 | 階段二 | 權限稽核紀錄與表格切分驗證完整保留 | 階段三 | 決定性指紋檢核與跨後端一致排序 | 階段四 | 唯讀模式與來源驗證隔離查核 |"\n'
        'notes: "| 欄目甲 | 確保所有內嵌決策條目於啟用表格分片時仍為單一完整區塊 | 欄目乙 | 絕不因條目內含管線符號或超過最大字數而被切分拆散 | 欄目丙 | 驗證決策條目字元總長超過四百字元門檻時依然維持單一 fenced-entry 片段且屬性解析完整無誤 | 欄目丁 | 確認跨後端索引與雜湊指紋完全決定性且不含任何本機路徑資訊 |"\n'
        'status: "approved"\n'
        "superseded_by: null\n"
        "sources: []\n"
        "scope:\n"
        '  area: "table-chunking"\n'
        "```"
    )

    fake_table_rows = "\n".join(
        f"| FENCE-{idx:02d} | 程式碼圍欄內的假表格列第 {idx:02d} 項必須完整保留不被切分 | 保留 |"
        for idx in range(1, 9)
    )
    oversized_code_fence = (
        "```markdown\n"
        "| 偽表格欄A | 偽表格欄B | 偽表格欄C |\n"
        "| --- | --- | --- |\n"
        f"{fake_table_rows}\n"
        "```"
    )

    body = "\n\n".join(
        [
            "## 表格與圍欄測試",
            small_table,
            oversized_table,
            oversized_prose,
            pipe_prose,
            oversized_decision,
            oversized_code_fence,
        ]
    )
    return body, oversized_rows, oversized_table


class TestRagCjkAndTableChunking(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("AC-MISSING: SQLite FTS5 extension unavailable")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-cjk"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically(
        self,
    ) -> None:
        record_data_source(
            "RHO_S04_1",
            "test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically",
            "fake",
            "Synthetic 4-document CJK corpus contrasting contiguous phrase, same Markdown table row co-occurrence, scattered high-TF paragraphs, and missing-character exclusion across SqliteFtsStorage and InMemoryBackend",
        )

        corpus_dir = os.path.join(self.work_dir, "corpus_cjk")
        _write_text(
            os.path.join(corpus_dir, "notes", "notes", "ACME-501.md"),
            _make_cjk_doc(
                doc_id="ACME-501",
                title="跨段分散測試文件",
                document_type="note",
                heading="## 分散段落記錄",
                body=_scattered_high_tf_body(),
            ),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "runbooks", "ACME-502.md"),
            _make_cjk_doc(
                doc_id="ACME-502",
                title="同列共現表格測試文件",
                document_type="runbook",
                heading="## 同列檢核表",
                body=(
                    "| 項目 | 處置 | 結果 |\n"
                    "| --- | --- | --- |\n"
                    "| 離線索引 | 自動重建 | 正常 |\n"
                    "| 預算科目核銷 | 權限稽核紀錄 | 通過 |"
                ),
            ),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-503.md"),
            _make_cjk_doc(
                doc_id="ACME-503",
                title="完整詞組測試文件",
                document_type="adr",
                heading="## 完整詞組條目",
                body=(
                    "系統支援離線索引重建機制以確保穩定性。\n\n"
                    + (
                        "本條目記載核心模組之架構設計背景與介面規範摘要，"
                        "涵蓋組態載入順序、沙盒邊界條件與日常維運檢核流程說明，"
                        "供後續版本維護與稽核參考使用。"
                    )
                    * 4
                ),
            ),
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "notes", "ACME-504.md"),
            _make_cjk_doc(
                doc_id="ACME-504",
                title="缺字排除測試文件",
                document_type="note",
                heading="## 缺字項目",
                body="系統執行離線索引與重複測試，但缺少最後一個關鍵字。",
            ),
        )

        db_path = os.path.join(self.work_dir, "cjk.sqlite")
        indexer.build_index(db_path, [(self.acme_profile, corpus_dir)])

        mem_backend = InMemoryBackend()
        indexer.build_index(
            None,
            [(self.acme_profile, corpus_dir)],
            backend_factory=lambda: mem_backend,
        )

        sqlite_backend = SqliteFtsStorage(db_path, read_only=True)
        try:
            # AC-ASSERT: RHO_S04_1 保留單字 AND 召回集合且兩種後端排序一致為 [ACME-503, ACME-502, ACME-501]，ACME-504 不在召回中
            sql_res_10 = retriever.retrieve(sqlite_backend, "離線索引重建", limit=10)
            mem_res_10 = retriever.retrieve(mem_backend, "離線索引重建", limit=10)
            sql_ids_10 = [hit["doc_id"] for hit in sql_res_10["hits"]]
            mem_ids_10 = [hit["doc_id"] for hit in mem_res_10["hits"]]
            self.assertEqual(set(sql_ids_10), {"ACME-503", "ACME-502", "ACME-501"})
            self.assertEqual(sql_ids_10, ["ACME-503", "ACME-502", "ACME-501"])
            self.assertEqual(mem_ids_10, ["ACME-503", "ACME-502", "ACME-501"])

            # AC-ASSERT: RHO_S04_1 直接呼叫 StorageBackend.search 亦須回傳正確詞組／同列優先排序
            q_tokens = tokenize.tokenize("離線索引重建")
            raw_sql_ids = [
                hit.doc_id
                for hit in sqlite_backend.search(q_tokens, {}, limit=10)
            ]
            raw_mem_ids = [
                hit.doc_id
                for hit in mem_backend.search(q_tokens, {}, limit=10)
            ]
            self.assertEqual(raw_sql_ids, ["ACME-503", "ACME-502", "ACME-501"])
            self.assertEqual(raw_mem_ids, ["ACME-503", "ACME-502", "ACME-501"])

            # AC-ASSERT: RHO_S04_1 小 limit (limit=1, limit=2) 不得因重排前截斷而遺失高分詞組／同列命中
            sql_ids_1 = [
                hit["doc_id"]
                for hit in retriever.retrieve(
                    sqlite_backend, "離線索引重建", limit=1
                )["hits"]
            ]
            mem_ids_1 = [
                hit["doc_id"]
                for hit in retriever.retrieve(mem_backend, "離線索引重建", limit=1)[
                    "hits"
                ]
            ]
            self.assertEqual(sql_ids_1, ["ACME-503"])
            self.assertEqual(mem_ids_1, ["ACME-503"])

            sql_ids_2 = [
                hit["doc_id"]
                for hit in retriever.retrieve(
                    sqlite_backend, "離線索引重建", limit=2
                )["hits"]
            ]
            mem_ids_2 = [
                hit["doc_id"]
                for hit in retriever.retrieve(mem_backend, "離線索引重建", limit=2)[
                    "hits"
                ]
            ]
            self.assertEqual(sql_ids_2, ["ACME-503", "ACME-502"])
            self.assertEqual(mem_ids_2, ["ACME-503", "ACME-502"])

            # AC-ASSERT: RHO_S04_1 空白分隔多詞組查詢同列命中優先於分散單字，且雙後端 doc_id/chunk_id 順序完全一致
            sql_multi = retriever.retrieve(
                sqlite_backend, "離線索引 自動重建", limit=10
            )
            mem_multi = retriever.retrieve(mem_backend, "離線索引 自動重建", limit=10)
            sql_pairs = [
                (hit["doc_id"], hit["chunk_id"]) for hit in sql_multi["hits"]
            ]
            mem_pairs = [
                (hit["doc_id"], hit["chunk_id"]) for hit in mem_multi["hits"]
            ]
            self.assertEqual(sql_pairs, mem_pairs)
            multi_doc_ids = [doc_id for doc_id, _chunk_id in sql_pairs]
            self.assertIn("ACME-502", multi_doc_ids)
            self.assertIn("ACME-501", multi_doc_ids)
            self.assertLess(
                multi_doc_ids.index("ACME-502"), multi_doc_ids.index("ACME-501")
            )
        finally:
            sqlite_backend.close()
            mem_backend.close()

        # AC-ASSERT: RHO_S04_1 tokenize.extract_cjk_phrases 應正規化並依首次出現去重萃取長度 >= 2 之連續中文詞組
        self.assertTrue(
            hasattr(tokenize, "extract_cjk_phrases"),
            "tokenize.extract_cjk_phrases is required",
        )
        self.assertEqual(
            tokenize.extract_cjk_phrases("離線索引 重建作業 離線索引"),
            ["離線索引", "重建作業"],
        )
        self.assertEqual(
            tokenize.extract_cjk_phrases("ＦＴＳ５ 離線索引重建 與 權限稽核紀錄"),
            ["離線索引重建", "權限稽核紀錄"],
        )
        self.assertEqual(tokenize.extract_cjk_phrases("FTS5"), [])

        # AC-ASSERT: RHO_S04_1 tokenize.compute_cjk_phrase_boost 對純 ASCII 或單字查詢回傳 0.0，且完整詞組加分高於同列共現與分散單字
        self.assertTrue(
            hasattr(tokenize, "compute_cjk_phrase_boost"),
            "tokenize.compute_cjk_phrase_boost is required",
        )
        self.assertEqual(
            tokenize.compute_cjk_phrase_boost(
                "FTS5 offline index",
                tokenize.extract_cjk_phrases("FTS5"),
                tokenize.tokenize("FTS5"),
            ),
            0.0,
        )
        self.assertEqual(
            tokenize.compute_cjk_phrase_boost(
                "單字測試",
                tokenize.extract_cjk_phrases("單"),
                tokenize.tokenize("單"),
            ),
            0.0,
        )

        query_tokens = tokenize.tokenize("離線索引重建")
        query_phrases = tokenize.extract_cjk_phrases("離線索引重建")
        exact_boost = tokenize.compute_cjk_phrase_boost(
            "系統支援離線索引重建機制以確保穩定性。",
            query_phrases,
            query_tokens,
        )
        same_row_boost = tokenize.compute_cjk_phrase_boost(
            "| 項目 | 處置 | 結果 |\n| --- | --- | --- |\n| 離線索引 | 自動重建 | 正常 |",
            query_phrases,
            query_tokens,
        )
        scattered_boost = tokenize.compute_cjk_phrase_boost(
            _scattered_high_tf_body(),
            query_phrases,
            query_tokens,
        )
        self.assertGreater(exact_boost, same_row_boost)
        self.assertGreater(same_row_boost, scattered_boost)

        # AC-ASSERT: RHO_S04_1 50 倍高詞頻分散單字不得蓋過僅出現 1 次之完整詞組與同表格列，且雙後端排序與分數一致
        self.assertTrue(
            hasattr(tokenize, "compute_cjk_saturated_tf"),
            "tokenize.compute_cjk_saturated_tf is required",
        )
        self.assertEqual(tokenize.compute_cjk_saturated_tf({"離": 50}, []), 0.0)
        tf_1 = tokenize.compute_cjk_saturated_tf({"離": 1, "線": 1}, ["離", "線"])
        tf_50 = tokenize.compute_cjk_saturated_tf({"離": 50, "線": 50}, ["離", "線"])
        tf_10k = tokenize.compute_cjk_saturated_tf(
            {"離": 10000, "線": 10000}, ["離", "線"]
        )
        self.assertGreater(tf_1, 0.0)
        self.assertGreater(tf_50, tf_1)
        self.assertGreater(tf_10k, tf_50)
        self.assertLess(tf_10k, 0.25)

        extreme_dir = os.path.join(self.work_dir, "corpus_cjk_extreme_tf")
        repeat_50_blocks: list[str] = []
        for _ in range(50):
            repeat_50_blocks.extend(["離。", "線。", "索。", "引。", "重。", "建。"])
        _write_text(
            os.path.join(extreme_dir, "notes", "notes", "ACME-511.md"),
            _make_cjk_doc(
                doc_id="ACME-511",
                title="五十倍高詞頻分散文件",
                document_type="note",
                heading="## 五十倍分散段落",
                body="\n".join(repeat_50_blocks),
            ),
        )
        _write_text(
            os.path.join(extreme_dir, "notes", "runbooks", "ACME-512.md"),
            _make_cjk_doc(
                doc_id="ACME-512",
                title="單次同表格列共現文件",
                document_type="runbook",
                heading="## 同列檢核",
                body="| 甲 | 乙 | 丙 |\n| --- | --- | --- |\n| 離線 | 索引 | 重建 |",
            ),
        )
        _write_text(
            os.path.join(extreme_dir, "notes", "adr", "ACME-513.md"),
            _make_cjk_doc(
                doc_id="ACME-513",
                title="單次完整詞組文件",
                document_type="adr",
                heading="## 完整詞組",
                body="系統執行離線索引重建作業僅此一次。",
            ),
        )

        extreme_db = os.path.join(self.work_dir, "cjk_extreme.sqlite")
        indexer.build_index(extreme_db, [(self.acme_profile, extreme_dir)])
        extreme_mem = InMemoryBackend()
        indexer.build_index(
            None,
            [(self.acme_profile, extreme_dir)],
            backend_factory=lambda: extreme_mem,
        )
        extreme_sql = SqliteFtsStorage(extreme_db, read_only=True)
        try:
            sql_ext_ret = retriever.retrieve(extreme_sql, "離線索引重建", limit=10)
            mem_ext_ret = retriever.retrieve(extreme_mem, "離線索引重建", limit=10)
            self.assertEqual(
                [h["doc_id"] for h in sql_ext_ret["hits"]],
                ["ACME-513", "ACME-512", "ACME-511"],
            )
            self.assertEqual(
                [h["doc_id"] for h in mem_ext_ret["hits"]],
                ["ACME-513", "ACME-512", "ACME-511"],
            )

            ext_tokens = tokenize.tokenize("離線索引重建")
            raw_sql_ext = extreme_sql.search(ext_tokens, {}, limit=10)
            raw_mem_ext = extreme_mem.search(ext_tokens, {}, limit=10)
            self.assertEqual(
                [h.doc_id for h in raw_sql_ext],
                ["ACME-513", "ACME-512", "ACME-511"],
            )
            self.assertEqual(
                [h.doc_id for h in raw_mem_ext],
                ["ACME-513", "ACME-512", "ACME-511"],
            )
            for sql_hit, mem_hit in zip(raw_sql_ext, raw_mem_ext):
                self.assertEqual(sql_hit.chunk_id, mem_hit.chunk_id)
                self.assertAlmostEqual(sql_hit.score, mem_hit.score, places=12)
        finally:
            extreme_sql.close()
            extreme_mem.close()

    def test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences(
        self,
    ) -> None:
        record_data_source(
            "RHO_S04_2",
            "test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences",
            "fake",
            "Synthetic Markdown document with small table, 12-row oversized table, oversized prose, pipe-containing non-table prose, decision fenced-entry with pipes, and markdown code fence containing pipe table, plus corpus-acme baseline check",
        )

        # AC-ASSERT: RHO_S04_2 預設語料庫 corpus-acme 維持基準 chunk_count == 27 與 fingerprint 不變
        baseline_db = os.path.join(self.work_dir, "acme_baseline.sqlite")
        baseline_summary = indexer.build_index(
            baseline_db, [(self.acme_profile, ACME_CORPUS_PATH)]
        )
        self.assertEqual(baseline_summary["chunk_count"], 27)
        self.assertEqual(baseline_summary["fingerprint"], _BASELINE_ACME_FINGERPRINT)

        # AC-ASSERT: RHO_S04_2 profile 須接受布林值 chunking.split_tables 並拒絕非布林值
        prof_split_true = copy.deepcopy(self.acme_profile)
        prof_split_true["chunking"] = {
            "max_chars": 240,
            "fenced_entry_langs": ["decision"],
            "split_tables": True,
        }
        self.assertEqual(profile.validate_profile(prof_split_true), [])

        prof_split_false = copy.deepcopy(self.acme_profile)
        prof_split_false["chunking"] = {
            "max_chars": 240,
            "fenced_entry_langs": ["decision"],
            "split_tables": False,
        }
        self.assertEqual(profile.validate_profile(prof_split_false), [])

        prof_split_invalid = copy.deepcopy(self.acme_profile)
        prof_split_invalid["chunking"] = {
            "max_chars": 240,
            "fenced_entry_langs": ["decision"],
            "split_tables": "yes",
        }
        self.assertNotEqual(profile.validate_profile(prof_split_invalid), [])

        # AC-ASSERT: RHO_S04_2 chunk_document 須支援 split_tables 關鍵字參數
        self.assertIn(
            "split_tables",
            inspect.signature(chunking.chunk_document).parameters,
        )

        body, oversized_rows, oversized_table = _table_and_fence_body()
        doc = contracts.Document(
            project="acme-notes",
            doc_id="ACME-601",
            path="notes/notes/ACME-601.md",
            title="表格與圍欄分片測試文件",
            document_type="note",
            status="approved",
            owner="acme-team",
        )

        # AC-ASSERT: RHO_S04_2 split_tables=False 時小表格、超長表格、超長單段、decision 條目與程式碼圍欄皆不切分
        chunks_default = chunking.chunk_document(
            doc,
            body,
            max_chars=240,
            fenced_entry_langs=("decision",),
            split_tables=False,
        )
        oversized_default = [c for c in chunks_default if "| ROW-01 |" in c.text]
        self.assertEqual(len(oversized_default), 1)
        for row in oversized_rows:
            self.assertIn(row, oversized_default[0].text)

        prose_default = [
            c for c in chunks_default if "本段為超長單一純文字說明段落" in c.text
        ]
        self.assertEqual(len(prose_default), 1)
        self.assertEqual(prose_default[0].kind, contracts.CHUNK_KIND_SECTION)

        decision_default = [
            c for c in chunks_default if c.kind == contracts.CHUNK_KIND_FENCED_ENTRY
        ]
        self.assertEqual(len(decision_default), 1)
        self.assertEqual(decision_default[0].attrs.get("id"), "ACME-DEC-599")

        fence_default = [c for c in chunks_default if "| FENCE-01 |" in c.text]
        self.assertEqual(len(fence_default), 1)
        self.assertEqual(fence_default[0].kind, contracts.CHUNK_KIND_SECTION)
        self.assertTrue(fence_default[0].text.rstrip().endswith("```"))

        # AC-ASSERT: RHO_S04_2 split_tables=True 時超長表格分片 >= 3 且每片保留表頭與分隔列、資料列無漏無重、長度 <= 240
        chunks_split = chunking.chunk_document(
            doc,
            body,
            max_chars=240,
            fenced_entry_langs=("decision",),
            split_tables=True,
        )
        small_split = [c for c in chunks_split if "| S1 |" in c.text]
        self.assertEqual(len(small_split), 1)
        self.assertIn("| S2 |", small_split[0].text)

        table_slices = [c for c in chunks_split if "| ROW-" in c.text]
        self.assertGreaterEqual(len(table_slices), 3)
        expected_header = "| 項目代號 | 檢核規則說明 | 狀態 |"
        expected_sep = "| --- | --- | --- |"
        seen_rows: list[str] = []
        for idx, slc in enumerate(table_slices):
            self.assertEqual(slc.kind, contracts.CHUNK_KIND_SECTION)
            self.assertLessEqual(len(slc.text), 240)
            self.assertIn(expected_header, slc.text)
            self.assertIn(expected_sep, slc.text)
            if idx > 0:
                self.assertEqual(slc.ord, table_slices[idx - 1].ord + 1)
            for line in slc.text.splitlines():
                if line.startswith("| ROW-"):
                    seen_rows.append(line)
        self.assertEqual(seen_rows, oversized_rows)

        # AC-ASSERT: RHO_S04_2 split_tables=True 仍絕不切分超長單一段落、無分隔列管線段落、decision fenced-entry 與程式碼圍欄
        prose_split = [
            c for c in chunks_split if "本段為超長單一純文字說明段落" in c.text
        ]
        self.assertEqual(len(prose_split), 1)
        self.assertEqual(prose_split[0].kind, contracts.CHUNK_KIND_SECTION)

        pipe_prose_split = [
            c for c in chunks_split if "無分隔列之一般段落測試文字" in c.text
        ]
        self.assertEqual(len(pipe_prose_split), 1)
        self.assertEqual(pipe_prose_split[0].kind, contracts.CHUNK_KIND_SECTION)
        self.assertIn("第 10 行 | 管線符號說明", pipe_prose_split[0].text)

        decision_split = [
            c for c in chunks_split if c.kind == contracts.CHUNK_KIND_FENCED_ENTRY
        ]
        self.assertEqual(len(decision_split), 1)
        self.assertEqual(decision_split[0].attrs.get("id"), "ACME-DEC-599")
        self.assertGreater(len(decision_split[0].text), 400)

        fence_split = [c for c in chunks_split if "| FENCE-01 |" in c.text]
        self.assertEqual(len(fence_split), 1)
        self.assertEqual(fence_split[0].kind, contracts.CHUNK_KIND_SECTION)
        self.assertTrue(fence_split[0].text.rstrip().endswith("```"))
        self.assertIn("| FENCE-08 |", fence_split[0].text)

        # AC-ASSERT: RHO_S04_2 超長表格位於獨立章節第一個區塊時，附加章節標題後第一片長度仍 <= max_chars 且每片皆含表頭與分隔列
        heading_first_body = f"## 獨立超長表章節\n\n{oversized_table}\n"
        heading_first_chunks = chunking.chunk_document(
            doc,
            heading_first_body,
            max_chars=240,
            fenced_entry_langs=("decision",),
            split_tables=True,
        )
        self.assertGreaterEqual(len(heading_first_chunks), 3)
        self.assertTrue(heading_first_chunks[0].text.startswith("## 獨立超長表章節\n\n"))
        heading_first_rows: list[str] = []
        for idx, slc in enumerate(heading_first_chunks):
            self.assertEqual(slc.kind, contracts.CHUNK_KIND_SECTION)
            self.assertLessEqual(len(slc.text), 240)
            self.assertIn(expected_header, slc.text)
            self.assertIn(expected_sep, slc.text)
            if idx > 0:
                self.assertEqual(slc.ord, heading_first_chunks[idx - 1].ord + 1)
            for line in slc.text.splitlines():
                if line.startswith("| ROW-"):
                    heading_first_rows.append(line)
        self.assertEqual(heading_first_rows, oversized_rows)

        # AC-ASSERT: RHO_S04_2 corpus.CHUNKING_RULE_VERSION 須遞增至 >= 2 且 schema 須包含 split_tables
        self.assertGreaterEqual(corpus.CHUNKING_RULE_VERSION, 2)
        schema = profile.load_profile_schema()
        chunking_props = (
            schema.get("properties", {}).get("chunking", {}).get("properties", {})
        )
        self.assertIn("split_tables", chunking_props)

        # Verify load_corpus, build_index, input_manifest_fingerprint, and check_stale integration
        corpus_dir = os.path.join(self.work_dir, "corpus_table")
        _write_text(
            os.path.join(corpus_dir, "notes", "notes", "ACME-601.md"),
            _make_cjk_doc(
                doc_id="ACME-601",
                title="表格與圍欄分片測試文件",
                document_type="note",
                heading="## 導言",
                body=body,
            ),
        )
        loaded_split = corpus.load_corpus(prof_split_true, corpus_dir)
        loaded_table_slices = [
            c for c in loaded_split["chunks"] if "| ROW-" in c.text
        ]
        self.assertGreaterEqual(len(loaded_table_slices), 3)

        # AC-ASSERT: RHO_S04_2 split_tables 切換須反映於 input_manifest_fingerprint 且 check_stale 偵測為過期
        db_false = os.path.join(self.work_dir, "table_false.sqlite")
        db_true = os.path.join(self.work_dir, "table_true.sqlite")
        idx_false = indexer.build_index(
            db_false, [(prof_split_false, corpus_dir)], include_manifest=True
        )
        idx_true = indexer.build_index(
            db_true, [(prof_split_true, corpus_dir)], include_manifest=True
        )
        self.assertNotEqual(
            idx_false["input_manifest_fingerprint"],
            idx_true["input_manifest_fingerprint"],
        )
        stale_res = service.check_stale(
            db_false, [(prof_split_true, corpus_dir)], read_only=True
        )
        self.assertTrue(stale_res["stale"])

        # AC-ASSERT: RHO_S04_2 表格前後未留空白行緊鄰說明文字時，split_tables=True 仍可切分超長表格並完整保留前後文字
        adj_header = "| 代號 | 檢核規則說明 |"
        adj_sep = "| --- | --- |"
        adj_rows_8 = [
            f"| R{idx:02d} | 規則第 {idx:02d} 項離線索引檢核完整性測試說明 |"
            for idx in range(1, 9)
        ]
        adj_table_8 = "\n".join([adj_header, adj_sep, *adj_rows_8])
        adj_rows_12 = [
            f"| R{idx:02d} | 規則第 {idx:02d} 項離線索引檢核完整性測試說明 |"
            for idx in range(1, 13)
        ]
        adj_table_12 = "\n".join([adj_header, adj_sep, *adj_rows_12])

        lead_chunks = chunking.chunk_document(
            doc,
            "前導說明文字\n" + adj_table_8,
            max_chars=120,
            split_tables=True,
        )
        self.assertEqual(len(lead_chunks), 5)
        self.assertEqual(lead_chunks[0].text, "前導說明文字")
        lead_seen_rows: list[str] = []
        for slc in lead_chunks[1:]:
            self.assertLessEqual(len(slc.text), 120)
            self.assertIn(adj_header, slc.text)
            self.assertIn(adj_sep, slc.text)
            for line in slc.text.splitlines():
                if line.startswith("| R"):
                    lead_seen_rows.append(line)
        self.assertEqual(lead_seen_rows, adj_rows_8)

        trail_chunks = chunking.chunk_document(
            doc,
            adj_table_12 + "\n表格結束說明",
            max_chars=120,
            split_tables=True,
        )
        self.assertEqual(len(trail_chunks), 7)
        self.assertEqual(trail_chunks[-1].text, "表格結束說明")
        trail_seen_rows: list[str] = []
        for slc in trail_chunks[:-1]:
            self.assertLessEqual(len(slc.text), 120)
            self.assertIn(adj_header, slc.text)
            self.assertIn(adj_sep, slc.text)
            for line in slc.text.splitlines():
                if line.startswith("| R"):
                    trail_seen_rows.append(line)
        self.assertEqual(trail_seen_rows, adj_rows_12)

        both_body = "前導說明\n" + adj_table_12 + "\n尾端說明"
        both_chunks = chunking.chunk_document(
            doc,
            both_body,
            max_chars=120,
            split_tables=True,
        )
        self.assertEqual(len(both_chunks), 8)
        self.assertEqual(both_chunks[0].text, "前導說明")
        self.assertEqual(both_chunks[-1].text, "尾端說明")
        both_seen_rows: list[str] = []
        for slc in both_chunks[1:-1]:
            self.assertLessEqual(len(slc.text), 120)
            self.assertIn(adj_header, slc.text)
            self.assertIn(adj_sep, slc.text)
            for line in slc.text.splitlines():
                if line.startswith("| R"):
                    both_seen_rows.append(line)
        self.assertEqual(both_seen_rows, adj_rows_12)

        both_default_chunks = chunking.chunk_document(
            doc,
            both_body,
            max_chars=120,
            split_tables=False,
        )
        self.assertEqual(len(both_default_chunks), 1)
        self.assertIn("前導說明", both_default_chunks[0].text)
        self.assertIn("尾端說明", both_default_chunks[0].text)


if __name__ == "__main__":
    unittest.main()
