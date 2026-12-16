# 交接紀錄：rag-harness-opt-p5-skills-split

- **一句話結論**：已完成 M5（`p5`）第 2 輪錯誤訊息絕對路徑遮罩修正與 `check_stale` 必填 `corpora` 參數補註，常駐入口位元組數由 `12827` 降至 `10439` bytes，全套 225 項 Python 測試、20 組安裝器測試（含 `7g` 缺子檔、`7h` 無效 UTF-8、`7i` 讀取權限失敗遮罩測試）、99 檔衛生審計與 `git diff --check` 全綠（最新 SHA：`a483fee9f6d6949c7d75a9546ec3f51b73ce9686`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`skills/SKILL.md`、`skills/README.md`、`skills/shared/ai-operations.md`、`skills/shared/delegation.md`、`setup/install.sh`、`setup/tests/test_install.sh`、`setup/rag-lib/tests/test_rag_skills_split.py`、`docs/acceptance/rag-harness-opt.tests.md`（共 8 檔，全數於 `p5`／`slice-m5.md` 允許清單內，未觸碰 `skills/agents/openai.yaml` 或任何 `ragcore/*`）。
  2. 紅燈證據：`cf78d0ee8d13953e0172650d1ec88c11505a0207`（`../rag-harness-records/rag-harness-opt/red-p5.md`，原始紅燈 JUnit `.scratch/ac-runs/3a5472a4/junit.xml` 保留在磁碟）；紅燈至 `a483fee9f6d6949c7d75a9546ec3f51b73ce9686` 之 `setup/rag-lib/tests/test_rag_skills_split.py` 與 `docs/acceptance/rag-harness-opt.tests.md` `git diff --stat` 為無差異（0 修改）。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S07_1` 跑完整 `test_rag_*.py` 共 225 tests 0 failures（執行目錄 `.scratch/ac-runs/211eba4e`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p5.md`），通過 `bash setup/install.sh --check`（exit 0）、`bash setup/tests/test_install.sh`（20 組全綠，含 `7g`–`7i` 負向與路徑遮罩測試）、`audit_hygiene.py --root .` 99 檔 exit 0 與 `git diff --check a4142c6968c54a028e9377645e90ed08e349b935` exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m5-r2.md`）。
  4. 第 1 輪審計與審查意見全數落實：(1) `setup/install.sh` `run_check()` 讀檔與檢核錯誤全面改為單行相對路徑診斷並遮罩所有絕對路徑（`SKILL.md` 與 `skills/shared/*.md` 無效 UTF-8 輸出 `invalid UTF-8 encoding`、`OSError` 僅取單行 `strerror` 並遮罩 `check_root`，移除 Bash `under ${check_root}`），並於 `test_install.sh` `T7` 補齊 `7h`/`7i` 故障注入測試；(2) `SKILL.md`（`5315` bytes）與 `shared/ai-operations.md`（`5124` bytes）補註 `check_stale=true` 搭配非空 `corpora`，常駐合計 `10439` bytes（較基線 `12827` bytes 減少 `2388` bytes）。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p5` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 2 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p5-skills-split`，最新 SHA：`a483fee9f6d6949c7d75a9546ec3f51b73ce9686`）
- **基準起點**：`rag-harness-opt-base-v5`（`a4142c6968c54a028e9377645e90ed08e349b935`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 前輪審查 `rag-harness-opt/review-p5-r1.md` ｜ 本輪審查 `rag-harness-opt/review-p5-r2.md`

## 1. 已做的決定
- **按需委派子檔拆分（`skills/shared/delegation.md`）**：將原常駐於 `shared/ai-operations.md` 之 52 行委派細則一字不減移至 `skills/shared/delegation.md`，常駐憲章僅保留按需開檔規則，常駐兩檔位元組總和由 `12827` 降至 `10439` bytes。
- **按需定向 `rag_verify`（含 `corpora` 補註）與單行無絕對路徑 `install.sh --check`**：於 `SKILL.md` §3／§5 與 `shared/ai-operations.md` 明定優先判讀 `rag_query` 內建 `verification_state`／`warnings` 並按需定向呼叫 `rag_verify`（含 `include_citation_eligibility=true` 或 `check_stale=true` 搭配非空 `corpora`）；`setup/install.sh --check` 無 heredoc 相容唯讀沙盒，且所有錯誤分支維持單行相對路徑診斷、不外洩本機絕對路徑。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S07_1`（225 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p5.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_skills_split.py' && bash setup/install.sh --check && bash setup/tests/test_install.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root . && git diff --check a4142c6968c54a028e9377645e90ed08e349b935` → 通過（`test_rag_skills_split.py` OK、`install.sh --check` exit 0、`test_install.sh` 20 組全綠、99 files hygiene OK、diff check 0 warnings；受測 SHA：`a483fee9f6d6949c7d75a9546ec3f51b73ce9686`）
- **未驗證**：
  - `RHO_S07_2`（最後 1 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行第 2 輪獨立唯讀 Codex 雙軌審查（`invoke-auditor.sh --mode milestone --milestone M5 --round 2` 與 `invoke-reviewer.sh --phase p5 --round 2`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v6`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`，暫存產物一律置於工作樹 `.scratch/` 下。
