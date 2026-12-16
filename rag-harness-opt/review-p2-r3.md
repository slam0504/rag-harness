本輪未發現阻塞；預設查詢已還原基準行為，選用引用資格模式仍保留來源隔離與拒絕判定。

基準 SHA：1a6cf7a00b38917ef36924187b17104cdf688415
受審 SHA：fe1dc7a5d282f9ecb2e7dca287c9edc1249b353d

**問題清單**

1. [建議] 交接紀錄應補列 Smoke 跳過項目。[handoff-p2.md:22](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p2.md:22) 記載 Smoke 通過，但原始 [m2-r2-verify.log:11](/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/logs/m2-r2-verify.log:11) 顯示 `TW_SKILL_DIR` 未設定，技能目錄雜湊檢查未執行。角色與異常退出碼檢查有通過紀錄，故不構成本輪阻塞。

**驗證結果**

- **C-OPTIN-BASELINE 修正成立。** `query()` 使用基準來源準備函式，見 [service.py:491](/Users/eason/playground/rag-harness-p2/setup/rag-lib/ragcore/service.py:491)；獨立來源驗證保留於選用資格路徑，見 [service.py:682](/Users/eason/playground/rag-harness-p2/setup/rag-lib/ragcore/service.py:682)。AST 比對確認 `query` 與 `_prepare_entry_verification_target` 均與基準相同。

- **獨立唯讀實測通過。** 執行 `PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 PYTHONPATH=setup/rag-lib python3 -c …`，exit 0：
  - InMemory、SQLite `:memory:` 各有四組預設查詢、三組預設驗證，序列化輸出與載入記憶體的基準服務逐位元組一致。
  - 選用模式拒絕同 ID 的遺失內嵌來源，保留顯示 ID `S01`；有效兄弟條目仍可引用。
  - 省略狀態條目為 `draft`，且不取得取代效力。
  - builder／auditor 共用判定函式拒絕父文件、異常條目及省略狀態條目，接受有效條目。對應實作見 [tw_adapter.py:606](/Users/eason/playground/rag-harness-p2/setup/rag-lib/teamwork/tw_adapter.py:606)、[tw_adapter.py:655](/Users/eason/playground/rag-harness-p2/setup/rag-lib/teamwork/tw_adapter.py:655)。

- **本輪測試調整符合相容性要求。** [test_rag_citation.py:886](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:886) 將預設查詢預期還原為父文件來源及 `verified`；選用模式的 `SOURCE_UNAVAILABLE`、`source_verified=false`、`citable=false` 斷言仍保留於 [第 878 行](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:878)。這項調整有基準程式與獨立實測支持，未削弱選用模式規格。

- **紅燈、綠燈原始證據相符。** XML 解析確認：
  - `.scratch/ac-runs/676b0bb6/junit.xml`：2 tests、2 failures、0 errors、0 skipped；失敗原因為缺少引用資格常數及不支援嚴格旗標，符合 [red-p2.md:28](/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p2.md:28)。
  - `.scratch/ac-runs/05df0c06/junit.xml`：219 tests、0 failures、0 errors、0 skipped，219 個識別均唯一。
  - 納入外部共用類別與繼承方法後，AST 測試清單與 JUnit **219／219 完全一致**；修正後核對指令 exit 0。這是證據核對，並非本輪重跑全套測試。

- **BDD 第 9 節核對通過。** 兩案例對應實際服務與 CLI 使用情境；關鍵斷言涵蓋狀態、三種來源異常、來源隔離、預設輸出及退出碼。測試自行建立合成語料、來源與索引，符合 `fake` 宣告，見 [test_rag_citation.py:298](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:298)、[第 1212 行](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:1212)。原始 `data-sources.jsonl` 的兩筆宣告與測試及 [測試清單:9](/Users/eason/playground/rag-harness-p2/docs/acceptance/rag-harness-opt.tests.md:9) 一致。紅燈至受審版本的測試差異為 **195 行新增、0 行刪除**，既有紅燈斷言未被削弱。

- **規格、核准與階段界線一致。** 規格 blob 雜湊符合核准值；規格與紅燈 commit 均為受審版本祖先，紅燈具有正確 `Phase` trailer。紀錄目錄只有 v1；核准檔追蹤、與 HEAD 一致及 `ac_trace.py --verify-chain …/acceptance-approval-v1.md` 均 exit 0，歷史僅有建立紀錄的 commit。沒有規格修訂或「既有」案例改變行為。部分驗收明確標示用途限制，見 [acceptance-run-p2.md:3](/Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-run-p2.md:3)；中間階段 4.6 另有 [明確授權:12](/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:12)。

- **範圍與靜態檢查通過。** 基準至受審版本僅修改 [規劃書:14](/Users/eason/playground/rag-harness-p2/docs/acceptance/rag-harness-opt-plan.md:14) 允許的五個檔案；前輪至本輪僅修改指定兩檔。`git diff --check`、`git diff --exit-code fe1dc7a --` 均 exit 0；四個 Python 檔案 AST 解析通過；`audit_hygiene.py --root .` exit 0，93 files checked。結束時工作樹狀態為空。

**未驗證項目與原因**

- 未重跑 `unittest discover`、`run_rag_all.sh`、`tw_smoke_test.sh`、`ac_trace.py --red/--run`：會建立、修改或清除檔案，違反嚴格唯讀要求。
- 檔案型 SQLite、CLI 子程序與五角色結果採既有原始證據核對；本輪獨立實測限記憶體後端及共用判定函式。
- `TW_SKILL_DIR` 雜湊檢查仍未驗證。後續七案例、合併後 4.6 與最終完整驗收，依上述授權留待相應階段執行。

**試跑觀察**

系統 Git 的 xcrun 快取及 shell heredoc 暫存建立遭唯讀環境拒絕；改用 CommandLineTools Git 與 `python3 -c` 完成檢查。自製 AST 清單初次漏計外部共用類別的繼承方法，補齊後與 JUnit 完全相符，並非產品測試失敗。全程未修改檔案，未執行 git 寫入。

審查結論：通過