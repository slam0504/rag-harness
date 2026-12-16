本輪需修正：前輪兩項程式阻塞已修復，保存的 216 項測試全數通過；但分階段整合驗證安排仍與 BDD 第 9 節衝突。全程唯讀，未修改檔案或執行 Git 寫入。

基準 SHA：724605379f751a424e52596610f91f5c2c9c5e90
受審 SHA：0b38d961b007efac6208a654f2f3c2c0e9efa2cd

**問題清單**

1. **[阻塞] 中間階段的 4.6 驗證安排仍違反指定規範。**

   [規劃書:7](/Users/eason/playground/rag-harness-p1/docs/acceptance/rag-harness-opt-plan.md:7) 明定 p1–p5 的 4.6 使用 `ac_trace.py --run --cases`，完整驗收延至 p6；但 [bdd-acceptance/SKILL.md:332](/Users/eason/.agents/skills/bdd-acceptance/SKILL.md:332) 要求 4.6／4.7 包含完整 `--run`，明文禁用 `--cases`、`--regression`。第 9 節審查項目亦要求核對此事（同檔 `:345`）。

   [部分驗收報告:3](/Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-run-p1.md:3) 正確聲明不能用於 4.6／4.7；[交接紀錄:9](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p1.md:9) 雖補上界線，仍未解除上述衝突。[核准紀錄:8](/Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-approval-v1.md:8) 僅記載核准 v1 規格，未記載覆寫此流程要求。

   這是驗證契約不符，依第一層規則列為阻塞；**不是把後續九案例尚未實作另判為 p1 程式缺陷**。應由整合者調整分階段規格／驗證安排，或取得使用者明確覆寫後留存依據；不得自行把部分驗收當作 4.6 通過。

2. **[建議] 正式容量測試仍可補上「讀取會更新淘汰順序」的斷言。**

   [test_rag_gitcache.py:432](/Users/eason/playground/rag-harness-p1/setup/rag-lib/tests/test_rag_gitcache.py:432) 已確認最早加入的項目被淘汰，但讀取存活項目是在淘汰之後，因此 FIFO（依加入順序淘汰）也可能通過。`:476` 已補位元組容量測試，但未核對具體淘汰對象。

   建議加入「放入 A、B → 讀取 A → 放入 C → 確認 B 被淘汰」。本輪純記憶體探針實測這項行為通過，故目前沒有實作失敗證據。

**前輪四項複核**

| 前輪項目 | 本輪判定與證據 |
|---|---|
| 建置讀取競態 | **已修復。** 語料與雜湊由同一次二進位讀取產生（`corpus.py:245–255`），建置直接使用該清單（`indexer.py:481–482`）。唯讀探針確認：建置只讀一次、索引保留 `draft`，後續虛擬內容變成 `approved` 時回報 `stale=true`；exit 0。正式回歸斷言見 `test_rag_manifest.py:472`。 |
| worktree 衛生檢查失敗 | **已修復。** 掃描排除同名檔案，見 `audit_hygiene.py:140`、`:163`、`:170`；新增測試見 `test_rag_hygiene.py:124`。本輪實跑衛生檢查 exit 0，92 檔通過。 |
| 容量與淘汰測試不足 | **已補強，仍有上述建議。** 新增存活／淘汰與位元組上限斷言，見 `test_rag_gitcache.py:432–503`；本輪 LRU、位元組上限及超大 blob 探針通過。 |
| 交接與驗收界線 | **已更新，但尚未解決規範衝突。** 交接已明列實際報告與部分驗收界線，見 `handoff-p1.md:7–9`、`:22–25`；剩餘問題列於阻塞 1。 |

另確認預設建置摘要保留六個鍵，指紋僅選用輸出（`indexer.py:559–568`）。本輪合成語料探針比較基準版與受審版 `query`／`verify` 的 canonical JSON，逐字相同，exit 0；此結論限該探針資料。

**BDD 第 9 節核對**

以下測試路徑均位於 `setup/rag-lib/tests/`。

| 核對項目 | 結果與證據 |
|---|---|
| 既有 1：實際使用情境 | 四案例涵蓋請求重用、來源錯誤、輸入變動與 CLI，對應規格 `docs/acceptance/rag-harness-opt.md:38–53`。 |
| 既有 2：關鍵斷言 | 實際檢查 Git 呼叫數、逐筆雜湊／行號、過期狀態、DB 雜湊及 CLI 退出碼；見 `test_rag_gitcache.py:324–356`、`test_rag_manifest.py:335–347`、`:516–593`。容量測試剩餘建議如上。 |
| 既有 3：紅燈原因 | 保存報告列出重複 Git 讀取與缺少目標功能，見 `red-p1.md:28–31`；與歷史實作相符。原始紅燈 JUnit 本輪無法讀回，限制列於下方。 |
| 既有 4：規格與核准一致 | `--verify-chain` exit 0；`git diff --exit-code 05e07a6 HEAD -- docs/acceptance/rag-harness-opt.md` exit 0。重算規格 blob hash 與核准紀錄相符。 |
| 既有 5：資料來源宣告 | `data-sources.jsonl:1–4` 均宣告 `fake`，符合合成 Git／語料／SQLite 測試。Git 計數使用 `wraps`，仍執行真實 Git，見 `test_rag_gitcache.py:312–322`。 |
| 既有 6：測試清單完整性 | p1 四案例各登記一項，見 `docs/acceptance/rag-harness-opt.tests.md:5–8`。全規格對照僅缺後續九案例，符合階段分工。 |
| 既有 7：紅燈後測試修改 | 已讀 `git diff 34086f3 HEAD -- setup/rag-lib/tests`，exit 0。新增容量、相容性及競態斷言；原摘要新增欄位斷言改為選用輸出檢查，未移除指紋檢查，見 `test_rag_manifest.py:195–325`。未發現削弱目標行為斷言。 |
| 新增 1：核准版本鏈完整 | 紀錄目錄僅 v1；全部版本交給 `--verify-chain`，exit 0。 |
| 新增 2：非情境區段 | 規格本輪無變更；例外與索取清單均為「無」，見規格 `:19–25`。 |
| 新增 3：4.6／4.7 指令 | **不符合。** 規劃書 `:7` 排入 `--cases`；詳見阻塞 1。尚未實際執行整合驗證。 |
| 新增 4：跨階段測試修改 | p1 無前置階段；已核對紅燈至受審版測試差異，結果同既有 7。 |
| 新增 5：「既有」案例行為 | 不適用；v1 全部為新增案例，見 `acceptance-approval-v1.md:22–34`。 |
| 新增 6：核准紀錄身分 | 紀錄 worktree 的 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0；`git log --` 僅初次新增 commit `6673fc3`。沒有延後驗證例外。 |

**驗證結果**

| 本輪執行項目 | 實測結果 |
|---|---|
| HEAD、祖先關係、工作目錄 | HEAD 相符；基準與紅燈 commit 均為祖先；檢查均 exit 0。最後 `git status --porcelain --untracked-files=all` 輸出空白。 |
| 範圍與格式 | 12 個變更檔均在規劃書 `:13` 的 p1 清單內；`git diff --check 7246053 HEAD` exit 0。 |
| Python 語法 | 11 個變更 Python 檔以 `ast.parse` 檢查通過，exit 0。 |
| 衛生檢查 | `PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 python3 setup/rag-lib/tests/audit_hygiene.py --root .`：exit 0，`92 files checked`。 |
| 核准鏈 | `ac_trace.py --verify-chain …/acceptance-approval-v1.md`：exit 0。 |
| 唯讀探針 | 單次讀取競態、摘要六鍵、基準版輸出比較、LRU、位元組上限及真實 Git 逐筆驗證均通過，探針 exit 0。 |
| 保存的 JUnit | XML 解析命令 exit 0：216 tests、0 failures、0 errors、0 skipped；四個 p1 測試均存在並通過。證據：`.scratch/ac-runs/ba2e1168/junit.xml:3`。**這是讀回保存結果，並非本輪重跑全套。** |
| 全規格 ID 對照 | `ac_trace.py --coverage-only …`：exit 1，僅列後續九案例缺測試；不另列為 p1 缺陷，也不當作完整驗收通過。 |

**未驗證項目與原因**

- 未執行全套 `unittest discover`：測試會建立／刪除檔案，部分還會執行 Git 初始化及提交，違反嚴格唯讀要求；見 `test_rag_gitcache.py:105–112`、`:146–155`，`test_rag_manifest.py:155–162`。
- 未重跑 `ac_trace.py --red`、部分或完整 `--run`：會建立執行目錄、JUnit 與資料來源紀錄；工具寫入位置見 `/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py:988–1012`。
- 原始紅燈 `.scratch/ac-runs/5d0e734c/junit.xml` 本輪不存在；讀取命令 exit 1，`FileNotFoundError`。因此紅燈原因核對依保存報告與歷史程式，未獨立核對原始 XML／完整失敗輸出，也未完成回放與當時執行紀錄的逐項比對。
- 未執行 4.6／4.7；後續九案例與完整驗收仍未驗證，階段範圍依規劃書 `:14–18`。

**試跑觀察**

系統 `/usr/bin/git` 初始輸出 xcrun 快取寫入遭唯讀沙箱拒絕的訊息；後續改用 `/Library/Developer/CommandLineTools/usr/bin/git`，關鍵檢查正常完成。首次合併探針在讀取缺失的紅燈 XML 時結束；之後已將程式探針與現存 JUnit 解析分開執行，均 exit 0。未修改檔案。

審查結論：需修正