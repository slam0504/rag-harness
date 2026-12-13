---
title: "出處驗證綜合基準文件"
doc_id: "ACME-901"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "owner-spec.md"
    lines: "L1-L5"
    sha256: "__LOCAL_SHA256__"
    role: "confirmed-decision"
  - id: "S02"
    kind: "git_snapshot"
    repo: "acme/sample-repo"
    commit: "__GIT_COMMIT__"
    path: "mod01/sample.js"
    lines: "L1-L3"
    sha256: "__GIT_SHA256__"
    role: "confirmed-decision"
  - id: "S03"
    kind: "owner_statement"
    date: "2026-10-01"
    channel: "meeting"
    role: "confirmed-decision"
    summary: "Owner verbal confirmation for baseline"
---

## 總覽

本段落對應整份文件的全部來源，關鍵詞為 provenance_all_section 與繁體中文驗證。

## 條目清單

```decision
id: "ACME-DEC-901"
statement: "provenance_local_only 僅引用 local_owner_doc 來源"
status: "approved"
superseded_by: null
sources: [S01]
scope:
  area: "provenance"
```

```decision
id: "ACME-DEC-902"
statement: "provenance_git_only 僅引用 git_snapshot 來源"
status: "approved"
superseded_by: null
sources: [S02]
scope:
  area: "provenance"
```

```decision
id: "ACME-DEC-903"
statement: "provenance_owner_only 僅引用 owner_statement 來源"
status: "approved"
superseded_by: null
sources: [S03]
scope:
  area: "provenance"
```

```decision
id: "ACME-DEC-904"
statement: "provenance_mixed_entry 同時引用三種來源"
status: "approved"
superseded_by: null
sources: [S01, S02, S03]
scope:
  area: "provenance"
```
