# 工作流授權紀錄：rag-harness-opt 多階段中間 4.6 整合驗證安排

- **主題**：`rag-harness-opt`（單一 `v1` 驗收規格涵蓋 `p1`–`p6` 共 13 個案例）
- **對應規格核准紀錄**：`rag-harness-opt/acceptance-approval-v1.md`（規格 commit：`05e07a6dccf4a34901143db23bc58bb326c432a3`，規格雜湊：`3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada`）
- **對應試跑紀錄**：`trial-log.md` 第 4 項（`4.6 × bdd-acceptance §9 多階段單一規格結構衝突`）
- **觸發審查依據**：`rag-harness-opt/review-p1-r2.md` 阻塞第 1 項（「應由整合者調整分階段規格／驗證安排，或取得使用者明確覆寫後留存依據；不得自行把部分驗收當作 4.6 通過」）

## 1. 使用者明確授權決定

透過互動式單選提問（`ask_question`）呈交兩種合法方案後，使用者明確選擇選項 1（`A1: 1`）：

> `(Recommended) 授權中間階段 p1–p5 之 4.6 執行 run_rag_all.sh、audit_hygiene.py 與 --verify-chain（不在 4.6 使用 --cases），完整 ac_trace.py --run 於 p6 4.6 與 4.7 執行，並寫入 workflow-records 留痕`

## 2. 授權後之各階段驗證契約

1. **各階段 `4.3`（階段執行者於階段 worktree）**：
   - 先建立帶 `Phase: rag-harness-opt-p<N>` trailer 之紅燈測試 commit，並以 `ac_trace.py --red <該階段案例> --phase rag-harness-opt-p<N>` 寫入 `rag-harness-opt/red-p<N>.md`。
   - 實作轉綠後執行全套 `test_rag_*.py`、`audit_hygiene.py --root .`，並以 `ac_trace.py --run --cases <該階段案例>` 產出階段部分驗收報告 `rag-harness-opt/acceptance-run-p<N>.md`（明確標示僅供 `4.3`/`4.4` 階段交付核對，不作為 `4.6`/`4.7` 完整驗收）。
2. **中間階段 `p1`–`p5` 之 `4.6`（整合者於整合分支 `feat/rag-harness-opt`）**：
   - **嚴禁**於 `4.6` 使用 `ac_trace.py --run --cases` 或 `--regression` 冒充完整驗收。
   - 中間階段 `4.6` 執行：
     - `bash setup/rag-lib/tests/run_rag_all.sh`
     - `python3 setup/rag-lib/tests/audit_hygiene.py --root .`
     - 先於紀錄 worktree 確認核准紀錄通過 `git ls-files --error-unmatch` 與 `git diff --quiet HEAD`，再執行 `ac_trace.py --verify-chain`
   - `chore(verify): rag-harness-opt-p<N> 整合驗證通過` 之 commit body 如實記錄已執行上述檢查，並載明「未驗證項目：後續階段案例與全規格完整 `ac_trace.py --run` 依使用者授權 `workflow-records:rag-harness-opt/workflow-override-4.6.md` 於 `p6` 4.6 與 4.7 執行」。
3. **最終階段 `p6` 之 `4.6` 與合併回 `main` 前之 `4.7`（整合者於整合分支 `feat/rag-harness-opt`）**：
   - 必須執行**不帶 `--cases`、不帶 `--regression` 之完整 `ac_trace.py --run`**（一次帶齊 `--red-evidence` `red-p1.md` 至 `red-p6.md`，驗收全部 13 個必驗案例，退出碼必須為 `0`），**加上** `ac_trace.py --verify-chain`、`run_rag_all.sh`、`tw_smoke_test.sh`、`install.sh --check`、`test_install.sh`、`test_workflow_compat.sh` 與 `audit_hygiene.py --root .`。
