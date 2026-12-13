---
title: "離線索引重建與一致性檢查手冊"
doc_id: "ACME-003"
document_type: "runbook"
status: "approved"
owner: "acme-team"
supersedes: []
---

# ACME-003：索引重建維運手冊

## 事前準備

執行索引重建前，請確認工作目錄內所有 Markdown 檔案皆為 UTF-8 編碼、使用 LF 換行，且不包含任何未閉合的 frontmatter 區塊。若新增了沒有 frontmatter 的說明檔案，系統會將其列入 skipped 清單而不會中斷重建流程。

在多成員協作情境下，請務必於乾淨的工作樹狀態執行決定性檢查，確保相同語料在任何機器上產出的 `corpus_fingerprint` 與 chunk 序列完全一致。任何手動修改 DB 檔的行為都會破壞檢索一致性，必須立即透過完整重建來修復。

## 重建指令與檢查腳本

下列腳本故意設計為超過單一 chunk 上限的長圍欄區塊，用來驗證 chunking 引擎不會將圍欄區塊從中腰斬：

```bash
#!/usr/bin/env bash
set -euo pipefail

# Step 1: Verify workspace cleanliness and UTF-8 LF encoding before indexing.
WORKSPACE_ROOT="${1:-.}"
PROFILE_NAME="${2:-acme-notes}"
OUTPUT_DB="${3:-.scratch/acme/index.sqlite}"

echo "Checking corpus files under ${WORKSPACE_ROOT} for profile ${PROFILE_NAME}..."
echo "Validating frontmatter headers, doc_id uniqueness, and chunk determinism..."
echo "Verifying that no CRLF line endings or UTF-8 BOM markers exist in markdown sources..."
echo "Checking that excluded draft templates matching _*.md are skipped during directory walk..."
echo "Running dry-run verification pass one to collect baseline chunk identifiers and hashes..."
echo "Running dry-run verification pass two to confirm byte-for-byte reproducible outputs..."
echo "Comparing pass one and pass two outputs across documents, chunks, and skipped lists..."
echo "Writing temporary SQLite index artifact and validating FTS5 virtual table availability..."
echo "Checking engine ownership marker before performing atomic rename to target database path..."
echo "Running post-build smoke queries across approved, draft, superseded, and deprecated notes..."
echo "Verifying that inactive statuses remain excluded unless include_inactive flag is enabled..."
echo "Verifying that approved superseding documents correctly mark replaced targets in output..."
echo "Checking CJK single-character tokenization hits for Traditional Chinese technical terms..."
echo "Checking ASCII case-insensitive token hits and special FTS5 character escaping safety..."
echo "Validating canonical JSON serialization with 6-decimal float rounding and sorted keys..."
echo "Done: offline index rebuild and consistency verification completed cleanly."
```

## 故障排除

當 `load_corpus` 回報 `PROFILE_VIOLATION` 時，請依錯誤訊息列出的相對路徑逐檔修補欄位，切勿使用絕對路徑作為設定值。

若出現重複的 `doc_id`，請確認各份文件是否誤用了相同的識別碼，並重新指定唯一編號後再重建索引。
