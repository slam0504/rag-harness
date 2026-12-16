# Skills 註冊與結構契約

## 1. 三層分離架構

本目錄採用嚴格三層分離設計，各層職責不得越界：

1. **Router 層（`SKILL.md`）**：
   - 只負責停止條件優先權、定位 `~/.rag-harness.json`（`harness_path`、`profile_path`、`kb_path`、`db_path`）、離線模式與來源可用性、RAG 查詢／驗證入口、Catalog 路由表，以及固定三步交接。
   - 不得寫入任何單一任務的 SOP 或領域細節。
2. **跨任務憲章層（`shared/ai-operations.md` 及按需子檔 `shared/delegation.md`）**：
   - `shared/ai-operations.md` 只放跨任務通用的常駐工程紀律：資源與成本控制、多輪 Working Brief、安全與寫回防護、證據與按需定向來源雜湊核對、委派按需指引、離線模式與最終觀測輸出。
   - `shared/delegation.md` 為自 `shared/ai-operations.md` 拆出的按需委派子檔，僅於委派子代理或跨工具／跨 session 交接前讀取，避免常駐佔用單一代理脈絡預算。
   - 不得寫入特定任務的流程步驟。
3. **Sub-skill 層（`skills/<task>.md` 與範本）**：
   - 只放該任務專屬的執行步驟（SOP）、限制、出口條件與輸出格式。
   - 不得重述 Router 定位邏輯或憲章規則，亦不得直接抄錄知識庫全文（應以條目 ID 與來源引用取代）。

## 2. Sub-skill 註冊與擴充規範

- **新增或改名 sub-skill**：複製 `_skill-template.md` 填入任務內容，並於 `SKILL.md` 的 Catalog 註冊；專案專用範本或附件可置於 `skills/<sub-skill>/` 目錄下，僅供該 sub-skill 引用。
- **尚未建成階段占位**：複製 `_placeholder-template.md` 建立占位檔，保留 `PHASE_NOT_AVAILABLE` 標記並於 `SKILL.md` Catalog 標示對應 Phase。

## 3. 結構檢查規則（供 `setup/install.sh --check` 依據）

`skills/` 目錄必須通過以下自動化檢查：

1. **必要檔案存在性**（缺一不可）：
   - `skills/SKILL.md`
   - `skills/README.md`
   - `skills/shared/ai-operations.md`
   - `skills/_skill-template.md`
   - `skills/_placeholder-template.md`
   - `skills/agents/openai.yaml`
2. **主檔引用之 `skills/shared/*.md` 按需子檔存在性**：
   - 掃描 `skills/SKILL.md` 與 `skills/shared/ai-operations.md` 中所有 `skills/shared/*.md` 相對路徑引用（例如 `skills/shared/delegation.md`），驗證對應檔案皆存在且為非空一般檔案。
3. **`SKILL.md` YAML frontmatter 驗證**：
   - 必須包含有效的 YAML frontmatter（以 `---` 起訖）。
   - 必須包含非空的 `name` 欄位（範本預設為 `rag-harness-router`）。
   - 必須包含非空的 `description` 欄位。
4. **Sub-skill frontmatter 約定**：
   - 各任務 sub-skill 檔需包含 `harness_type: skill`、`name` 與 `description` 欄位。
5. **防洩漏與環境中立規範**：
   - 嚴禁出現任何專案私有資料、特定業務名詞、硬編碼本機絕對路徑、電子郵件地址或敏感憑證（token、金鑰、PII）。
   - 所有文字檔須為 UTF-8（無 BOM）、LF 換行且檔尾保留換行符號。
