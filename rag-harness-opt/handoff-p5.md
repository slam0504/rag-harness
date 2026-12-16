# 交接紀錄：rag-harness-opt-p5-skills-split

- **一句話結論**：已完成 M5（`p5`：P7 `skills/` 範本按需拆讀、按需定向 `rag_verify` 範圍明定與無 heredoc 唯讀相容 `install.sh --check` 子檔引用檢核），常駐入口位元組數由 `12827` 降至 `10393` bytes，全套 225 項 Python 測試、20 組安裝器測試、99 檔衛生審計與 `git diff --check` 全綠（最新 SHA：`5205bd6a8258f8eb6fa42d0411819fbf31278af6`）。
- **關鍵事實（最多 5 行）**：
  1. 變更範圍：`skills/SKILL.md`、`skills/README.md`、`skills/shared/ai-operations.md`、`skills/shared/delegation.md`、`setup/install.sh`、`setup/tests/test_install.sh`、`setup/rag-lib/tests/test_rag_skills_split.py`、`docs/acceptance/rag-harness-opt.tests.md`（共 8 檔，全數於 `p5`／`slice-m5.md` 允許清單內，未觸碰 `skills/agents/openai.yaml` 或任何 `ragcore/*`）。
  2. 紅燈證據：`cf78d0ee8d13953e0172650d1ec88c11505a0207`（`../rag-harness-records/rag-harness-opt/red-p5.md`，原始紅燈 JUnit `.scratch/ac-runs/3a5472a4/junit.xml` 保留在磁碟）；紅燈至 `5205bd6a8258f8eb6fa42d0411819fbf31278af6` 測試檔與清單檔 `git diff --stat` 為無差異（0 修改）。
  3. 實測驗證：`ac_trace.py --run --cases RHO_S07_1` 跑完整 `test_rag_*.py` 共 225 tests 0 failures（執行目錄 `.scratch/ac-runs/f217677d`，報告 `../rag-harness-records/rag-harness-opt/acceptance-run-p5.md`），通過 `bash setup/install.sh --check`（exit 0）、`bash setup/tests/test_install.sh`（20 組全綠，含 `7g` 缺子檔負向測試）、`audit_hygiene.py --root .` 99 檔 exit 0 與 `git diff --check a4142c6968c54a028e9377645e90ed08e349b935` exit 0（審查包：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/review-pack-m5-r1.md`）。
  4. 結構與成本效益：`skills/` 6 個必備檔齊全非空、`SKILL.md` YAML frontmatter 維持合法非空 `name`（`rag-harness-router`）與 `description`；`shared/ai-operations.md` 將完整委派規範無損移入 `skills/shared/delegation.md` 並以相對路徑指向，使 `SKILL.md`（`5292` bytes）＋ `shared/ai-operations.md`（`5101` bytes）常駐合計降至 `10393` bytes（較拆分前 `12827` bytes 減少 `2434` bytes）；兩檔均明定按需定向 `rag_verify` 範圍而不強制每次查詢無條件全庫驗證。
  5. 多階段 4.6 授權依據：依使用者明確授權 `../rag-harness-records/rag-harness-opt/workflow-override-4.6.md`，`p5` 4.6 執行 `run_rag_all.sh`、`audit_hygiene.py` 與 `ac_trace.py --verify-chain`，完整全規格 `ac_trace.py --run` 於 `p6` 4.6 與 4.7 執行。

- **目前狀態**：待第 1 輪雙軌唯讀審查（分支：`feat/rag-harness-opt-p5-skills-split`，最新 SHA：`5205bd6a8258f8eb6fa42d0411819fbf31278af6`）
- **基準起點**：`rag-harness-opt-base-v5`（`a4142c6968c54a028e9377645e90ed08e349b935`）
- **相關連結**：規劃書 `rag-harness-opt-plan-v1` ｜ 授權紀錄 `rag-harness-opt/workflow-override-4.6.md` ｜ 紅燈證據 `rag-harness-opt/red-p5.md` ｜ 本輪審查 `rag-harness-opt/review-p5-r1.md`

## 1. 已做的決定
- **按需委派子檔拆分（`skills/shared/delegation.md`）**：將原常駐於 `shared/ai-operations.md` 之 52 行委派細則（原文傳遞、責任分配表、切分隔離、七欄位任務單、證據等級、收回核對）一字不減移至 `skills/shared/delegation.md`，常駐憲章僅保留 2 行明確按需開檔規則，消除單一代理一般檢索任務的固定脈絡開銷。
- **按需定向 `rag_verify` 與無 heredoc 安裝檢核**：於 `SKILL.md` §3／§5 與 `shared/ai-operations.md` 對齊 M1–M4 新能力，明定檢索優先判讀 `rag_query` 內建 `verification_state`／`warnings` 並按需以 `doc_id`、`include_citation_eligibility` 或 `check_stale` 定向呼叫 `rag_verify`，避免每次查詢無條件全庫驗證；`setup/install.sh --check` 以無 heredoc 之 `python3 -c` 檢核所有 `skills/shared/*.md` 引用存在非空且 `realpath` 不越出 `skills/shared/`，可直接於無 `/tmp` 寫入權限之唯讀沙盒執行。

## 2. 已驗證／未驗證
- **已驗證**：
  - `ac_trace.py --run --cases RHO_S07_1`（225 tests, 0 failures；exit code 3 部分驗收通過，報告：`../rag-harness-records/rag-harness-opt/acceptance-run-p5.md`）
  - `export PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 && python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_skills_split.py' && bash setup/install.sh --check && bash setup/tests/test_install.sh && python3 setup/rag-lib/tests/audit_hygiene.py --root . && git diff --check a4142c6968c54a028e9377645e90ed08e349b935` → 通過（`test_rag_skills_split.py` OK、`install.sh --check` exit 0、`test_install.sh` 20 組全綠、99 files hygiene OK、diff check 0 warnings；受測 SHA：`5205bd6a8258f8eb6fa42d0411819fbf31278af6`）
- **未驗證**：
  - `RHO_S07_2`（最後 1 個案例）與不帶 `--cases` 之完整 `ac_trace.py --run` → 依使用者授權 `rag-harness-opt/workflow-override-4.6.md` 於 `p6` 實作並於 `p6` 4.6／4.7 執行完整驗收。

## 3. 下一步
1. 執行第 1 輪獨立唯讀 Codex 雙軌審查（`invoke-auditor.sh --mode milestone --milestone M5 --round 1` 與 `invoke-reviewer.sh --phase p5 --round 1`）。
2. 審查通過後，於整合分支 `feat/rag-harness-opt` 依 4.5 執行 squash 合併與 4.6 整合驗證，建立 `rag-harness-opt-base-v6`。

## 4. 環境設定（嚴禁寫入密碼或 Token）
- 純 Python 3.9+ 標準函式庫離線執行，執行所有測試與 `ac_trace.py` 時設定環境變數 `PYTHONDONTWRITEBYTECODE=1` 與 `RAG_HARNESS_OFFLINE=1`，暫存產物一律置於工作樹 `.scratch/` 下。
