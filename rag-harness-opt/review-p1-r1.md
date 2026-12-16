本輪需修正：已重現清單指紋與索引內容不一致卻回報未過期的問題；指定工作目錄的衛生檢查也未通過。全程未修改檔案，未執行 Git 寫入。

基準 SHA：05e07a6dccf4a34901143db23bc58bb326c432a3
受審 SHA：2ca989700e0b03b5da594df68fca69671104ddc6

**問題清單**

1. **[阻塞] 建置期間的兩次讀取可能讓過期檢查漏報。**  
   `build_index` 先解析語料，再重新掃描、讀檔產生清單雜湊，兩者沒有綁定同一份輸入快照。若文件在兩次讀取之間改變，索引會保存舊內容，指紋卻記錄新內容；後續檢查因此誤判未過期。位置：`setup/rag-lib/ragcore/indexer.py:478`、`:504`，`setup/rag-lib/ragcore/corpus.py:229`、`:336`。

   本輪以 `StringIO`／`BytesIO` 模擬同一檔案兩次讀取之間由 `approved` 改成 `draft`，使用實際解析器、建置流程與記憶體後端，沒有寫檔。探針 exit 0，確認重現：

   ```text
   indexed_status: approved
   current_virtual_status: draft
   stale: false
   reasons: []
   ```

   這違反 `docs/acceptance/rag-harness-opt.md:47`、`:52` 的準確過期偵測要求，屬第一層規格未達。應讓索引與清單雜湊來自同一次讀取，或偵測輸入變動後拒絕完成建置，並補回歸測試。

2. **[阻塞] 指定工作目錄未達衛生檢查完成條件。**  
   實測：

   ```text
   PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 python3 setup/rag-lib/tests/audit_hygiene.py --root .
   exit 1
   .git:1: ABS_PATH: disallowed path prefix '/Users/'
   ```

   掃描器只排除 `.git` **目錄**，沒有排除 worktree 的 `.git` **檔案**：`setup/rag-lib/tests/audit_hygiene.py:104`、`:137`；本工作目錄的指向檔見 `.git:1`。該掃描器在本輪 diff 沒有變更，因此這是既有的 worktree 相容性問題，不能解讀成此次程式新增了路徑外洩。

   不過，階段完成條件明定全套測試與衛生檢查通過（`docs/acceptance/rag-harness-opt-plan.md:12`）。保存的 `.scratch/ac-runs/f0aefe81/junit.xml:1` 也記錄 **215 tests、1 failure**，失敗正是 `test_positive_current_repository_passes_full_audit`。交接宣稱通過的紀錄見 [handoff-p1.md:21](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p1.md:21)，目前不能據此認定指定環境已通過。依第一層驗證失敗規則列為阻塞；須處理檢查器的 worktree 邊界並重新保留全套結果。

3. **[建議] 補強容量與淘汰策略的正式測試。**  
   `setup/rag-lib/tests/test_rag_gitcache.py:423` 只斷言數量不超標，沒有確認淘汰對象，也沒有測試位元組上限。實作包含這些邏輯（`setup/rag-lib/ragcore/sourceverify.py:88`、`:99`），本輪額外唯讀探針通過；建議納入正式測試，避免後續退化未被發現。

4. **[建議] 交接應明列部分驗收與後續整合驗收的界線。**  
   [handoff-p1.md:9](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p1.md:9) 尚寫「下一步執行」部分驗收，但報告已存在。且規劃要求每階段完成 4.6 後才能繼續，完整驗收卻安排至 p6（`docs/acceptance/rag-harness-opt-plan.md:13`、`:17`）。應釐清這個流程安排；不得把本次四案例報告拿去替代 4.6／4.7 所要求的完整驗收。

**BDD 第 9 節核對**

| 核對項目 | 結果與證據 |
|---|---|
| 既有 1：實際使用情境 | 四案例涵蓋請求重用、來源錯誤、狀態變動與 CLI；對應規格 `docs/acceptance/rag-harness-opt.md:38`、`:39`、`:52`、`:53`。 |
| 既有 2：關鍵斷言 | 有實際子程序計數、逐筆來源狀態、過期結果、DB 雜湊與 CLI 退出碼斷言；見 `test_rag_gitcache.py:324`、`:338`，`test_rag_manifest.py:247`、`:380`、`:450`。但未涵蓋問題 1 的建置期間變動。 |
| 既有 3：紅燈原因 | 原始 JUnit 的四項失敗分別為重複 Git 讀取與缺少新功能，沒有載入錯誤；見 `.scratch/ac-runs/5d0e734c/junit.xml:1`，以及 [red-p1.md:28](/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p1.md:28)。 |
| 既有 4：規格與核准版本 | `--verify-chain` exit 0；規格在受審 diff 無變更。核准資訊見 [acceptance-approval-v1.md:3](/Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-approval-v1.md:3)。 |
| 既有 5：資料來源宣告 | 四筆均宣告合成資料 `fake`，符合合成 Git 儲存庫、語料及 SQLite 測試；見 `.scratch/ac-runs/9b45756a/data-sources.jsonl:1` 至 `:4`。Git 計數使用 `wraps`，仍執行真實 Git：`test_rag_gitcache.py:311`。 |
| 既有 6：測試清單 | p1 四案例各登記一個對應測試，見 `docs/acceptance/rag-harness-opt.tests.md:5` 至 `:8`。其餘九案例屬後續階段。 |
| 既有 7：紅燈後測試修改 | `git diff --exit-code 34086f3 2ca9897 -- setup/rag-lib/tests docs/acceptance/rag-harness-opt.md` exit 0，沒有削弱斷言。 |
| 新增 1：完整核准版本鏈 | 目錄只有 v1；將該版本交給 `--verify-chain`，exit 0。 |
| 新增 2：非情境區段規則 | 非情境區段為說明、檢查清單及空白例外／索取清單；本輪未修改規格。見 `docs/acceptance/rag-harness-opt.md:1` 至 `:25`。 |
| 新增 3：4.6／4.7 驗證指令 | 尚未執行，不能判定通過。本次報告明確禁止用於整合驗收，見 [acceptance-run-p1.md:3](/Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-run-p1.md:3)；流程安排見建議 4。 |
| 新增 4：跨階段測試修改 | 本輪尚無前置階段；紅燈至受審版本的測試無差異，命令同既有 7，exit 0。 |
| 新增 5：「既有」案例行為 | 不適用；v1 全部為新增案例，見核准紀錄 `acceptance-approval-v1.md:22` 至 `:34`。 |
| 新增 6：核准紀錄版本身分 | 在紀錄 worktree 執行 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0；`git log --` 只有初次新增 commit `6673fc3`。沒有較早版本或延後驗證例外需再核對。 |

表中測試檔名均位於 `setup/rag-lib/tests/`。

**本輪驗證結果**

| 檢查 | 實測結果 |
|---|---|
| HEAD、祖先關係、工作目錄 | HEAD 符合受審版本；基準與紅燈 commit 均為祖先；`git status --porcelain --untracked-files=all` exit 0、輸出空白。 |
| 修改範圍與格式 | `git diff --name-status` 的 10 個檔案均在 p1 允許範圍；`git diff --check` exit 0。範圍依據：`docs/acceptance/rag-harness-opt-plan.md:12`。 |
| 核准鏈 | `ac_trace.py --verify-chain acceptance-approval-v1.md` exit 0。 |
| 唯讀探針 | 4 tests 全通過、exit 0：LRU／位元組容量、真實 Git 逐筆驗證、基本過期偵測與舊版降級、變更 Python 檔案語法解析。 |
| 建置期間變動探針 | exit 0，成功重現問題 1；這是缺陷重現，不能算驗收通過。 |
| 衛生檢查 | exit 1，詳見問題 2。 |
| 全規格 ID 對照 | `--coverage-only` exit 1，僅列出後續九案例缺測試；符合目前分階段範圍，不另列為 p1 缺陷。 |

**既有證據與未驗證項目**

- 已讀取部分驗收原始 JUnit：33 tests、0 failures、0 errors、0 skipped；四個 p1 案例均通過。這是保存的執行結果，並非本輪重跑，見 `.scratch/ac-runs/9b45756a/junit.xml:1`。
- 已讀取交接指向的完整 log，內容為 215 tests 通過及衛生檢查通過；但另一份保存的完整 JUnit 為 215 tests、1 failure，且本輪衛生檢查重現該失敗。因此保留兩份結果，不以較佳結果覆蓋失敗證據。
- 未執行 `python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py'`：測試會建立、刪除測試檔案，部分還會執行 Git 初始化與提交，違反本輪嚴格唯讀要求。相關程式見 `test_rag_gitcache.py:93`、`:146`，`test_rag_manifest.py:149`。
- 未重跑 `ac_trace.py --red`、`--run --cases` 或完整 `--run`：會建立執行目錄、JUnit 與資料來源紀錄。未執行 4.6／4.7，亦未把本階段部分驗收當成完整驗收。

**試跑觀察**

系統 `/usr/bin/git` 曾輸出嘗試建立 xcrun 快取但被唯讀沙箱拒絕的訊息；後續關鍵 Git 檢查改用 CommandLineTools 的 Git，正常完成。Shell heredoc 也因需要暫存檔而受阻，改以 `python3 -c` 完成純記憶體探針。上述調整沒有修改檔案。

審查結論：需修正