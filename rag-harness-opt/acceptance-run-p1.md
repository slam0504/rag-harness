# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（4 個）：RHO_S01_1、RHO_S01_2、RHO_S02_1、RHO_S02_2
- 必驗案例 4 個（指定共 4 個案例，核准例外 0 個；規格共 13 個案例）：通過 4 個、未通過 0 個
- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T17:53:29.204+08:00
- 結束：2026-12-16T17:54:08.337+08:00
- 測試指令結束碼：0
- HEAD：e8a43a34a308d28f6da4ae8c7ac294234f5d523e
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
- 執行目錄：/Users/eason/playground/rag-harness-p1/.scratch/ac-runs/382f8c09

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
     setup/rag-lib/tests/test_rag_gitcache.py | 206 +++++++++++++++++++++++++++++++
     1 file changed, 206 insertions(+)
- 紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
     setup/rag-lib/tests/test_rag_manifest.py | 489 ++++++++++++++++++++++++++++++-
     1 file changed, 485 insertions(+), 4 deletions(-)

### 以 fake 通過

- RHO_S01_1｜通過｜預期：相同 `(repo_path, commit, path)` 於單次請求內不重複啟動相同 Git blob／commit 讀取子程序；每筆來源仍獨立完成預期 `sha256` 與 `lines` 核對（預期值不符者準確回報 `SOURCE_HASH_MISMATCH` 或 `LINES_OUT_OF_RANGE`），且輸出與未快取逐字一致｜關鍵斷言：setup/rag-lib/tests/test_rag_gitcache.py:324 # AC-ASSERT: RHO_S01_1 單次 verify 內相同 (repo_path, commit, path) 僅執行 1 次 cat-file 與 1 次 show｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p1.md｜紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_gitcache.TestRagGitCache::test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source｜AssertionError｜4 != 1
    - 測試 test_rag_gitcache.TestRagGitCache::test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source｜setup/rag-lib/tests/test_rag_gitcache.py:157｜通過｜資料模式：fake
- RHO_S01_2｜通過｜預期：快取維持在設定容量上限內執行決定性淘汰；不同儲存庫互不混用；缺失 commit 或路徑回報 `SOURCE_UNAVAILABLE`；第二次請求重新讀取本機檔案並立即反映修改後之雜湊狀態，無跨請求快取殘留｜關鍵斷言：setup/rag-lib/tests/test_rag_gitcache.py:370 # AC-ASSERT: RHO_S01_2 sourceverify 須提供有界快取類別 GitSnapshotCache｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p1.md｜紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_gitcache.TestRagGitCache::test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache｜AssertionError｜unexpectedly None : sourceverify.GitSnapshotCache is required
    - 測試 test_rag_gitcache.TestRagGitCache::test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache｜setup/rag-lib/tests/test_rag_gitcache.py:360｜通過｜資料模式：fake
- RHO_S02_1｜通過｜預期：索引 `meta` 保留既有 `fingerprint` 語意不變，另存不含本機絕對路徑與時間戳之決定性 `input_manifest_fingerprint`；預設 `query`／`verify` 輸出與基線一致；無變更時回報未過期，上述任一變更皆回報 `stale=true` 與固定排序之原因｜關鍵斷言：setup/rag-lib/tests/test_rag_manifest.py:527 # AC-ASSERT: RHO_S02_1 corpus 與 profile 須定義規則版本常數｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p1.md｜紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_manifest.TestRagInputManifest::test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift｜AssertionError｜False is not true
    - 測試 test_rag_manifest.TestRagInputManifest::test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift｜setup/rag-lib/tests/test_rag_manifest.py:517｜通過｜資料模式：fake
- RHO_S02_2｜通過｜預期：舊版索引明確回報缺少輸入清單指紋原因而不拋出未處理例外；檢查前後 SQLite 檔案 SHA-256 位元組完全不變（純唯讀、不觸發重建），CLI 退出碼與單行無絕對路徑錯誤格式符合契約｜關鍵斷言：setup/rag-lib/tests/test_rag_manifest.py:861 # AC-ASSERT: RHO_S02_2 服務層對缺少清單指紋的舊版索引回報 missing_input_manifest 且不寫入 DB｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p1.md｜紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_manifest.TestRagInputManifest::test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only｜AssertionError｜unexpectedly None : service.check_stale is required
    - 測試 test_rag_manifest.TestRagInputManifest::test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only｜setup/rag-lib/tests/test_rag_manifest.py:824｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
