# 交接紀錄：rag-harness-opt-p1-cache-manifest

- **一句話結論**：已完成 M1（`p1`）單次請求有界 Git 快照快取與輸入清單指紋唯讀過期檢查，紅燈轉綠並通過 `pre-audit.sh` 機械閘門（最新 SHA：`2ca989700e0b03b5da594df68fca69671104ddc6`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`sourceverify.py`、`provenance.py`、`profile.py`、`corpus.py`、`indexer.py`、`service.py`、`cli.py`，以及新增測試 `test_rag_gitcache.py`、`test_rag_manifest.py` 與 `docs/acceptance/rag-harness-opt.tests.md`。
  2. 紅燈證據：`34086f3edfbcce34559583a1799177abc58f0825`（`../rag-harness-records/rag-harness-opt/red-p1.md`），實作轉綠後未修改任何紅燈測試斷言。
  3. 實測驗證：`pre-audit.sh` 全套 `test_rag_*.py` 與 `audit_hygiene.py` exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m1-r1.md`）。
  4. 關鍵決策：規則版本常數置於 `corpus.py` 與 `profile.py` 供後續 M3 無衝突更新；預設 `service.query`／`verify` 的 `index` 鍵集合維持不變，唯讀過期檢查透過 `service.check_stale` 與 `rag.py verify --check-stale --corpus` 選用提供。
  5. 下一步：執行 `ac_trace.py --run --cases` 並送獨立唯讀 Codex 進行 `teamwork-workflow` Milestone Audit 與 `git-branch-workflow` 4.4 審查。

- **目前狀態**：待審查（分支：`feat/rag-harness-opt-p1-cache-manifest`，最新 SHA：`2ca989700e0b03b5da594df68fca69671104ddc6`）
- **基準起點**：`rag-harness-opt-base-v1`（`05e07a6dccf4a34901143db23bc58bb326c432a3`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 票單 `rag-harness-opt-plan-v1` ｜ 審查紀錄 `rag-harness-opt/review-p1-r1.md`

## 1. 已做的決定
- **請求級有界 Git 快取**：`GitSnapshotCache` 僅於單次 `service.query`／`service.verify` 內建立並於 `finally` 清除，僅快取完整 40 碼 commit SHA 之 `commit_exists` 與 `git_blob`（LRU `max_entries` 與 `max_total_bytes` 雙上限），不快取 `local_owner_doc`，且每筆來源仍各自執行 `_finish` 核對預期 `sha256` 與 `lines`。
- **完整輸入清單指紋與過期檢查分離**：保留既有 `fingerprint`（`compute_corpus_fingerprint`）不變，另存不含絕對路徑與時間戳之 `input_manifest_fingerprint` 與 `input_manifest`；舊版索引缺該欄位時回報 `missing_input_manifest` 且全程唯讀不覆寫 DB。

## 2. 已驗證／未驗證
- **已驗證**：
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' && python3 setup/rag-lib/tests/audit_hygiene.py --root .` → 通過（受測 SHA：`2ca989700e0b03b5da594df68fca69671104ddc6`；審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m1-r1.md`）
- **未驗證**：
  - `RHO_S03`–`RHO_S07` 案例 → 排定於後續階段 `p2`–`p6` 實作與驗收。

## 3. 下一步
1. 執行獨立唯讀審查（`invoke-auditor.sh --mode milestone --milestone M1 --round 1` 與 `invoke-reviewer.sh --phase p1 --round 1`）。
2. 審查通過後於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v2`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`。
