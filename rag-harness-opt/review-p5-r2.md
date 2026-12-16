基準 SHA：a4142c6968c54a028e9377645e90ed08e349b935
受審 SHA：a483fee9f6d6949c7d75a9546ec3f51b73ce9686

本輪發現 1 項規格未達，需修正後重新送審。以下路徑除另註外，皆相對於受審工作目錄。

**問題清單**

- **[阻塞] YAML 解析錯誤仍會輸出未遮罩的絕對路徑。** `setup/install.sh:967` 只替換 `check_root`，但解析器會將不支援的輸入原文帶入例外（`setup/rag-lib/ragcore/yamlsubset.py:38`）。當 frontmatter 包含 `description: '/Users/example/private-notes'`，錯誤訊息仍保留該路徑，違反 `slice-m5.md:50` 的所有錯誤須遮罩絕對路徑要求。

  本輪擷取原始解析區塊，以記憶體內輸入探測，結果為：

  ```text
  block exit: 1
  stderr: ERROR: invalid skills/SKILL.md frontmatter: line 2: unsupported scalar "'/Users/example/private-notes'"
  absolute path leaked: True
  ```

  探測命令 exit 0，表示成功重現缺陷；這不是完整安裝器整合測試。建議避免直接輸出可能包含輸入內容的例外，改用安全的錯誤分類與行號，並新增對應負向測試。此項屬第一層「規格未達」，不適用第二層重大三條件。

  規範檔位置：`/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/slice-m5.md:50`。

**其餘審查結果**

- 範圍符合：`git diff --numstat` exit 0，僅列出允許範圍內的 8 檔；允許清單見 `docs/acceptance/rag-harness-opt-plan.md:17`。
- 委派正文完整保留：Python 比對輸出 `delegation text unchanged: PASS`；常駐大小由 12827 降至 10439 bytes，減少 2388 bytes，命令 exit 0。按需讀取條件見 `skills/shared/ai-operations.md:40`。
- 前輪 `corpora` 建議已補齊：`skills/SKILL.md:32`、`skills/shared/ai-operations.md:28`。
- 新測試實際呼叫安裝器，並刪除副本中的子檔驗證失敗結果，未以 mock 取代主要驗收流程：`setup/rag-lib/tests/test_rag_skills_split.py:262`、`:275`、`:299`。既有安裝器測試僅新增斷言，未刪改既有內容，依據為本輪 diff。

**本輪驗證結果**

Python 與安裝器檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`RAG_HARNESS_OFFLINE=1`。

| 檢查 | 實測結果 |
|---|---|
| `bash setup/install.sh --check` | exit 0，`OK: check passed` |
| `python3 setup/rag-lib/tests/audit_hygiene.py --root .` | exit 0，99 files checked |
| `bash -n setup/install.sh setup/tests/test_install.sh` | exit 0 |
| 基準至受審版本 `git diff --check` | exit 0，無輸出 |
| 新 Python 測試檔 `ast.parse` | exit 0 |
| 紅燈 commit 至受審版的測試檔及測試清單比對 | exit 0，無差異 |
| UTF-8／權限例外的記憶體內定向探測 | 診斷單行、無根目錄絕對路徑；探測 exit 0 |
| `git status --porcelain` | 審查前後均無輸出 |

另以唯讀解析核對既存證據，解析命令 exit 0：

- `.scratch/ac-runs/3a5472a4/junit.xml`：1 test、1 failure、0 errors；失敗原因為常駐大小尚未下降。
- `.scratch/ac-runs/211eba4e/junit.xml`：225 tests、0 failures、0 errors、0 skipped。
- 安裝器紀錄顯示 20 組通過：上述審查資料目錄的 `logs/m5-r2-verify.log:28`。此為既存紀錄，並非本輪重跑。
- 交接的部分驗收界線符合授權：`/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:18`；但交接所稱所有錯誤分支均已遮罩，仍受本輪阻塞項推翻，見同目錄 `handoff-p5.md:17`。

**未驗證項目與原因**

- 未重跑 `test_rag_skills_split.py`、全套 `test_rag_*.py`、`test_install.sh`、`run_rag_all.sh`：會建立或刪除暫存檔，違反嚴格唯讀要求；寫入位置見 `setup/rag-lib/tests/test_rag_skills_split.py:123`、`:275`、`setup/tests/test_install.sh:16`。
- 未執行 `ac_trace.py --red`／`--run`：會寫入驗收產物。
- 未重驗核准鏈、即時遠端狀態或合併後 4.6。`RHO_S07_2` 與完整驗收由 p6 負責，依據為 `docs/acceptance/rag-harness-opt-plan.md:18`。

**試跑觀察**

系統 Git 啟動時嘗試建立 `/tmp/xcrun_db-*`，遭沙盒拒絕；後續改用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成唯讀檢查。未修改任何檔案，未執行 Git 寫入操作。

審查結論：需修正