基準 SHA：a4142c6968c54a028e9377645e90ed08e349b935
受審 SHA：e92309b32908d1e6851d1e3444d92e72e156558a

本輪仍有 1 項規格未達，需修正。以下相對路徑均以受審工作目錄為基準。

**問題清單**

- **[阻塞] `--check` 的參數錯誤仍未符合單行 stderr 要求。** 本輪修改的未知選項分支於 `setup/install.sh:856` 輸出錯誤後，仍於 `setup/install.sh:857` 呼叫 `usage_error`；該函式會將多行 usage 寫入 stderr（`setup/install.sh:34`、`setup/install.sh:46`）。這違反 [slice-m5.md:50](/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/slice-m5.md:50) 的「所有錯誤 stderr 維持單行」要求。

  實測 `bash setup/install.sh --check /example/private-notes`，路徑成功遮罩，但得到：

  ```text
  exit：1
  stderr 行數：2
  ERROR: unknown --check option: <path>
  setup/install.sh: line 34: cannot create temp file for here document: Operation not permitted
  ```

  exit 1 是 heredoc 遭唯讀沙盒拒絕的環境結果，不據此推定一般環境也會失敗；多行 usage 則可由上述程式路徑直接確認。此行為雖非新增回歸，仍是本階段明定規格未達，屬第一層硬阻塞。

  建議讓 `--check` 參數錯誤直接輸出單行受控診斷並維持 exit 64，補測未知選項及 `--root` 缺值的 stderr 行數；現有缺值測試只檢查退出碼（`setup/tests/test_install.sh:550`）。

**其餘審查結果**

- 範圍符合：`git diff --numstat` exit 0，共 8 檔，均在 `docs/acceptance/rag-harness-opt-plan.md:17` 的允許範圍。
- 委派正文完整保留：Python 逐字比對輸出 `delegation text unchanged: PASS`；常駐兩檔由 12827 降至 10439 bytes，命令 exit 0。
- 前輪 YAML 路徑外洩已修正：擷取原始解析區塊，以記憶體輸入重現單引號路徑案例，區塊 exit 1，僅輸出單行固定診斷，未回顯路徑；探測命令 exit 0。修正位置為 `setup/install.sh:969`，新增負向斷言見 `setup/tests/test_install.sh:479`。
- 新測試實際呼叫安裝器，並刪除副本中的委派子檔驗證拒絕結果，未以 mock 取代主要驗收流程（`setup/rag-lib/tests/test_rag_skills_split.py:262`、`:275`、`:299`）。既有安裝器測試僅新增內容，依本輪 diff 確認。

**驗證結果**

Python 與安裝器檢查均設定 `PYTHONDONTWRITEBYTECODE=1`、`RAG_HARNESS_OFFLINE=1`。

| 本輪實際執行 | 結果 |
|---|---|
| `bash setup/install.sh --check` | exit 0，`OK: check passed` |
| `python3 -B setup/rag-lib/tests/audit_hygiene.py --root .` | exit 0，99 files checked |
| `bash -n setup/install.sh setup/tests/test_install.sh` | exit 0 |
| 基準至受審版 `git diff --check` | exit 0，無輸出 |
| 新 Python 測試檔 `ast.parse` | exit 0 |
| 紅燈 commit 至受審版的測試檔、測試清單比對 | exit 0，無差異 |
| 紅燈 commit 祖先關係檢查 | exit 0 |
| `git status --porcelain` | 審查前後均無輸出 |

另以唯讀解析核對既存證據，解析命令 exit 0：

- `.scratch/ac-runs/3a5472a4/junit.xml`：1 test、1 failure、0 errors。
- `.scratch/ac-runs/d7f28ad5/junit.xml`：225 tests、0 failures、0 errors、0 skipped。
- 安裝器紀錄顯示 20 組通過，見 [m5-r3-verify.log:28](/Users/eason/.gemini/antigravity-cli/brain/eef17435-281c-4561-bbc6-32858beb2adf/scratch/teamwork-run-20261216/logs/m5-r3-verify.log:28)。這是既存紀錄，並非本輪重跑。
- 部分驗收界線符合授權，見 [workflow-override-4.6.md:18](/Users/eason/playground/rag-harness-records/rag-harness-opt/workflow-override-4.6.md:18)；但交接所稱錯誤皆為單行受控診斷仍不成立，見 [handoff-p5.md:17](/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p5.md:17)。

**未驗證項目與原因**

- 未重跑 `test_rag_skills_split.py`、全套 `test_rag_*.py`、`test_install.sh`、`run_rag_all.sh`：會建立或刪除暫存檔，違反嚴格唯讀要求；寫入位置見 `setup/rag-lib/tests/test_rag_skills_split.py:123`、`setup/tests/test_install.sh:16`。
- 未執行 `ac_trace.py --red`／`--run`：會寫入驗收產物。
- 未重驗核准鏈、遠端狀態、合併後 4.6 或 Python 3.9 執行相容性。`RHO_S07_2` 與完整驗收由 p6 負責，見 `docs/acceptance/rag-harness-opt-plan.md:18`。

**試跑觀察**

系統 Git 啟動時嘗試建立 `/tmp/xcrun_db-*`，遭沙盒拒絕；後續改用 `/Library/Developer/CommandLineTools/usr/bin/git` 完成唯讀檢查。另如上述，參數錯誤路徑的 heredoc 遭沙盒拒絕。未修改任何檔案，未執行 Git 寫入操作。

審查結論：需修正