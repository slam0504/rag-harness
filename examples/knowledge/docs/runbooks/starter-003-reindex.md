---
title: "知識庫索引重建、查詢與驗證手冊"
doc_id: "starter-003"
document_type: "runbook"
status: "approved"
owner: "maintainer"
supersedes: []
sources: []
---

# starter-003：知識庫索引重建、查詢與驗證手冊

## 重建離線索引

當知識庫文件新增或更新後，使用內建 `starter` profile 重建 SQLite FTS5 索引資料庫：

```bash
python3 setup/rag-lib/rag.py index --db .scratch/starter.sqlite --corpus starter:examples/knowledge
```

重建過程具備決定性（deterministic），相同語料在多次重建下會產生完全一致的 `fingerprint` 與 chunk 序列，且具備引擎標記防誤覆寫保護。

## 查詢與出處驗證

執行關鍵字查詢並同時檢視出處驗證狀態：

```bash
python3 setup/rag-lib/rag.py query --db .scratch/starter.sqlite --text "離線索引 FTS5"
```

若要針對全庫所有文件執行唯讀 provenance 出處檢查，可執行 `verify` 子命令：

```bash
python3 setup/rag-lib/rag.py verify --db .scratch/starter.sqlite
```

當文件包含 `local_owner_doc` 或 `git_snapshot` 來源時，可搭配 `--docs-path` 與 `--repo-path` 參數，或透過 `config_binding` 指定的設定檔解析對應路徑。
