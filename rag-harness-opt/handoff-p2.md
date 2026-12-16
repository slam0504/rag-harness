# 交接紀錄：rag-harness-opt-p2-citation-eligibility

- **一句話結論**：已完成 M2（`p2`）引用資格明確化、條目級內嵌來源獨立槽位隔離、格式錯誤條目 `sources` 拒絕攔截、省略狀態條目取代效力一致性及預設 `service.query()` 100% 基準相容，全套 219 項測試、`tw_smoke_test.sh` 與 93 檔衛生審計全綠（最新 SHA：`ea64ee69561eebbf96baf3e1d4070593955bdf73`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/ragcore/contracts.py`、`setup/rag-lib/ragcore/service.py`、`setup/rag-lib/teamwork/tw_adapter.py`、`setup/rag-lib/tests/test_rag_citation.py`、`docs/acceptance/rag-harness-opt.tests.md`（全數於 `p2` 允許清單內）。
  2. 紅燈證據：`6d789f638eb6b39a50b55437f5ad368383146606`（`../rag-harness-records/rag-harness-opt/red-p2.md`，原始紅燈 JUnit `.scratch/ac-runs/676b0bb6/junit.xml` 保留在磁碟）；後續輪次僅新增同 ID 內嵌來源衝突、省略狀態取代關係、預設 `query()` 基準相容及格式錯誤條目 `sources` 回歸斷言，未削弱或刪除任何既有紅燈斷言。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S03_1 RHO_S03_2` 跑完整 `test_rag_*.py` 共 219 tests 0 failures（執行目錄 `.scratch/ac-runs/906677f2`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p2.md`），並通過 `tw_smoke_test.sh` 與 `audit_hygiene.py --root .` 93 檔 exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m2-r2.md`）。
  4. 審計與審查意見全數落實：(B1) 選用引用資格路徑以 `_verify_entry_sources` 獨立槽位 ID 防止父文件同 ID 遮蔽；(B2) `contracts.build_supersede_index(..., inherit_entry_doc_status=False)` 使省略 `status` 之條目不取得取代效力；(B3) 預設 `service.query()` 維持基準相容，且選用路徑對非陣列／型別錯誤之條目明示 `sources`（如 `[123]`、`[false]`、`MISSING`、`null`）一律標記 `SOURCE_UNAVAILABLE` 與 `citable=false`。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p2` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待最終雙軌唯讀審查（分支：`feat/rag-harness-opt-p2-citation-eligibility`，最新 SHA：`ea64ee69561eebbf96baf3e1d4070593955bdf73`）
- **基準起點**：`rag-harness-opt-base-v2`（`1a6cf7a00b38917ef36924187b17104cdf688415`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 前輪審查 `rag-harness-opt/review-p2-r3.md` ｜ 本輪審查 `rag-harness-opt/review-p2-r4.md`

## 1. 已做的決定
- **選用路徑內嵌來源隔離與畸形來源攔截**：`service.verify(..., include_citation_eligibility=True)` 對任何明示 `"sources"` 之條目一律經 `_verify_entry_sources` 驗證，非 `list`/`tuple` 或無效元素皆標記 `SOURCE_UNAVAILABLE`（`citable=false`），不會靜默退回無來源或父文件來源；預設 `service.query()` 與預設 `service.verify()` 維持 `1a6cf7a` 基準逐位元組不變。
- **省略狀態條目取代效力一致性**：選用引用資格路徑一律以 `inherit_entry_doc_status=False` 重建取代索引。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S03_1 RHO_S03_2`（219 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p2.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && bash setup/rag-lib/teamwork/tw_smoke_test.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（219 tests OK，smoke OK，93 files hygiene OK；受測 SHA：`ea64ee69561eebbf96baf3e1d4070593955bdf73`）
- **未驗證**：
  - `RHO_S04`–`RHO_S07`（其餘 7 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p3`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行獨立唯讀 Codex 審查（`invoke-auditor.sh --mode milestone --milestone M2 --round 2` 與 `invoke-reviewer.sh --phase p2 --round 4`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v3`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
