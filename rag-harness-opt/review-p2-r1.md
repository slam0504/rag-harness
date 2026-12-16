本輪發現 1 項阻塞：條目內嵌來源與父文件來源 ID 相同時，會驗錯來源並放行不合格引用。

基準 SHA：1a6cf7a00b38917ef36924187b17104cdf688415
受審 SHA：e7301e694fbe2a7e22e0c662b2c6f22439e0337f

**問題清單**

1. **[阻塞] 內嵌來源 ID 衝突會繞過來源驗證與嚴格引用檢查。**

   新增的引用資格流程在 [service.py:601](/Users/eason/playground/rag-harness-p2/setup/rag-lib/ragcore/service.py:601) 呼叫既有來源準備函式；該函式將條目內嵌來源附加在父文件來源之後（同檔案第 181–197 行），但 [provenance.py:225](/Users/eason/playground/rag-harness-p2/setup/rag-lib/ragcore/provenance.py:225) 遇到相同 ID 時只保留第一筆，因此實際驗證父文件來源，沒有驗證條目宣告的來源。

   **本輪實測：**以純記憶體語料，令父文件 `S01` 指向雜湊正確的 `README.md`，條目內嵌 `S01` 指向不存在的檔案。經實際 Markdown 切分及 `service.verify` 後，條目卻回傳：

   ```text
   verification_state=verified
   source_verified=true
   citable=true
   reasons=[]
   ```

   同一來源獨立驗證為 `SOURCE_UNAVAILABLE`。再以 SQLite `:memory:` 執行嚴格模式共用函式 `_evaluate_doc_ids`，引用父文件及直接引用條目皆得到 `ok=true, failures=[]`；只將內嵌來源 ID 改為 `SINLINE`，兩者即正確拒絕。重現指令為本輪 `PYTHONPATH=setup/rag-lib python3 -c …`，exit 0（成功重現缺陷）。

   這違反 [rag-harness-opt.md:66](/Users/eason/playground/rag-harness-p2/docs/acceptance/rag-harness-opt.md:66) 的「條目各自驗證其完整來源集合」，且會影響嚴格模式直接採用資格結果的判定（[tw_adapter.py:655](/Users/eason/playground/rag-harness-p2/setup/rag-lib/teamwork/tw_adapter.py:655)）。屬第一層「規格未達」，不需套用第二層重大三條件。

   修正應保留字串來源 ID 的參照語意，同時避免內嵌來源被父文件同 ID 來源遮蔽，並補上同 ID、不同來源內容的回歸測試。目前內嵌來源測試使用獨立 `SINLINE`，未涵蓋衝突（[test_rag_citation.py:648](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:648)）。

無其他建議事項。

**驗證結果**

- **範圍與工作樹：**`git diff --name-only 1a6cf7a e7301e6` 僅列出指定五個檔案，符合 [規劃書:14](/Users/eason/playground/rag-harness-p2/docs/acceptance/rag-harness-opt-plan.md:14)。`git diff --check`、`git diff --quiet e7301e6 --`、前後 `git status --porcelain` 均 exit 0，工作樹乾淨。
- **紅燈證據：**解析 `.scratch/ac-runs/676b0bb6/junit.xml`，結果為 2 tests、2 failures、0 errors、0 skipped；原因分別為缺少引用資格常數及尚未支援 `--strict-citation`，與 [red-p2.md:28](/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p2.md:28) 一致，確為目標功能未實作。
- **綠燈證據：**解析 `.scratch/ac-runs/1a71b9d0/junit.xml`，確認 219 tests、0 failures、0 errors、0 skipped；兩個登記案例皆實際執行。這是原始證據核對，並非本輪重跑全套測試。
- **測試未被削弱：**`git diff --exit-code 6d789f6 e7301e6 -- setup/rag-lib/tests docs/acceptance` exit 0；紅燈 commit 為受審版本祖先，且具有正確 `Phase` trailer。兩個測試均已登記於 [測試清單:9](/Users/eason/playground/rag-harness-p2/docs/acceptance/rag-harness-opt.tests.md:9)。
- **斷言與資料宣告：**測試實際建立合成來源、索引並呼叫服務與 CLI，符合 `fake` 宣告；包含預設輸出快照、條目狀態、三種來源異常及嚴格模式退出碼檢查（[test_rag_citation.py:327](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:327)、[同檔案:810](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:810)、[同檔案:916](/Users/eason/playground/rag-harness-p2/setup/rag-lib/tests/test_rag_citation.py:916)）。但上述 ID 衝突案例缺漏。
- **核准鏈：**本輪 `ac_trace.py --verify-chain …/acceptance-approval-v1.md` exit 0。紀錄目錄只有 v1；其 `git ls-files --error-unmatch`、`git diff --quiet HEAD` 均 exit 0，歷史僅初次建立紀錄。規格 commit 為 HEAD 祖先，現行規格雜湊符合核准值。
- **本輪額外檢查：**四個變更 Python 檔案均通過 AST 解析；`audit_hygiene.py --root .` exit 0，93 files checked。純記憶體索引的預設 `verify` 輸出符合固定快照，未知 `doc_id` 仍回傳空文件清單；檢查指令 exit 0。

**未驗證項目與原因**

- 未重跑 `unittest discover`、`tw_smoke_test.sh`、`run_rag_all.sh`、`ac_trace.py --red/--run`：這些指令會建立、修改或清除測試檔案，違反本輪嚴格唯讀要求。Smoke 通過目前僅有 [handoff-p2.md:23](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p2.md:23) 的交接記載，本輪未獨立實測。
- 未以檔案型 SQLite 與 CLI 子程序重跑缺陷案例；已實測 InMemory、SQLite `:memory:` 及 builder／auditor 共用判定函式。
- 後續七個案例、p2 合併後 4.6 及最終完整驗收未執行。中間階段安排有 [workflow-override-4.6.md:12](/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:12) 明確授權，因此不另列為本輪阻塞。
- 交接紀錄「各條目完整來源獨立驗證」的主張尚不成立，需隨本項修正更新（[handoff-p2.md:17](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p2.md:17)）。

**試跑觀察**

系統 `/usr/bin/git` 起初嘗試建立 xcrun 暫存快取而遭唯讀環境拒絕；後續改用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成核對。一次 heredoc 亦遭拒絕，改用不建立檔案的 `python3 -c`。本輪未修改檔案，未執行 git 寫入操作。

審查結論：需修正