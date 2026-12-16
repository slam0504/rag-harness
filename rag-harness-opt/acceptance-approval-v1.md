# 核准紀錄：rag-harness-opt v1

- 版本：v1
- 規格路徑：docs/acceptance/rag-harness-opt.md
- 規格 commit：05e07a6dccf4a34901143db23bc58bb326c432a3
- 規格雜湊：3ac77310574f7f65b7ddd4b80fa3ab5f26a2fada
- 核准日期：2026-12-16
- 使用者原話：「核准 v1 規格（commit 05e07a6）」
- 核准範圍：新增 13、修改 0、移除 0、未變 0；區段變動：開頭、案例展開檢查清單、人工例外申請、索取清單

## 接受的例外

| 案例 ID | 例外種類 | 剩餘風險 |
|---|---|---|

## 本版差異

- 摘要：新增 13、修改 0、移除 0、未變 0；區段變動：開頭、案例展開檢查清單、人工例外申請、索取清單

| 異動 | 項目 | 說明 | 來源 |
|---|---|---|---|
| 新增 | RHO_S01_1 | 同一 query 或 verify 請求內多筆來源引用相同 `(repo_path, commit, path)`（含預期雜湊與行號相同及不同之組合） | request.md AC-3、交接檔候選 #3 |
| 新增 | RHO_S01_2 | 快取項目超過容量上限、不同 `repo_path`、缺失 commit／blob，以及兩次獨立請求之間本機 `local_owner_doc` 檔案發生修改 | request.md AC-3、交接檔候選 #3 |
| 新增 | RHO_S02_1 | 建置索引後分別僅修改文件或內嵌條目 `status`（`draft` 轉 `approved`）、`sources`、`supersedes`／`superseded_by`、增刪檔案或更新解析切分規則版本，執行唯讀過期檢查 | request.md AC-1、交接檔候選 #1 |
| 新增 | RHO_S02_2 | 對缺少 `input_manifest_fingerprint` 的舊版 SQLite 索引及一般索引透過服務層與 `rag.py` CLI 選用檢查入口執行過期偵測 | request.md AC-1、交接檔候選 #1 |
| 新增 | RHO_S03_1 | 預設呼叫 `service.verify`（含未知 `doc_id`）與啟用引用資格輸出時，檢驗核准文件內含 `draft` 條目、文件與條目引用不同來源集合，以及 `SOURCE_UNAVAILABLE`／`SOURCE_HASH_MISMATCH`／`LINES_OUT_OF_RANGE` 三種來源異常 | request.md AC-2、交接檔候選 #2 |
| 新增 | RHO_S03_2 | 透過 `tw_adapter.py` CLI 執行 `builder` 與 `auditor`（預設模式對照選用嚴格引用資格模式）檢查含 `draft` 或 `SOURCE_UNAVAILABLE` 的引用 | request.md AC-2、交接檔候選 #2 |
| 新增 | RHO_S04_1 | 以多字繁體中文詞組查詢同時存在「完整詞組連續出現／同一表格列命中」與「單字分散於不同段落或不同列」的語料（跨 SQLite 與記憶體兩種後端） | request.md AC-6、交接檔候選 #6 |
| 新增 | RHO_S04_2 | 對包含超長 Markdown 表格、小表格、超長單一段落、`decision` fenced-entry 與程式碼 fenced block 的文件分別以預設與啟用表格分片選項執行切分與索引建置 | request.md AC-6、交接檔候選 #6 |
| 新增 | RHO_S05_1 | 對交錯重複來源（非相鄰命中共用同一來源陣列）、空結果（`NO_HITS`）、含 `warnings`、`draft`、`superseded` 與來源異常的查詢結果執行精簡化與展開還原 | request.md AC-4、交接檔候選 #4 |
| 新增 | RHO_S06_1 | 依 `(project, doc_id / chunk_id / entry_id)` 執行精確查詢（含跨專案同 ID 隔離與未知 ID），並執行 `preview` 摘要後分別在索引未變與索引重建指紋改變兩種狀態下執行 `expand` | request.md AC-5、交接檔候選 #5 |
| 新增 | RHO_S06_2 | 透過 `rag.py` CLI 與唯讀 stdio MCP（`rag_query`、`rag_verify`）呼叫預設查詢與選用參數（精簡格式、精確 ID、`preview`／`expand`、唯讀過期／引用資格），並傳入未知欄位或錯誤型別參數 | request.md AC-5、交接檔候選 #5 |
| 新增 | RHO_S07_1 | 檢查 `skills/SKILL.md` 與 `skills/shared/ai-operations.md` 拆分委派細則至 `skills/shared/` 按需子檔後之位元組數、相對路徑引用、按需 `verify` 範圍說明與 `setup/install.sh --check` 結果 | request.md AC-7、交接檔候選 #7 |
| 新增 | RHO_S07_2 | 檢驗 `setup/rag-lib/CONTRACTS.md` 與 `README.md` 可選擴充說明、全庫衛生稽核與合成語料重複索引／查詢／精簡還原／引用資格端到端流程 | request.md AC-8 |
| 區段新增 | 區段：開頭 | 不影響案例指紋 | v1 初版規格建立 |
| 區段新增 | 區段：案例展開檢查清單 | 不影響案例指紋 | v1 初版規格建立 |
| 區段新增 | 區段：人工例外申請 | 不影響案例指紋 | v1 初版規格建立 |
| 區段新增 | 區段：索取清單 | 不影響案例指紋 | v1 初版規格建立 |

## 指紋表

| 項目 | 指紋 | 狀態 | 核准於 |
|---|---|---|---|
| RHO_S01_1 | 9353229f64871477e6860b9756648b7eb6539c1cebdb6876e46d5891d97e84f7 | 有效 | v1 |
| RHO_S01_2 | 0a58336cd197693e9343e915f778a049e0cc767fcf58de31b12570457e8c6376 | 有效 | v1 |
| RHO_S02_1 | a607eacd60c2f02d36739079eaed47cdeef7ac5ebd96d5a0a854339d8d76bffc | 有效 | v1 |
| RHO_S02_2 | a2ff76894c6e0d227ca38c2300911ba6409ff65234330a788ffec544bff45c8d | 有效 | v1 |
| RHO_S03_1 | bf032f6911b184d6525bc738c119b412eee21d4b9bd2b559a1cd2c89423cd883 | 有效 | v1 |
| RHO_S03_2 | 7a4f2fc6304bfa807e51c50ab196af1757bf0660ee1dc644b05dbbc4996a304e | 有效 | v1 |
| RHO_S04_1 | 6ed1b341040b6d38aa4496c2f0351e3792f21604ff78deac40ea48d3720554c7 | 有效 | v1 |
| RHO_S04_2 | 03ae2a0ea32336ef11a903ec214bb504d3c8f77336be77a656315ff89c7b6621 | 有效 | v1 |
| RHO_S05_1 | 58fc885efff62afca83f3a1729a1d4170ae6edba28d65b932b19f340c08d9e51 | 有效 | v1 |
| RHO_S06_1 | 76828d6289b6fd25a62030a22d8a515318f8dcc793e45ae461ce4e5109da955e | 有效 | v1 |
| RHO_S06_2 | d42783b783dc9f5e3d858171ab2771edae3c7d2d0d69da06ac586ba1800488f8 | 有效 | v1 |
| RHO_S07_1 | 8ec04a9f676ed27953da017010e36feea34c9cc285cac7982648b82e11ed6de8 | 有效 | v1 |
| RHO_S07_2 | d4af01cf62e7df83fe6b9aab1edce958d13e80e1d9bcc94ee463587450ca2fc5 | 有效 | v1 |
| 區段：開頭 | 8eb07ad8e41f4752c0f14d9f535e345af0b34f2e56c52ffb8fa5988ba93b0627 | 有效 | v1 |
| 區段：案例展開檢查清單 | 7fa6d0c21d8e431fb3b628a18b7f05cb34b613d5f1980583863d34afe05b6b02 | 有效 | v1 |
| 區段：人工例外申請 | ee5a7cd22f00fc36baa7315e1f84824c87342c8698b20e1d7b9b4d66ae417014 | 有效 | v1 |
| 區段：索取清單 | 08d703314c0213e6ed881f4e041c9612ac8e16ceefea3f1a8309b5625e8c901a | 有效 | v1 |
