"""Source provenance path resolution and verification via sourceverify (stdlib only)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import os
import json
from typing import Any

from ragcore.contracts import (
    STATE_NOT_APPLICABLE,
    STATE_SOURCE_UNAVAILABLE,
    STATE_VERIFIED,
    VERIFICATION_PRIORITY,
    Document,
    aggregate_verification_state,
)

from . import sourceverify


def _doc_field(doc: Document | Mapping[str, Any], name: str, default: Any = None) -> Any:
    if isinstance(doc, Mapping):
        return doc.get(name, default)
    return getattr(doc, name, default)


def _safe_label(path_str: str) -> str:
    """Strip directory and drive components so local absolute paths never leak."""
    trimmed = (path_str or "").rstrip("/\\")
    if not trimmed:
        return ""
    base = trimmed.replace("\\", "/").rsplit("/", 1)[-1]
    if len(base) >= 2 and base[1] == ":" and base[0].isalpha():
        base = base[2:]
    return base


def _looks_absolute_path(val: str) -> bool:
    if not val:
        return False
    if os.path.isabs(val) or val.startswith(("/", "\\")):
        return True
    if len(val) >= 2 and val[1] == ":" and val[0].isalpha():
        return True
    return False


def _abs_roots(docs_path: str | None, repo_path: str | None) -> tuple[str, ...]:
    roots: list[str] = []
    for raw in (docs_path, repo_path):
        if isinstance(raw, str) and raw:
            if _looks_absolute_path(raw):
                roots.append(raw)
            abs_raw = os.path.abspath(raw)
            if abs_raw not in roots:
                roots.append(abs_raw)
    return tuple(roots)


def _sanitize_rel_path(
    value: Any,
    docs_path: str | None = None,
    repo_path: str | None = None,
) -> Any:
    if value is None:
        return None
    if not isinstance(value, str):
        return str(value)
    if _looks_absolute_path(value):
        return _safe_label(value)
    for root in _abs_roots(docs_path, repo_path):
        if root in value:
            return _safe_label(value)
    return value


def _sanitize_verification(
    raw_verification: Mapping[str, Any],
    docs_path: str | None,
    repo_path: str | None,
) -> dict[str, Any]:
    """Return a sanitized copy of sourceverify output without absolute local paths."""
    cleaned: dict[str, Any] = {}
    abs_roots = _abs_roots(docs_path, repo_path)
    for key, val in raw_verification.items():
        if key == "path" and isinstance(val, str):
            cleaned[key] = _sanitize_rel_path(val, docs_path, repo_path)
        elif isinstance(val, str):
            sanitized = val
            for root in abs_roots:
                if root in sanitized:
                    sanitized = sanitized.replace(root, "<path>")
            if _looks_absolute_path(sanitized):
                sanitized = _safe_label(sanitized)
            cleaned[key] = sanitized
        else:
            cleaned[key] = val

    state = cleaned.get("state")
    if not isinstance(state, str) or state not in VERIFICATION_PRIORITY:
        cleaned["state"] = STATE_SOURCE_UNAVAILABLE
    return cleaned


def _read_config_json(cfg_file: str) -> Mapping[str, Any] | None:
    cfg_path = os.path.expanduser(cfg_file)
    try:
        with open(cfg_path, "r", encoding="utf-8") as handle:
            parsed = json.load(handle)
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return parsed if isinstance(parsed, Mapping) else None


def resolve_source_paths(
    profile_meta: Mapping[str, Any] | None,
    docs_path: str | None = None,
    repo_path: str | None = None,
) -> tuple[str | None, str | None]:
    """Resolve `(docs_path, repo_path)` in contract order: explicit -> config_binding -> None.

    Missing or unreadable config files quietly fall back to `None` so `sourceverify`
    reports `SOURCE_UNAVAILABLE` rather than raising exceptions.
    """
    resolved_docs: str | None = (
        os.path.expanduser(docs_path)
        if isinstance(docs_path, str) and docs_path.strip()
        else None
    )
    resolved_repo: str | None = (
        os.path.expanduser(repo_path)
        if isinstance(repo_path, str) and repo_path.strip()
        else None
    )

    if resolved_docs is not None and resolved_repo is not None:
        return resolved_docs, resolved_repo

    if not isinstance(profile_meta, Mapping):
        return resolved_docs, resolved_repo

    binding = profile_meta.get("config_binding")
    if not isinstance(binding, Mapping):
        return resolved_docs, resolved_repo

    cfg_file = binding.get("file")
    if not isinstance(cfg_file, str) or not cfg_file.strip():
        return resolved_docs, resolved_repo

    cfg = _read_config_json(cfg_file)
    if cfg is None:
        return resolved_docs, resolved_repo

    docs_key = binding.get("docs_path_key")
    if resolved_docs is None and isinstance(docs_key, str) and docs_key:
        raw_docs = cfg.get(docs_key)
        if isinstance(raw_docs, str) and raw_docs.strip():
            resolved_docs = os.path.expanduser(raw_docs)

    repo_key = binding.get("repo_path_key")
    if resolved_repo is None and isinstance(repo_key, str) and repo_key:
        raw_repo = cfg.get(repo_key)
        if isinstance(raw_repo, str) and raw_repo.strip():
            resolved_repo = os.path.expanduser(raw_repo)

    return resolved_docs, resolved_repo


def _build_source_record(
    src: Mapping[str, Any],
    docs_path: str | None,
    repo_path: str | None,
    *,
    cache: sourceverify.GitSnapshotCache | None = None,
) -> tuple[dict[str, Any], str]:
    raw_verification = sourceverify.verify_source(
        dict(src), docs_path, repo_path, cache=cache
    )
    verification = _sanitize_verification(
        raw_verification if isinstance(raw_verification, Mapping) else {},
        docs_path,
        repo_path,
    )
    state = str(verification["state"])
    record = {
        "id": src.get("id"),
        "kind": src.get("kind"),
        "ref": _sanitize_rel_path(src.get("ref"), docs_path, repo_path),
        "path": _sanitize_rel_path(src.get("path"), docs_path, repo_path),
        "commit": src.get("commit"),
        "lines": src.get("lines"),
        "role": src.get("role"),
        "verification": verification,
    }
    return record, state


def verify_document(
    doc: Document | Mapping[str, Any],
    docs_path: str | None,
    repo_path: str | None,
    source_ids: Sequence[str] | None = None,
    *,
    cache: sourceverify.GitSnapshotCache | None = None,
) -> dict[str, Any]:
    """Verify declared sources for a document (or an entry's `source_ids` subset).

    Every source whose verification state is neither `verified` nor `not-applicable`
    produces a warning entry `{"code": state, "doc_id": doc_id, "source_id": sid}`.
    """
    project = str(_doc_field(doc, "project", "") or "")
    doc_id = str(_doc_field(doc, "doc_id", "") or "")
    raw_sources = _doc_field(doc, "sources", ()) or ()

    doc_sources: list[Mapping[str, Any]] = [
        item for item in raw_sources if isinstance(item, Mapping)
    ]

    verified_sources: list[dict[str, Any]] = []
    states: list[str] = []
    warnings: list[dict[str, str]] = []

    if source_ids is not None:
        by_id: dict[str, Mapping[str, Any]] = {}
        for item in doc_sources:
            sid = item.get("id")
            if isinstance(sid, str) and sid and sid not in by_id:
                by_id[sid] = item

        seen_ids: set[str] = set()
        for raw_sid in source_ids:
            if not isinstance(raw_sid, str) or not raw_sid or raw_sid in seen_ids:
                continue
            seen_ids.add(raw_sid)
            if raw_sid in by_id:
                record, state = _build_source_record(
                    by_id[raw_sid], docs_path, repo_path, cache=cache
                )
            else:
                state = STATE_SOURCE_UNAVAILABLE
                record = {
                    "id": raw_sid,
                    "kind": None,
                    "ref": None,
                    "path": None,
                    "commit": None,
                    "lines": None,
                    "role": None,
                    "verification": {
                        "state": STATE_SOURCE_UNAVAILABLE,
                        "reason": "source-not-declared",
                    },
                }
            verified_sources.append(record)
            states.append(state)
            if state not in (STATE_VERIFIED, STATE_NOT_APPLICABLE):
                warnings.append(
                    {"code": state, "doc_id": doc_id, "source_id": raw_sid}
                )
    else:
        for src in doc_sources:
            record, state = _build_source_record(src, docs_path, repo_path, cache=cache)
            sid = str(src.get("id") or "")
            verified_sources.append(record)
            states.append(state)
            if state not in (STATE_VERIFIED, STATE_NOT_APPLICABLE):
                warnings.append(
                    {"code": state, "doc_id": doc_id, "source_id": sid}
                )

    agg_state = aggregate_verification_state(states)
    return {
        "project": project,
        "doc_id": doc_id,
        "sources": verified_sources,
        "verification_state": agg_state,
        "warnings": warnings,
    }
