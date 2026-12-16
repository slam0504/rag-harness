# Trial Log (workflow-records)

- **2026-12-16｜整合者（Sentinel）｜4.1 / 4.4 / bdd-acceptance §2**：
  - **發生什麼事**：呼叫外部無頭 CLI（`claude` Planner 與 `codex exec -s read-only` 預審）時，使用者本機全域 `SessionStart` hooks 會在受檢工作目錄寫出 `.agent/`（Codex checkpoint）與 `.remember/`（Claude hook 日誌，雖被全域 git ignore 忽略，但會被專案 `audit_hygiene.py` 全目錄掃描攔下為含本機絕對路徑）。
  - **怎麼處理**：經回報使用者並獲明確同意後，清除未追蹤 `.agent/` 與 `.remember/`，並將 `.agent/` 加入本機 `.git/info/exclude`（所有 git worktree 共用且不改動追蹤檔 `.gitignore`）；後續每次外部無頭 CLI 審查後亦固定確認並清理外部 hook 產生的 `.remember/` 日誌目錄，確保 `git status --porcelain --untracked-files=all` 與 `audit_hygiene.py` 均維持乾淨。
- **2026-12-16｜整合者（Sentinel）｜teamwork-workflow Phase 2 × git-branch-workflow 分工**：
  - **發生什麼事**：`teamwork-workflow` 在 >2 里程碑時可派獨立 Orchestrator subagent，但使用者全域規則 `git-branch-workflow.md` 明確規定「主 session 擔任整合者並負責所有 git 寫入；階段實作交給 subagent，各自在自己的 worktree 進行；審查交給 Codex」。
  - **怎麼處理**：依使用者全域規則優先原則，由主 session 兼任 Sentinel／整合者統一負責所有 git 分支、commit、合併與紀錄分支寫入，各里程碑實作派發獨立 Builder subagent 於專屬 git worktree（`../rag-harness-p<N>`）執行，審計與階段審查皆經獨立唯讀 Codex CLI 執行，並嚴守 Self-Succession 接班門檻。
