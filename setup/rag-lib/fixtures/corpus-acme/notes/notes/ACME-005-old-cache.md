---
title: "舊版記憶體快取層停用公告"
doc_id: "ACME-005"
document_type: "note"
status: "deprecated"
owner: "acme-lead"
supersedes: []
---

# ACME-005：舊版記憶體快取層停用公告

## 停用原因

舊版單機記憶體快取層缺乏持久化與版本指紋檢查，已於新版引擎正式停用。

## 替代方案

所有新開發的離線檢索工具應直接使用支援重建交易與元資料指紋的後端介面。
