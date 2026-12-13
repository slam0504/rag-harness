---
title: "繁體中文與混合術語切詞筆記"
doc_id: "ACME-004"
document_type: "note"
status: "draft"
owner: "acme-team"
supersedes: []
---

# ACME-004：繁體中文與混合術語切詞設計筆記

## 觀察紀錄

在工程文件中常見「歸檔單」、「版本紀錄」、「SQLite 索引」等中英混排詞彙。採用 NFKC 正規化後，全形英數會先收斂為半形，接著再將連續 ASCII 字母與數字拆為完整詞彙，同時對每個 CJK 字元建立單字索引。

## 草稿提案

```decision
id: "ACME-DEC-003"
statement: "草稿階段建議對雙字以上中文查詢自動轉為相鄰或共現比對"
status: "draft"
superseded_by: null
sources: []
scope:
  area: "tokenizer"
```

本筆記仍處於草稿階段，尚未正式核准，不得覆蓋已核准規範的行為。
