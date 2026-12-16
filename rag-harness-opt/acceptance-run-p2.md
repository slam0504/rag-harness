# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（2 個）：RHO_S03_1、RHO_S03_2
- 必驗案例 2 個（指定共 2 個案例，核准例外 0 個；規格共 13 個案例）：通過 2 個、未通過 0 個
- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T18:45:22.525+08:00
- 結束：2026-12-16T18:46:07.052+08:00
- 測試指令結束碼：0
- HEAD：fe1dc7a5d282f9ecb2e7dca287c9edc1249b353d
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
- 執行目錄：/Users/eason/playground/rag-harness-p2/.scratch/ac-runs/05df0c06

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 6d789f638eb6b39a50b55437f5ad368383146606 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
     setup/rag-lib/tests/test_rag_citation.py | 195 +++++++++++++++++++++++++++++++
     1 file changed, 195 insertions(+)

### 以 fake 通過

- RHO_S03_1｜通過｜預期：預設 `service.verify` 輸出鍵集合（含未知 `doc_id` 回傳 `ok=true, documents=[]`）與修改前基線一致；啟用引用資格時明確回報 `exists`、`approved`、`effective`、`source_verified`、`citable` 與固定排序原因；`draft`、非生效或任一來源為上述三種異常者一律 `citable=false`，且條目各自驗證其完整來源集合｜關鍵斷言：setup/rag-lib/tests/test_rag_citation.py:327 # AC-ASSERT: RHO_S03_1 預設 verify() 與未知 doc_id 維持修改前基準快照完全相容｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p2.md｜紅燈 commit 6d789f638eb6b39a50b55437f5ad368383146606｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_citation.TestRagCitationEligibility::test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation｜AssertionError｜False is not true : missing contracts.CITATION_REASON_NOT_FOUND
    - 測試 test_rag_citation.TestRagCitationEligibility::test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation｜setup/rag-lib/tests/test_rag_citation.py:317｜通過｜資料模式：fake
- RHO_S03_2｜通過｜預期：預設模式維持既有 `{"role", "ok", "payload"}` 相容行為與退出碼；開啟選用嚴格引用資格模式時，`draft`、內嵌未核准或 `SOURCE_UNAVAILABLE` 引用皆被攔截並回傳 `ok=false` 與退出碼 `1`，stderr 無絕對路徑外洩｜關鍵斷言：setup/rag-lib/tests/test_rag_citation.py:1015 # AC-ASSERT: RHO_S03_2 預設 builder 與 auditor 輸出逐位元組符合修改前固定基準快照｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p2.md｜紅燈 commit 6d789f638eb6b39a50b55437f5ad368383146606｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_citation.TestRagCitationEligibility::test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode｜AssertionError｜64 != 0 : role=builder rc=64 stdout= stderr=USAGE_ERROR: unrecognized arguments: --strict-citation
    - 測試 test_rag_citation.TestRagCitationEligibility::test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode｜setup/rag-lib/tests/test_rag_citation.py:1005｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
