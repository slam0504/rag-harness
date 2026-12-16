# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_cjk.py' setup/rag-lib/tests
- 開始：2026-12-16T19:17:55.347+08:00
- 結束：2026-12-16T19:17:55.488+08:00
- 測試指令結束碼：1
- HEAD：7fb5969667cde316db5c0862a97dc67b0ebfa4d1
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
- 執行目錄：/Users/eason/playground/rag-harness-p3/.scratch/ac-runs/8f10e685

## 紅燈結果

- RHO_S04_1｜test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically｜failure｜AssertionError｜Lists differ: ['ACME-501', 'ACME-502', 'ACME-503'] != ['ACME-503', 'ACME-502', 'ACME-501']
- RHO_S04_2｜test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences｜failure｜AssertionError｜Lists differ: ['/chunking: additional property not allowed'] != []

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "7fb5969667cde316db5c0862a97dc67b0ebfa4d1", "spec_path": "docs/acceptance/rag-harness-opt.md", "spec_hash": "3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada", "approval_version": "v1", "cases": {"RHO_S04_1": [{"test": "test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically", "result": "failure", "type": "AssertionError", "message": "Lists differ: ['ACME-501', 'ACME-502', 'ACME-503'] != ['ACME-503', 'ACME-502', 'ACME-501']"}], "RHO_S04_2": [{"test": "test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences", "result": "failure", "type": "AssertionError", "message": "Lists differ: ['/chunking: additional property not allowed'] != []"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "04fd1fff5ace559cb26f6e94331cff7fad2c0745", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
