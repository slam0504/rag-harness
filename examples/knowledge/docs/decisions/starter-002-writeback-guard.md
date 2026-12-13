---
title: "草稿回寫隔離與核准護欄決定"
doc_id: "starter-002"
document_type: "decision"
status: "approved"
owner: "tech-lead"
supersedes: []
sources:
  - id: "S01"
    kind: "owner_statement"
    date: "2026-10-01"
    channel: "design-review"
    role: "confirmed-decision"
    summary: "所有自動化產生的知識草稿必須先寫入隔離暫存區，並維持 draft 狀態等待人工審核。"
---

# starter-002：草稿回寫隔離與核准護欄決定

## 條目級決定

```decision
id: "starter-dec-001"
statement: "所有自動產出的知識草稿必須維持 draft 狀態並寫入 knowledge_roots 之外的隔離暫存目錄"
status: "approved"
superseded_by: null
sources: [S01]
scope:
  area: "writeback-guard"
```

## 實施說明

草稿檢查工具會在寫入磁碟前強制執行 `W001` 至 `W008` 護欄規則：拒絕直接以 `approved` 狀態寫回、攔截審核簽署欄位（`approved_by`、`approved_at`、`approval_ref`），並禁止將草稿寫入 `docs/` 等正式知識目錄。
