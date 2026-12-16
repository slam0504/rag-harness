本輪通過：前輪流程阻塞已有明確授權及一致的規劃書修訂；固定基準快照、LRU 讀取更新順序與位元組淘汰測試均已補齊。未發現需修正項目。全程未修改檔案或執行 Git 寫入。

基準 SHA：97fc2634710588d22cf0f1d0a7d7afc5d0440a47
受審 SHA：e8a43a34a308d28f6da4ae8c7ac294234f5d523e

**審查範圍與問題清單**

本輪依草案第 4.4 節審查完整指定差異，非確認輪 3C。以下程式路徑以受審工作目錄為根目錄；紀錄路徑以 `/Users/eason/playground/rag-harness-records/rag-harness-opt/` 為根目錄。

問題清單：無需修正項目，無新增建議。

| 複核項目 | 判定與證據 |
|---|---|
| 中間階段 4.6 授權 | 已解除前輪衝突。[workflow-override-4.6.md:10](/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:10) 記載使用者選擇及授權原文；`:19–27` 明定中間階段替代檢查、最終完整驗收及退出碼要求。[規劃書:7](/Users/eason/playground/rag-harness-p1/docs/acceptance/rag-harness-opt-plan.md:7) 與其一致。此明確授權優先於 BDD 第 9 節的一般安排。 |
| 授權紀錄已提交 | 紀錄工作目錄分支為 `workflow-records`；對授權及核准紀錄執行 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0。授權紀錄提交為 `55aa49e`。 |
| 修改前固定基準快照 | 已補齊。`test_rag_manifest.py:49–304` 保存固定字串，`:441–512` 比對服務輸出及 CLI stdout，`:821–822` 納入案例測試。本輪另以記憶體 SQLite 載入 `afa991c` 與受審版，兩者 index/query/verify 均符合固定快照，探針 exit 0。 |
| LRU 讀取更新順序 | 已補齊「加入 A、B → 讀取 A → 加入 C → A、C 命中，B 重新讀取」；見 `test_rag_gitcache.py:536–636`。實作讀取時更新順序，見 `sourceverify.py:53–58`、`:72–80`；本輪記憶體探針 exit 0。 |
| 位元組容量淘汰對象 | `test_rag_gitcache.py:476–534` 同時檢查容量、存活項目命中與被淘汰項目重新讀取。本輪容量淘汰及超大 blob 不入快取探針 exit 0。 |
| 前輪單次讀取修正 | 語料解析與雜湊使用同一次讀取的位元組，見 `corpus.py:245–257`；建置直接使用該清單，見 `indexer.py:481–482`。回歸斷言檢查讀取次數、原始狀態及後續過期結果，見 `test_rag_manifest.py:773–818`。 |
| 範圍與交接 | 12 個變更檔均在 `docs/acceptance/rag-harness-opt-plan.md:13` 的 p1 清單內；`git diff --check 97fc263 HEAD` exit 0。`handoff-p1.md:22–25` 如實區分部分驗收與後續未驗證項目。 |

**BDD 第 9 節核對**

| 核對項目 | 結果與證據 |
|---|---|
| 既有 1、2：情境與關鍵斷言 | 四案例對應規格 `docs/acceptance/rag-harness-opt.md:38–53`。Git 呼叫數與逐筆來源結果見 `test_rag_gitcache.py:324–358`；過期變異見 `test_rag_manifest.py:677–769`；舊版降級、DB 位元組不變及 CLI 契約見同檔 `:861–938`。 |
| 既有 3：紅燈原因 | `red-p1.md:28–31` 列出重複 Git 讀取與缺少目標功能。`git show 34086f3:…` 查讀歷史實作，確認當時沒有快取、清單蒐集與過期檢查功能；紅燈 commit 具正確 `Phase: rag-harness-opt-p1`。原始 XML 限制列於下方。 |
| 既有 4：規格與核准一致 | `--verify-chain` exit 0；`git diff --exit-code 05e07a6 HEAD -- docs/acceptance/rag-harness-opt.md` exit 0。規格 blob hash 重算符合核准紀錄 `:6`。 |
| 既有 5：資料來源宣告 | 保存的 `data-sources.jsonl` 四筆均宣告 `fake`，符合合成語料、Git 與 SQLite 測試。Git 計數使用 `wraps` 保留真實執行，見 `test_rag_gitcache.py:312–322`。 |
| 既有 6：測試清單完整 | p1 四案例各登記一項，見 `docs/acceptance/rag-harness-opt.tests.md:5–8`。另以 AST 納入繼承的契約測試後，比對 JUnit：217 項完全一致，無缺漏或額外項目，exit 0。 |
| 既有 7、新增 4：紅燈後測試修改 | 已讀 `git diff 34086f3 HEAD -- …test_rag_gitcache.py …test_rag_manifest.py`。新增容量、競態、相容性及固定快照斷言；摘要指紋改為明確選用輸出後仍持續檢查，見 `test_rag_manifest.py:557–566`、`:623–635`。未發現削弱目標斷言。p1 無前置階段。 |
| 新增 1、6：核准版本與檔案身分 | 紀錄目錄僅 v1，已將全部版本交給 `--verify-chain`。核准紀錄已追蹤且與 HEAD 相同；`git log -- acceptance-approval-v1.md` 僅初次提交 `6673fc3`。無延後驗證例外，見核准紀錄 `:11–15`。 |
| 新增 2、5：非情境規則與「既有」案例 | 規格自核准 commit 未變；13 案例全部列為新增，見核准紀錄 `:22–34`，沒有以「既有」標記規避紅燈的情形。 |
| 新增 3：4.6／4.7 指令 | 依本次明確授權核對，規劃一致；完整驗收仍須於 p6 4.6 與 4.7 執行。部分報告正確聲明適用界線，見 `acceptance-run-p1.md:1–3`。 |

**驗證結果**

| 本輪實際執行項目 | 結果 |
|---|---|
| HEAD、基準與紅燈祖先關係 | HEAD 相符；兩個祖先檢查均 exit 0。 |
| 差異格式與 Python 語法 | `git diff --check` exit 0；11 個變更 Python 檔 `ast.parse` 通過，exit 0。 |
| 核准鏈 | `ac_trace.py --verify-chain …/acceptance-approval-v1.md` exit 0。 |
| 衛生檢查 | `PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 python3 setup/rag-lib/tests/audit_hygiene.py --root .`：exit 0，92 files checked。 |
| 保存的 JUnit | 解析 `.scratch/ac-runs/382f8c09/junit.xml`：217 tests、0 failures、0 errors、0 skipped；四個案例與新增快照測試皆通過。解析命令 exit 0。這是讀回保存結果。 |
| 唯讀記憶體探針 | 修改前及受審版固定快照、未過期結果、LRU 讀取更新順序、位元組淘汰與超大 blob 處理均通過，exit 0。 |
| 最後工作目錄檢查 | `git status --porcelain --untracked-files=all` exit 0，輸出空白。 |

**未驗證項目與原因**

- 未重跑 `unittest discover` 或 `run_rag_all.sh`：測試會建立、刪除檔案及執行 Git 初始化與提交，違反嚴格唯讀要求；見 `test_rag_gitcache.py:105–112`、`:146–155`、`test_rag_manifest.py:409–420`。
- 未重跑 `ac_trace.py --red`、部分或完整 `--run`：工具會建立執行目錄與證據檔，見 `/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py:988–1012`。交接所記部分驗收 exit 3（`handoff-p1.md:22`）未由本輪重新執行確認。
- 原始紅燈 `.scratch/ac-runs/5d0e734c/junit.xml` 不存在，本輪存在性檢查輸出 `False`。紅燈判定依保存報告與歷史實作核對，未獨立核對原始 XML 或完整失敗輸出。
- 使用者選項回覆依已提交的授權紀錄核對，未另讀原始互動逐字稿。
- 尚未執行 4.6／4.7、後續九案例及完整驗收；後續責任與時點見 `workflow-override-4.6.md:19–27`。

**試跑觀察**

系統 Git 嘗試建立 xcrun 快取而遭沙箱拒絕，後續改用 CommandLineTools Git，檢查正常完成。兩次 heredoc 探針因 shell 需要暫存檔而在啟動前失敗，改用 `python3 -c` 後通過。初版測試數比對未計入繼承方法；查讀 `test_rag_storage.py:51–79` 並補計後，217 項完全吻合。以上均未修改檔案。

審查結論：通過