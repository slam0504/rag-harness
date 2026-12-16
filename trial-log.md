# Trial Log (workflow-records)

- **2026-12-16｜整合者（Sentinel）｜4.1 / 4.4 / bdd-acceptance §2**：
  - **發生什麼事**：呼叫外部無頭 CLI（`claude` Planner 與 `codex exec -s read-only` 預審）時，使用者本機全域 `SessionStart` hooks 會在受檢工作目錄寫出 `.agent/`（Codex checkpoint）與 `.remember/`（Claude hook 日誌，雖被全域 git ignore 忽略，但會被專案 `audit_hygiene.py` 全目錄掃描攔下為含本機絕對路徑）。
  - **怎麼處理**：經回報使用者並獲明確同意後，清除未追蹤 `.agent/` 與 `.remember/`，並將 `.agent/` 加入本機 `.git/info/exclude`（所有 git worktree 共用且不改動追蹤檔 `.gitignore`）；後續每次外部無頭 CLI 審查後亦固定確認並清理外部 hook 產生的 `.remember/` 日誌目錄，確保 `git status --porcelain --untracked-files=all` 與 `audit_hygiene.py` 均維持乾淨。
- **2026-12-16｜整合者（Sentinel）｜teamwork-workflow Phase 2 × git-branch-workflow 分工**：
  - **發生什麼事**：`teamwork-workflow` 在 >2 里程碑時可派獨立 Orchestrator subagent，但使用者全域規則 `git-branch-workflow.md` 明確規定「主 session 擔任整合者並負責所有 git 寫入；階段實作交給 subagent，各自在自己的 worktree 進行；審查交給 Codex」。
  - **怎麼處理**：依使用者全域規則優先原則，由主 session 兼任 Sentinel／整合者統一負責所有 git 分支、commit、合併與紀錄分支寫入，各里程碑實作派發獨立 Builder subagent 於專屬 git worktree（`../rag-harness-p<N>`）執行，審計與階段審查皆經獨立唯讀 Codex CLI 執行，並嚴守 Self-Succession 接班門檻。
- **2026-12-16｜整合者（Sentinel）｜4.3 / audit_hygiene.py linked worktree 相容性**：
  - **發生什麼事**：在 linked git worktree（`../rag-harness-p1`）內直接執行 `audit_hygiene.py` 與 `test_rag_hygiene.py` 時，因 linked worktree 根目錄的 `.git` 為指向主工作樹 `.git/worktrees/...` 的單行文字檔（而非 `.git/` 目錄），既有 `audit_hygiene.py` 的 `_EXCLUDED_DIRS` 僅過濾 `dirnames` 未過濾 `filenames` 中的 `.git`，導致 r1 審查於階段 worktree 直接實跑 `audit_hygiene.py` exit 1。
  - **怎麼處理**：於 `milestones.md` 與 `docs/acceptance/rag-harness-opt-plan.md` 正式擴充 `p1` 允許範圍納入 `audit_hygiene.py` 與 `test_rag_hygiene.py`，修正 `_collect_targets` 排除同名 `.git` 指向檔並補回歸測試；r2 已於 linked worktree 實測全套 216 項測試與 92 檔衛生審計全數通過。
- **2026-12-16｜整合者（Sentinel）｜4.6 × bdd-acceptance §9 多階段單一規格結構衝突**：
  - **發生什麼事**：`v1` 驗收規格（`docs/acceptance/rag-harness-opt.md`）一次定義並經使用者核准全部 6 個階段（`p1`–`p6`）共 13 個案例。`git-branch-workflow` 要求每個階段合併（4.5）後執行 4.6 整合驗證才可進入下一階段；但 `bdd-acceptance` 第 9 節規定「4.6／4.7 的驗證指令必須包含完整 `ac_trace.py --run`（禁用 `--cases` 與 `--regression`）」。在 `p1`–`p5` 中間階段合併時，後續階段案例尚未實作，完整 `ac_trace.py --run` 必然因後續案例缺測試而失敗，而改用 `--cases` 又違反 `bdd-acceptance` 第 9 節第 3 項，因此 `review-p1-r2.md` 依第一層驗證契約不符判為阻塞並要求由整合者取得使用者明確覆寫或調整分階段規格安排。
  - **怎麼處理**：依全域規則 `git-branch-workflow.md`「照做卡住或明顯不合實際使用情境時，記入試跑紀錄並回報使用者，不要自行簡化流程」，不自行簡化，記入本試跑紀錄並向使用者請示明確授權方案後寫入 `workflow-records` 留存依據。
