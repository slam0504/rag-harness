# `rag-harness` 通用 RAG 知識庫引擎（`setup/rag-lib`）

本模組為 `rag-harness` 的離線知識庫核心，提供與專案無關的索引、檢索、出處雜湊驗證、唯讀 MCP Server、草稿回寫護欄與 `teamwork-workflow` 角色轉接，並可直接整合 `https://github.com/slam0504/workflow`。內建 `starter` Profile 與範例語料位於 `examples/knowledge/`。

## 架構概覽（`core + profile`）

- **核心套件（`ragcore/`）**：純 Python 3.9+ stdlib，無第三方相依、無跨目錄外部模組依賴。
  - 契約與模型：`contracts.py`（`Document`、`Chunk`、`RawHit`、`Hit`、`EmbeddingProvider`、`StorageBackend`、`canonical_json()`、雙層取代解析）與 `CONTRACTS.md`。
  - Profile、語料與前置子模組：`profile.py`、`minischema.py`、`yamlsubset.py`、`corpus.py`、`chunking.py`（依 `##` 標題切段，保留完整圍欄區塊並抽取 `fenced_entry_langs`）。
  - 切詞、向量與儲存：`tokenize.py`（CJK 單字 + ASCII 詞彙切分）、`embedding.py`（`MockEmbeddingProvider`、`NullEmbeddingProvider`）、`storage_sqlite.py`（SQLite FTS5 + `bm25()`，`ENGINE_MARKER = "rag-harness"`）、`storage_memory.py`（`InMemoryBackend`）。
  - 索引、檢索與出處門面：`indexer.py`、`retriever.py`、`sourceverify.py`、`provenance.py`、`service.py`（CLI 與 MCP 共用門面）。
  - 介面與護欄：`cli.py`、`mcp_server.py`（`SERVER_INFO["name"] = "rag-harness"`）、`writeback.py`（`W001`–`W008` 草稿檢核與非覆寫暫存寫入）。
- **Profile 層（`profiles/`、`profile.schema.json`）**：
  - 內建 Starter Profile：`profiles/starter.profile.json`（`project_id: "starter"`、`knowledge_roots: ["docs"]`、`fenced_entry_langs: ["decision"]`、`config_binding` 指向 `~/.rag-harness.json` 的 `kb_path` 與 `harness_path`；範例語料位於 `examples/knowledge/`）。
  - 測試用多專案範例 Profile：`fixtures/profiles/acme-notes.profile.json`、`fixtures/profiles/beta-ops.profile.json`。

## CLI 使用方式（`rag.py`）

```bash
# 建立單一或多專案索引（--db 必填，原子寫入且拒絕覆寫非本引擎 DB）
python3 setup/rag-lib/rag.py index \
  --db .scratch/generic-rag/index.sqlite \
  --corpus starter:examples/knowledge

python3 setup/rag-lib/rag.py index \
  --db .scratch/generic-rag/multi.sqlite \
  --corpus starter:examples/knowledge \
  --corpus setup/rag-lib/fixtures/profiles/acme-notes.profile.json:setup/rag-lib/fixtures/corpus-acme

# 查詢索引（預設排除 inactive_statuses 與已取代項目）
python3 setup/rag-lib/rag.py query \
  --db .scratch/generic-rag/index.sqlite \
  --text "FTS5" \
  --limit 10 \
  --docs-path /path/to/docs \
  --repo-path /path/to/repo

# 驗證索引內文件出處雜湊與行號
python3 setup/rag-lib/rag.py verify \
  --db .scratch/generic-rag/index.sqlite \
  --doc-id starter-001 \
  --project starter
```

退出碼契約：`0` 成功（含 `NO_HITS`）；`1` 驗證或草稿違規；`2` 資源不可用（`INDEX_UNAVAILABLE`／`SOURCE_UNAVAILABLE`／`FTS5_UNAVAILABLE`）；`3` 解析或 Profile 違規（`CORPUS_PARSE_ERROR`／`PROFILE_VIOLATION`）；`4` 設定錯誤（`PROFILE_INVALID`／`PROFILE_UNKNOWN`／`CONFIG_ERROR`）；`64` 用法錯誤（`USAGE_ERROR`）。

## 唯讀 MCP Server（`rag_mcp.py`）

`rag_mcp.py` 提供 stdio JSON-RPC 2.0（NDJSON）唯讀介面（`SERVER_INFO["name"] = "rag-harness"`），以 SQLite `mode=ro` URI 開啟索引並與 CLI 共用 `ragcore.service`：

- 支援方法：`initialize`、`notifications/initialized`、`ping`、`tools/list`、`tools/call`。
- 提供工具：`rag_query`、`rag_verify`（皆標記 `annotations.readOnlyHint: true`）。

MCP 用戶端設定範例（寫入用戶端 MCP 設定檔的 `mcpServers` 區塊）：

```json
{
  "mcpServers": {
    "rag-harness": {
      "command": "python3",
      "args": [
        "setup/rag-lib/rag_mcp.py",
        "--db",
        ".scratch/generic-rag/index.sqlite",
        "--docs-path",
        "/path/to/docs",
        "--repo-path",
        "/path/to/repo"
      ]
    }
  }
}
```

## 草稿回寫護欄（`rag_draft.py`）

Agent 產出的知識草稿必須維持 `status: draft` 且寫入隔離的暫存目錄，不可直接寫入 `knowledge_roots`：

```bash
# 檢查草稿是否通過 W001-W008 規則（有違規 exit 1）
python3 setup/rag-lib/rag_draft.py check \
  --profile starter \
  --file .scratch/generic-rag/drafts/my-draft.md \
  --staging-dir .scratch/generic-rag/drafts \
  --corpus-root examples/knowledge

# 通過檢查後以 O_EXCL + 原子連結寫入暫存區（不覆寫既有檔案）
python3 setup/rag-lib/rag_draft.py stage \
  --profile starter \
  --staging-dir .scratch/generic-rag/drafts \
  --doc-id starter-draft-001 \
  --input /path/to/draft.md \
  --corpus-root examples/knowledge
```

護欄碼涵蓋：`W001` frontmatter 解析失敗、`W002` `status` 非精確 `draft`、`W003` 含簽核欄位（`approved_by`／`approved_at`／`approval_ref`）、`W004` 與非草稿 `doc_id` 衝突、`W005` 路徑逃逸暫存區、`W006` 落在 `knowledge_roots` 內、`W007` 命中 `deny_patterns`、`W008` 原文頂層鍵重複。

## `teamwork-workflow` 串接

`setup/rag-lib/teamwork/` 提供與 `https://github.com/slam0504/workflow` 相容、且與全域 skill 解耦的五角色轉接 CLI（`tw_adapter.py`：`explorer`、`planner`、`builder`、`auditor`、`sentinel`）：

- 整合契約、角色輸入／輸出格式與遠端 RAG 預留邊界見 `setup/rag-lib/teamwork/INTEGRATION.md`。
- 端到端煙霧測試見 `setup/rag-lib/teamwork/tw_smoke_test.sh`。

## 撰寫自訂 Profile 與介面擴充點

### 自訂 Profile JSON

Profile 須通過 `setup/rag-lib/profile.schema.json`（由 `ragcore/minischema.py` 驗證）：

- 必填欄位：`profile_version`（`1`）、`project_id`、`display_name`、`knowledge_roots`、`doc_globs`、`exclude_globs`、`owners`、`doc_id_pattern`、`document_types`、`statuses`、`inactive_statuses`、`approved_status`、`draft_status`、`required_frontmatter`、`hashable_source_kinds`。
- 選填欄位：`config_binding`、`chunking`（`{max_chars, fenced_entry_langs}`，如 `["decision"]`）、`deny_patterns`、`staging_dir_default`。
- 傳入 `--corpus <profile>:<root>` 時，不含路徑分隔與 `.json` 的名稱會解析至 `setup/rag-lib/profiles/<name>.profile.json`，其餘視為 JSON 檔路徑。

### 介面擴充點（`CONTRACTS.md §4`）

1. **`EmbeddingProvider`**（`ragcore/contracts.py`、`ragcore/embedding.py`）：
   - 定義 `name: str`、`dim: int` 與決定性方法 `embed(texts: list[str]) -> list[list[float]]`。
   - 內建 `MockEmbeddingProvider` 與 `NullEmbeddingProvider`，可在離線環境或測試中抽換為自訂向量提供者。
2. **`StorageBackend`**（`ragcore/contracts.py`、`ragcore/storage_sqlite.py`、`ragcore/storage_memory.py`）：
   - 定義 `supports_vectors`、`rebuild(...)`、`search(...)`、`get_document(...)`、`meta()`、`close()`，排序鍵固定為 `raw_hit_sort_key`（`(-score, project, doc_id, ord)`）。
   - 任何新後端皆可透過 `setup/rag-lib/tests/rag_backend_contract.py` 的契約測試套件驗證相容性。

## 總驗收與測試指令

```bash
# 完整 5 階段總驗收（衛生與洩漏稽核 + 全部測試 + teamwork 煙霧 + 決定性複驗 + 安裝器測試）
bash setup/rag-lib/tests/run_rag_all.sh

# 單獨執行特定驗證
python3 setup/rag-lib/tests/audit_hygiene.py --root .
python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_hygiene.py' -v
python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_acceptance.py' -v
```
