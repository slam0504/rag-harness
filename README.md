# rag-harness

零第三方套件相依、純 Python 3.9+ 標準函式庫（stdlib）的離線知識庫 RAG 引擎與通用 Skill 範本，可直接整合 [`https://github.com/slam0504/workflow`](https://github.com/slam0504/workflow)。

## 專案定位

- **零相依離線執行**：核心僅使用 Python 3.9+ stdlib（SQLite FTS5 + `bm25()`），無需網路或外部套件即可建置索引、檢索與驗證出處。
- **來源可驗證（Provenance）**：針對 `local_owner_doc` 與 `git_snapshot` 進行 SHA-256 雜湊與行號範圍比對，偵測過時、已取代（`superseded`）或來源遭竄改的文件。
- **唯讀 MCP 與草稿護欄**：內建唯讀 stdio JSON-RPC 2.0 MCP Server（`rag_query`、`rag_verify`）與寫回護欄（`W001`–`W008`），防止 AI Agent 未經核准直接修改正式知識庫。
- **即插即用工作流整合**：提供三層分離通用 Skill 範本與 `teamwork-workflow` 五角色轉接層，支援 `https://github.com/slam0504/workflow` 的 `--with-rag` / `--rag-db` 一鍵串接。

## 目錄結構概覽

```text
rag-harness/
├── examples/
│   └── knowledge/          # 內建範例知識庫（對應 starter Profile）
├── setup/
│   ├── install.sh          # 初始化索引、安裝 Skill、--check 驗證、--uninstall 移除與輸出 workflow 指令
│   ├── rag-lib/            # 純 Python 3.9+ stdlib 離線 RAG 引擎與測試（詳見 setup/rag-lib/README.md）
│   │   ├── profiles/       # 內建 Profile（含 starter.profile.json）
│   │   ├── ragcore/        # 核心套件（索引、檢索、出處驗證、MCP、寫回護欄）
│   │   ├── teamwork/       # workflow 五角色轉接 CLI（tw_adapter.py、INTEGRATION.md、tw_smoke_test.sh）
│   │   ├── tests/          # 單元測試、契約測試、衛生稽核（audit_hygiene.py）與總驗收腳本
│   │   ├── profile.schema.json
│   │   ├── rag.py          # 索引／查詢／驗證 CLI
│   │   ├── rag_mcp.py      # 唯讀 stdio MCP Server 入口
│   │   └── rag_draft.py    # 草稿檢核與暫存區寫入 CLI
│   └── tests/              # 安裝器與 workflow 相容性測試（test_install.sh、test_workflow_compat.sh）
└── skills/                 # 三層分離通用 Skill 範本（SKILL.md、shared/ai-operations.md、shared/delegation.md、範本檔）
```

## 快速開始（3 步驟上手）

使用內建 `starter` Profile 與 `examples/knowledge/` 範例知識庫，3 步驟即可完成建置與查詢：

```bash
# 1. 初始化範例索引（預設寫入 ~/.local/share/rag-harness/rag.sqlite 與 ~/.rag-harness.json）
bash setup/install.sh --init --example

# 2. 安裝 Claude Code 與 Codex 的通用 Router Skill 符號連結
bash setup/install.sh --install

# 3. 查詢範例知識庫並驗證來源出處
python3 setup/rag-lib/rag.py query \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --text "FTS5"
```

> 可加上 `--home <dir>` 與 `--db <path>` 覆寫預設的家目錄與索引資料庫路徑；亦可執行 `python3 setup/rag-lib/rag.py verify --db ~/.local/share/rag-harness/rag.sqlite --doc-id starter-001 --project starter` 驗證文件出處。

## 自訂專案 Profile 與知識庫

### 1. 定義專案 Profile

參考 `setup/rag-lib/profiles/starter.profile.json` 與結構定義 `setup/rag-lib/profile.schema.json` 建立專案專屬 Profile JSON，主要欄位包含：

- **識別與掃描範圍**：`profile_version`（`1`）、`project_id`、`display_name`、`knowledge_roots`、`doc_globs`、`exclude_globs`。
- **文件規範**：`owners`、`doc_id_pattern`、`document_types`、`statuses`、`inactive_statuses`、`approved_status`、`draft_status`、`required_frontmatter`、`hashable_source_kinds`。
- **選填設定**：`config_binding`（綁定 `~/.rag-harness.json` 欄位）、`chunking`（`max_chars`、`fenced_entry_langs`，以及選用 `"split_tables": true` 預設 `false`，可於超過 `max_chars` 時依資料列切分 GFM 表格並於每片保留表頭與分隔列，且絕不切斷 `decision` `fenced_entry_langs` 或程式碼 fenced block）、`deny_patterns`、`staging_dir_default`。

### 2. 建立自訂索引

```bash
bash setup/install.sh --init \
  --profile path/to/project.profile.json \
  --kb path/to/knowledge-base \
  --db path/to/index.sqlite
```

如需為多個專案建置同一個共享索引，可直接呼叫 `rag.py index` 並重複傳入 `--corpus <profile>:<kb>`：

```bash
python3 setup/rag-lib/rag.py index \
  --db path/to/multi.sqlite \
  --corpus starter:examples/knowledge \
  --corpus path/to/project.profile.json:path/to/knowledge-base
```

### 3. 草稿回寫護欄（`rag_draft.py`，`W001`–`W008`）

AI Agent 產出的知識草稿必須維持 `status: draft` 並寫入隔離的暫存區，不得直接寫入 `knowledge_roots`：

```bash
# 檢查草稿是否符合 W001-W008 規則（違規回傳 exit 1）
python3 setup/rag-lib/rag_draft.py check \
  --profile starter \
  --file .scratch/starter-drafts/my-draft.md \
  --staging-dir .scratch/starter-drafts \
  --corpus-root examples/knowledge

# 通過檢查後以非覆寫原子方式寫入暫存區
python3 setup/rag-lib/rag_draft.py stage \
  --profile starter \
  --staging-dir .scratch/starter-drafts \
  --doc-id starter-draft-001 \
  --input path/to/draft.md \
  --corpus-root examples/knowledge
```

護欄碼定義：`W001` frontmatter 解析失敗、`W002` `status` 非精確 `draft`、`W003` 含簽核欄位（`approved_by`／`approved_at`／`approval_ref`）、`W004` 與既有非草稿 `doc_id` 衝突、`W005` 路徑逃逸暫存區、`W006` 落在 `knowledge_roots` 內、`W007` 命中 `deny_patterns`、`W008` 原文頂層鍵重複。

## 進階檢索、唯讀過期偵測與嚴格引用資格（選用擴充）

以下選用旗標預設皆為關閉，未啟用時原有 CLI／MCP 與 `tw_adapter.py` 輸出結構及退出碼完全不變（範例均使用相對路徑或 `~/.local/share/rag-harness/rag.sqlite`）：

### 1. 建置輸出清單與唯讀過期偵測（`--include-manifest`、`--check-stale`）

```bash
# 建置索引並於摘要輸出 input_manifest_fingerprint（索引 meta 同時寫入 input_manifest）
python3 setup/rag-lib/rag.py index \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --corpus starter:examples/knowledge \
  --include-manifest

# 以純唯讀方式比對現有索引是否與語料／Profile／規則版本過期（不覆寫 DB）
python3 setup/rag-lib/rag.py verify \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --check-stale \
  --corpus starter:examples/knowledge
```

> 若舊版索引尚未寫入 `input_manifest_fingerprint`，`--check-stale` 會回報 `stale: true` 與 `["missing_input_manifest"]`，執行一次 `rag.py index` 重建即可補齊。

### 2. 引用資格核對與嚴格門檻（`--citation-eligibility`、`--strict-citation`）

```bash
# 查詢單一或全部文件／內嵌條目的結構化引用資格（citation_eligibility）
python3 setup/rag-lib/rag.py verify \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --project starter \
  --doc-id starter-001 \
  --citation-eligibility

# teamwork-workflow builder／auditor 嚴格攔截未核准條目或來源異常引用（失敗回傳 exit 1）
python3 setup/rag-lib/teamwork/tw_adapter.py builder \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --project starter \
  --doc-id starter-001 \
  --strict-citation

python3 setup/rag-lib/teamwork/tw_adapter.py auditor \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --project starter \
  --report path/to/audit-report.md \
  --strict-citation
```

### 3. 可逆精簡輸出、精確識別碼查詢與兩階段預覽展開

```bash
# 可逆精簡查詢格式（以 source_table + sources_ref 去重重複來源陣列）
python3 setup/rag-lib/rag.py query \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --text "FTS5" \
  --compact

# 階段一：精確 ID 查詢或關鍵字查詢搭配 preview 模式（強制標記 citable: false 並回傳 expand_fingerprint）
python3 setup/rag-lib/rag.py query \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --project starter \
  --doc-id starter-001 \
  --mode preview \
  --preview-chars 160

# 階段二：以 preview 取得之 expand_fingerprint 執行精確識別碼展開（支援 --doc-id / --chunk-id / --entry-id）
python3 setup/rag-lib/rag.py query \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --project starter \
  --entry-id starter-dec-001 \
  --mode expand \
  --expected-fingerprint "<expand_fingerprint>"

python3 setup/rag-lib/rag.py query \
  --db ~/.local/share/rag-harness/rag.sqlite \
  --project starter \
  --chunk-id "starter:starter-001#0" \
  --mode expand \
  --expected-fingerprint "<expand_fingerprint>"
```

## 通用 Skill 範本客製與安裝／驗證／安全移除

### 三層分離結構與客製

`skills/` 採用嚴格三層設計（規範見 `skills/README.md`）：

1. **Router 層（`skills/SKILL.md`）**：讀取 `~/.rag-harness.json`、處理離線與查詢驗證入口（依需求以 `rag_verify` 定向核對必要引用），以及依 Catalog 執行三步交接。
2. **跨任務憲章層（`skills/shared/ai-operations.md` 及按需 `skills/shared/delegation.md`）**：`skills/shared/ai-operations.md` 定義資源控管、Working Brief、回寫防護與按需來源雜湊核對紀律；多代理委派規範則獨立拆至按需讀取的 `skills/shared/delegation.md`，以縮減單一代理常駐脈絡字元數（`setup/install.sh --check` 會驗證 `skills/shared/*.md` 相對路徑引用存在性與 `realpath` 範圍邊界）。
3. **Sub-skill 層**：複製 `skills/_skill-template.md` 撰寫任務 SOP，或複製 `skills/_placeholder-template.md` 建立尚未就緒階段的占位檔（保留 `PHASE_NOT_AVAILABLE` 標記），再註冊至 `skills/SKILL.md` 的 Catalog 表。

### 安裝與結構驗證

```bash
# 同步設定並建立 Claude Code / Codex 符號連結
bash setup/install.sh --install

# 檢查 skills/ 必備檔案、SKILL.md frontmatter、衛生稽核與 MCP/adapter 入口
bash setup/install.sh --check
```

### 安全移除（屬主核實原則）

```bash
bash setup/install.sh --uninstall
```

`--uninstall` 嚴格遵守屬主核實原則，絕不誤刪非本 checkout 建立的檔案：
- **Skill 目錄**：僅在目標確實為符號連結且 `realpath` 解析後指向本 repo 的 `skills/` 時才移除；實體檔案、目錄或指向外部路徑的 symlink 一律保留並回報。
- **組態檔 `~/.rag-harness.json`**：僅在非 symlink 正規檔、合法 JSON 物件且 `harness_path` 解析後與本 repo 相符時才移除；其餘組態檔與已建立的 `.sqlite` 索引資料庫皆完整保留。

## 與 `https://github.com/slam0504/workflow` 串接

本專案與 [`https://github.com/slam0504/workflow`](https://github.com/slam0504/workflow) 原生相容，串接步驟如下：

1. **產生對應的 workflow 安裝指令**：
   ```bash
   bash setup/install.sh --print-workflow-cmd
   ```
   （可加上 `--db <path>` 或 `--home <dir>` 覆寫資料庫／家目錄；未指定 `--db` 時會優先讀取 `~/.rag-harness.json` 的 `db_path`。）
2. **於 `workflow` 目錄內執行串接**：
   ```bash
   bash install.sh --with-rag <rag-harness-root> --rag-db <db-path>
   ```
   `workflow` 會驗證 `setup/rag-lib/rag_mcp.py` 與 `setup/rag-lib/teamwork/tw_adapter.py`，並為支援 MCP 的 Agent 自動註冊唯讀 RAG Server，於調度角色時注入唯讀指引。
3. **唯讀 MCP 與五角色轉接摘要**（詳細契約見 `setup/rag-lib/teamwork/INTEGRATION.md`）：
   - **唯讀 MCP（`setup/rag-lib/rag_mcp.py`）**：暴露 `rag_query` 與 `rag_verify` 兩項工具（皆標記 `readOnlyHint: true`），以 SQLite `mode=ro` 開啟索引。
   - **五角色轉接（`setup/rag-lib/teamwork/tw_adapter.py`）**：
     - `explorer`：規劃前探索預設活躍知識條目與出處狀態。
     - `planner`：納入非活躍項目後嚴格篩分可用約束 `constraints` 與 `excluded`。
     - `builder`：施工前預檢任務引用的 `doc_id`（阻擋不存在、已取代、停用或來源不符）。
     - `auditor`：自動抽取審查報告內的 `doc_id` 引用並逐一核對存在性、取代狀態與雜湊。
     - `sentinel`：草稿回寫守門，執行 `W001`–`W008` 檢查並阻止違規草稿寫入正式知識庫。

## 測試與驗證指令

```bash
# 1. 完整 5 階段總驗收（衛生稽核 + Python 測試 + teamwork 煙霧 + 決定性複驗 + 安裝器測試）
bash setup/rag-lib/tests/run_rag_all.sh

# 2. Python 單元、契約與行為驗收測試（含 test_rag_workflow_contract.py）
python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py' -v

# 3. 安裝器與安全移除測試
bash setup/tests/test_install.sh

# 4. Teamwork 五角色煙霧測試
bash setup/rag-lib/teamwork/tw_smoke_test.sh

# 5. workflow 串接相容性測試（預設尋找相鄰 ../workflow，可用 WORKFLOW_DIR 覆寫）
bash setup/tests/test_workflow_compat.sh

# 6. 全庫衛生與防洩漏稽核（加 --git-history 可一併稽核 Git 紀錄）
python3 setup/rag-lib/tests/audit_hygiene.py --root .
```
