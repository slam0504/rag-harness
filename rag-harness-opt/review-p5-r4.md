基準 SHA：a4142c6968c54a028e9377645e90ed08e349b935
受審 SHA：bce5cd3a099c4212c11ede03a4993b8a1ef7da34

本輪仍有 1 項明定完成條件未達，需修正。以下相對路徑以指定工作目錄為基準。

**問題清單**

- **[阻塞] 含換行的未知參數仍會產生多行 stderr。** `mask_cli_token()` 只遮罩含斜線的參數，其餘原樣回傳（`setup/install.sh:48`）；未知選項與模式再直接輸出該內容（`setup/install.sh:859`、`:1125`）。

  實測：

  ```bash
  bash setup/install.sh --check $'--unknown\nsecond-line'
  ```

  結果為 exit 64，stderr 共兩行：

  ```text
  ERROR: unknown --check option: --unknown
  second-line
  ```

  未知模式亦可重現。這違反 [slice-m5.md:50](/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/slice-m5.md:50) 的「所有錯誤 stderr 維持單行」要求，也使 [handoff-p5.md:8](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p5.md:8) 所稱所有用法錯誤皆為單行仍不成立。此項屬第一層「規格／完成條件未達」，不套用第二層重大三條件。

  應將未知參數中的換行轉為單行表示或固定占位文字，維持路徑遮罩與 exit 64，並補上未知模式、未知選項的含換行參數測試；現有 T9 僅覆蓋一般字串與路徑（`setup/tests/test_install.sh:536`、`:566`、`:574`）。

**其餘審查結果**

- 範圍符合：`git diff --numstat` exit 0，共 8 檔，均在 `docs/acceptance/rag-harness-opt-plan.md:17` 允許範圍內。
- 委派正文逐字保留，Python 比對輸出 `delegation text unchanged: PASS`；常駐兩檔由 12827 降至 10439 bytes，檢查 exit 0。
- 按需驗證與非空 `corpora` 要求已寫明，見 `skills/SKILL.md:32`、`skills/shared/ai-operations.md:28`；對應入口支援見 `setup/rag-lib/ragcore/mcp_server.py:476`、`:504`。
- 新測試實際呼叫安裝器，並刪除副本子檔驗證拒絕結果，未以 mock 取代主要流程（`setup/rag-lib/tests/test_rag_skills_split.py:262`、`:275`、`:289`）。既有安裝器測試僅新增 99 行，未刪改既有內容，依 diff 確認。

**驗證結果**

Python 與安裝器檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`RAG_HARNESS_OFFLINE=1`。

| 本輪實際執行 | 實測結果 |
|---|---|
| `bash setup/install.sh --check` | exit 0，`OK: check passed` |
| `python3 setup/rag-lib/tests/audit_hygiene.py --root .` | exit 0，99 files checked |
| `bash -n setup/install.sh setup/tests/test_install.sh` | exit 0 |
| 基準至受審版本 `git diff --check` | exit 0，無輸出 |
| 新 Python 測試檔 `ast.parse` | exit 0 |
| 無參數、`--root` 缺值、一般未知選項、路徑參數 | 各 exit 64，stderr 均為一行 |
| `--help` | exit 0，stderr 空白，無 heredoc 沙盒錯誤 |
| 紅燈 commit 祖先關係檢查 | exit 0 |
| 紅燈 commit 至受審版本的測試檔、測試清單比對 | exit 0，無差異 |
| `git status --porcelain` | 審查前後均無輸出 |

另以唯讀解析核對既存證據，解析命令 exit 0：

- `.scratch/ac-runs/3a5472a4/junit.xml`：1 test、1 failure、0 errors。
- `.scratch/ac-runs/02cccc1e/junit.xml`：225 tests、0 failures、0 errors、0 skipped。
- 安裝器既存紀錄顯示 20 組通過，見 [m5-r4-verify.log:28](/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/logs/m5-r4-verify.log:28)。以上並非本輪重新執行測試。

**未驗證項目與原因**

- 未重跑 `test_rag_skills_split.py`、完整 `test_rag_*.py`、`test_install.sh`、`run_rag_all.sh`：會建立或刪除暫存檔，不符合嚴格唯讀限制；寫入位置見 `setup/rag-lib/tests/test_rag_skills_split.py:123`、`setup/tests/test_install.sh:16`、`setup/rag-lib/tests/run_rag_all.sh:28`。
- 未執行 `ac_trace.py --red`／`--run`，因會寫入驗收產物；未重新執行 `--verify-chain`、遠端檢查、合併後 4.6 或 Python 3.9 執行相容性驗證。
- `RHO_S07_2` 與完整驗收屬 p6；本次部分驗收界線符合 [workflow-override-4.6.md:18](/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:18)，不視為缺少 p5 交付項目。

**試跑觀察**

系統 Git 啟動時嘗試建立 `/tmp/xcrun_db-*`，遭沙盒拒絕；後續使用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成唯讀檢查。未修改檔案，未執行 Git 寫入操作。

審查結論：需修正