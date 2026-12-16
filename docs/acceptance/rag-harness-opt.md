# 驗收規格：rag-harness 正確性、可靠性與 Token 成本優化（RHO）

- 主題：在不破壞既有凍結契約預設輸出與退出碼相容性的前提下，完成單次請求有界 Git 快照快取、輸入清單指紋與唯讀過期偵測、引用資格明確化、中文詞組排序與超長表格選用分片、可逆精簡查詢格式、精確識別碼查詢與兩階段預覽展開，以及通用 Skill 範本按需拆讀
- ID 前綴：RHO

## 案例展開檢查清單

| 項目 | 是否適用 | 對應情境或不適用原因 |
|---|---|---|
| 正常流程 | 適用 | RHO_S01_1、RHO_S04_1、RHO_S05_1、RHO_S06_1 |
| 輸入邊界值 | 適用 | RHO_S01_2（快取容量淘汰上限與跨請求邊界）、RHO_S04_2（超長表格分片門檻與 fenced 區塊邊界） |
| 無效輸入 | 適用 | RHO_S06_2（CLI 與唯讀 MCP 選用參數型別／未知鍵／版本不符錯誤拒絕） |
| 權限不足 | 適用 | RHO_S03_1、RHO_S03_2（草稿或來源未驗證項目之正式引用資格攔截，以及 MCP 唯讀邊界限制） |
| 外部相依失敗 | 適用 | RHO_S01_2（缺失 Git commit／blob 回報 SOURCE_UNAVAILABLE）、RHO_S02_2（舊版索引缺清單指紋唯讀降級回報） |
| 重複或併發操作 | 適用 | RHO_S01_1（單次請求內重複來源查詢重用）、RHO_S07_2（重複建置與查詢之位元組決定性） |
| 狀態轉換 | 適用 | RHO_S02_1（文件或條目由 draft 轉 approved 等輸入狀態變更之唯讀過期偵測）、RHO_S06_1（preview 後索引重建導致版本指紋漂移之攔截） |
| 真實入口路徑 | 適用 | RHO_S02_2（rag.py CLI）、RHO_S03_2（tw_adapter.py CLI）、RHO_S06_2（rag.py 與 stdio MCP 入口）、RHO_S07_1（setup/install.sh --check 入口） |

## 人工例外申請

無。

## 索取清單

無。

## RHO_S01 單次請求有界 Git 快照快取

```gherkin
Scenario: 單次請求內有界重用相同 Git commit 與路徑快照且不跨請求殘留
  Given 一組引用相同與不同 Git 儲存庫 commit 快照及本機來源檔的已索引語料
  When 執行單次或連續多次 query 與 verify 請求核對來源出處
  Then 單次請求內相同儲存庫、完整 commit SHA 與路徑的 Git 讀取得以有界重用，每筆來源仍各自比對預期 SHA-256 與行號範圍，且跨請求不殘留任何快取或本機可變檔案狀態
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S01_1 | 同一 query 或 verify 請求內多筆來源引用相同 `(repo_path, commit, path)`（含預期雜湊與行號相同及不同之組合） | 相同 `(repo_path, commit, path)` 於單次請求內不重複啟動相同 Git blob／commit 讀取子程序；每筆來源仍獨立完成預期 `sha256` 與 `lines` 核對（預期值不符者準確回報 `SOURCE_HASH_MISMATCH` 或 `LINES_OUT_OF_RANGE`），且輸出與未快取逐字一致 | 正常 | 新增 | unit | fake（建立暫存合成 Git 儲存庫與計數包裝驗證） |
| RHO_S01_2 | 快取項目超過容量上限、不同 `repo_path`、缺失 commit／blob，以及兩次獨立請求之間本機 `local_owner_doc` 檔案發生修改 | 快取維持在設定容量上限內執行決定性淘汰；不同儲存庫互不混用；缺失 commit 或路徑回報 `SOURCE_UNAVAILABLE`；第二次請求重新讀取本機檔案並立即反映修改後之雜湊狀態，無跨請求快取殘留 | 邊界 | 新增 | unit | fake（暫存合成多 Git 儲存庫與本機檔案變更模擬） |

## RHO_S02 完整輸入清單指紋與唯讀過期偵測

```gherkin
Scenario: 索引保留既有片段指紋並另存完整輸入清單指紋以供唯讀過期偵測
  Given 已由 Profile 與知識庫語料建置完成的索引資料庫（或缺少新欄位的舊版索引）
  When 唯讀檢查目前語料輸入清單與索引紀錄是否過期
  Then 既有片段文字 fingerprint 維持不變，新輸入清單指紋不含絕對路徑與時間戳，且能在不寫入或重建 DB 的前提下準確識別狀態／來源／取代／增刪檔／規則版本變更與舊版缺欄位狀態
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S02_1 | 建置索引後分別僅修改文件或內嵌條目 `status`（`draft` 轉 `approved`）、`sources`、`supersedes`／`superseded_by`、增刪檔案或更新解析切分規則版本，執行唯讀過期檢查 | 索引 `meta` 保留既有 `fingerprint` 語意不變，另存不含本機絕對路徑與時間戳之決定性 `input_manifest_fingerprint`；預設 `query`／`verify` 輸出與基線一致；無變更時回報未過期，上述任一變更皆回報 `stale=true` 與固定排序之原因 | 正常 | 新增 | unit | fake（暫存目錄與記憶體後端建置合成語料與變異比對） |
| RHO_S02_2 | 對缺少 `input_manifest_fingerprint` 的舊版 SQLite 索引及一般索引透過服務層與 `rag.py` CLI 選用檢查入口執行過期偵測 | 舊版索引明確回報缺少輸入清單指紋原因而不拋出未處理例外；檢查前後 SQLite 檔案 SHA-256 位元組完全不變（純唯讀、不觸發重建），CLI 退出碼與單行無絕對路徑錯誤格式符合契約 | 入口 | 新增 | integration | fake（於暫存目錄構造舊版 meta SQLite 資料庫並以子程序呼叫 CLI） |

## RHO_S03 引用資格明確化與條目級來源隔離

```gherkin
Scenario: 在維持預設驗證與轉接契約相容下明確表達文件與獨立條目之正式引用資格
  Given 包含已核准文件、草稿文件、內嵌草稿與已核准 fenced-entry（各自具獨立來源集合）及不同來源驗證狀態的索引
  When 執行預設或啟用引用資格輸出的 verify 與 tw_adapter 角色檢查
  Then 預設輸出與退出碼維持既有相容性；引用資格判定明確區分存在、核准、生效、來源驗證與 citable，且文件核准不使草稿條目或來源異常項目獲得正式引用資格
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S03_1 | 預設呼叫 `service.verify`（含未知 `doc_id`）與啟用引用資格輸出時，檢驗核准文件內含 `draft` 條目、文件與條目引用不同來源集合，以及 `SOURCE_UNAVAILABLE`／`SOURCE_HASH_MISMATCH`／`LINES_OUT_OF_RANGE` 三種來源異常 | 預設 `service.verify` 輸出鍵集合（含未知 `doc_id` 回傳 `ok=true, documents=[]`）與修改前基線一致；啟用引用資格時明確回報 `exists`、`approved`、`effective`、`source_verified`、`citable` 與固定排序原因；`draft`、非生效或任一來源為上述三種異常者一律 `citable=false`，且條目各自驗證其完整來源集合 | 權限 | 新增 | unit | fake（合成雙層狀態與獨立來源集合語料驗證） |
| RHO_S03_2 | 透過 `tw_adapter.py` CLI 執行 `builder` 與 `auditor`（預設模式對照選用嚴格引用資格模式）檢查含 `draft` 或 `SOURCE_UNAVAILABLE` 的引用 | 預設模式維持既有 `{"role", "ok", "payload"}` 相容行為與退出碼；開啟選用嚴格引用資格模式時，`draft`、內嵌未核准或 `SOURCE_UNAVAILABLE` 引用皆被攔截並回傳 `ok=false` 與退出碼 `1`，stderr 無絕對路徑外洩 | 入口 | 新增 | integration | fake（以子程序執行 `tw_adapter.py` 五角色與嚴格旗標測試） |

## RHO_S04 中文詞組／同列相關性排序與超長表格選用分片

```gherkin
Scenario: 提升完整中文詞組與同列命中排序優先序並支援超長表格保表頭選用分片
  Given 含有完整中文詞組命中、同表格列命中、跨段分散單字命中，以及超長 Markdown 表格與 fenced 區塊的語料
  When 執行檢索排序與預設／選用表格分片切塊
  Then 保留既有 CJK 單字 AND 召回集合並優先排序完整詞組與同列命中；超長表格僅於明確啟用分片時保留表頭切分，且絕不拆斷 decision 等 fenced-entry 與程式碼區塊
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S04_1 | 以多字繁體中文詞組查詢同時存在「完整詞組連續出現／同一表格列命中」與「單字分散於不同段落或不同列」的語料（跨 SQLite 與記憶體兩種後端） | 召回集合保留既有 CJK 單字 AND 命中不漏失；完整詞組連續命中與同列命中排序穩定優先於分散單字命中；兩種儲存後端經 `retriever` 輸出排序一致且完全決定性 | 正常 | 新增 | unit | fake（建立含詞組連續、同列與跨段分散對照語料） |
| RHO_S04_2 | 對包含超長 Markdown 表格、小表格、超長單一段落、`decision` fenced-entry 與程式碼 fenced block 的文件分別以預設與啟用表格分片選項執行切分與索引建置 | 預設切分維持超長 fenced block 與單一段落不切分（既有語料 `chunk_id` 與 `fingerprint` 不變）；明確啟用超長表格分片時，超過門檻之表格每片皆保留表頭與分隔列，位於 `fenced_entry_langs` 或程式碼 fenced block 內之內容絕不切斷，且規則版本反映於 `input_manifest_fingerprint` | 邊界 | 新增 | unit | fake（合成超長表格與各類 fenced block 文件切分驗證） |

## RHO_S05 可逆精簡查詢格式

```gherkin
Scenario: 選用精簡查詢格式跨命中合併相同來源陣列並可逐位元組無損還原
  Given 查詢結果包含多筆交錯引用相同與不同來源陣列、空結果、草稿、取代與來源驗證警告的命中清單
  When 以選用精簡格式輸出並執行反向展開還原
  Then 預設查詢維持 CONTRACTS.md 固定格式；精簡格式以頂層首次出現順序來源表合併相同且順序一致的 sources 陣列、保持命中順序不變，且展開後與預設 canonical_json 逐位元組完全相等
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S05_1 | 對交錯重複來源（非相鄰命中共用同一來源陣列）、空結果（`NO_HITS`）、含 `warnings`、`draft`、`superseded` 與來源異常的查詢結果執行精簡化與展開還原 | 預設查詢輸出與修改前基線逐位元組相同；精簡格式不改變 `hits` 順序、成功去重跨命中相同且順序一致的 `sources` 陣列使重複來源案例序列化位元組數下降，且展開還原後經 `canonical_json` 序列化與預設輸出逐位元組 100% 相等 | 正常 | 新增 | unit | fake（構造多組交錯來源、空結果與警告查詢結構逐位元組核對） |

## RHO_S06 精確識別碼查詢、兩階段預覽展開與 CLI／MCP 選用參數

```gherkin
Scenario: 支援依專案與識別碼精確讀取、不可引用之預覽摘要與核對索引指紋之原文展開
  Given 已建置多專案文件與內嵌條目的唯讀索引資料庫
  When 透過服務層、rag.py CLI 與唯讀 stdio MCP 執行精確 ID 查詢、preview 探索摘要、expand 原文展開與非法參數呼叫
  Then 精確 ID 直接命中目標且跨專案隔離；preview 標記 citable=false 並保留全部警告與索引指紋；expand 於指紋不符時拒絕或告警；MCP 維持兩工具唯讀契約且非法輸入依契約錯誤碼拒絕
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S06_1 | 依 `(project, doc_id / chunk_id / entry_id)` 執行精確查詢（含跨專案同 ID 隔離與未知 ID），並執行 `preview` 摘要後分別在索引未變與索引重建指紋改變兩種狀態下執行 `expand` | 三種識別碼皆無須依賴全文切詞即可精確取回目標且跨專案不混淆；`preview` 強制標記 `citable=false` 並完整保留頂層與命中警告、狀態、取代關係與索引指紋；索引未變時 `expand` 正確取回原文，索引重建導致指紋漂移時明確攔截回報版本不符 | 正常 | 新增 | unit | fake（合成雙專案索引與重建前後指紋漂移模擬） |
| RHO_S06_2 | 透過 `rag.py` CLI 與唯讀 stdio MCP（`rag_query`、`rag_verify`）呼叫預設查詢與選用參數（精簡格式、精確 ID、`preview`／`expand`、唯讀過期／引用資格），並傳入未知欄位或錯誤型別參數 | MCP `tools/list` 維持精確為 `["rag_query", "rag_verify"]`、全部呼叫 `read_only=True` 且無禁用寫入字串；預設呼叫與修改前基線逐位元組相等；非法參數於 CLI 回傳退出碼 `64`（單行無絕對路徑 stderr）、於 MCP 回傳 `-32602` 或 `isError=true` 無路徑外洩 | 錯誤 | 新增 | integration | fake（子程序呼叫 `rag.py` 與記憶體 stdio JSON-RPC 呼叫 `ReadOnlyMcpServer`） |

## RHO_S07 Skill 範本按需拆讀與全庫契約總驗收

```gherkin
Scenario: 降低通用 Skill 範本常駐固定成本並通過安裝檢核、衛生稽核與決定性總驗收
  Given 重構後的 skills 三層範本與更新可選擴充附錄後的契約與說明文件
  When 執行安裝器結構檢核、全庫衛生稽核與端到端決定性驗收測試
  Then 常駐入口檔總位元組數低於拆分前基線、按需委派子檔引用有效且明定按需驗證範圍，6 個必備檔齊全並通過安裝檢核、衛生稽核與重複建置決定性驗證
```

| 案例 ID | 描述 | 預期結果 | 類型 | 行為狀態 | 自動化手段 | 資料計畫 |
|---|---|---|---|---|---|---|
| RHO_S07_1 | 檢查 `skills/SKILL.md` 與 `skills/shared/ai-operations.md` 拆分委派細則至 `skills/shared/` 按需子檔後之位元組數、相對路徑引用、按需 `verify` 範圍說明與 `setup/install.sh --check` 結果 | `skills/` 6 個必備檔齊全非空、`SKILL.md` frontmatter 合法；`SKILL.md` 與 `shared/ai-operations.md` 合計位元組數低於拆分前基線，按需子檔存在且路徑有效，明定按需 `verify` 範圍不強制每次查詢無條件全庫驗證，且 `setup/install.sh --check` 退出碼為 `0` | 入口 | 新增 | integration | fake（讀取 repo 內 `skills/` 檔案並以子程序執行 `setup/install.sh --check`） |
| RHO_S07_2 | 檢驗 `setup/rag-lib/CONTRACTS.md` 與 `README.md` 可選擴充說明、全庫衛生稽核與合成語料重複索引／查詢／精簡還原／引用資格端到端流程 | 全庫通過 `audit_hygiene.py`（`0` 違規）；重複兩次建置索引與執行預設查詢、精簡查詢還原、唯讀過期檢查與引用資格核對之輸出位元組 100% 決定性一致 | 正常 | 新增 | integration | fake（於暫存目錄執行雙次獨立索引建置、查詢還原與全庫衛生稽核） |
