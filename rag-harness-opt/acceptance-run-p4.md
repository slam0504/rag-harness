# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（3 個）：RHO_S05_1、RHO_S06_1、RHO_S06_2
- 必驗案例 3 個（指定共 3 個案例，核准例外 0 個；規格共 13 個案例）：通過 3 個、未通過 0 個
- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T20:54:44.773+08:00
- 結束：2026-12-16T20:55:28.430+08:00
- 測試指令結束碼：0
- HEAD：651e0a81afe071f07077c6d30f45f73b52e09281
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
- 執行目錄：/Users/eason/playground/rag-harness-p4/.scratch/ac-runs/42400824

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
    無差異
- 紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
     setup/rag-lib/tests/test_rag_lookup.py | 171 ++++++++++++++++++++++++++++++++-
     1 file changed, 169 insertions(+), 2 deletions(-)

### 以 fake 通過

- RHO_S05_1｜通過｜預期：預設查詢輸出與修改前基線逐位元組相同；精簡格式不改變 `hits` 順序、成功去重跨命中相同且順序一致的 `sources` 陣列使重複來源案例序列化位元組數下降，且展開還原後經 `canonical_json` 序列化與預設輸出逐位元組 100% 相等｜關鍵斷言：setup/rag-lib/tests/test_rag_compact.py:209 # AC-ASSERT: RHO_S05_1 預設查詢不含精簡鍵且與凍結基準快照逐位元組一致｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p4.md｜紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_compact.TestRagCompactFormat::test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte｜TypeError｜query() got an unexpected keyword argument 'compact'
    - 測試 test_rag_compact.TestRagCompactFormat::test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte｜setup/rag-lib/tests/test_rag_compact.py:185｜通過｜資料模式：fake
- RHO_S06_1｜通過｜預期：三種識別碼皆無須依賴全文切詞即可精確取回目標且跨專案不混淆；`preview` 強制標記 `citable=false` 並完整保留頂層與命中警告、狀態、取代關係與索引指紋；索引未變時 `expand` 正確取回原文，索引重建導致指紋漂移時明確攔截回報版本不符｜關鍵斷言：setup/rag-lib/tests/test_rag_lookup.py:339 # AC-ASSERT: RHO_S06_1 doc_id 精確查詢不需切詞且嚴格隔離專案｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p4.md｜紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard｜TypeError｜query() got an unexpected keyword argument 'doc_id'
    - 測試 test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard｜setup/rag-lib/tests/test_rag_lookup.py:322｜通過｜資料模式：fake
- RHO_S06_2｜通過｜預期：MCP `tools/list` 維持精確為 `["rag_query", "rag_verify"]`、全部呼叫 `read_only=True` 且無禁用寫入字串；預設呼叫與修改前基線逐位元組相等；非法參數於 CLI 回傳退出碼 `64`（單行無絕對路徑 stderr）、於 MCP 回傳 `-32602` 或 `isError=true` 無路徑外洩｜關鍵斷言：setup/rag-lib/tests/test_rag_lookup.py:803 # AC-ASSERT: RHO_S06_2 MCP 原始碼維持唯讀契約且不含任何寫入禁用字串｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p4.md｜紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling｜AssertionError｜64 != 0 : compact_alpha: USAGE_ERROR: unrecognized arguments: --compact
    - 測試 test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling｜setup/rag-lib/tests/test_rag_lookup.py:792｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
