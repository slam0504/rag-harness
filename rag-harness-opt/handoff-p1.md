# 交接紀錄：rag-harness-opt-p1-cache-manifest

- **一句話結論**：已完成 M1（`p1`）固定修改前基準快照測試、LRU 讀取保活測試與使用者明確授權之多階段中間 4.6 驗證契約紀錄，全套 217 項測試與 92 檔衛生審計全綠（最新 SHA：`e8a43a34a308d28f6da4ae8c7ac294234f5d523e`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`sourceverify.py`、`provenance.py`、`profile.py`、`corpus.py`、`indexer.py`、`service.py`、`cli.py`、`audit_hygiene.py`，以及測試 `test_rag_hygiene.py`、`test_rag_gitcache.py`、`test_rag_manifest.py` 與 `docs/acceptance/rag-harness-opt.tests.md`（全數於 `milestones.md` 與 `rag-harness-opt-plan.md` `p1` 允許清單內）。
  2. 紅燈證據：`34086f3edfbcce34559583a1799177abc58f0825`（`../rag-harness-records/rag-harness-opt/red-p1.md`）；後續輪次僅新增防 TOCTOU、固定修改前基準位元組快照及 LRU read-touch／位元組淘汰斷言，未削弱任何既有斷言。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S01_1 RHO_S01_2 RHO_S02_1 RHO_S02_2` 跑完整 `test_rag_*.py` 共 217 tests 0 failures（執行目錄 `.scratch/ac-runs/382f8c09`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p1.md`），且於 linked worktree 執行 `audit_hygiene.py --root .` 92 檔 exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m1-r2.md`）。
  4. 前輪審計與審查意見全數落實：`test_rag_manifest.py` 以取自修改前 `afa991c` 之硬編碼固定基準字串鎖定預設 `index`／`query`／`verify` 與 `rag.py` CLI stdout 逐位元組不變；`test_rag_gitcache.py` 補齊 `read-touch` 更新淘汰順序（區分 LRU 與 FIFO）及 `max_total_bytes` 淘汰對象驗證。
  5. 多階段 4.6 授權依據：經使用者明確選擇授權並留存於 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`（同步更新整合分支 `docs/acceptance/rag-harness-opt-plan.md` `97fc263` 並併入本分支），`p1`–`p5` 中間階段不在 4.6 使用 `--cases`／`--regression`，改跑 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整不帶 `--cases` 之 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 3 輪審查與 M1 里程碑審計（分支：`feat/rag-harness-opt-p1-cache-manifest`，最新 SHA：`e8a43a34a308d28f6da4ae8c7ac294234f5d523e`）
- **基準起點**：整合分支 `origin/feat/rag-harness-opt`（`97fc2634710588d22cf0f1d0a7d7afc5d0440a47`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 前輪審查 `rag-harness-opt/review-p1-r1.md`、`rag-harness-opt/review-p1-r2.md` ｜ 本輪審查 `rag-harness-opt/review-p1-r3.md`

## 1. 已做的決定
- **單次讀取綁定語料與清單指紋**：`corpus.load_corpus(..., include_manifest=True)` 對每份語料檔僅開啟一次 `"rb"`，由同一份位元組同步計算 SHA-256 清單與 UTF-8 解碼分塊，杜絕 TOCTOU。
- **固定修改前基準快照鎖定預設相容性**：以修改前 `afa991c` 在 `acme-notes` 語料產生之完整 `canonical_json` 硬編碼字串鎖定 `indexer.build_index`、`service.query`、`service.verify` 與 `rag.py` CLI 預設輸出逐位元組相等。
- **使用者授權多階段中間 4.6 契約**：依 `rag-harness-opt/workflow-override-4.6.md` 留痕，解除單一 `v1` 規格在中間階段 4.6 禁用 `--cases` 之流程衝突。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S01_1 RHO_S01_2 RHO_S02_1 RHO_S02_2`（217 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p1.md`，JUnit：`.scratch/ac-runs/382f8c09/junit.xml`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（217 tests OK，92 files hygiene OK；受測 SHA：`e8a43a34a308d28f6da4ae8c7ac294234f5d523e`）
- **未驗證**：
  - `RHO_S03`–`RHO_S07`（其餘 9 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p2`–`p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行獨立唯讀 Codex 審查（`invoke-auditor.sh --mode milestone --milestone M1 --round 2` 與 `invoke-reviewer.sh --phase p1 --round 3`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v2`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
