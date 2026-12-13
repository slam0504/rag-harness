---
title: "離線 RAG 索引與出處驗證架構決策"
doc_id: "starter-001"
document_type: "adr"
status: "approved"
owner: "maintainer"
supersedes: []
sources: []
---

# starter-001：離線 RAG 索引與出處驗證架構決策

## 背景與決策

本知識庫採用純 Python 標準庫實作的離線索引（offline RAG）架構，底層使用 SQLite FTS5 建立全文檢索資料庫，無需任何外部套件或網路連線即可完成索引建置與查詢。

針對中英文混排語料，檢索層支援英文詞彙大小寫不敏感比對以及中文單字元／詞組切分，確保搜尋「離線索引」、「FTS5」或「SQLite」時皆能穩定命中相關段落。

## 出處追溯（Provenance）

所有知識文件均可在 frontmatter 宣告 `sources`，並在查詢與驗證階段透過 provenance 模組核對 `local_owner_doc` 與 `git_snapshot` 的 SHA-256 雜湊及行號範圍，防止知識內容與原始程式碼或規格文件脫節。
