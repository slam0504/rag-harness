# Generic RAG × teamwork-workflow 整合契約

> [!IMPORTANT]
> 本整合契約與轉接腳本（`setup/rag-lib/teamwork/tw_adapter.py`）完全定義於 `rag-harness` 專案側，**不修改、亦不依賴外部 `teamwork-workflow` skill 目錄**。工作流只需透過標準 CLI 子命令呼叫本轉接層並讀取 stdout JSON／exit code 即可完成串接。

---

## 1. 共同輸出契約與錯誤碼

所有子命令皆由 `setup/rag-lib/teamwork/tw_adapter.py` 提供（純 Python 3.9+ stdlib），stdout 一律輸出經 `canonical_json()` 格式化的單一 JSON 物件：

```json
{
  "role": "<explorer|planner|builder|auditor|sentinel>",
  "ok": true,
  "payload": {}
}
```

### 退出碼（Exit Codes）與 stderr 規範

| Exit Code | 意義 | 觸發情境 |
|---|---|---|
| `0` | 執行成功 | `explorer`／`planner` 查詢完成；`builder`／`auditor` 全數引用通過核對；`sentinel` 草稿無違規 |
| `1` | 驗證／預檢／審查／寫回失敗（`ok: false`） | `builder` 缺漏或引用已取代／竄改文件；`auditor` 報告含不存在、已取代或竄改引用；`sentinel` 偵測 `W001`–`W008` 違規 |
| `2` | 資源不可用 | 索引 DB 不存在／非本引擎格式（`INDEX_UNAVAILABLE`）、報告檔或草稿檔無法讀取（`SOURCE_UNAVAILABLE`） |
| `3` | 資料解析失敗 | 報告或語料非合法 UTF-8（`CORPUS_PARSE_ERROR`）或 Profile 違規（`PROFILE_VIOLATION`） |
| `4` | 設定錯誤 | Profile 不存在或格式不合法（`PROFILE_UNKNOWN`／`PROFILE_INVALID`） |
| `64` | CLI 用法錯誤 | 缺少必要參數或未知子命令（`USAGE_ERROR`） |

所有異常皆以單行 `<CODE>: <訊息>` 寫入 stderr，且經路徑遮罩處理，不外洩本機絕對路徑。

---

## 2. 五個角色節點契約

### 2.1 Explorer（探索檢索）

- **職責**：在規劃前探索知識庫既有條目與出處驗證狀態，僅回傳預設活躍項目（`include_inactive=false`）。
- **輸入**：
  ```text
  python3 setup/rag-lib/teamwork/tw_adapter.py explorer \
    --db DB --text TEXT [--project P] [--limit N] [--docs-path D] [--repo-path R]
  ```
- **輸出（`ok: true`, exit `0`）**：
  - `payload.query`：正規化查詢條件（`text`, `filters`, `limit`）。
  - `payload.result`：`"HITS"` 或 `"NO_HITS"`。
  - `payload.index`：`{fingerprint, schema_version, projects}`。
  - `payload.hits`：命中清單，每筆包含 `rank`、`score`、`project`、`doc_id`、`chunk_id`、`title`、`path`、`document_type`、`status`、`presentation`、`snippet`、`sources`、`supersedes`、`superseded_by`、`verification_state`。
  - `payload.warnings`：來源驗證告警清單（無可用來源時記於 `warnings`，不影響 exit `0`）。
- **失敗行為**：DB 缺失或損毀時於 stderr 輸出 `INDEX_UNAVAILABLE: ...` 並 exit `2`；參數錯誤 exit `64`。
- **呼叫範例**：
  ```bash
  python3 setup/rag-lib/teamwork/tw_adapter.py explorer \
    --db .scratch/generic-rag/tw-smoke/index.sqlite \
    --text "FTS5 離線檢索" \
    --limit 5 \
    --docs-path .scratch/generic-rag/tw-smoke/docs
  ```

### 2.2 Planner（規範篩選）

- **職責**：查詢時開啟 `include_inactive=true`，嚴格區分「可作為設計約束的生效核准項目」與「應排除項目」，避免把草稿、已取代或來源驗證失敗的內容納入計畫。
- **輸入**：
  ```text
  python3 setup/rag-lib/teamwork/tw_adapter.py planner \
    --db DB --text TEXT [--project P] [--limit N] [--docs-path D] [--repo-path R]
  ```
- **篩選規則**：
  - 進入 `payload.constraints`：必須同時滿足 `status == profile.approved_status`、`presentation == "active"` 且 `verification_state` 為 `"verified"` 或 `"not-applicable"`。
  - 其餘全部進入 `payload.excluded`，並附加 `reason` 欄位：
    - `"superseded"`：`presentation == "superseded"`、`status == "superseded"` 或 `superseded_by` 非空。
    - `"not_approved"`：非該 project 的 `approved_status` 或 `presentation != "active"`（例如 `draft`、`deprecated`、`historical`）。
    - `"verification_failed"`：狀態為核准生效，但 `verification_state` 非 `"verified"`／`"not-applicable"`（如 `SOURCE_UNAVAILABLE`、`SOURCE_HASH_MISMATCH`、`LINES_OUT_OF_RANGE`）。
- **輸出（`ok: true`, exit `0`）**：
  - `payload.constraints`：通過篩選之命中清單。
  - `payload.excluded`：被排除項目清單（含原命中欄位與 `reason`）。
  - `payload.index`／`payload.query`／`payload.warnings`。
- **失敗行為**：DB 缺失或不可讀時 exit `2`；查詢無命中時仍回傳空陣列與 exit `0`。
- **呼叫範例**：
  ```bash
  python3 setup/rag-lib/teamwork/tw_adapter.py planner \
    --db .scratch/generic-rag/tw-smoke/index.sqlite \
    --text "檢索" \
    --docs-path .scratch/generic-rag/tw-smoke/docs
  ```

### 2.3 Builder（開工前預檢）

- **職責**：實作前對計畫或任務書預計引用的每一個 `doc_id` 進行預檢，防止依據過時或來源遭竄改的文件施工。
- **輸入**：
  ```text
  python3 setup/rag-lib/teamwork/tw_adapter.py builder \
    --db DB --doc-id ID [--doc-id ID ...] [--project P] [--docs-path D] [--repo-path R]
  ```
- **檢查條件**（呼叫 `service.verify(...)` 並查核索引 `supersede_index` 與 `profiles_meta`）：
  1. `doc_id` 必須存在於索引中（否則失敗碼 `DOC_NOT_FOUND`）。
  2. 不得已被取代或處於停用狀態：`superseded_by` 非空或 `status == "superseded"` 記為 `DOC_SUPERSEDED`；`status` 屬於 `inactive_statuses` 記為 `DOC_INACTIVE`。
  3. `verification_state` 不得為 `SOURCE_HASH_MISMATCH` 或 `LINES_OUT_OF_RANGE`。
- **輸出與失敗行為**：
  - 全數通過：`ok: true`、`payload.checked` 列出各筆檢查結果、`payload.failures: []`，**exit `0`**。
  - 任一失敗：`ok: false`、`payload.failures` 列出 `{doc_id, project, code, reason, detail, ...}`，輸出完整 JSON 至 stdout 後 **exit `1`**。
- **呼叫範例**：
  ```bash
  python3 setup/rag-lib/teamwork/tw_adapter.py builder \
    --db .scratch/generic-rag/tw-smoke/index.sqlite \
    --doc-id ACME-010 \
    --docs-path .scratch/generic-rag/tw-smoke/docs
  ```

### 2.4 Auditor（審查報告出處核對）

- **職責**：讀取審查報告檔案，自動抽出報告內的 `doc_id` 引用並逐一核對存在性、取代狀態與來源雜湊，防止審查報告引用不存在、已取代或來源遭竄改之文件。
- **輸入**：
  ```text
  python3 setup/rag-lib/teamwork/tw_adapter.py auditor \
    --db DB --report FILE [--project P] [--docs-path D] [--repo-path R]
  ```
- **引用抽取規則**：
  1. 顯式標記：`[doc:ID]` 與 `doc_id: ID`／`doc_id=ID`。
  2. 索引已知 `doc_id`：比對索引內所有（或指定 `--project`）`doc_id` 的完整詞界匹配（涵蓋如 `starter-001`、`arch-decisions` 等小寫連字號識別碼）。
  3. 標準大寫編號樣式：如 `ACME-001`、`BETA-001`、`BETA-OPS-01`（排除標準雜湊／編碼縮寫與僅屬條目 ID 的已知 `fenced-entry` 識別碼）。
- **輸出與失敗行為**：
  - 全數引用通過 `service.verify(...)` 與取代狀態檢查：`ok: true`、`payload.citations`、`payload.checked`、`payload.failures: []`，**exit `0`**。
  - 任一引用找不到（`DOC_NOT_FOUND`）、已被取代／停用（`DOC_SUPERSEDED`／`DOC_INACTIVE`）或來源竄改／行號越界（`SOURCE_HASH_MISMATCH`／`LINES_OUT_OF_RANGE`）：`ok: false`、`payload.failures` 列出原因，輸出 JSON 至 stdout 後 **exit `1`**。
  - 報告檔不存在或無法讀取時於 stderr 輸出 `SOURCE_UNAVAILABLE: ...` 並 exit `2`。
- **呼叫範例**：
  ```bash
  python3 setup/rag-lib/teamwork/tw_adapter.py auditor \
    --db .scratch/generic-rag/tw-smoke/index.sqlite \
    --report .scratch/generic-rag/tw-smoke/reports/audit_ok.md \
    --docs-path .scratch/generic-rag/tw-smoke/docs
  ```

### 2.5 Sentinel（草稿回寫守門）

- **職責**：結案或建議回寫知識庫前，呼叫 `ragcore.writeback.check_draft(...)` 檢查草稿是否嚴格遵守 `W001`–`W008`（必須為 `status: draft`、不得含審核簽核欄位、不得撞庫既有非草稿 ID、必須位於隔離 `staging_dir` 且在 `knowledge_roots` 之外、不得命中 `deny_patterns`、不得有重複鍵）。
- **輸入**：
  ```text
  python3 setup/rag-lib/teamwork/tw_adapter.py sentinel \
    --profile P --file FILE [--staging-dir D] [--corpus-root R] [--repo-root R]
  ```
- **輸出與失敗行為**：
  - 無違規：`ok: true`、`payload.profile`、`payload.violations: []`、`payload.violation_codes: []`，**exit `0`**。
  - 有任一違規：`ok: false`、`payload.violations` 列出 `{"code": "W00x", "message": "..."}`、`payload.violation_codes` 列出排序後的違規碼，輸出 JSON 至 stdout 後 **exit `1`**。
  - Profile 無效 exit `4`；草稿檔不存在且未先觸發路徑違規時 exit `2`。
- **呼叫範例**：
  ```bash
  python3 setup/rag-lib/teamwork/tw_adapter.py sentinel \
    --profile setup/rag-lib/fixtures/profiles/acme-notes.profile.json \
    --file .scratch/generic-rag/tw-smoke/staging/ACME-099.md \
    --staging-dir .scratch/generic-rag/tw-smoke/staging \
    --corpus-root .scratch/generic-rag/tw-smoke/corpus
  ```

---

## 3. 遠端 RAG Server 預留契約

本轉接層與 `ragcore.service` 皆透過凍結的介面邊界操作索引與檢索，未來若將本機 SQLite FTS5 索引遷移至遠端 RAG Server（例如共享企業知識服務），可依以下兩條邊界對接而不必改動 `teamwork-workflow` 角色流程：

### 3.1 `StorageBackend` 遠端代理替換點（程式庫邊界）

依 `CONTRACTS.md §4`，`ragcore.service.query(...)` 與 `ragcore.service.verify(...)` 均支援傳入自訂 `backend: StorageBackend`。遠端實作只需繼承 `StorageBackend` 並實作以下五個抽象方法與屬性：

| 成員 | 遠端對應語意 | 決定性要求 |
|---|---|---|
| `supports_vectors: bool` | 宣告遠端後端是否支援向量混合檢索 | 與遠端能力一致 |
| `rebuild(chunks, docs, meta, vectors=None)` | 遠端索引重建／推送（唯讀查詢端可拒絕並拋出 `RagError`） | 保持 `(project, doc_id, ord)` 排序與 `fingerprint` 語意 |
| `search(tokens, filters, limit, query_vector=None) -> list[RawHit]` | 將已切詞 `tokens`、`filters`、`limit` 送往遠端檢索 | 回傳之 `RawHit` 必須依 `raw_hit_sort_key` 排序 |
| `get_document(project, doc_id) -> dict` | 向遠端取回單一文件完整元資料與 `sources` | 缺漏時回傳 `None` 或依契約拋出 `INDEX_UNAVAILABLE` |
| `meta() -> dict` | 取得遠端索引 `fingerprint`、`schema_version`、`projects`、`profiles_meta`、`supersede_index` | 供 `retriever` 與 `tw_adapter` 執行專案隔離與取代解析 |
| `close() -> None` | 釋放連線或連線池資源 | 冪等可重複呼叫 |

> [!NOTE]
> `tw_adapter.py` 的 `explorer`／`planner`／`builder` 角色邏輯（包含 `approved_status` 篩選、取代判定、`payload.constraints`／`payload.excluded`／`payload.failures` 組裝）皆建立在 `service.query`／`service.verify` 與 `meta()` 之上。至於 `auditor` 角色，出處驗證同樣經由 `service.verify` 與 `meta()` 執行，但其前置的已索引文件 ID（`docs`）與條目 ID（`chunk_meta`）列舉目前於本機直接查詢 SQLite；未來替換為遠端 `StorageBackend` 代理並接入遠端 RAG Server 時，除實作上表方法與 `meta()` 外，需一併提供文件／條目 ID 列舉介面，方能保持相同的 JSON 契約與 exit code 行為。

### 3.2 CLI 與 MCP 跨行程邊界

1. **CLI 邊界（`tw_adapter.py` / `rag.py`）**：
   - 當遠端索引位於獨立服務時，可在工作流環境以遠端 CLI 包裝器取代本機 `--db` 呼叫，只要維持相同的角色子命令參數、stdout `canonical_json({"role", "ok", "payload"})` 結構、單行無絕對路徑 stderr 與 `0 / 1 / 2 / 3 / 4 / 64` 退出碼，上層工作流無需調整。
2. **MCP 邊界（`rag_mcp.py` / `ragcore/mcp_server.py`）**：
   - MCP Server 目前暴露唯讀工具 `rag_query`（對應 `Explorer`／`Planner` 查詢來源）與 `rag_verify`（對應 `Builder`／`Auditor` 出處核對），兩者皆標記 `annotations.readOnlyHint = true` 並以 JSON-RPC 2.0 stdio NDJSON 傳輸。
   - 若遠端 RAG Server 直接以 MCP Server 形式提供服務，Agent 可透過 MCP `tools/call` 呼叫遠端 `rag_query`／`rag_verify`，再依本文件第 2 節之篩選與失敗規則進行角色決策。
3. **Sentinel 回寫隔離原則**：
   - 遠端 RAG Server 僅負責唯讀檢索與出處驗證；`Sentinel` 的草稿檢查（`writeback.check_draft`）與暫存寫入（`writeback.stage_draft`）**永遠在本機隔離暫存區執行**，不透過遠端查詢服務直接寫入正式知識庫。

---

## 4. 與 agent-context 的互補雙層定位

在 `workflow` 多 Agent 協作環境中，本轉接層（`rag-harness/setup/rag-lib`）可與本機記憶系統（`agent-context`）採「互補雙層、由 `workflow` 統一調度」方式並存，兩者職責邊界清晰且互不重疊：

### 4.1 雙層職責分工

| 系統層 | 負責範圍 | 主要唯讀介面 | 不負責範圍／回寫原則 |
|---|---|---|---|
| **`rag-harness/setup/rag-lib`**（本層） | 專案共享知識庫、正式決策文件（`decisions`）、整檔 SHA-256 來源出處核對，以及 `W001`–`W008` 草稿回寫護欄 | CLI：`tw_adapter.py <role>`；MCP：`rag_query`、`rag_verify` | 不負責本機個人記憶、跨專案脈絡與 `.remember/` 工作日誌；僅透過 `Sentinel` 執行隔離暫存檢查 |
| **`agent-context`**（互補層） | 本機個人／跨專案記憶（`auto-memory`、`approved-memory`、`review-memory`）、plans／specs 與 `.remember/` 工作日誌之嚴格唯讀檢索 | CLI：`agent-context workflow <role>`；MCP：`search_context`、`get_context` | `sentinel` 固定回傳 exit `64`，不支援草稿回寫；不負責團隊共享決策簽核與出處雜湊核對 |

### 4.2 `workflow` 統一調度與注入順序

- 由 `workflow` 的 `lib/wf-dispatch.sh` 統一解析與調度：當同時啟用 `WORKFLOW_RAG_DB` 與 `WORKFLOW_AC_ROOT` 時，調度器固定**先**注入 RAG 層指引（`Read-Only RAG Context Guidance:`），**再**注入本機記憶層指引（`Read-Only Local Memory Context Guidance:`）。
- 兩層在唯讀角色調度階段（`planner`／`auditor`／`reviewer`）均維持嚴格唯讀邊界，各自僅暴露允許的查詢與核對工具，禁止寫入索引或知識庫。

### 4.3 契約對齊與環境隔離

- **退出碼契約對齊**：`agent-context workflow <role>` 對齊本文件第 1 節定義之 `0`、`1`、`2`、`3`、`4`、`64` 退出碼契約與單行無絕對路徑 stderr 格式，使上層 `workflow` 調度器可共用單一異常判定邏輯。
- **獨立設定鍵**：`agent-context` 層使用獨立環境變數與 `roles.conf` 設定鍵（`WORKFLOW_AC_ROOT`／`ac_root`、`WORKFLOW_AC_PYTHON`／`ac_python`、`WORKFLOW_AC_CONFIG_DIR`／`ac_config_dir`、`WORKFLOW_AC_LOCAL_CONFIG`／`ac_local_config`），不與 `WORKFLOW_RAG_*` 混用。
- **Python 執行環境分離**：`tw_adapter.py` 維持零外部依賴、使用系統 `python3`（3.9+ stdlib）執行；`agent-context` 則透過 `WORKFLOW_AC_PYTHON`／`ac_python` 指定獨立 Python `>=3.13` 虛擬環境（venv）執行，兩者直譯器與相依套件完全隔離。

---

## 5. 與 workflow 透過 `--with-rag` / `--rag-db` 串接

上游多 Agent 工作流（`https://github.com/slam0504/workflow`）已內建 RAG 轉接層調度能力，依下列步驟即可與本專案的 `tw_adapter.py` 串接：

1. **建立本機 SQLite FTS5 索引**：
   使用對應專案 Profile（例如 `setup/rag-lib/profiles/starter.profile.json`）建立唯讀查詢所需的索引資料庫：
   ```bash
   python3 setup/rag-lib/rag.py index \
     --db .scratch/generic-rag/index.sqlite \
     --corpus setup/rag-lib/profiles/starter.profile.json:.
   ```
2. **啟動 `workflow` 並啟用 `--with-rag` 與 `--rag-db`**：
   於呼叫 `workflow` 時傳入 `--with-rag` 旗標與 `--rag-db` 索引路徑（或於 `roles.conf`／環境變數設定對應的 `WORKFLOW_RAG_DB`）：
   ```bash
   workflow --with-rag --rag-db .scratch/generic-rag/index.sqlite ...
   ```
   調度器會在各角色節點自動呼叫 `setup/rag-lib/teamwork/tw_adapter.py` 的五個子命令（`explorer`、`planner`、`builder`、`auditor`、`sentinel`），並依第 1 節的 `canonical_json` stdout 結構與退出碼（`0` / `1` / `2` / `3` / `4` / `64`）判定放行或阻斷。
3. **跨環境煙霧驗證（選用）**：
   執行 `bash setup/rag-lib/teamwork/tw_smoke_test.sh` 可於 repo 內 `.scratch/` 完成五角色與負向測試；預設不碰觸任何外部目錄，僅當明確設定 `TW_SKILL_DIR` 環境變數且目錄存在時，才額外執行唯讀 SHA-256 雜湊不變檢查。
