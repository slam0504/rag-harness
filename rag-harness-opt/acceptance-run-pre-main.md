# 完整驗收（--run）

## 結論與執行資訊

結論：通過

- 必驗案例 13 個（規格共 13 個案例，核准例外 0 個）：通過 13 個、未通過 0 個
- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T23:19:18.784+08:00
- 結束：2026-12-16T23:20:09.033+08:00
- 測試指令結束碼：0
- HEAD：8ec50a15371995026136970a7d536f9f6f6bedec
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
- 執行目錄：/Users/eason/playground/rag-harness/.scratch/ac-runs/f4d68f15

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825 不是 HEAD 的祖先；經 squash commit b5015928b9ab0c7026a70ed474e306b29918aea3（Phase rag-harness-opt-p1、Reviewed-SHA e8a43a34a308d28f6da4ae8c7ac294234f5d523e）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 34086f3edfbcce34559583a1799177abc58f0825 不是 HEAD 的祖先；經 squash commit b5015928b9ab0c7026a70ed474e306b29918aea3（Phase rag-harness-opt-p1、Reviewed-SHA e8a43a34a308d28f6da4ae8c7ac294234f5d523e）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 6d789f638eb6b39a50b55437f5ad368383146606 不是 HEAD 的祖先；經 squash commit 6cd3cf28dffb5139f605db022b2b38544bd6a9f6（Phase rag-harness-opt-p2、Reviewed-SHA ea64ee69561eebbf96baf3e1d4070593955bdf73）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 7fb5969667cde316db5c0862a97dc67b0ebfa4d1 不是 HEAD 的祖先；經 squash commit 2451ccfb3c2b71190ac77ceeaac8f2f2b1bcd907（Phase rag-harness-opt-p3、Reviewed-SHA 7baf7d860874a6645386836fa1fec789bd00abaa）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5 不是 HEAD 的祖先；經 squash commit d7c615347971c4f3f968754bab94687c4bc5b487（Phase rag-harness-opt-p4、Reviewed-SHA 651e0a81afe071f07077c6d30f45f73b52e09281）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5 不是 HEAD 的祖先；經 squash commit d7c615347971c4f3f968754bab94687c4bc5b487（Phase rag-harness-opt-p4、Reviewed-SHA 651e0a81afe071f07077c6d30f45f73b52e09281）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit cf78d0ee8d13953e0172650d1ec88c11505a0207 不是 HEAD 的祖先；經 squash commit f1f3e8090e7b157ca05b68003521000fa216789e（Phase rag-harness-opt-p5、Reviewed-SHA e61bdcc234f9c80c2040cc6b158ec9844859b522）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同
- 紅燈 commit 0449ed686af5f577ec3633218cf542b5df69904b 不是 HEAD 的祖先；經 squash commit f17e33cd87fccf49b260bd1ce598e4564c39af7f（Phase rag-harness-opt-p6、Reviewed-SHA 85212e0f0ff5e776afa607c4d548621bbcb39435）追溯，測試檔在 Reviewed-SHA 與 HEAD 相同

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
- RHO_S03_1｜通過｜預期：預設 `service.verify` 輸出鍵集合（含未知 `doc_id` 回傳 `ok=true, documents=[]`）與修改前基線一致；啟用引用資格時明確回報 `exists`、`approved`、`effective`、`source_verified`、`citable` 與固定排序原因；`draft`、非生效或任一來源為上述三種異常者一律 `citable=false`，且條目各自驗證其完整來源集合｜關鍵斷言：setup/rag-lib/tests/test_rag_citation.py:327 # AC-ASSERT: RHO_S03_1 預設 verify() 與未知 doc_id 維持修改前基準快照完全相容｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p2.md｜紅燈 commit 6d789f638eb6b39a50b55437f5ad368383146606｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_citation.TestRagCitationEligibility::test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation｜AssertionError｜False is not true : missing contracts.CITATION_REASON_NOT_FOUND
    - 測試 test_rag_citation.TestRagCitationEligibility::test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation｜setup/rag-lib/tests/test_rag_citation.py:317｜通過｜資料模式：fake
- RHO_S03_2｜通過｜預期：預設模式維持既有 `{"role", "ok", "payload"}` 相容行為與退出碼；開啟選用嚴格引用資格模式時，`draft`、內嵌未核准或 `SOURCE_UNAVAILABLE` 引用皆被攔截並回傳 `ok=false` 與退出碼 `1`，stderr 無絕對路徑外洩｜關鍵斷言：setup/rag-lib/tests/test_rag_citation.py:1102 # AC-ASSERT: RHO_S03_2 預設 builder 與 auditor 輸出逐位元組符合修改前固定基準快照｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p2.md｜紅燈 commit 6d789f638eb6b39a50b55437f5ad368383146606｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_citation.TestRagCitationEligibility::test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode｜AssertionError｜64 != 0 : role=builder rc=64 stdout= stderr=USAGE_ERROR: unrecognized arguments: --strict-citation
    - 測試 test_rag_citation.TestRagCitationEligibility::test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode｜setup/rag-lib/tests/test_rag_citation.py:1092｜通過｜資料模式：fake
- RHO_S04_1｜通過｜預期：召回集合保留既有 CJK 單字 AND 命中不漏失；完整詞組連續命中與同列命中排序穩定優先於分散單字命中；兩種儲存後端經 `retriever` 輸出排序一致且完全決定性｜關鍵斷言：setup/rag-lib/tests/test_rag_cjk.py:270 # AC-ASSERT: RHO_S04_1 保留單字 AND 召回集合且兩種後端排序一致為 [ACME-503, ACME-502, ACME-501]，ACME-504 不在召回中｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p3.md｜紅燈 commit 7fb5969667cde316db5c0862a97dc67b0ebfa4d1｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically｜AssertionError｜Lists differ: ['ACME-501', 'ACME-502', 'ACME-503'] != ['ACME-503', 'ACME-502', 'ACME-501']
    - 測試 test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically｜setup/rag-lib/tests/test_rag_cjk.py:193｜通過｜資料模式：fake
- RHO_S04_2｜通過｜預期：預設切分維持超長 fenced block 與單一段落不切分（既有語料 `chunk_id` 與 `fingerprint` 不變）；明確啟用超長表格分片時，超過門檻之表格每片皆保留表頭與分隔列，位於 `fenced_entry_langs` 或程式碼 fenced block 內之內容絕不切斷，且規則版本反映於 `input_manifest_fingerprint`｜關鍵斷言：setup/rag-lib/tests/test_rag_cjk.py:502 # AC-ASSERT: RHO_S04_2 預設語料庫 corpus-acme 維持基準 chunk_count == 27 與 fingerprint 不變｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p3.md｜紅燈 commit 7fb5969667cde316db5c0862a97dc67b0ebfa4d1｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences｜AssertionError｜Lists differ: ['/chunking: additional property not allowed'] != []
    - 測試 test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences｜setup/rag-lib/tests/test_rag_cjk.py:492｜通過｜資料模式：fake
- RHO_S05_1｜通過｜預期：預設查詢輸出與修改前基線逐位元組相同；精簡格式不改變 `hits` 順序、成功去重跨命中相同且順序一致的 `sources` 陣列使重複來源案例序列化位元組數下降，且展開還原後經 `canonical_json` 序列化與預設輸出逐位元組 100% 相等｜關鍵斷言：setup/rag-lib/tests/test_rag_compact.py:209 # AC-ASSERT: RHO_S05_1 預設查詢不含精簡鍵且與凍結基準快照逐位元組一致｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p4.md｜紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_compact.TestRagCompactFormat::test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte｜TypeError｜query() got an unexpected keyword argument 'compact'
    - 測試 test_rag_compact.TestRagCompactFormat::test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte｜setup/rag-lib/tests/test_rag_compact.py:185｜通過｜資料模式：fake
- RHO_S06_1｜通過｜預期：三種識別碼皆無須依賴全文切詞即可精確取回目標且跨專案不混淆；`preview` 強制標記 `citable=false` 並完整保留頂層與命中警告、狀態、取代關係與索引指紋；索引未變時 `expand` 正確取回原文，索引重建導致指紋漂移時明確攔截回報版本不符｜關鍵斷言：setup/rag-lib/tests/test_rag_lookup.py:339 # AC-ASSERT: RHO_S06_1 doc_id 精確查詢不需切詞且嚴格隔離專案｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p4.md｜紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard｜TypeError｜query() got an unexpected keyword argument 'doc_id'
    - 測試 test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard｜setup/rag-lib/tests/test_rag_lookup.py:322｜通過｜資料模式：fake
- RHO_S06_2｜通過｜預期：MCP `tools/list` 維持精確為 `["rag_query", "rag_verify"]`、全部呼叫 `read_only=True` 且無禁用寫入字串；預設呼叫與修改前基線逐位元組相等；非法參數於 CLI 回傳退出碼 `64`（單行無絕對路徑 stderr）、於 MCP 回傳 `-32602` 或 `isError=true` 無路徑外洩｜關鍵斷言：setup/rag-lib/tests/test_rag_lookup.py:803 # AC-ASSERT: RHO_S06_2 MCP 原始碼維持唯讀契約且不含任何寫入禁用字串｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p4.md｜紅燈 commit 74fd89dde07e889ed04b9f9b32efc60a3b33b6e5｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling｜AssertionError｜64 != 0 : compact_alpha: USAGE_ERROR: unrecognized arguments: --compact
    - 測試 test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling｜setup/rag-lib/tests/test_rag_lookup.py:792｜通過｜資料模式：fake
- RHO_S07_1｜通過｜預期：`skills/` 6 個必備檔齊全非空、`SKILL.md` frontmatter 合法；`SKILL.md` 與 `shared/ai-operations.md` 合計位元組數低於拆分前基線，按需子檔存在且路徑有效，明定按需 `verify` 範圍不強制每次查詢無條件全庫驗證，且 `setup/install.sh --check` 退出碼為 `0`｜關鍵斷言：setup/rag-lib/tests/test_rag_skills_split.py:143 # AC-ASSERT: RHO_S07_1 skills/ 6 個必備檔齊全非空且 SKILL.md YAML frontmatter 合法｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p5.md｜紅燈 commit cf78d0ee8d13953e0172650d1ec88c11505a0207｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_skills_split.TestRagSkillsOnDemandSplit::test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check｜AssertionError｜12827 not less than 12827 : Resident bytes (12827) must be strictly below pre-split baseline (12827)
    - 測試 test_rag_skills_split.TestRagSkillsOnDemandSplit::test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check｜setup/rag-lib/tests/test_rag_skills_split.py:131｜通過｜資料模式：fake
- RHO_S07_2｜通過｜預期：全庫通過 `audit_hygiene.py`（`0` 違規）；重複兩次建置索引與執行預設查詢、精簡查詢還原、唯讀過期檢查與引用資格核對之輸出位元組 100% 決定性一致｜關鍵斷言：setup/rag-lib/tests/test_rag_acceptance.py:327 # AC-ASSERT: RHO_S07_2 Compact query output roundtrips byte-for-byte to default canonical_json｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p6.md｜紅燈 commit 0449ed686af5f577ec3633218cf542b5df69904b｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_acceptance.TestRagAcceptanceCriteria::test_RHO_S07_2_contracts_docs_hygiene_and_end_to_end_deterministic_extensions｜AssertionError｜'input_manifest_fingerprint' not found in '# `rag-harness` 通用 RAG 引擎介面契約與共用規範\n\n本文件為 `setup/rag-lib`（通用核心引擎 `ragcore` 與專案 Profile 層）之凍結契約，對應實作模組 `ragcore/contr…
    - 測試 test_rag_acceptance.TestRagAcceptanceCriteria::test_RHO_S07_2_contracts_docs_hygiene_and_end_to_end_deterministic_extensions｜setup/rag-lib/tests/test_rag_acceptance.py:406｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
