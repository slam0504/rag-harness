# 紅燈證據（--red）

結論：通過

本報告記錄選定案例的測試在目前 HEAD 全部失敗（紅燈）；只有結論為通過時才附證據區塊。

## 執行資訊

- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T16:49:12.843+08:00
- 結束：2026-12-16T16:49:50.785+08:00
- 測試指令結束碼：1
- HEAD：34086f3edfbcce34559583a1799177abc58f0825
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
- 執行目錄：/Users/eason/playground/rag-harness-p1/.scratch/ac-runs/5d0e734c

## 紅燈結果

- RHO_S01_1｜test_rag_gitcache.TestRagGitCache::test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source｜failure｜AssertionError｜4 != 1
- RHO_S01_2｜test_rag_gitcache.TestRagGitCache::test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache｜failure｜AssertionError｜unexpectedly None : sourceverify.GitSnapshotCache is required
- RHO_S02_1｜test_rag_manifest.TestRagInputManifest::test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift｜failure｜AssertionError｜False is not true
- RHO_S02_2｜test_rag_manifest.TestRagInputManifest::test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only｜failure｜AssertionError｜unexpectedly None : service.check_stale is required

## 發現

- 無

## 證據區塊

```json ac-trace-evidence
{"mode": "red", "run_type": "事後回放", "head": "34086f3edfbcce34559583a1799177abc58f0825", "spec_path": "docs/acceptance/rag-harness-opt.md", "spec_hash": "3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada", "approval_version": "v1", "cases": {"RHO_S01_1": [{"test": "test_rag_gitcache.TestRagGitCache::test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source", "result": "failure", "type": "AssertionError", "message": "4 != 1"}], "RHO_S01_2": [{"test": "test_rag_gitcache.TestRagGitCache::test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache", "result": "failure", "type": "AssertionError", "message": "unexpectedly None : sourceverify.GitSnapshotCache is required"}], "RHO_S02_1": [{"test": "test_rag_manifest.TestRagInputManifest::test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift", "result": "failure", "type": "AssertionError", "message": "False is not true"}], "RHO_S02_2": [{"test": "test_rag_manifest.TestRagInputManifest::test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only", "result": "failure", "type": "AssertionError", "message": "unexpectedly None : service.check_stale is required"}]}, "tool": {"path": "/Users/eason/playground/workflow/bdd-acceptance/tools/ac_trace.py", "commit": "04fd1fff5ace559cb26f6e94331cff7fad2c0745", "hash": "2387219ccdf6e7a71a1372792325d8b18cc9857d", "outside_worktree": true}, "external_tools": []}
```

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
