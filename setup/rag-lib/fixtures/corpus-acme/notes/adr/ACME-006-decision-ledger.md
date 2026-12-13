---
title: "工程決策條目總帳"
doc_id: "ACME-006"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "acme-ledger-notes.md"
    lines: "L1-L30"
    role: "ledger"
---

# ACME-006：工程決策條目總帳

## 條目清單

```decision
id: "ACME-DEC-010"
statement: "初版測試暫存目錄允許寫入系統暫存路徑"
status: "superseded"
superseded_by: "ACME-DEC-011"
sources: [S01]
scope:
  area: "testing"
```

此條目已由 ACME-DEC-011 正式取代。

```decision
id: "ACME-DEC-011"
statement: "所有測試暫存檔必須寫入專案專用 scratch 目錄並於結束時清理"
status: "approved"
superseded_by: null
sources: [S01]
scope:
  area: "testing"
```

核准作為全專案測試隔離標準。

```decision
id: "ACME-DEC-012"
statement: "未來考量增加向量索引快照匯出功能"
status: "draft"
superseded_by: null
sources: [S01]
scope:
  area: "vector-index"
```

待後續評估效能後再行決定是否核准。
