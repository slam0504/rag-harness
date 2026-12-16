# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（2 個）：RHO_S04_1、RHO_S04_2
- 必驗案例 2 個（指定共 2 個案例，核准例外 0 個；規格共 13 個案例）：通過 2 個、未通過 0 個
- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T19:49:12.080+08:00
- 結束：2026-12-16T19:49:58.718+08:00
- 測試指令結束碼：0
- HEAD：7baf7d860874a6645386836fa1fec789bd00abaa
- 規格：docs/acceptance/rag-harness-opt.md
- 規格雜湊：3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada
- 核准紀錄版本：v1
- Python 版本：3.15.2
- 作業系統：Darwin
- ac_trace.py 路徑：/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py
- ac_trace.py 內容雜湊：2387219ccdf6e7a71a1372792325d8b18cc9857d
- ac_trace.py 所在 commit：04fd1fff5ace559cb26f6e94331cff7fad2c0745
- ac_trace.py 位於受測工作目錄之外：是
- 執行型態：事後回放
- 執行目錄：/Users/eason/playground/rag-harness-p3/.scratch/ac-runs/9f499a66

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 7fb5969667cde316db5c0862a97dc67b0ebfa4d1 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
     setup/rag-lib/tests/test_rag_cjk.py | 172 +++++++++++++++++++++++++++++++++++-
     1 file changed, 171 insertions(+), 1 deletion(-)

### 以 fake 通過

- RHO_S04_1｜通過｜預期：召回集合保留既有 CJK 單字 AND 命中不漏失；完整詞組連續命中與同列命中排序穩定優先於分散單字命中；兩種儲存後端經 `retriever` 輸出排序一致且完全決定性｜關鍵斷言：setup/rag-lib/tests/test_rag_cjk.py:270 # AC-ASSERT: RHO_S04_1 保留單字 AND 召回集合且兩種後端排序一致為 [ACME-503, ACME-502, ACME-501]，ACME-504 不在召回中｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p3.md｜紅燈 commit 7fb5969667cde316db5c0862a97dc67b0ebfa4d1｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically｜AssertionError｜Lists differ: ['ACME-501', 'ACME-502', 'ACME-503'] != ['ACME-503', 'ACME-502', 'ACME-501']
    - 測試 test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically｜setup/rag-lib/tests/test_rag_cjk.py:193｜通過｜資料模式：fake
- RHO_S04_2｜通過｜預期：預設切分維持超長 fenced block 與單一段落不切分（既有語料 `chunk_id` 與 `fingerprint` 不變）；明確啟用超長表格分片時，超過門檻之表格每片皆保留表頭與分隔列，位於 `fenced_entry_langs` 或程式碼 fenced block 內之內容絕不切斷，且規則版本反映於 `input_manifest_fingerprint`｜關鍵斷言：setup/rag-lib/tests/test_rag_cjk.py:502 # AC-ASSERT: RHO_S04_2 預設語料庫 corpus-acme 維持基準 chunk_count == 27 與 fingerprint 不變｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p3.md｜紅燈 commit 7fb5969667cde316db5c0862a97dc67b0ebfa4d1｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences｜AssertionError｜Lists differ: ['/chunking: additional property not allowed'] != []
    - 測試 test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences｜setup/rag-lib/tests/test_rag_cjk.py:492｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
