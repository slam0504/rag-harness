基準 SHA：3a7fd00064bd6e8a55d1f2319d8ff3910df1455f
受審 SHA：c3d180122b0155cead64ace43316f82e3b60b2ab

本輪未發現須修正的問題；有一項交接措辭建議。依草案第 4.4 節完成唯讀審查，未修改檔案或執行 git 寫入。

**審查判定與問題清單**

- 變更範圍符合 p4：實際 11 檔均在允許清單內，未修改既有測試；紅燈 commit 為受審版本祖先，紅燈至受審版本的測試差異為空。依據：`docs/acceptance/rag-harness-opt-plan.md:16`；`git diff --exit-code 74fd89d c3d1801 -- setup/rag-lib/tests`、`git merge-base --is-ancestor 74fd89d c3d1801` 均 exit 0。
- 完成條件有相應實作與有效斷言：精簡格式涵蓋交錯來源去重、順序、警告與無損還原；精確查詢涵蓋專案隔離、未知 ID、preview 與 expand 指紋拒絕。依據：`setup/rag-lib/tests/test_rag_compact.py:350`、`:385`、`:411`；`setup/rag-lib/tests/test_rag_lookup.py:339`、`:406`、`:489`、`:614`。
- MCP 保持兩工具與唯讀呼叫：AST 檢查確認所有 service 呼叫皆顯式使用 `read_only=True`，兩入口均無指定禁用字串，檢查 exit 0。實作依據：`setup/rag-lib/ragcore/mcp_server.py:446`、`:508`、`:527`。
- [建議] 限縮「preview 雙後端輸出一致」的描述。`/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p4.md:8`、`:17` 建議改為「相同精確 ID 與查詢條件下，preview 輸出一致」。實測一般 `FTS5` 查詢兩後端第一筆分別為 `ACME-003#3`、`ACME-002#0`；指定同一 chunk 後 preview 完全一致。這是既有評分差異，未違反本階段規格，不影響通過。

**驗證結果**

本輪實際執行：

- `git diff --check 3a7fd00 c3d1801`：exit 0。
- `PYTHONDONTWRITEBYTECODE=1 RAG_HARNESS_OFFLINE=1 python3 -B setup/rag-lib/tests/audit_hygiene.py --root .`：exit 0，97 檔通過。
- `ac_trace.py --verify-chain /Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-approval-v1.md`：exit 0，v1 核准鏈通過。
- `python3 -B -c …` 靜態檢查：20 個核心模組 AST 解析成功；四個凍結 dataclass 與基準 AST 相同；範圍及 MCP 唯讀檢查通過。
- `python3 -B -c …` 記憶體內探針：真實 InMemory 與 SQLite `:memory:` 後端均通過精簡還原、空結果、精確查詢、preview、expand、錯誤指紋拒絕及五組非法參數檢查，exit 0。
- 與基準版本比較預設 query：兩後端共 24 組輸出逐位元組相同；SQLite 凍結快照亦相符，exit 0。
- CLI 五組非法請求：各回傳 exit 64、單行 stderr；MCP 四組非法請求均回傳 `isError=true`。
- 審查結束 `git --no-optional-locks status --porcelain`：exit 0，工作樹乾淨。

另以 XML parser 核對保留證據，並非本輪重跑：

- `.scratch/ac-runs/68e16b30/junit.xml`：3 項測試，1 failure、2 errors，符合缺少新增能力的預期失敗。
- `.scratch/ac-runs/8181d7f4/junit.xml`：224 項測試，0 failures、0 errors、0 skipped，包含本階段三個案例。
- smoke 原始紀錄顯示五角色及異常退出碼檢查通過；外部技能目錄雜湊檢查跳過。依據：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/logs/m4-r1-verify.log:16`–`:29`。

**未驗證項目與原因**

- 未重跑 `unittest discover`、`run_rag_all.sh`、`tw_smoke_test.sh` 或 `ac_trace.py --run`：這些流程會建立或刪除檔案，不符合本輪嚴格唯讀限制。測試寫入依據：`setup/rag-lib/tests/test_rag_lookup.py:108`、`setup/rag-lib/tests/test_rag_compact.py:168`；smoke 寫入依據：`setup/rag-lib/teamwork/tw_smoke_test.sh:13`。
- 未驗證外部技能目錄雜湊：原始執行未設定 `TW_SKILL_DIR`，紀錄已如實揭露。
- `RHO_S07_1`、`RHO_S07_2` 與全規格最終驗收尚待後續階段；此安排有明確授權，並非本輪漏驗。依據：`/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:16`–`:27`。
- 未跨 Python 版本執行相容性測試。

**試跑觀察**

- heredoc 探針因 shell 嘗試建立暫存檔而遭唯讀環境拒絕（exit 1）；改用 `python3 -B -c` 完成，未放寬權限。
- 首版探針錯將兩後端各自第一筆命中視為相同目標，導致斷言失敗。查明為不同命中後，改指定同一 chunk，檢查通過；此失敗不屬產品缺陷。
- Git 曾輸出無法建立 `/tmp/xcrun_db-*` 快取的診斷，但上述必要檢查均取得 exit 0。

審查結論：通過