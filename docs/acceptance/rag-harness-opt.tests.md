# 測試清單：rag-harness 正確性、可靠性與 Token 成本優化（RHO）

| 案例 ID | 測試識別 | 原始檔 |
|---|---|---|
| RHO_S01_1 | test_rag_gitcache.TestRagGitCache::test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source | setup/rag-lib/tests/test_rag_gitcache.py |
| RHO_S01_2 | test_rag_gitcache.TestRagGitCache::test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache | setup/rag-lib/tests/test_rag_gitcache.py |
| RHO_S02_1 | test_rag_manifest.TestRagInputManifest::test_RHO_S02_1_tracks_input_manifest_fingerprint_and_detects_metadata_or_rule_drift | setup/rag-lib/tests/test_rag_manifest.py |
| RHO_S02_2 | test_rag_manifest.TestRagInputManifest::test_RHO_S02_2_legacy_index_without_manifest_and_cli_check_stale_stays_read_only | setup/rag-lib/tests/test_rag_manifest.py |
| RHO_S03_1 | test_rag_citation.TestRagCitationEligibility::test_RHO_S03_1_verify_citation_eligibility_and_entry_source_isolation | setup/rag-lib/tests/test_rag_citation.py |
| RHO_S03_2 | test_rag_citation.TestRagCitationEligibility::test_RHO_S03_2_tw_adapter_default_compat_and_strict_citation_mode | setup/rag-lib/tests/test_rag_citation.py |
| RHO_S04_1 | test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_1_cjk_phrase_and_same_row_boost_preserves_and_recall_deterministically | setup/rag-lib/tests/test_rag_cjk.py |
| RHO_S04_2 | test_rag_cjk.TestRagCjkAndTableChunking::test_RHO_S04_2_opt_in_oversized_table_chunking_preserves_headers_and_fences | setup/rag-lib/tests/test_rag_cjk.py |
| RHO_S05_1 | test_rag_compact.TestRagCompactFormat::test_RHO_S05_1_compact_query_deduplicates_interleaved_sources_and_roundtrips_byte_for_byte | setup/rag-lib/tests/test_rag_compact.py |
| RHO_S06_1 | test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_1_exact_id_lookup_project_isolation_and_preview_expand_drift_guard | setup/rag-lib/tests/test_rag_lookup.py |
| RHO_S06_2 | test_rag_lookup.TestRagExactLookupAndTwoStage::test_RHO_S06_2_cli_and_readonly_mcp_optional_params_baseline_and_error_handling | setup/rag-lib/tests/test_rag_lookup.py |
| RHO_S07_1 | test_rag_skills_split.TestRagSkillsOnDemandSplit::test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check | setup/rag-lib/tests/test_rag_skills_split.py |
| RHO_S07_2 | test_rag_acceptance.TestRagAcceptanceCriteria::test_RHO_S07_2_contracts_docs_hygiene_and_end_to_end_deterministic_extensions | setup/rag-lib/tests/test_rag_acceptance.py |
