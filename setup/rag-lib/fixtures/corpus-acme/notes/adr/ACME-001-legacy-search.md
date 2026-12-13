---
title: "採用純文字掃描進行筆記檢索"
doc_id: "ACME-001"
document_type: "adr"
status: "superseded"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "acme-search-v1.md"
    lines: "L1-L20"
    role: "legacy-decision"
---

# ACME-001：早期純文字掃描方案

## 背景說明

早期筆記數量少於百份，檢索採用單純的逐檔字串比對。

## 決策結果

```decision
id: "ACME-DEC-001"
statement: "初期以逐檔掃描關鍵字作為暫行檢索方式"
status: "superseded"
superseded_by: "ACME-DEC-002"
sources: [S01]
scope:
  area: "search-engine"
```

隨著文件數量成長與繁體中文查詢需求增加，此方案已由 ACME-002 取代。
