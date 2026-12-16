# 交接紀錄：rag-harness-opt-p2-citation-eligibility

- **一句話結論**：已完成 M2（`p2`）引用資格明確化、條目級狀態／來源獨立驗證與 `tw_adapter.py --strict-citation` 選用閘門，紅燈至綠燈測試檔零差異，全套 219 項測試、`tw_smoke_test.sh` 與 93 檔衛生審計全綠（最新 SHA：`e7301e694fbe2a7e22e0c662b2c6f22439e0337f`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/ragcore/contracts.py`、`setup/rag-lib/ragcore/service.py`、`setup/rag-lib/teamwork/tw_adapter.py`、`setup/rag-lib/tests/test_rag_citation.py`、`docs/acceptance/rag-harness-opt.tests.md`（全數於 `milestones.md` 與 `rag-harness-opt-plan.md` `p2` 允許清單內）。
  2. 紅燈證據：`6d789f638eb6b39a50b55437f5ad368383146606`（`../rag-harness-records/rag-harness-opt/red-p2.md`，原始 JUnit 保留於 `.scratch/ac-runs/676b0bb6/junit.xml`）；綠燈實作未修改任何紅燈測試或規格檔（`git diff 6d789f6 HEAD -- setup/rag-lib/tests docs/acceptance` 輸出為空）。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S03_1 RHO_S03_2` 跑完整 `test_rag_*.py` 共 219 tests 0 failures（執行目錄 `.scratch/ac-runs/1a71b9d0`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p2.md`，紅燈至綠燈測試檔無差異），並通過 `tw_smoke_test.sh` 與 `audit_hygiene.py --root .` 93 檔 exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m2-r1.md`）。
  4. 契約與隔離設計：以修改前固定基準位元組快照鎖定預設 `service.verify` 與 `tw_adapter.py` `builder`／`auditor` stdout 不變；`include_citation_eligibility=True` 對 `fenced-entry` 維持獨立審核單位（省略 `status` 時預設 `draft_status` 不繼承文件核准狀態）並獨立驗證各條目完整 `sources`，跨 SQLite 與 InMemory 後端輸出 100% 一致。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p2` 4.6 將執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`（不在 4.6 使用 `--cases`），完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 1 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p2-citation-eligibility`，最新 SHA：`e7301e694fbe2a7e22e0c662b2c6f22439e0337f`）
- **基準起點**：`rag-harness-opt-base-v2`（`1a6cf7a00b38917ef36924187b17104cdf688415`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 審查紀錄 `rag-harness-opt/review-p2-r1.md`

## 1. 已做的決定
- **五維引用資格與固定排序原因**：`contracts.evaluate_citation_eligibility` 明確回傳 `exists`、`approved`、`effective`、`source_verified`、`citable` 與排序後 `reasons`；未知 `doc_id` 於預設與選用模式皆維持 `ok=True, documents=[]`，選用模式另以 `requested.citation_eligibility` 表達 `not_found`。
- **條目級獨立資格與來源隔離**：`service.verify(..., include_citation_eligibility=True)` 逐一列舉各文件內嵌 `fenced-entry`，不繼承父文件 `approved`，並針對條目自有或內嵌 `sources` 獨立呼叫 `provenance.verify_document` 核對雜湊與行號。
- **`tw_adapter.py --strict-citation` 選用閘門**：`builder` 與 `auditor` 開啟 `--strict-citation` 時攔截 `DOC_NOT_APPROVED`（草稿）、`SOURCE_UNAVAILABLE` 及 `ENTRY_NOT_CITABLE`（引用含草稿條目之總帳文件或直接引用未核准／來源異常之條目），同時支援直接引用已核准且來源已驗證之獨立 `entry_id`。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S03_1 RHO_S03_2`（219 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p2.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && bash setup/rag-lib/teamwork/tw_smoke_test.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（219 tests OK，smoke OK，93 files hygiene OK；受測 SHA：`e7301e694fbe2a7e22e0c662b2c6f22439e0337f`）
- **未驗證**：
  - `RHO_S04`–`RHO_S07`（其餘 7 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p3`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行獨立唯讀 Codex 審查（`invoke-auditor.sh --mode milestone --milestone M2 --round 1` 與 `invoke-reviewer.sh --phase p2 --round 1`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v3`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
