---
title: "改用 SQLite FTS5 作為離線檢索後端"
doc_id: "ACME-002"
document_type: "adr"
status: "approved"
owner: "acme-lead"
supersedes: ["ACME-001"]
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "acme-fts5-benchmark.md"
    lines: "L10-L45"
    role: "benchmark"
---

# ACME-002：SQLite FTS5 離線檢索架構

## 動機與需求

知識庫包含大量繁體中文與技術名詞混合內容，需要決定性的離線全文索引與可重複重現的排序結果。

## 正式決策

```decision
id: "ACME-DEC-002"
statement: "採用內建 SQLite FTS5 搭配單字 CJK 與 ASCII 混合切詞建置決定性離線索引"
status: "approved"
superseded_by: null
sources: [S01]
scope:
  area: "search-engine"
```

## 切詞器範例實作

```python
def tokenize_preview(text: str) -> list[str]:
    """示範單字切分與 ASCII 詞彙正規化。"""
    tokens: list[str] = []
    for ch in text.lower():
        if "\u4e00" <= ch <= "\u9fff":
            tokens.append(ch)
    return tokens
```

此範例程式碼區塊不屬於 `decision` 語言，應保留於一般 `section` chunk 中。
