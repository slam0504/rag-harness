# 交接紀錄：rag-harness-opt-p2-citation-eligibility

- **一句話結論**：已完成 M2（`p2`）第 2 輪審查修復（消除條目內嵌來源與父文件同 ID 來源遮蔽、統一省略狀態條目於取代關係索引視為草稿不生效），全套 219 項測試、`tw_smoke_test.sh` 與 93 檔衛生審計全綠（最新 SHA：`05d269e90af2ec0f180f174a0c97f090865749db`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/ragcore/contracts.py`、`setup/rag-lib/ragcore/service.py`、`setup/rag-lib/teamwork/tw_adapter.py`、`setup/rag-lib/tests/test_rag_citation.py`、`docs/acceptance/rag-harness-opt.tests.md`（全數於 `p2` 允許清單內）。
  2. 紅燈證據：`6d789f638eb6b39a50b55437f5ad368383146606`（`../rag-harness-records/rag-harness-opt/red-p2.md`，原始紅燈 JUnit `.scratch/ac-runs/676b0bb6/junit.xml` 保留在磁碟）；r2 僅新增同 ID 內嵌來源衝突與省略狀態取代關係回歸斷言，未削弱或刪除任何既有紅燈斷言。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S03_1 RHO_S03_2` 跑完整 `test_rag_*.py` 共 219 tests 0 failures（執行目錄 `.scratch/ac-runs/bf2206c7`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p2.md`），並通過 `tw_smoke_test.sh` 與 `audit_hygiene.py --root .` 93 檔 exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m2-r2.md`）。
  4. r1 兩項阻塞全數修復：(B1) `service._verify_entry_sources` 對條目內嵌來源使用獨立槽位 ID 驗證後還原顯示 `id` 與 `warning.source_id`，徹底防止被父文件同 ID 來源遮蔽（同步套用於 `query` 與 `verify`）；(B2) `contracts.build_supersede_index(..., inherit_entry_doc_status=False, draft_status=...)` 與 `service.verify(..., include_citation_eligibility=True)` 由語料快照重建取代索引，確保省略 `status` 之條目不繼承父文件 `approved` 亦不取得取代效力。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p2` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 2 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p2-citation-eligibility`，最新 SHA：`05d269e90af2ec0f180f174a0c97f090865749db`）
- **基準起點**：`rag-harness-opt-base-v2`（`1a6cf7a00b38917ef36924187b17104cdf688415`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 前輪審查 `rag-harness-opt/review-p2-r1.md` ｜ 本輪審查 `rag-harness-opt/review-p2-r2.md`

## 1. 已做的決定
- **內嵌來源獨立槽位隔離（B1）**：字串項目維持依 ID 參照父文件首次出現之 `sources`，而內嵌 `Mapping` 項目一律分配獨立合成槽位 ID 送入 `provenance.verify_document` 後還原原始 `id` 與警告 `source_id`，消除同 ID 遮蔽。
- **省略狀態條目取代效力一致性（B2）**：`contracts.build_supersede_index` 新增 `inherit_entry_doc_status`（預設 `True` 保持既有相容），選用引用資格路徑一律以 `inherit_entry_doc_status=False` 重建取代索引，使省略 `status` 之條目於本身資格與取代邊皆一致視為 `draft`。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S03_1 RHO_S03_2`（219 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p2.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && bash setup/rag-lib/teamwork/tw_smoke_test.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（219 tests OK，smoke OK，93 files hygiene OK；受測 SHA：`05d269e90af2ec0f180f174a0c97f090865749db`）
- **未驗證**：
  - `RHO_S04`–`RHO_S07`（其餘 7 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p3`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行獨立唯讀 Codex 第 2 輪審查（`invoke-auditor.sh --mode milestone --milestone M2 --round 2` 與 `invoke-reviewer.sh --phase p2 --round 2`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v3`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
