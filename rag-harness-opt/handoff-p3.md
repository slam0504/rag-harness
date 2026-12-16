# 交接紀錄：rag-harness-opt-p3-cjk-table-chunking

- **一句話結論**：已完成 M3（`p3`）CJK 多字詞組／同表格列共現排序加權與超長 Markdown 表格選用保表頭分片，全套 221 項測試、`tw_smoke_test.sh` 與 94 檔衛生審計全綠，且預設 ASCII／單字查詢及 `corpus-acme` 切塊指紋維持 100% 基準相容（最新 SHA：`5a21c558487a04d465d43bf27fe508bbda74bf5d`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/ragcore/tokenize.py`、`chunking.py`、`corpus.py`、`profile.py`、`retriever.py`、`storage_sqlite.py`、`storage_memory.py`、`setup/rag-lib/tests/test_rag_cjk.py`、`docs/acceptance/rag-harness-opt.tests.md`（共 9 檔，全數於 `p3`／`slice-m3.md` 允許清單內，未改磁碟 `profile.schema.json` 或任何禁止檔）。
  2. 紅燈證據：`7fb5969667cde316db5c0862a97dc67b0ebfa4d1`（`../rag-harness-records/rag-harness-opt/red-p3.md`，原始紅燈 JUnit `.scratch/ac-runs/8f10e685/junit.xml` 保留在磁碟）；紅燈至 `5a21c55` 測試檔僅有 1 行合成 fixture 長度修正（將 `oversized_decision` 的 `notes` 由 309 字元補滿至 >430 字元以匹配既有 `> 400` 斷言），未刪減或放寬任何紅燈斷言。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S04_1 RHO_S04_2` 跑完整 `test_rag_*.py` 共 221 tests 0 failures（執行目錄 `.scratch/ac-runs/fcc21bf2`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p3.md`），並通過 `tw_smoke_test.sh`（五角色與異常退出碼通過；未設定 `TW_SKILL_DIR` 故跳過外部技能目錄雜湊檢查）與 `audit_hygiene.py --root .` 94 檔 exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m3-r1.md`）。
  4. 決定性與基準相容保證：純 ASCII 與單一 CJK 字查詢 `compute_cjk_phrase_boost` 回傳 `0.0` 且 SQLite 維持原 SQL `LIMIT ?`，確保 `_FROZEN_PRE_M1_QUERY_JSON`（`"FTS5"`）逐位元組不變；多字 CJK 查詢在 SQLite 免先截斷重排並與 `InMemoryBackend` 排序一致；`split_tables=False` 預設行為不變（`corpus-acme` 維持 27 chunks 與基準 `fingerprint`），`split_tables=True` 絕不切分 `fenced_entry_langs` 或程式碼圍欄。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p3` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待雙軌唯讀審查（分支：`feat/rag-harness-opt-p3-cjk-table-chunking`，最新 SHA：`5a21c558487a04d465d43bf27fe508bbda74bf5d`）
- **基準起點**：`rag-harness-opt-base-v3`（`dc200370f59d3c08a0074d14ed0c6454f57cf461`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 紅燈證據 `rag-harness-opt/red-p3.md` ｜ 部分驗收 `rag-harness-opt/acceptance-run-p3.md` ｜ 本輪審查 `rag-harness-opt/review-p3-r1.md`

## 1. 已做的決定
- **雙後端 CJK 詞組／同表格列分層加權**：保留單字 CJK `AND` 召回，對長度 `>= 2` CJK 詞組或 `>= 2` 唯一 CJK 字元查詢依「完整連續詞組 > 同 Markdown 表格資料／表頭列共現 > 同行共現 > 跨段分散單字」分層加分；SQLite 於多字 CJK 查詢時取回完整 `AND` 命中集重排後再切片 `[:limit]`，防止小 `limit` 在重排前截斷完整詞組命中。
- **選用保表頭表格分片與規則版本綁定**：`chunk_document(..., split_tables=True)` 僅切分超長合法多列 GFM 表格（每片保留表頭與分隔列，且計入章節首片 `## Heading` 附加預算），非 `entry_langs` 圍欄獨立標記為 `"fence"` 確保與 `decision` 同受絕對保護；`corpus.CHUNKING_RULE_VERSION` 與 `profile.PROFILE_RULE_VERSION` 升至 `2`，並於 `profile.load_profile_schema()` 記憶體結構擴充布林 `chunking.split_tables` 以反映於 `input_manifest_fingerprint`。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S04_1 RHO_S04_2`（221 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p3.md`）
  - `RAG_SCRATCH=/tmp/rag-preaudit-p3 PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && bash setup/rag-lib/teamwork/tw_smoke_test.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（221 tests OK，smoke 五角色與錯誤退出碼 OK［未設 `TW_SKILL_DIR` 跳過技能目錄雜湊檢查］，94 files hygiene OK；受測 SHA：`5a21c558487a04d465d43bf27fe508bbda74bf5d`）
- **未驗證**：
  - `RHO_S05`–`RHO_S07`（其餘 5 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p4`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行獨立唯讀 Codex 雙軌審查（`invoke-auditor.sh --mode milestone --milestone M3 --round 1` 與 `invoke-reviewer.sh --phase p3 --round 1`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v4`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
