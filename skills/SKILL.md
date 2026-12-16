---
harness_type: rule
name: rag-harness-router
description: >
  通用離線知識庫 RAG harness 入口與路由器範本。讓 AI Agent 依專案組態查詢本地知識庫、
  驗證來源檔案 SHA-256 雜湊與行號出處，並路由至專案自訂的 sub-skill。
  Claude Code 使用 /rag-harness-router；Codex 使用 $rag-harness-router。
---

# rag-harness-router

## 0. 明確停止要求優先
使用者明確要求停止時，本節優先於 §1–§5：自收到該要求起不新增任何工具操作（包括定位 harness、讀取設定、更新索引、查詢知識庫與交接讀檔）；收到要求前已啟動的操作，其結果返回不算新操作。簡短確認停止即可。

## 1. 定位 harness 與知識庫
讀取使用者組態檔 `~/.rag-harness.json`，取得以下欄位：
- `harness_path`：harness 根目錄路徑（若未設定，退回本檔所在目錄的上層目錄，仍無法定位則詢問使用者）。
- `profile_path`：專案 corpus profile 組態檔路徑。
- `kb_path`：本地知識庫目錄路徑。
- `db_path`：SQLite FTS5 索引資料庫路徑。

不得在 repo 追蹤檔案內硬編碼本機絕對路徑或專案私有資料。

## 2. 離線模式與來源可用性
- `RAG_HARNESS_OFFLINE=1` 時不得執行任何網路操作（如 `git fetch`、`git pull` 或遠端 API 呼叫），僅使用本地知識庫與索引資料庫。
- 允許線上更新且需同步知識庫時，僅在工作樹乾淨時更新；若工作樹有未提交修改，必須保留現況快照並明確揭露。
- 若 `kb_path` 或 `db_path` 不存在或無法讀取，揭露 `SOURCE_UNAVAILABLE` 或 `INDEX_UNAVAILABLE`，不得推測補齊內容。
- 知識優先序：以經來源驗證的知識庫與實際程式碼為準；工具自身的生成式 memory（auto-memory、`.remember` 等）僅視為 `UNVERIFIED` 線索，不得引用為正式依據。

## 3. 查詢與來源雜湊驗證
透過唯讀方式查詢知識庫並按需驗證來源出處：
- **唯讀 MCP 工具**（優先）：呼叫 `rag_query` 檢索條目（回傳已含每筆命中的 `verification_state` 與 `warnings`，並可選用 `mode="preview"`/`"expand"`、`compact` 及 `project` 搭配 `doc_id`/`chunk_id`/`entry_id`）。**不強制每次查詢無條件追加全庫 `rag_verify`**；應按需對目標 `doc_id`／`project` 呼叫 `rag_verify`（搭配 `include_citation_eligibility=true` 核對正式引用資格與雜湊，或以 `check_stale=true` 搭配非空 `corpora` 執行唯讀過期檢查）。
- **本機 CLI 工具**（無 MCP 時）：於 `harness_path` 執行：
  - `python3 setup/rag-lib/rag.py query --db <db_path> --text "<查詢字串>"`（可選 `--mode preview|expand`、`--compact`、`--project`、`--doc-id`、`--chunk-id`、`--entry-id`）
  - `python3 setup/rag-lib/rag.py verify --db <db_path>`（按需定向加 `--doc-id`、`--project`、`--citation-eligibility`、`--docs-path`、`--repo-path`，或 `--check-stale --corpus`）
- 遇到 `SOURCE_HASH_MISMATCH`、`LINES_OUT_OF_RANGE` 或 `SOURCE_UNAVAILABLE` 時，必須向使用者揭露狀態並以實際程式碼或原始來源檔為準。

## 4. Catalog（路由表）
專案導入時，於下表註冊自訂的 sub-skill（複製 `_skill-template.md` 建立，未建成階段以 `_placeholder-template.md` 占位）：

| 目標 skill | 使用時機 | 知識庫查詢 | 狀態 / Phase |
|---|---|:---:|:---:|
| `<project-task>.md` | （範例）專案自訂任務：填寫明確觸發條件與範圍 | required | 範例：已啟用 / Phase 1 |
| `<upcoming-task>.md` | （範例）尚未建成的階段任務，首行標記 `PHASE_NOT_AVAILABLE` | conditional | 範例：占位中 / Phase 2 |

路由規則：
1. 僅能從上表已註冊項目選擇目標 skill，不得臆造不存在的路徑。
2. 若目標檔內文首行（frontmatter 之後）為 `PHASE_NOT_AVAILABLE`，依該占位檔指示回覆，不得擅自以通用猜測替代。
3. 若尚未註冊任何實作 sub-skill 或使用者僅查詢通用知識庫資訊，可直接依 §3 查詢與驗證並遵守 `skills/shared/ai-operations.md` 作答。

## 5. 交接（固定三步）
輸出任何實質回覆前，必須依序完成以下三步（僅當 §0 明確要求立即停止時可省略）：
1. **讀憲章**：實際讀取 `skills/shared/ai-operations.md`。
2. **讀目標 sub-skill**：實際讀取 `skills/<Catalog 檔名>`（即使目標檔為 `PHASE_NOT_AVAILABLE` 占位檔或使用者僅要求路由資訊，仍須實際開檔）。
3. **查詢並按需核對知識庫**：依 Catalog 的「知識庫查詢」欄位，透過 `rag_query`（或 `setup/rag-lib/rag.py query`）檢索相關條目並檢視 `verification_state`／`warnings`，僅於正式引用、確認引用資格或排查異常時按需對目標 `doc_id`／`project` 呼叫 `rag_verify`（或 `verify --doc-id`）；`required` 為必做，`conditional` 僅於缺乏可驗證入口時執行。

以上路徑一律以 §1 定位的 `harness_path` 為基準，不得以目前工作目錄或外層安裝位置推算。讀取失敗時先核對根目錄與完整路徑並重讀一次；仍失敗則回報「交接未完成」並停止，不得宣稱已讀。本檔提及的摘要或檔名不算已讀，必須以工具實際開檔；預設不輸出內部讀取 trace。
