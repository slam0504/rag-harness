# 部分驗收（僅指定案例，非完整驗收）

本次只判定指定的案例，非完整驗收；不能用於 4.6／4.7 合併驗收。

## 結論與執行資訊

結論：通過

- 指定案例（1 個）：RHO_S07_1
- 必驗案例 1 個（指定共 1 個案例，核准例外 0 個；規格共 13 個案例）：通過 1 個、未通過 0 個
- 指令：PYTHONPATH=setup/rag-lib python3 /Users/eason/playground/workflow/bdd-acceptance/tools/junit_runner.py --out {junit_dir} --pattern 'test_rag_*.py' setup/rag-lib/tests
- 開始：2026-12-16T21:35:46.600+08:00
- 結束：2026-12-16T21:36:29.842+08:00
- 測試指令結束碼：0
- HEAD：a483fee9f6d6949c7d75a9546ec3f51b73ce9686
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
- 執行目錄：/Users/eason/playground/rag-harness-p5/.scratch/ac-runs/211eba4e

## 未通過案例

- 無

## 核准例外

- 無

## 逐案例證據表

實際資料模式只是測試自己宣告的內容，宣告與程式碼是否一致需由審查核對。

### 紅燈證據綁定

- 紅燈 commit cf78d0ee8d13953e0172650d1ec88c11505a0207 是 HEAD 的祖先；測試檔 git diff --stat（紅燈 commit 到 HEAD）：
    無差異

### 以 fake 通過

- RHO_S07_1｜通過｜預期：`skills/` 6 個必備檔齊全非空、`SKILL.md` frontmatter 合法；`SKILL.md` 與 `shared/ai-operations.md` 合計位元組數低於拆分前基線，按需子檔存在且路徑有效，明定按需 `verify` 範圍不強制每次查詢無條件全庫驗證，且 `setup/install.sh --check` 退出碼為 `0`｜關鍵斷言：setup/rag-lib/tests/test_rag_skills_split.py:143 # AC-ASSERT: RHO_S07_1 skills/ 6 個必備檔齊全非空且 SKILL.md YAML frontmatter 合法｜紅燈證據：/Users/eason/playground/rag-harness-records/rag-harness-opt/red-p5.md｜紅燈 commit cf78d0ee8d13953e0172650d1ec88c11505a0207｜規格雜湊 3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada｜規格資料計畫：fake｜實際資料模式：fake
    - 紅燈失敗訊息：test_rag_skills_split.TestRagSkillsOnDemandSplit::test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check｜AssertionError｜12827 not less than 12827 : Resident bytes (12827) must be strictly below pre-split baseline (12827)
    - 測試 test_rag_skills_split.TestRagSkillsOnDemandSplit::test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check｜setup/rag-lib/tests/test_rag_skills_split.py:131｜通過｜資料模式：fake

### 以 sandbox／real 通過

- 無

### 未通過或核准例外（不計入通過）

- 無

本報告只保證規格、測試清單、本次結果與紅燈證據之間的對照；測試是否真的驗證了預期行為，需由審查核對交付證據。
