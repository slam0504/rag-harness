"""Corpus scanning, frontmatter parsing, profile validation, and chunking (pure stdlib)."""

from __future__ import annotations

from collections.abc import Sequence
import fnmatch
import hashlib
import os
import posixpath
from typing import Any

from ragcore import profile as profile_mod
from ragcore.chunking import chunk_document
from ragcore.contracts import (
    Chunk,
    Document,
    ERR_CONFIG_ERROR,
    ERR_CORPUS_PARSE_ERROR,
    ERR_PROFILE_INVALID,
    ERR_PROFILE_VIOLATION,
    RagError,
)
from ragcore.profile import validate_frontmatter, validate_profile

from . import yamlsubset

CORPUS_PARSER_VERSION: int = 1
CHUNKING_RULE_VERSION: int = 2


def _match_glob(rel_posix_path: str, pattern: str) -> bool:
    """Match a POSIX relative path against a glob pattern supporting `**` segments."""
    clean_pat = pattern.strip("/")
    if not clean_pat:
        return False
    path_parts = [p for p in rel_posix_path.split("/") if p]
    pat_parts = [p for p in clean_pat.split("/") if p]
    memo: dict[tuple[int, int], bool] = {}

    def _dp(i: int, j: int) -> bool:
        key = (i, j)
        if key in memo:
            return memo[key]
        if j == len(pat_parts):
            res = i == len(path_parts)
        elif pat_parts[j] == "**":
            res = _dp(i, j + 1) or (i < len(path_parts) and _dp(i + 1, j))
        else:
            res = (
                i < len(path_parts)
                and fnmatch.fnmatchcase(path_parts[i], pat_parts[j])
                and _dp(i + 1, j + 1)
            )
        memo[key] = res
        return res

    return _dp(0, 0)


def _matches_any(rel_posix_path: str, patterns: Sequence[str]) -> bool:
    return any(_match_glob(rel_posix_path, pat) for pat in patterns)


def _scan_knowledge_files(
    root: str,
    knowledge_roots: Sequence[str],
    doc_globs: Sequence[str],
    exclude_globs: Sequence[str],
) -> list[tuple[str, str]]:
    """Return sorted `(rel_path_from_root, abs_path)` pairs matching profile globs."""
    root_real = os.path.realpath(root)
    discovered: dict[str, str] = {}

    for raw_kr in sorted(knowledge_roots):
        kr_rel = raw_kr.strip("/")
        kr_abs = os.path.join(root, *kr_rel.split("/")) if kr_rel else root
        kr_real = os.path.realpath(kr_abs)
        if kr_real != root_real and not kr_real.startswith(root_real + os.sep):
            raise RagError(
                ERR_CONFIG_ERROR, f"knowledge root escapes corpus root: {kr_rel}"
            )
        if not os.path.isdir(kr_abs):
            raise RagError(ERR_CONFIG_ERROR, f"knowledge root not found: {kr_rel}")

        def _walk(curr_abs: str, rel_sub_parts: list[str]) -> None:
            try:
                entries = sorted(os.listdir(curr_abs))
            except OSError as exc:
                rel_dir = (
                    posixpath.join(kr_rel, *rel_sub_parts)
                    if kr_rel
                    else posixpath.join(*rel_sub_parts)
                )
                raise RagError(
                    ERR_CORPUS_PARSE_ERROR,
                    f"cannot list directory {rel_dir or '.'}: {type(exc).__name__}",
                ) from exc

            dirs: list[str] = []
            files: list[str] = []
            for name in entries:
                entry_abs = os.path.join(curr_abs, name)
                if os.path.isdir(entry_abs) and not os.path.islink(entry_abs):
                    dirs.append(name)
                elif os.path.isfile(entry_abs):
                    files.append(name)

            for fname in files:
                rel_within_kr = posixpath.join(*rel_sub_parts, fname) if rel_sub_parts else fname
                if not _matches_any(rel_within_kr, doc_globs):
                    continue
                if _matches_any(rel_within_kr, exclude_globs):
                    continue
                rel_from_root = (
                    posixpath.join(kr_rel, rel_within_kr) if kr_rel else rel_within_kr
                )
                discovered.setdefault(rel_from_root, os.path.join(curr_abs, fname))

            for dname in dirs:
                _walk(os.path.join(curr_abs, dname), [*rel_sub_parts, dname])

        _walk(kr_abs, [])

    return [(rel_path, discovered[rel_path]) for rel_path in sorted(discovered)]


def _split_frontmatter(
    rel_path: str, text: str
) -> tuple[dict[str, Any] | None, str]:
    """Split frontmatter and body. Returns `(None, text)` when no leading `---` exists."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0] != "---":
        return None, normalized

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx] == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise RagError(
            ERR_CORPUS_PARSE_ERROR, f"unterminated frontmatter in {rel_path}"
        )

    fm_raw = "\n".join(lines[1:end_idx])
    try:
        fm = yamlsubset.parse(fm_raw)
    except yamlsubset.YamlError as exc:
        raise RagError(
            ERR_CORPUS_PARSE_ERROR,
            f"invalid frontmatter in {rel_path}: line {1 + exc.line}: {exc.message}",
        ) from exc

    if not isinstance(fm, dict):
        raise RagError(
            ERR_CORPUS_PARSE_ERROR,
            f"invalid frontmatter in {rel_path}: expected mapping",
        )

    body = "\n".join(lines[end_idx + 1 :])
    return fm, body


def _normalize_sources(rel_path: str, raw_sources: Any) -> list[dict[str, Any]]:
    if raw_sources is None:
        return []
    if not isinstance(raw_sources, list):
        raise RagError(
            ERR_CORPUS_PARSE_ERROR, f"invalid 'sources' field in {rel_path}: expected list"
        )
    out: list[dict[str, Any]] = []
    for item in raw_sources:
        if not isinstance(item, dict):
            raise RagError(
                ERR_CORPUS_PARSE_ERROR,
                f"invalid 'sources' item in {rel_path}: expected mapping",
            )
        out.append(dict(item))
    return out


def _normalize_supersedes(rel_path: str, raw_supersedes: Any) -> list[str]:
    if raw_supersedes is None:
        return []
    if not isinstance(raw_supersedes, list):
        raise RagError(
            ERR_CORPUS_PARSE_ERROR,
            f"invalid 'supersedes' field in {rel_path}: expected list",
        )
    out: list[str] = []
    for item in raw_supersedes:
        if not isinstance(item, str):
            raise RagError(
                ERR_CORPUS_PARSE_ERROR,
                f"invalid 'supersedes' item in {rel_path}: expected string",
            )
        out.append(item)
    return out


def _build_manifest_dict(
    profile_obj: dict[str, Any], files_list: list[dict[str, str]]
) -> dict[str, Any]:
    return {
        "project_id": str(profile_obj["project_id"]),
        "profile_sha256": profile_mod.canonical_profile_digest(profile_obj),
        "parser_version": int(CORPUS_PARSER_VERSION),
        "chunking_version": int(CHUNKING_RULE_VERSION),
        "profile_rule_version": int(profile_mod.PROFILE_RULE_VERSION),
        "files": files_list,
    }


def load_corpus(
    profile: dict[str, Any], root: str, *, include_manifest: bool = False
) -> dict[str, Any]:
    """Load, validate, and chunk all corpus documents under `root` for `profile`."""
    profile_errs = validate_profile(profile)
    if profile_errs:
        raise RagError(
            ERR_PROFILE_INVALID,
            f"invalid profile: {'; '.join(profile_errs)}",
            details=profile_errs,
        )

    if not isinstance(root, str) or not root or not os.path.isdir(root):
        raise RagError(ERR_CONFIG_ERROR, "corpus root directory not found")

    project_id = str(profile["project_id"])
    matched_files = _scan_knowledge_files(
        root,
        profile["knowledge_roots"],
        profile["doc_globs"],
        profile["exclude_globs"],
    )

    skipped: list[dict[str, str]] = []
    parsed_records: list[tuple[str, dict[str, Any], str]] = []
    accumulated_violations: list[tuple[str, str]] = []
    files_list: list[dict[str, str]] = []

    for rel_path, abs_path in matched_files:
        try:
            with open(abs_path, "rb") as handle:
                raw_bytes = handle.read()
            file_sha = hashlib.sha256(raw_bytes).hexdigest()
            raw_text = raw_bytes.decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise RagError(
                ERR_CORPUS_PARSE_ERROR,
                f"cannot read corpus file {rel_path}: {type(exc).__name__}",
            ) from exc

        files_list.append({"path": rel_path, "sha256": file_sha})

        fm, body = _split_frontmatter(rel_path, raw_text)
        if fm is None:
            skipped.append({"path": rel_path, "reason": "NO_FRONTMATTER"})
            continue

        violations = validate_frontmatter(profile, fm)
        if violations:
            for violation in violations:
                accumulated_violations.append((rel_path, violation))
            continue

        parsed_records.append((rel_path, fm, body))

    if accumulated_violations:
        sorted_violations = sorted(accumulated_violations)
        details = [
            f"{rel_path}: {violation}" for rel_path, violation in sorted_violations
        ]
        raise RagError(
            ERR_PROFILE_VIOLATION,
            "; ".join(details),
            details=details,
        )

    seen_doc_ids: dict[str, str] = {}
    doc_bodies: list[tuple[Document, str]] = []

    for rel_path, fm, body in parsed_records:
        doc_id = str(fm["doc_id"])
        if doc_id in seen_doc_ids:
            raise RagError(
                ERR_CORPUS_PARSE_ERROR,
                f"duplicate doc_id '{doc_id}' in {rel_path} (already in {seen_doc_ids[doc_id]})",
            )
        seen_doc_ids[doc_id] = rel_path

        doc = Document(
            project=project_id,
            doc_id=doc_id,
            path=rel_path,
            title=str(fm["title"]),
            document_type=str(fm["document_type"]),
            status=str(fm["status"]),
            owner=str(fm["owner"]),
            sources=_normalize_sources(rel_path, fm.get("sources")),
            supersedes=_normalize_supersedes(rel_path, fm.get("supersedes")),
            fm=dict(fm),
        )
        doc_bodies.append((doc, body))

    doc_bodies.sort(key=lambda pair: (pair[0].project, pair[0].doc_id))

    chunk_cfg = profile.get("chunking") or {}
    max_chars = int(chunk_cfg.get("max_chars", 1200))
    fenced_entry_langs = tuple(chunk_cfg.get("fenced_entry_langs") or ())
    split_tables = bool(chunk_cfg.get("split_tables", False))

    documents: list[Document] = []
    chunks: list[Chunk] = []
    for doc, body in doc_bodies:
        documents.append(doc)
        chunks.extend(
            chunk_document(
                doc,
                body,
                max_chars=max_chars,
                fenced_entry_langs=fenced_entry_langs,
                split_tables=split_tables,
            )
        )

    skipped.sort(key=lambda item: item["path"])
    result: dict[str, Any] = {
        "documents": documents,
        "chunks": chunks,
        "skipped": skipped,
    }
    if include_manifest:
        result["manifest"] = _build_manifest_dict(profile, files_list)
    return result


def collect_corpus_manifest(profile_obj: dict[str, Any], root: str) -> dict[str, Any]:
    """Collect a deterministic, path-free raw input manifest for `profile_obj` at `root`."""
    profile_errs = validate_profile(profile_obj)
    if profile_errs:
        raise RagError(
            ERR_PROFILE_INVALID,
            f"invalid profile: {'; '.join(profile_errs)}",
            details=profile_errs,
        )

    if not isinstance(root, str) or not root or not os.path.isdir(root):
        raise RagError(ERR_CONFIG_ERROR, "corpus root directory not found")

    matched_files = _scan_knowledge_files(
        root,
        profile_obj["knowledge_roots"],
        profile_obj["doc_globs"],
        profile_obj["exclude_globs"],
    )

    files_list: list[dict[str, str]] = []
    for rel_path, abs_path in matched_files:
        try:
            with open(abs_path, "rb") as handle:
                file_sha = hashlib.sha256(handle.read()).hexdigest()
        except OSError as exc:
            raise RagError(
                ERR_CORPUS_PARSE_ERROR,
                f"cannot read corpus file {rel_path}: {type(exc).__name__}",
            ) from exc
        files_list.append({"path": rel_path, "sha256": file_sha})

    return _build_manifest_dict(profile_obj, files_list)
