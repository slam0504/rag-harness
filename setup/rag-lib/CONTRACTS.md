# `rag-harness` 通用 RAG 引擎介面契約與共用規範

本文件為 `setup/rag-lib`（通用核心引擎 `ragcore` 與專案 Profile 層）之凍結契約，對應實作模組 `ragcore/contracts.py`（`SCHEMA_VERSION = 1`），並透過 `teamwork/tw_adapter.py` 與 `teamwork/INTEGRATION.md` 支援外部多 Agent 工作流整合。後續里程碑只能依賴、不得破壞既有介面簽名與資料結構。

---

## 1. 目錄與命名

```text
setup/rag-lib/
  ragcore/        __init__ contracts profile chunking corpus tokenize embedding
                  storage_sqlite storage_memory indexer retriever provenance
                  service cli mcp_server writeback compact
                  minischema sourceverify yamlsubset
  profiles/       starter.profile.json
  profile.schema.json   CONTRACTS.md   README.md
  rag.py (CLI 入口)  rag_mcp.py (MCP 入口)  rag_draft.py (草稿入口)
  teamwork/       tw_adapter.py  INTEGRATION.md  tw_smoke_test.sh
  fixtures/       profiles/  corpus-acme/  provenance/  drafts/
  tests/          test_rag_*.py  _rag_testutil.py  audit_hygiene.py  run_rag_all.sh
```

---

## 2. Profile 檔（JSON）欄位

結構受 `setup/rag-lib/profile.schema.json` 約束（僅使用 `ragcore/minischema.py` `_SHAPE_KEYS` 支援之關鍵字，不含 `$schema` 與外部網址）。

### 必填欄位

| 欄位 | 型別／格式 | 說明 |
|---|---|---|
| `profile_version` | 整數 `1` | Profile 格式版本 |
| `project_id` | 字串，`^[a-z0-9]+(-[a-z0-9]+)*$` | 專案識別碼 |
| `display_name` | 非空字串 | 顯示名稱 |
| `knowledge_roots` | 非空唯一相對路徑陣列（不含前導 `/`、`..`、`\`） | 知識庫根目錄清單 |
| `doc_globs` | 非空唯一字串陣列 | 納入掃描的檔案 glob |
| `exclude_globs` | 唯一字串陣列（可空） | 排除掃描的檔案 glob |
| `owners` | 非空唯一字串陣列 | 允許的 `owner` 列舉 |
| `doc_id_pattern` | 非空合法正規表示式字串 | `doc_id` 驗證樣式 |
| `document_types` | 非空唯一字串陣列 | 允許的 `document_type` 列舉 |
| `statuses` | 非空唯一字串陣列 | 允許的文件層 `status` 列舉 |
| `inactive_statuses` | 唯一字串陣列（可空） | 預設檢索排除狀態（例如 `superseded`、`deprecated`、`historical`、`withdrawn`） |
| `approved_status` | 非空字串（須列於 `statuses`） | 代表正式核准生效的狀態名稱 |
| `draft_status` | 非空字串（須列於 `statuses` 且異於 `approved_status`） | 代表草稿的狀態名稱 |
| `required_frontmatter` | 非空唯一字串陣列 | 文件 frontmatter 必填欄位 |
| `hashable_source_kinds` | 唯一字串陣列（預設 `["local_owner_doc", "git_snapshot"]`） | 需核對出處雜湊的來源種類 |

### 選填欄位

- `config_binding`：`{file, docs_path_key, repo_path_key}`，內建 `starter` Profile（`profiles/starter.profile.json`）指向 `~/.rag-harness.json` 的 `kb_path`／`harness_path`（`docs_path_key` 與 `repo_path_key` 可為非空字串或 `null`）。
- `chunking`：`{max_chars, fenced_entry_langs}`，內建 `starter` Profile 為 `fenced_entry_langs: ["decision"]`。
- `deny_patterns`：正規表示式清單，草稿禁止出現的字串樣式。
- `staging_dir_default`：預設草稿暫存相對或指定目錄（`starter` 為 `.scratch/starter-drafts`）。

### 解析與驗證規則

- 內建名稱（不含 `/`、`\`、`.json` 且符合 `^[a-z0-9]+(-[a-z0-9]+)*$`，例如 `"starter"`）解析至 `setup/rag-lib/profiles/<name>.profile.json`；其餘視為檔案路徑。
- 找不到內建名稱或檔案不存在時以 `PROFILE_UNKNOWN`（exit 4）失敗；JSON 損壞、違反 `profile.schema.json`、`doc_id_pattern`／`deny_patterns` 非合法正規表示式、或 `approved_status`／`draft_status` 與 `statuses` 衝突時以 `PROFILE_INVALID`（exit 4）失敗。所有錯誤訊息不得含絕對路徑。
- Frontmatter 驗證（`validate_frontmatter(profile, fm)`）只檢查 `required_frontmatter`、`doc_id_pattern`、`owners`、`document_types`、`statuses`；**未知鍵一律放行**。違規回傳以 `PROFILE_VIOLATION:` 開頭、含欄位名且不含絕對路徑的訊息清單。各專案若有更嚴格的領域欄位規範，可於外部前置驗證層另行擴充。
- 缺 frontmatter 的檔案列入 index 摘要 `skipped[{path, reason: "NO_FRONTMATTER"}]`；已有 frontmatter 但違反 Profile 者，整個 `index` 以 `PROFILE_VIOLATION`（exit 3）失敗。

---

## 3. 資料模型（dataclass，欄位固定）

1. `Document`
   `{project, doc_id, path, title, document_type, status, owner, sources[], supersedes[], fm{}}`
2. `Chunk`
   `{chunk_id, doc_id, ord, kind("section" | "fenced-entry"), heading, text, attrs{}}`
   - `chunk_id` 格式固定為 `"<project>:<doc_id>#<ord>"`。
   - `ord` 依文件內出現順序自 `0` 起算。
3. `RawHit`
   `{score, project, doc_id, ord, chunk_id, kind, heading, text, attrs{}}`
   - 後端檢索回傳之原始命中項目。
4. `Hit`
   `{rank, score, project, doc_id, chunk_id, title, path, document_type, status, presentation, snippet, sources[], supersedes[], superseded_by[], verification_state}`
   - `service` 門面對外輸出之豐富命中項目（欄位對齊 §5）。

---

## 4. 抽象介面

```python
class EmbeddingProvider(ABC):
    name: str
    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class StorageBackend(ABC):
    supports_vectors: bool

    @abstractmethod
    def rebuild(self, chunks, docs, meta, vectors=None) -> None: ...

    @abstractmethod
    def search(self, tokens, filters, limit, query_vector=None) -> list[RawHit]: ...

    @abstractmethod
    def get_document(self, project: str, doc_id: str) -> dict: ...

    @abstractmethod
    def meta(self) -> dict: ...

    @abstractmethod
    def close(self) -> None: ...
```

- 排序鍵固定為：`(-float(score), project, doc_id, ord)`（分數降冪，其次 `project`、`doc_id`、`ord` 升冪；實作於 `raw_hit_sort_key`）。
- 任何 `StorageBackend` 實作都必須通過同一份契約測試。

---

## 5. 查詢結果 JSON 與決定性序列化

- 序列化函式 `canonical_json(obj) -> str`：遞迴將有限浮點數四捨五入至小數第 6 位（將 `-0.0` 正規化為 `0.0`，拒絕 `NaN`/`Infinity`），並以 `json.dumps(..., ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)` 輸出。
- `result` 欄位值為 `"HITS"` 或 `"NO_HITS"`。

```json
{
  "query": {
    "text": "...",
    "filters": {
      "project": null,
      "status": null,
      "document_type": null,
      "include_inactive": false
    },
    "limit": 10
  },
  "result": "HITS",
  "index": {
    "fingerprint": "<sha256>",
    "schema_version": 1,
    "projects": ["starter"]
  },
  "hits": [
    {
      "rank": 1,
      "score": 1.234567,
      "project": "starter",
      "doc_id": "...",
      "chunk_id": "...",
      "title": "...",
      "path": "...",
      "document_type": "...",
      "status": "approved",
      "presentation": "active|superseded|deprecated|historical|draft",
      "snippet": "...",
      "sources": [
        {
          "id": "S01",
          "kind": "local_owner_doc",
          "ref": "...",
          "path": "...",
          "commit": null,
          "lines": null,
          "role": "...",
          "verification": {
            "state": "verified"
          }
        }
      ],
      "supersedes": [],
      "superseded_by": [],
      "verification_state": "verified"
    }
  ],
  "warnings": [
    {
      "code": "SOURCE_HASH_MISMATCH",
      "doc_id": "...",
      "source_id": "S01"
    }
  ]
}
```

---

## 6. `verification_state`、`warnings` 與雙層取代關係映射

### 出處驗證狀態與聚合優先序

- **單一來源狀態**實作於 `ragcore/sourceverify.py`（並由 `ragcore/provenance.py` 封裝驗證）：
  `verified`、`SOURCE_UNAVAILABLE`、`SOURCE_HASH_MISMATCH`、`LINES_OUT_OF_RANGE`、`not-applicable`。
- **文件／條目層聚合優先序**（由高至低）：
  `SOURCE_HASH_MISMATCH` > `LINES_OUT_OF_RANGE` > `SOURCE_UNAVAILABLE` > `verified` > `not-applicable`。
  - 全部來源為 `not-applicable`（或無來源）時，聚合結果為 `not-applicable`。
  - 混有 `verified` 與 `not-applicable` 時，聚合結果為 `verified`。
- 任何非 `verified` 且非 `not-applicable` 的來源，都必須在 `warnings` 出現一筆，不得靜默忽略。

### 雙層取代關係映射（文件層 `supersedes` ＋ 條目層 `decision` fenced entry `superseded_by`）

針對 `examples/knowledge`（`starter.profile.json`）與自訂 Profile 知識庫之兩層取代語意，由 `ragcore/contracts.py` 的 `build_supersede_index()`、`resolve_chunk_supersede()` 與 `resolve_presentation()` 統一定義：

1. **實證結構與方向**：
   - **文件層（`frontmatter.supersedes`）**：型別為 `list[str]`，元素可引用另一個 `doc_id` 或單一 `fenced-entry` 的 `id`。方向為「宣告文件主動取代目標識別碼」。
   - **條目層（`fenced-entry` `attrs.superseded_by`，例如 `decision` fenced entry 的 `superseded_by` 欄位）**：型別為 `string | null`（例如條目 ID `starter-D001` 指向取代它的條目 ID）。方向為「被取代條目前向指向取代它的條目 ID」。當條目 `status: superseded` 時應填入取代條目 ID，其餘狀態（`draft`／`approved`／`deprecated` 等）為 `null`；條目為獨立審核單位，不繼承文件層 `status`。
2. **專案隔離**：
   - 所有取代解析皆以 `(project, id)` 為鍵，跨專案絕不互相影響。
3. **`effective_status` 判定**：
   - `section` chunk：`effective_status = doc.status`。
   - `fenced-entry` chunk：若 `attrs["status"]` 為非空字串則取之，否則退回 `doc.status`。
4. **文件層反向映射（僅核准文件生效）**：
   - 僅當文件 `D.status == profile.approved_status` 時，`D.supersedes` 內的每個目標 `target_id` 才會把 `D.doc_id` 寫入該目標的 `superseded_by`。
   - 若 `target_id` 為 `doc_id`，該文件所有 chunk 的 `superseded_by` 皆包含 `D.doc_id`；若 `target_id` 為某 `fenced-entry` 的 `attrs["id"]`，僅該條目 chunk 的 `superseded_by` 包含 `D.doc_id`。
   - `draft` 或非核准文件宣告 `supersedes` **不產生效力**。
5. **條目層正規化與雙向同步**：
   - 若 `fenced-entry` 的 `attrs["superseded_by"]` 為非空字串 `repl_id`：
     - 若 `repl_id` 存在於同專案語料中且其 `effective_status != approved_status`（例如仍是 `draft`），則該草稿取代者不取得取代效力（不寫入 `superseded_by` 與反向 `supersedes`）。
     - 若 `repl_id` 為 `approved_status`（或為語料外外部參照且本條目自身 `effective_status == "superseded"`），則本條目 `Hit.superseded_by` 納入 `repl_id`（純量轉為去重排序清單 `[repl_id]`）。
     - 若 `repl_id` 存在於同專案且為 `approved_status`，則 `repl_id` 對應條目之 `Hit.supersedes` 亦納入被取代條目的 `id`。
6. **`Hit.supersedes`／`Hit.superseded_by`／`Hit.presentation` 合成**：
   - `Hit.supersedes` 與 `Hit.superseded_by` 一律為去重後遞增排序的 `list[str]`。
   - `Hit.presentation` 值域固定為 `active | superseded | deprecated | historical | draft`：
     1. 若 `effective_superseded_by` 非空或 `effective_status == "superseded"` → `"superseded"`
     2. 否則若 `effective_status == "historical"` → `"historical"`
     3. 否則若 `effective_status == "deprecated"` → `"deprecated"`
     4. 否則若 `effective_status == profile.draft_status` → `"draft"`
     5. 否則若 `effective_status == profile.approved_status` → `"active"`
     6. 否則若 `effective_status` 屬於 `profile.inactive_statuses`（如 `withdrawn`）→ `"deprecated"`
     7. 否則保守退回 `"draft"`。

---

## 7. 錯誤碼與 exit code

| exit | 意義 | 穩定錯誤碼 |
|---|---|---|
| `0` | 成功（含 `NO_HITS`；`query` 遇來源異常仍為 `0`，異常記於 `warnings`） | — |
| `1` | `verify` 發現竄改或違規 | `SOURCE_HASH_MISMATCH`、`LINES_OUT_OF_RANGE`、`DRAFT_VIOLATION` |
| `2` | 資源不可用 | `INDEX_UNAVAILABLE`、`SOURCE_UNAVAILABLE`、`FTS5_UNAVAILABLE` |
| `3` | 資料解析失敗 | `CORPUS_PARSE_ERROR`、`PROFILE_VIOLATION` |
| `4` | 設定錯誤 | `PROFILE_INVALID`、`PROFILE_UNKNOWN`、`CONFIG_ERROR` |
| `64` | 用法錯誤 | `USAGE_ERROR` |

- 例外基底類別為 `RagError(code, message, *, exit_code=None, details=())`，提供 `.code`、`.exit_code`、`.format_stderr()`。
- stderr 輸出必須為單行 `<CODE>: <訊息>`，且**不得包含任何絕對路徑**。

---

## 8. CLI 契約

```text
rag.py index  --db DB --corpus <profile>:<root> [--corpus ...]
rag.py query  --db DB --text TEXT [--project P] [--status S] [--document-type T]
              [--include-inactive] [--limit N] [--docs-path D] [--repo-path R]
rag.py verify --db DB [--doc-id ID] [--project P] [--docs-path D] [--repo-path R]
```

- `<profile>` 可為內建名稱（如 `starter`）或 JSON 檔路徑。
- `--db` 一律必填，無預設路徑。
- `index` 只覆寫帶有本引擎 `meta` 標記（`ENGINE_MARKER = "rag-harness"`，定義於 `ragcore/storage_sqlite.py`）的 DB 檔；遇非本引擎產物之既有檔案以 `CONFIG_ERROR`（exit 4）拒絕。寫入採用「暫存檔＋原子 rename」。

---

## 9. MCP 契約

- 傳輸：stdio，每行一則 JSON-RPC 2.0 訊息；stdout 僅輸出協定訊息，日誌寫入 stderr。
- `initialize` 回傳伺服器識別 `SERVER_INFO["name"] = "rag-harness"`（定義於 `ragcore/mcp_server.py`）。
- 方法：`initialize`、`notifications/initialized`（不回應）、`ping`、`tools/list`、`tools/call`。未知方法回 `-32601`，壞 JSON 回 `-32700`，參數錯誤回 `-32602`。
- 工具僅有 `rag_query`、`rag_verify`，皆標 `annotations.readOnlyHint = true`。
- DB 一律以唯讀 URI（`mode=ro`）開啟；索引不存在時 `tools/call` 回 `isError: true` 與 `INDEX_UNAVAILABLE`。

---

## 10. 共用工程規範

- 純 Python stdlib；相容 Python 3.9+（必要時加 `from __future__ import annotations`）。
- 檔案編碼 UTF-8、LF 換行、無 BOM，非空檔必須以 `\n` 結尾。
- 除白名單 workflow 專案網址與根目錄 `LICENSE` 外，檔案不得含其他網址、email、個人絕對路徑、金鑰或外部 `$schema` 網址；全 repo 受 `setup/rag-lib/tests/audit_hygiene.py` 稽核。
- 檔案走訪一律 `sorted()`；索引寫入順序為 `(project, doc_id, ord)`；索引內不寫入時間戳。
- 測試檔命名 `test_rag_<主題>.py`；暫存資料透過 `_rag_testutil.scratch_dir()` 寫入 `RAG_SCRATCH`（預設 `./.scratch/generic-rag`）。
- 純內聚套件匯入（將 `setup/rag-lib` 加入 `sys.path` 後直接匯入 `ragcore.*`），無外部跨目錄依賴。

---

## 11. 可選相容擴充契約（預設行為與凍結模型 100% 不變）

本節規範於凍結契約（§§1–10）之上新增之選用相容擴充能力；未啟用任何新參數或旗標時，既有的資料模型、抽象方法集、預設 `canonical_json` 輸出鍵集合、CLI／MCP 預設行為與退出碼 100% 維持不變。

### 11.1 單次請求有界 Git 快照快取（`GitSnapshotCache`）

- `ragcore/sourceverify.py` 提供 `GitSnapshotCache(max_entries=256, max_total_bytes=64 * 1024 * 1024)`，僅於單次 `service.query` 或 `service.verify` 請求生命週期內使用，請求結束時於 `finally` 區塊立即呼叫 `clear()` 釋放，絕不跨請求保留狀態，亦不跨請求快取本機 `local_owner_doc` 內容。
- 快取鍵固定為 `(realpath(repo_path), 40 碼完整 commit SHA, path)`；對於非 40 碼十六進位完整 SHA 不進行跨解析快取重用。
- 每次來源驗證仍各自獨立核對預期 `sha256` 與 `lines` 範圍，回傳結果與未啟用快取時逐字一致。

### 11.2 完整輸入清單指紋與唯讀過期偵測（`input_manifest_fingerprint`、`check_stale`）

- 既有片段文字指紋 `index.fingerprint`（`compute_corpus_fingerprint`）語意維持不變；索引 `meta` 另寫入獨立欄位 `input_manifest` 與 `input_manifest_fingerprint`（`compute_input_manifest_fingerprint`）。
- `input_manifest` 涵蓋依 `project_id` 排序的各專案 `profile_sha256`、依相對路徑排序之檔案清單與全文 `sha256`（單次讀檔計算，不含絕對路徑與時間戳），以及規則版本常數 `CORPUS_PARSER_VERSION`（`1`）、`CHUNKING_RULE_VERSION`（`2`）、`PROFILE_RULE_VERSION`（`2`）。
- `indexer.build_index(..., include_manifest=False)` 與 `rag.py index --include-manifest` 為選用輸出；預設建置摘要鍵集合不變。
- 唯讀過期偵測入口：
  - `service.check_stale(db_path, corpora, *, read_only=True, backend=None)`
  - `rag.py verify --db DB --check-stale --corpus <profile>:<root> [--corpus ...]`
  - MCP `rag_verify` 選用參數 `check_stale: true` 搭配非空 `corpora`（預設皆為唯讀開啟 DB，不覆寫或重建索引）。
- 回傳結構區分（核心過期欄位為 `stale`（bool）、固定排序之 `reasons`（值域：`missing_input_manifest`、`rule_version_changed`、`project_added:<proj>`、`project_removed:<proj>`、`profile_changed:<proj>`、`file_added:<proj>:<path>`、`file_removed:<proj>:<path>`、`file_modified:<proj>:<path>`、`manifest_fingerprint_mismatch`）、`stored_input_manifest_fingerprint` 與 `current_input_manifest_fingerprint`；缺少 `input_manifest`／`input_manifest_fingerprint` 之舊版索引一律回報 `stale=true` 與 `["missing_input_manifest"]`）：
  - `service.check_stale` 直接回傳頂層 `{index, stale, reasons, stored_input_manifest_fingerprint, current_input_manifest_fingerprint}`（其中 `index` 包含 `input_manifest_fingerprint`）。
  - `rag.py verify --check-stale --corpus ...` 與 MCP `rag_verify`（`check_stale: true` 搭配 `corpora`）保留原本 `verify` 輸出物件，將 `result["index"]` 更新為包含 `input_manifest_fingerprint`，並於頂層附加 `result["staleness"] = {stale, reasons, stored_input_manifest_fingerprint, current_input_manifest_fingerprint}`（`rag.py` 退出碼仍僅於 `has_violation` 為 `true` 時回 `1`，否則回 `0`）。

### 11.3 引用資格明確化與條目級來源隔離（`citation_eligibility`、`--citation-eligibility`、`--strict-citation`）

- 預設 `service.verify`（包含未知 `doc_id` 時回傳 `ok=true, documents=[]`）與預設 `teamwork/tw_adapter.py` 之輸出結構及退出碼完全維持不變。
- 啟用 `service.verify(..., include_citation_eligibility=True)`、`rag.py verify --citation-eligibility` 或 MCP `rag_verify` 參數 `include_citation_eligibility=true` 時：
  - 每筆文件紀錄附加 `superseded_by`、`citation_eligibility` 與內嵌 `fenced-entry` 清單 `entries[]`（每筆含 `entry_id`、`chunk_id`、`ord`、`status`、`superseded_by`、`sources`、`verification_state`、`citation_eligibility`）。
  - 若同時指定 `doc_id`，回傳頂層額外附加 `requested: {doc_id, project, citation_eligibility}`（未知 `doc_id` 明確回報 `exists=false, citable=false, reasons=["not_found"]`）。
- `citation_eligibility` 結構固定為 `{exists, approved, effective, source_verified, citable, reasons}`；`CITATION_REASONS`（定義於 `ragcore/contracts.py`）值域為 `not_found`、`not_approved`、`superseded`、`inactive`、`source_unavailable`、`source_hash_mismatch`、`lines_out_of_range`（去重後遞增排序）。
- 文件與內嵌條目各自獨立核對狀態、取代關係與完整來源集合：條目未標 `status` 時保守視為草稿；內嵌 `sources` 支援參照父文件來源 ID 或獨立 inline 定義且互不遮蔽，畸形條目來源明確判定為 `SOURCE_UNAVAILABLE`／`citable=false`。
- `teamwork/tw_adapter.py` 於 `builder` 與 `auditor` 子命令提供選用 `--strict-citation` 旗標，啟用時攔截 `draft`、內嵌未核准條目或 `SOURCE_UNAVAILABLE`／雜湊／行號異常引用並回傳 `ok=false`（exit `1`）。

### 11.4 中文詞組／同表格列排序加權與超長表格選用分片（`split_tables`）

- 多字繁體中文查詢保留既有單字 CJK `AND` 召回集合，並於 SQLite 與 InMemory 雙後端統一套用 `compute_cjk_phrase_boost` 與有界飽和詞頻 `compute_cjk_saturated_tf`（嚴格 `< 0.25`），確保完整連續詞組與同表格列命中穩定優先於分散單字命中，且雙後端排序一致。
- Profile `chunking` 支援選填布林欄位 `split_tables`（由 `load_profile_schema()` 相容注入 `chunking.properties`，預設 `false` 維持超長 fenced block 與單一段落不切分、既有 `chunk_id` 與 `fingerprint` 不變）。
- 明確設定 `split_tables: true` 時，超過 `max_chars` 之 GFM Markdown 表格（包含與前後文字無空行相鄰之表格）依資料列分片並於每片保留表頭與分隔列，絕不切斷 `fenced_entry_langs`（如 `decision`）或程式碼 fenced block；切塊與 Profile 規則版本（`CHUNKING_RULE_VERSION = 2`、`PROFILE_RULE_VERSION = 2`）自動反映於 `input_manifest_fingerprint`。

### 11.5 可逆精簡查詢格式（`compact_format`、`source_table`、`sources_ref`、`--compact`）

- 啟用 `service.query(..., compact=True)`、`rag.py query --compact` 或 MCP `rag_query` `compact=true`（實作於 `ragcore/compact.py`）時，輸出頂層 `compact_format: 1` 與依首次出現順序編號的 `source_table`，將每筆命中的 `sources` 替換為整數索引 `sources_ref`，保留 `hits` 順序與其餘欄位不變。
- 精簡輸出經 `expand_compact_query_result` 還原後，其 `canonical_json` 與預設未精簡輸出逐位元組 100% 相同。
- `compact=True` 不可與 `mode="preview"` 併用（違規回傳 `USAGE_ERROR`，exit `64`）。

### 11.6 精確識別碼查詢與兩階段預覽展開（`lookup_chunks`、`chunk_ids`、`--entry-id`、`preview_chars`、`expand_fingerprint`、`expected_fingerprint`）

- `StorageBackend.lookup_chunks(project, *, doc_id=None, chunk_id=None, entry_id=None, chunk_ids=None)` 為具預設實作之非抽象方法（§4 六個抽象方法簽名維持不變）。
- 精確 ID 查詢（`doc_id`、`chunk_id`、`chunk_ids`、`entry_id`；CLI `--doc-id`、可重複 `--chunk-id`、`--entry-id`）強制要求指定 `project`（`--project`）以確保跨專案同 ID 隔離，且不可與非空 `text` 混用，亦不可同時傳入 `chunk_id` 與 `chunk_ids`。
- `mode="preview"`（選填 `preview_chars`，正整數，預設 `160`）：頂層與每筆命中強制標記 `citable: false`，回傳截斷 `preview`、`truncated`、`snippet_chars`、`source_count`，保留全部 `warnings`、狀態、取代關係與 `index`（含 `input_manifest_fingerprint`），並於頂層提供 `expand_fingerprint`。
- `mode="expand"`（必填 `project`、精確 ID 與 `expected_fingerprint`）：展開前核對索引版本指紋；若索引重建（包含正文或 `status`／`sources`／`supersedes`／Profile 政策變更）導致指紋漂移，立即以 `INDEX_UNAVAILABLE`（exit `2`）拒絕。
- **舊版索引降級限制**：讀取缺少 `input_manifest_fingerprint` 欄位之舊版索引（舊索引）時，`expand_fingerprint` 與 `mode="expand"` 相容退回比對片段文字 `index.fingerprint`；此時若僅以舊版格式變更中繼資料而未改動 chunk 正文，片段文字 `fingerprint` 無法反映純中繼資料漂移。建議對舊版索引執行一次 `rag.py index` 重建以寫入完整 `input_manifest_fingerprint`。

### 11.7 CLI 與唯讀 MCP 選用參數對照

- **CLI 選用旗標**（預設省略時行為不變）：
  - `rag.py index --db DB --corpus <profile>:<root> [--include-manifest]`
  - `rag.py query --db DB [--text TEXT] [--doc-id ID] [--chunk-id CID ...] [--entry-id EID] [--project P] [--compact] [--mode preview|expand] [--preview-chars N] [--expected-fingerprint FP]`（使用精確 ID 查詢或 `--mode expand` 時可省略 `--text`）
  - `rag.py verify --db DB [--doc-id ID] [--project P] [--citation-eligibility] [--check-stale --corpus <profile>:<root> ...]`
  - `teamwork/tw_adapter.py builder|auditor [--strict-citation] ...`
- **唯讀 MCP（`rag_mcp.py`）**：維持固定兩工具（`rag_query`、`rag_verify`）、`annotations.readOnlyHint = true` 與 `additionalProperties: false`：
  - `rag_query` 選用欄位：`compact`、`doc_id`、`chunk_id`、`chunk_ids`、`entry_id`、`mode`、`preview_chars`、`expected_fingerprint`。
  - `rag_verify` 選用欄位：`include_citation_eligibility`、`check_stale`、`corpora`。
