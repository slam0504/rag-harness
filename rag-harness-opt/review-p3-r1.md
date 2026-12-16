本輪需修正：兩項核心行為未達驗收規格，另有一項差異格式檢查失敗。全程未修改檔案，未執行 Git 寫入。

基準 SHA：dc200370f59d3c08a0074d14ed0c6454f57cf461
受審 SHA：5a21c558487a04d465d43bf27fe508bbda74bf5d

**問題清單**

1. **[阻塞] 高詞頻可蓋過完整詞組加權，造成兩後端排序不同。**  
   `setup/rag-lib/ragcore/storage_memory.py:211` 累加未設上限的詞頻，再於 `:224` 加上固定相關性分數。純記憶體實測：查詢「離線索引重建」，一份文件只含完整詞組，另一份將每個查詢字各重複 40 次、分置不同段落；兩份皆未超過預設切塊上限。經真實 `retriever.retrieve` 輸出：
   
   ```text
   InMemoryBackend: scatter 240.0 → exact 187.0
   SqliteFtsStorage: exact 181.00000982214155 → scatter 0.000012554659861972975
   ```
   
   違反 `docs/acceptance/rag-harness-opt.md:80` 的完整詞組優先及兩後端排序一致要求，屬第一層硬阻塞。現有測試僅重複四輪（`setup/rag-lib/tests/test_rag_cjk.py:101`），未涵蓋此邊界。應修正排序方式並補上高詞頻反例。

2. **[阻塞] 表格前後未留空白行時，啟用分片仍不切分。**  
   `setup/rag-lib/ragcore/chunking.py:214` 以空白行建立整個段落，`:324` 再將整段交給表格解析；解析器要求每一行均為表格列（`:128`），所以相鄰的一般文字會使整張表格被忽略。
   
   以相同八列、每列可放入預算的表格，設定 `max_chars=120, split_tables=True`，實測：
   
   ```text
   獨立表格：四片，長度 [103, 103, 103, 103]
   表格前接 "Intro\n"：一片，長度 [349]
   表格後接 "\nAfter"：一片，長度 [349]
   ```
   
   違反 `docs/acceptance/rag-harness-opt.md:81` 的超長表格選用分片要求，屬第一層硬阻塞。應辨識段落內的表格邊界，保留相鄰文字，並補測前後沒有空白行的案例。

3. **[阻塞] 差異格式檢查失敗。**  
   `git diff --check` 對本輪兩端版本獨立執行，exit **2**，輸出：
   
   ```text
   docs/acceptance/rag-harness-opt.tests.md:13: new blank line at EOF.
   ```
   
   依本輪「驗證失敗一律需修正」規則列入；移除新增的檔尾空白行後重驗即可。

4. **[建議] 後續測試產物改存工作目錄內。**  
   `/Users/eason/playground/rag-harness-records/rag-harness-opt/handoff-p3.md:22` 與同目錄 `acceptance-run-p3.md:11` 使用 `/tmp` 作為 `RAG_SCRATCH`，與本次提供的暫存目錄規則不符。後續應改用專案 `.scratch/`；既有歷史紀錄應保留原貌。

**驗證結果**

- 範圍核對：差異共 9 檔，均符合 `docs/acceptance/rag-harness-opt-plan.md:15` 的允許清單。`git status --porcelain=v1` 無輸出、`git diff --exit-code HEAD` exit **0**；基準祖先檢查 exit **0**。
- 上述排序、表格反例皆使用 `python3 -B -c`，只操作記憶體；SQLite 使用 `:memory:`，未 mock 核心路徑。診斷命令 exit **0**，實際輸出如上。
- 衛生稽核：`PYTHONDONTWRITEBYTECODE=1 python3 -B setup/rag-lib/tests/audit_hygiene.py --root .` exit **0**，輸出 `94 files checked`。
- 核准鏈：`ac_trace.py --verify-chain /Users/eason/playground/rag-harness-records/rag-harness-opt/acceptance-approval-v1.md` exit **0**，v1 通過。
- 8 個變更 Python 檔案以 `ast.parse` 檢查，exit **0**。
- 純記憶體基準建置確認：`corpus-acme` 為 **27 chunks**，fingerprint 為 `618e28f152ba794d2aba60bdeadbeabfa2f121e752e6d29ca78b842f8d827c28`；ASCII／單一 CJK 字加權為 **0.0**；351 字元的 fenced 表格保持完整。檢查命令皆 exit **0**。
- 讀取保存的 JUnit：`.scratch/ac-runs/8f10e685/junit.xml:3` 記錄 **2 tests、2 failures**；`.scratch/ac-runs/fcc21bf2/junit.xml:3` 記錄 **221 tests、0 failures、0 errors、0 skipped**。這是既有結果，並非本輪重跑。
- 紅燈 commit 至受審版本的測試差異，確實僅擴充 fixture 的 `notes` 一行，沒有放寬斷言（`setup/rag-lib/tests/test_rag_cjk.py:141`）。

**未驗證項目與原因**

- 未重跑完整 unittest、`run_rag_all.sh`、`tw_smoke_test.sh`、`ac_trace.py --run／--red`：會建立、修改或刪除測試產物，不符合嚴格唯讀限制。新增測試的寫入與清理位於 `setup/rag-lib/tests/test_rag_cjk.py:180`；smoke 的清理與建目錄位於 `setup/rag-lib/teamwork/tw_smoke_test.sh:14`。
- 未驗證外部技能目錄雜湊；交接亦明示未設定 `TW_SKILL_DIR` 而跳過（`handoff-p3.md:7`）。
- 未執行後續階段案例與合併後整合驗證；其延期安排見 `docs/acceptance/rag-harness-opt-plan.md:7`。

**試跑觀察**

Shell heredoc 因唯讀環境無法建立暫存檔而失敗（exit **1**），已改用不建立檔案的 `python3 -B -c` 完成查證。Git 另有無法建立 `/tmp/xcrun_db-*` 快取的診斷訊息；已取得的差異及退出碼如實列於上文，未提升權限或放寬唯讀限制。

審查結論：需修正