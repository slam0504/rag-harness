# 交接紀錄：rag-harness-opt-p6-docs-acceptance

- **一句話結論**：已完成 M6（`p6`）`CONTRACTS.md` §11 可選相容擴充契約、`README.md` 使用說明與 `RHO_S07_2` 端到端決定性驗收測試，並通過無 `--cases`／`--regression` 之完整 13 案例 `ac_trace.py --run`（exit `0`）、`run_rag_all.sh`、`test_workflow_compat.sh` 與 99 檔衛生審計（最新 SHA：`85212e0f0ff5e776afa607c4d548621bbcb39435`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`setup/rag-lib/CONTRACTS.md`、`README.md`、`setup/rag-lib/tests/test_rag_acceptance.py`、`docs/acceptance/rag-harness-opt.tests.md`（共 4 檔，全數位於 `p6`／`slice-m6.md` 允許清單內，未觸碰任何 `ragcore/*`、`skills/*`、`setup/install.sh` 或 `docs/acceptance/rag-harness-opt.md`）。
  2. 紅燈證據：`0449ed686af5f577ec3633218cf542b5df69904b`（`../rag-harness-records/rag-harness-opt/red-p6.md`，原始紅燈 JUnit `.scratch/ac-runs/d42d73f4/junit.xml` 保留在磁碟）；紅燈至 `85212e0f0ff5e776afa607c4d548621bbcb39435` 之 `setup/rag-lib/tests/test_rag_acceptance.py` 與 `docs/acceptance/rag-harness-opt.tests.md` `git diff --stat` 為無差異（0 修改）。
  3. 完整 13 案例 BDD 驗收：不帶 `--cases` 與 `--regression` 執行 `ac_trace.py --run`（核對 `red-p1.md`..`red-p6.md` 全數 6 份紅燈證據，執行目錄 `.scratch/ac-runs/faf107f0`）結束碼 `0`、`結論：通過`（13/13 必驗案例全數通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p6.md`）。
  4. 契約與說明文件對齊：`setup/rag-lib/CONTRACTS.md` 保留 §§1–10 凍結定義並新增 §11 詳列 M1–M5 選用擴充、介面簽名、`service.check_stale` 與 CLI／MCP `result["staleness"]` 結構區分，並明確揭露 M4 審計提醒之「舊版索引缺 `input_manifest_fingerprint` 時 `expand_fingerprint` 相容退回 `index.fingerprint` 之降級限制與重建建議」；`README.md` 補齊相對路徑 CLI 範例（對齊真實旗標 `--doc-id` 與真實內建條目 `--entry-id starter-dec-001`）及 `skills/shared/delegation.md` 按需拆讀說明。
  5. 全套回歸與相容性：通過 `run_rag_all.sh`、`tw_smoke_test.sh`、`install.sh --check`、`test_install.sh`、`test_workflow_compat.sh`、`audit_hygiene.py --root .`（99 files 0 違規）與 `git diff --check e8d1fc277ed62b92bc9bef8772436f5d821c7fca`（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m6-r1.md`）。

- **目前狀態**：待第 1 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p6-docs-acceptance`，最新 SHA：`85212e0f0ff5e776afa607c4d548621bbcb39435`）
- **基準起點**：`rag-harness-opt-base-v6`（`e8d1fc277ed62b92bc9bef8772436f5d821c7fca`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 紅燈證據 `rag-harness-opt/red-p6.md` ｜ 完整驗收報告 `rag-harness-opt/acceptance-run-p6.md` ｜ 本輪審查 `rag-harness-opt/review-p6-r1.md`

## 1. 已做的決定
- **契約文件分層呈現（`setup/rag-lib/CONTRACTS.md` §11）**：維持 §§1–10 凍結契約結構不動，將 M1–M5 新增能力集中於 §11（§11.1 `GitSnapshotCache`、§11.2 `input_manifest_fingerprint`／`check_stale`、§11.3 `citation_eligibility`／`--strict-citation`、§11.4 CJK 詞組加權與 `split_tables`、§11.5 `compact_format=1`／`source_table`／`sources_ref`、§11.6 `lookup_chunks`／`preview`／`expand`／`expand_fingerprint` 與舊版索引退回限制、§11.7 CLI／MCP 選用參數總覽）。
- **端到端雙目錄決定性驗收測試（`RHO_S07_2`）**：於 `test_rag_acceptance.py` 保留既有 `test_ac1`..`test_ac6` 全數測試不動，新增 `test_RHO_S07_2_contracts_docs_hygiene_and_end_to_end_deterministic_extensions` 實際執行 `audit_hygiene.py` 與兩組獨立目錄完整建置／預設查詢／`compact` 逐位元組無損還原／唯讀 `check_stale`／條目隔離 `citation_eligibility`／`preview`→`expand` 雙次位元組決定性比對及文件契約完整性檢核。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run`（無 `--cases`、無 `--regression`，核對 `red-p1.md`..`red-p6.md` 共 13/13 必驗案例全數通過，exit `0`；報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p6.md`，原始 JUnit `.scratch/ac-runs/faf107f0/junit.xml`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && bash setup/rag-lib/tests/run_rag_all.sh && bash setup/rag-lib/teamwork/tw_smoke_test.sh && bash setup/install.sh --check && bash setup/tests/test_install.sh && bash setup/tests/test_workflow_compat.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root . && test -z "$(git status --porcelain --untracked-files=all)"` → 全數通過（受測 SHA：`85212e0f0ff5e776afa607c4d548621bbcb39435`）
- **未驗證**：
  - 整合分支 `feat/rag-harness-opt` squash merge 後之 `p6` 4.6 完整驗收、最終總審計 `audit-final.md` 與 4.7 合併回 `main` 前驗證（將於本輪雙軌審查通過並合併後立即執行）。

## 3. 下一步
1. 執行 M6 第 1 輪獨立唯讀 Codex 雙軌審查（`invoke-auditor.sh --mode milestone --milestone M6 --round 1` 與 `invoke-reviewer.sh --phase p6 --round 1`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併、4.6 完整無過濾 `ac_trace.py --run` 整合驗證、Teamwork 最終總審計與 4.7 Step 1–2 合併前驗證。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`，暫存產物一律置於工作樹 `.scratch/` 下。
