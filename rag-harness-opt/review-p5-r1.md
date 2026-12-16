基準 SHA：a4142c6968c54a028e9377645e90ed08e349b935
受審 SHA：5205bd6a8258f8eb6fa42d0411819fbf31278af6

本輪未發現必須修正的問題；有一項文件補充建議。結論限於 p5 階段審查，不代表整合驗證或最終驗收完成。

**審查結果與問題清單**

- 變更範圍符合 p5 規劃：`git diff --numstat` 實測僅列出允許範圍內的 8 檔，未修改 `ragcore/*` 或 `skills/agents/openai.yaml`。依據：`docs/acceptance/rag-harness-opt-plan.md:17`。
- 委派正文完整保留：以 Python 比對基準版本委派段落與新子檔，輸出 `delegation text unchanged: PASS`，exit 0。常駐兩檔合計由 12827 降至 10393 bytes，減少 2434 bytes；按需讀取條件見 `skills/shared/ai-operations.md:40`。
- 新測試實際讀取範本並呼叫安裝器，未以 mock 取代安裝檢核；負向案例刪除副本中的委派子檔後要求 exit 1。依據：`setup/rag-lib/tests/test_rag_skills_split.py:143`、`:262`、`:275`、`:299`。既有安裝器測試僅新增 10 行，未刪改既有斷言。
- **[建議] 補齊 MCP 過期檢查的必要參數說明。** `skills/SKILL.md:32` 與 `skills/shared/ai-operations.md:28` 只提到 `check_stale=true`，但入口要求同時提供非空 `corpora`，格式為 `<profile>:<root>`。依據：`setup/rag-lib/ragcore/mcp_server.py:165`、`:504`。本輪直接呼叫參數檢查，實測得到 `USAGE_ERROR: check_stale requires non-empty corpora`，探測命令 exit 0。建議補上 `corpora` 說明；此情況會明確報錯，不符合第二層重大三條件，故不阻擋。

**本輪實測驗證**

所有 Python／安裝器檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`RAG_HARNESS_OFFLINE=1`。

| 檢查 | 實測結果 |
|---|---|
| `bash setup/install.sh --check` | exit 0，`OK: check passed` |
| `python3 setup/rag-lib/tests/audit_hygiene.py --root .` | exit 0，99 files checked |
| `bash -n setup/install.sh setup/tests/test_install.sh` | exit 0 |
| 指定基準至受審版本的 `git diff --check` | exit 0，無輸出 |
| 新增 Python 測試檔 `ast.parse` | exit 0 |
| 紅燈 commit 至受審版本的測試檔、測試清單比對 | exit 0，無差異 |
| `git status --porcelain` | 審查前後均無輸出 |
| 基準祖先關係及本機遠端追蹤分支核對 | exit 0，追蹤分支頂端符合受審版本 |

**既存驗證證據核對**

以下為讀取原始產物，並非本輪重新執行測試：

- 解析 `.scratch/ac-runs/3a5472a4/junit.xml`：1 項測試、1 failure、0 error、0 skipped；失敗原因為常駐位元組數尚未下降。
- 解析 `.scratch/ac-runs/f217677d/junit.xml`：225 項測試、0 failure、0 error、0 skipped。解析命令 exit 0。
- 安裝器紀錄顯示 20 組通過：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/logs/m5-r1-verify.log:28`。
- 部分驗收的使用範圍符合授權紀錄，未當作完整驗收：`/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:18`；交接亦揭露完整驗收尚待 p6：`/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p5.md:24`。

**未驗證項目與原因**

- 未重跑 `test_rag_skills_split.py`、全套 `test_rag_*.py`、`test_install.sh` 或 `run_rag_all.sh`：會建立或刪除暫存檔，違反本輪嚴格唯讀限制。具體寫入位置見 `setup/rag-lib/tests/test_rag_skills_split.py:123`、`:275` 與 `setup/tests/test_install.sh:16`。
- 未執行 `ac_trace.py --red`／`--run`：會寫入驗收產物。
- 未重新驗證核准鏈、即時遠端狀態或 p5 合併後的 4.6；本輪僅核對本機 Git 資料與既存證據。
- `RHO_S07_2` 與全規格完整驗收依規劃由 p6 負責，見 `docs/acceptance/rag-harness-opt-plan.md:18`。

**試跑觀察**

系統 Git 啟動時曾嘗試建立 `/tmp/xcrun_db-*` 而遭沙盒拒絕；改用已安裝的 `/Library/Developer/CommandLineTools/usr/bin/git` 後，唯讀檢查正常完成。未要求寫入權限，未修改任何檔案或執行 Git 寫入。

審查結論：通過