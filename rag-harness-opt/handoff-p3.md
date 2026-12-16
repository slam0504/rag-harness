# 交接紀錄：rag-harness-opt-p3-cjk-table-chunking

- **一句話結論**：已完成 M3（`p3`）第 2 輪全數阻塞修正（雙後端一致有界飽和詞頻排序、無空白行緊鄰說明文字之超長表格拆解分片與 `tests.md` 檔尾空行移除），全套 221 項測試、`tw_smoke_test.sh`、94 檔衛生審計與 `git diff --check` 全綠（最新 SHA：`7baf7d860874a6645386836fa1fec789bd00abaa`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/ragcore/tokenize.py`、`chunking.py`、`corpus.py`、`profile.py`、`retriever.py`、`storage_sqlite.py`、`storage_memory.py`、`setup/rag-lib/tests/test_rag_cjk.py`、`docs/acceptance/rag-harness-opt.tests.md`（共 9 檔，全數於 `p3`／`slice-m3.md` 允許清單內）。
  2. 紅燈證據：`7fb5969667cde316db5c0862a97dc67b0ebfa4d1`（`../rag-harness-records/rag-harness-opt/red-p3.md`，原始紅燈 JUnit `.scratch/ac-runs/8f10e685/junit.xml` 保留在磁碟）；紅燈至 `7baf7d8` 測試檔僅有 1 行合成 fixture `notes` 長度補滿與 170 行反例回歸斷言新增，未刪減或放寬任何紅燈斷言。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S04_1 RHO_S04_2` 跑完整 `test_rag_*.py` 共 221 tests 0 failures（執行目錄 `.scratch/ac-runs/9f499a66`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p3.md`），通過 `tw_smoke_test.sh`（五角色與錯誤退出碼通過；未設 `TW_SKILL_DIR` 跳過外部技能目錄雜湊檢查）、`audit_hygiene.py --root .` 94 檔 exit 0 與 `git diff --check dc200370f59d3c08a0074d14ed0c6454f57cf461` exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m3-r2.md`）。
  4. 第 1 輪審查意見全數落實：(B1) 多字 CJK 查詢在雙後端統一採用 `compute_cjk_phrase_boost + compute_cjk_saturated_tf`（有界 `< 0.25`，`InMemoryBackend` 保留 `+ cos`），50 倍高詞頻分散單字絕不反超詞組／同列且雙後端分數與排序 100% 一致；(B2) `chunking.py` 新增 `_extract_table_segments` 辨識無空白行緊鄰說明文字之 GFM 表格邊界並保留前後文字；(B3) 移除 `rag-harness-opt.tests.md` 檔尾空行並全面改用專案 `.scratch/` 執行暫存測試。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p3` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 2 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p3-cjk-table-chunking`，最新 SHA：`7baf7d860874a6645386836fa1fec789bd00abaa`）
- **基準起點**：`rag-harness-opt-base-v3`（`dc200370f59d3c08a0074d14ed0c6454f57cf461`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 前輪審查 `rag-harness-opt/review-p3-r1.md` ｜ 本輪審查 `rag-harness-opt/review-p3-r2.md`

## 1. 已做的決定
- **雙後端統一有界飽和詞頻排序**：當 `needs_cjk_boost=True` 時，SQLite 與 InMemory 統一以 `compute_cjk_phrase_boost + compute_cjk_saturated_tf` 決定詞彙分數（飽和項嚴格有界於 `[0.0, 0.25)`），保證任意高詞頻分散單字不抵銷詞組／同列優先序且雙後端排序完全一致；`needs_cjk_boost=False` 時維持原計分 100% 基準相容。
- **無空白行段落內 GFM 表格邊界拆解**：`split_tables=True` 時以 `_extract_table_segments` 掃描段落內合法 GFM 表格起訖，將前後緊鄰說明文字與超長表格分片乾淨拆解且每片保留表頭與分隔列；`split_tables=False` 預設行為不變。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S04_1 RHO_S04_2`（221 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p3.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && bash setup/rag-lib/teamwork/tw_smoke_test.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root . && git diff --check dc200370f59d3c08a0074d14ed0c6454f57cf461` → 通過（221 tests OK，smoke 五角色與異常退出碼 OK［未設 `TW_SKILL_DIR` 跳過外部技能目錄雜湊檢查］，94 files hygiene OK，diff check 0 warnings；受測 SHA：`7baf7d860874a6645386836fa1fec789bd00abaa`）
- **未驗證**：
  - `RHO_S05`–`RHO_S07`（其餘 5 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p4`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行第 2 輪獨立唯讀 Codex 雙軌審查（`invoke-auditor.sh --mode milestone --milestone M3 --round 2` 與 `invoke-reviewer.sh --phase p3 --round 2`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v4`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`，暫存產物一律置於工作樹 `.scratch/` 下。
