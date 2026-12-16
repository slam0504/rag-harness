# 交接紀錄：rag-harness-opt-p1-cache-manifest

- **一句話結論**：已完成 M1（`p1`）第 2 輪審查修正（單次二進位讀檔防 TOCTOU、linked worktree `.git` 指向檔衛生排除、預設 `index` 輸出鍵相容與位元組快照／LRU 容量測試），全套 216 項測試與 92 檔衛生審計全綠（最新 SHA：`0b38d961b007efac6208a654f2f3c2c0e9efa2cd`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`sourceverify.py`、`provenance.py`、`profile.py`、`corpus.py`、`indexer.py`、`service.py`、`cli.py`、`audit_hygiene.py`，以及測試 `test_rag_hygiene.py`、`test_rag_gitcache.py`、`test_rag_manifest.py` 與 `docs/acceptance/rag-harness-opt.tests.md`（均於 `milestones.md` 與 `rag-harness-opt-plan.md` `p1` 允許清單內）。
  2. 紅燈證據：`34086f3edfbcce34559583a1799177abc58f0825`（`../rag-harness-records/rag-harness-opt/red-p1.md`）；r2 僅新增防 TOCTOU、位元組快照與 LRU／bytes 上限回歸斷言，未刪改既有紅燈斷言。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S01_1 RHO_S01_2 RHO_S02_1 RHO_S02_2` 跑完整 `--pattern 'test_rag_*.py'` 共 216 tests 0 failures（執行目錄 `.scratch/ac-runs/ba2e1168`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p1.md`），且於 linked worktree 內執行 `audit_hygiene.py --root .` 92 檔 exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m1-r2.md`）。
  4. r1 阻塞全數修復：`load_corpus(..., include_manifest=True)` 以單次 `"rb"` 讀檔同步衍生語料與清單雜湊消除 TOCTOU；`audit_hygiene.py` 排除 `.git` 指向檔；預設 `build_index`／`rag.py index` 維持基線 6 鍵輸出（`--include-manifest` 選用揭露）。
  5. 驗收邊界說明：`acceptance-run-p1.md` 為 `p1` 階段指定 4 案例之部分驗收（不替代全規格完整驗收）；`p1`–`p5` 的 4.6 執行 `run_rag_all.sh` 與 `ac_trace.py --verify-chain`，待 `p6` 13 案例全數到齊後於 `p6` 4.6 與 4.7 執行不帶 `--cases` 之完整 `ac_trace.py --run`（依 `docs/acceptance/rag-harness-opt-plan.md` 第 13–17 行）。

- **目前狀態**：待第 2 輪審查（分支：`feat/rag-harness-opt-p1-cache-manifest`，最新 SHA：`0b38d961b007efac6208a654f2f3c2c0e9efa2cd`）
- **基準起點**：整合分支 `origin/feat/rag-harness-opt`（`724605379f751a424e52596610f91f5c2c9c5e90`，自 `rag-harness-opt-base-v1` `05e07a6` 補齊 `p1` 範圍宣告）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 票單 `rag-harness-opt-plan-v1` ｜ 前輪審查 `rag-harness-opt/review-p1-r1.md` ｜ 本輪審查 `rag-harness-opt/review-p1-r2.md`

## 1. 已做的決定
- **單次讀取綁定語料與清單指紋**：`corpus.load_corpus(..., include_manifest=True)` 對每份語料檔僅開啟一次 `"rb"`，由同一份位元組同步計算 SHA-256 清單與 UTF-8 解碼分塊，杜絕建置期間檔案變動造成索引與指紋脫鉤。
- **請求級有界 Git 快取與預設輸出相容**：`GitSnapshotCache` 僅於單次 `service.query`／`service.verify` 內快取 40 碼 SHA 之 `commit_exists` 與 `git_blob`（LRU 筆數與位元組雙上限），不快取 `local_owner_doc`；`build_index`、`rag.py index`、`service.query`、`service.verify` 預設輸出位元組與基線完全一致。
- **Linked Worktree 衛生掃描相容**：`audit_hygiene.py` 同時排除目錄與檔案名稱為 `.git` 之 Git 元資料指向檔，使階段 worktree 與整合 worktree 皆可通過全庫衛生審計。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S01_1 RHO_S01_2 RHO_S02_1 RHO_S02_2`（執行完整 `test_rag_*.py` 216 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p1.md`，JUnit：`.scratch/ac-runs/ba2e1168/junit.xml`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（216 tests OK，92 files hygiene OK；受測 SHA：`0b38d961b007efac6208a654f2f3c2c0e9efa2cd`）
- **未驗證**：
  - `RHO_S03`–`RHO_S07`（其餘 9 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依規劃排定於 `p2`–`p6` 實作並於 `p6` 4.6／4.7 完成全規格完整驗收。

## 3. 下一步
1. 執行獨立唯讀 Codex 第 2 輪審查（`invoke-auditor.sh --mode milestone --milestone M1 --round 2` 與 `invoke-reviewer.sh --phase p1 --round 2`）。
2. 兩項審查皆通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v2`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
