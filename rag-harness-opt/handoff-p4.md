# 交接紀錄：rag-harness-opt-p4-compact-lookup

- **一句話結論**：已完成 M4（`p4`：P4 可逆精簡查詢格式 + P5 精確 ID 查詢、兩階段 `preview`/`expand` 與 CLI／唯讀 MCP 選用參數接線），全套 224 項測試、`tw_smoke_test.sh`、97 檔衛生審計與 `git diff --check` 全綠（最新 SHA：`c3d180122b0155cead64ace43316f82e3b60b2ab`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/ragcore/compact.py`、`contracts.py`、`storage_sqlite.py`、`storage_memory.py`、`retriever.py`、`service.py`、`cli.py`、`mcp_server.py`、`setup/rag-lib/tests/test_rag_compact.py`、`test_rag_lookup.py`、`docs/acceptance/rag-harness-opt.tests.md`（共 11 檔，全數於 `p4`／`slice-m4.md` 允許清單內，未修改任何凍結資料模型或禁用檔案）。
  2. 紅燈證據：`74fd89dde07e889ed04b9f9b32efc60a3b33b6e5`（`../rag-harness-records/rag-harness-opt/red-p4.md`，原始紅燈 JUnit `.scratch/ac-runs/68e16b30/junit.xml` 保留在磁碟）；紅燈至 `c3d180122b0155cead64ace43316f82e3b60b2ab` 測試檔 `git diff --stat` 為無差異（0 修改）。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S05_1 RHO_S06_1 RHO_S06_2` 跑完整 `test_rag_*.py` 共 224 tests 0 failures（執行目錄 `.scratch/ac-runs/8181d7f4`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p4.md`），通過 `tw_smoke_test.sh`（五角色與錯誤退出碼通過；未設 `TW_SKILL_DIR` 跳過外部技能目錄雜湊檢查）、`audit_hygiene.py --root .` 97 檔 exit 0 與 `git diff --check 3a7fd00064bd6e8a55d1f2319d8ff3910df1455f` exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m4-r1.md`）。
  4. 契約與邊界保護：預設查詢／驗證／CLI／MCP 輸出與凍結基線逐位元組 100% 一致；`StorageBackend.lookup_chunks` 保持非抽象預設實作；MCP `tools/list` 維持 `["rag_query", "rag_verify"]`、全部呼叫顯式 `read_only=True` 且無任何寫入禁用字串；`preview` 強制 `citable=False` 且雙後端輸出一致，`expand` 核對 `expected_fingerprint` 並於索引重建漂移時拋 `ERR_INDEX_UNAVAILABLE`（exit code `2`）。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p4` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 1 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p4-compact-lookup`，最新 SHA：`c3d180122b0155cead64ace43316f82e3b60b2ab`）
- **基準起點**：`rag-harness-opt-base-v4`（`3a7fd00064bd6e8a55d1f2319d8ff3910df1455f`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 紅燈證據 `rag-harness-opt/red-p4.md` ｜ 本輪審查 `rag-harness-opt/review-p4-r1.md`

## 1. 已做的決定
- **可逆精簡查詢格式（`ragcore/compact.py`）**：`compact_query_result` 依首次出現順序建立頂層 `source_table` 並將完全相同且元素順序一致之 `sources` 陣列替換為 `sources_ref`（不改變 `hits` 順序與任何警告／狀態欄位）；`expand_compact_query_result` 嚴格檢核 `compact_format == 1` 與索引範圍，還原後經 `canonical_json` 序列化與預設輸出逐位元組 100% 一致。
- **跨專案隔離精確 ID 查詢與兩階段 `preview`/`expand`**：`lookup_chunks` 與 `retrieve_by_ids` 強制要求 `project` 過濾以避免跨專案同 `doc_id`／`entry_id` 混淆，並禁止精確 ID 與非空 `text` 或同時傳入 `chunk_id`/`chunk_ids` 靜默混用；`preview` 省略後端相依 `score` 使 SQLite 與 InMemory 輸出逐位元組一致、強制標記頂層與命中 `citable=False` 並保留警告、狀態、取代關係與索引雙指紋；`expand` 強制要求 `expected_fingerprint` 與精確 ID，於索引重建指紋漂移時以 `ERR_INDEX_UNAVAILABLE`（exit `2`）拒絕。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S05_1 RHO_S06_1 RHO_S06_2`（224 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p4.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_compact.py' && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_lookup.py' && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && bash setup/rag-lib/teamwork/tw_smoke_test.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root . && git diff --check 3a7fd00064bd6e8a55d1f2319d8ff3910df1455f` → 通過（224 tests OK，smoke 五角色與異常退出碼 OK［未設 `TW_SKILL_DIR` 跳過外部技能目錄雜湊檢查］，97 files hygiene OK，diff check 0 warnings；受測 SHA：`c3d180122b0155cead64ace43316f82e3b60b2ab`）
- **未驗證**：
  - `RHO_S07_1`、`RHO_S07_2`（其餘 2 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p5`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行第 1 輪獨立唯讀 Codex 雙軌審查（`invoke-auditor.sh --mode milestone --milestone M4 --round 1` 與 `invoke-reviewer.sh --phase p4 --round 1`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v5`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`，暫存產物一律置於工作樹 `.scratch/` 下。
