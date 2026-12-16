#!/usr/bin/env python3
"""Teamwork-workflow adapter CLI for generic-rag (pure Python 3.9+ stdlib)."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
import json
import os
import re
import sqlite3
import sys
from typing import Any, NoReturn

_TEAMWORK_DIR = os.path.dirname(os.path.abspath(__file__))
_RAG_LIB_DIR = os.path.abspath(os.path.join(_TEAMWORK_DIR, ".."))
_HARNESS_ROOT = os.path.abspath(os.path.join(_RAG_LIB_DIR, "..", ".."))

if _RAG_LIB_DIR not in sys.path:
    sys.path.insert(0, _RAG_LIB_DIR)

from ragcore import corpus as corpus_mod  # noqa: E402
from ragcore import profile as profile_mod  # noqa: E402
from ragcore import service, writeback  # noqa: E402
from ragcore.contracts import (  # noqa: E402
    CHUNK_KIND_FENCED_ENTRY,
    ERR_CORPUS_PARSE_ERROR,
    ERR_INDEX_UNAVAILABLE,
    ERR_SOURCE_UNAVAILABLE,
    ERR_USAGE_ERROR,
    EXIT_OK,
    EXIT_VERIFY_FAILED,
    PRESENTATION_ACTIVE,
    PRESENTATION_SUPERSEDED,
    STATE_LINES_OUT_OF_RANGE,
    STATE_NOT_APPLICABLE,
    STATE_SOURCE_HASH_MISMATCH,
    STATE_SOURCE_UNAVAILABLE,
    STATE_VERIFIED,
    RagError,
    canonical_json,
)
from ragcore.storage_sqlite import ENGINE_MARKER, SqliteFtsStorage  # noqa: E402

_DEFAULT_INACTIVE_STATUSES: tuple[str, ...] = (
    "superseded",
    "deprecated",
    "historical",
)

_WIN_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:[\\/]")
_ABS_PATH_TOKEN_RE = re.compile(
    r"(?:^|(?<=[\s'\"`=:(]))(?:[A-Za-z]:[\\/][^\s'\"`]+|/(?:[^\s/'\"`]+/)+[^\s/'\"`]*)"
)

_DOC_MARKER_RE = re.compile(r"\[doc:\s*([A-Za-z0-9][A-Za-z0-9._-]*)\]")
_DOC_JSON_RE = re.compile(
    r"[\"']doc_id[\"']\s*:\s*[\"']([A-Za-z0-9][A-Za-z0-9_.-]*)[\"']"
)
_DOC_KV_RE = re.compile(
    r"(?:^|[\s(`\"'\[{])doc_id\s*[:=]\s*[\"`']?([A-Za-z0-9][A-Za-z0-9_.-]*)[\"`']?",
    re.MULTILINE,
)
_BARE_UPPER_DOC_RE = re.compile(
    r"(?<![A-Za-z0-9_-])([A-Z]{2,}(?:-[A-Z0-9]+)*-[0-9]{2,})(?![A-Za-z0-9_-])"
)
_IGNORED_TECH_TOKENS: frozenset[str] = frozenset(
    {
        "AES-128",
        "AES-256",
        "CRC-32",
        "HTTP-1",
        "HTTP-2",
        "ISO-8601",
        "RSA-2048",
        "RSA-4096",
        "SHA-1",
        "SHA-224",
        "SHA-256",
        "SHA-384",
        "SHA-512",
        "TLS-1",
        "UTF-8",
        "UTF-16",
        "UTF-32",
    }
)


def _safe_label(path_str: str) -> str:
    trimmed = (path_str or "").rstrip("/\\")
    if not trimmed:
        return "<index>"
    base = trimmed.replace("\\", "/").rsplit("/", 1)[-1]
    if len(base) >= 2 and base[1] == ":" and base[0].isalpha():
        base = base[2:]
    return base or "<index>"


def _looks_absolute(token: str) -> bool:
    if not token:
        return False
    return (
        token.startswith("/")
        or token.startswith("\\")
        or bool(_WIN_DRIVE_PREFIX_RE.match(token))
        or os.path.isabs(token)
    )


def _add_sensitive_candidate(candidates: set[str], raw: str) -> None:
    if not raw or len(raw) <= 1 or not _looks_absolute(raw):
        return
    candidates.add(raw)
    candidates.add(os.path.abspath(raw))
    candidates.add(os.path.realpath(raw))


def _sanitize_text(text: str, sensitive_paths: Sequence[str] = ()) -> str:
    """Collapse text to one line and redact absolute filesystem paths."""
    clean = " ".join(text.splitlines()).strip()
    candidates: set[str] = set()
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = ""
    for base in (
        cwd,
        _TEAMWORK_DIR,
        _RAG_LIB_DIR,
        _HARNESS_ROOT,
        os.environ.get("TMPDIR", ""),
        os.environ.get("TEMP", ""),
        os.environ.get("TMP", ""),
    ):
        _add_sensitive_candidate(candidates, base)

    for raw in sensitive_paths:
        if not raw:
            continue
        _add_sensitive_candidate(candidates, raw)
        for eq_part in raw.split("="):
            _add_sensitive_candidate(candidates, eq_part)
            for colon_part in eq_part.split(":"):
                _add_sensitive_candidate(candidates, colon_part)

    for item in sorted(candidates, key=len, reverse=True):
        if item and len(item) > 1:
            clean = clean.replace(item, "<path>")

    clean = _ABS_PATH_TOKEN_RE.sub("<path>", clean)
    return clean


class _ContractArgumentParser(argparse.ArgumentParser):
    """ArgumentParser converting syntax errors into single-line RagError."""

    def __init__(
        self,
        *args: Any,
        sensitive_paths: Sequence[str] = (),
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self._sensitive_paths: list[str] = list(sensitive_paths)

    def error(self, message: str) -> NoReturn:
        paths = self._sensitive_paths or sys.argv[1:]
        raise RagError(ERR_USAGE_ERROR, _sanitize_text(message, paths))


def _add_common_source_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--project", default=None, help="Optional project ID filter.")
    parser.add_argument(
        "--docs-path",
        dest="docs_path",
        default=None,
        help="Override local owner docs directory.",
    )
    parser.add_argument(
        "--repo-path",
        dest="repo_path",
        default=None,
        help="Override git repository path for snapshot verification.",
    )


def build_parser(sensitive_paths: Sequence[str] = ()) -> argparse.ArgumentParser:
    """Build the teamwork adapter CLI parser for the 5 role subcommands."""
    parser = _ContractArgumentParser(
        prog="tw_adapter.py",
        description="Role-oriented RAG adapter for teamwork-workflow.",
        sensitive_paths=sensitive_paths,
    )
    sub = parser.add_subparsers(dest="command")

    p_exp = sub.add_parser(
        "explorer",
        prog="tw_adapter.py explorer",
        help="Query index and return hits with provenance verification state.",
    )
    p_exp.add_argument("--db", required=True, help="SQLite index database path.")
    p_exp.add_argument("--text", required=True, help="Search query text.")
    p_exp.add_argument("--limit", type=int, default=10, help="Maximum hits.")
    _add_common_source_args(p_exp)

    p_plan = sub.add_parser(
        "planner",
        prog="tw_adapter.py planner",
        help="Split query hits into approved active constraints and excluded items.",
    )
    p_plan.add_argument("--db", required=True, help="SQLite index database path.")
    p_plan.add_argument("--text", required=True, help="Search query text.")
    p_plan.add_argument("--limit", type=int, default=10, help="Maximum hits.")
    _add_common_source_args(p_plan)

    p_build = sub.add_parser(
        "builder",
        prog="tw_adapter.py builder",
        help="Preflight cited doc_ids for existence, supersede state, and provenance.",
    )
    p_build.add_argument("--db", required=True, help="SQLite index database path.")
    p_build.add_argument(
        "--doc-id",
        dest="doc_ids",
        action="append",
        required=True,
        help="Cited document ID to verify (repeatable).",
    )
    p_build.add_argument(
        "--strict-citation",
        action="store_true",
        default=False,
        dest="strict_citation",
        help="Enforce strict citation eligibility for documents and embedded entries.",
    )
    _add_common_source_args(p_build)

    p_aud = sub.add_parser(
        "auditor",
        prog="tw_adapter.py auditor",
        help="Extract doc_id citations from a report and verify provenance/supersede state.",
    )
    p_aud.add_argument("--db", required=True, help="SQLite index database path.")
    p_aud.add_argument("--report", required=True, help="Audit report markdown/text file.")
    p_aud.add_argument(
        "--strict-citation",
        action="store_true",
        default=False,
        dest="strict_citation",
        help="Enforce strict citation eligibility for documents and embedded entries.",
    )
    _add_common_source_args(p_aud)

    p_sent = sub.add_parser(
        "sentinel",
        prog="tw_adapter.py sentinel",
        help="Validate a staged draft against W001-W008 writeback rules.",
    )
    p_sent.add_argument("--profile", required=True, help="Profile name or JSON path.")
    p_sent.add_argument("--file", required=True, help="Draft markdown file path.")
    p_sent.add_argument("--staging-dir", dest="staging_dir", default=None, help="Staging dir.")
    p_sent.add_argument("--corpus-root", dest="corpus_root", default=None, help="Corpus root.")
    p_sent.add_argument("--repo-root", dest="repo_root", default=None, help="Repository root.")

    return parser


def _open_readonly_storage(db_path: str) -> tuple[SqliteFtsStorage, dict[str, Any]]:
    if not isinstance(db_path, str) or not db_path.strip():
        raise RagError(ERR_INDEX_UNAVAILABLE, "index database path is required")
    label = _safe_label(db_path)
    if db_path != ":memory:" and not os.path.isfile(db_path):
        raise RagError(ERR_INDEX_UNAVAILABLE, f"index database unavailable: {label}")
    storage = SqliteFtsStorage(db_path, read_only=True)
    try:
        meta_dict = storage.meta()
        if not isinstance(meta_dict, Mapping) or meta_dict.get("engine") != ENGINE_MARKER:
            raise RagError(ERR_INDEX_UNAVAILABLE, f"invalid index database: {label}")
        return storage, dict(meta_dict)
    except Exception:
        storage.close()
        raise


def _project_policy(
    profiles_meta: Mapping[str, Any], project: str
) -> tuple[str, tuple[str, ...]]:
    raw_pmeta = profiles_meta.get(project)
    pmeta = raw_pmeta if isinstance(raw_pmeta, Mapping) else {}
    approved = pmeta.get("approved_status")
    approved_status = approved if isinstance(approved, str) and approved else "approved"
    raw_inactive = pmeta.get("inactive_statuses")
    if isinstance(raw_inactive, (list, tuple, set)):
        inactive_statuses = tuple(
            item for item in raw_inactive if isinstance(item, str) and item
        )
    else:
        inactive_statuses = _DEFAULT_INACTIVE_STATUSES
    return approved_status, inactive_statuses


def _doc_superseded_by(
    meta_dict: Mapping[str, Any], project: str, doc_id: str
) -> list[str]:
    supersede_idx = meta_dict.get("supersede_index")
    if not isinstance(supersede_idx, Mapping):
        return []
    proj_map = supersede_idx.get(project)
    if not isinstance(proj_map, Mapping):
        return []
    doc_sb = proj_map.get("doc_superseded_by")
    if not isinstance(doc_sb, Mapping):
        return []
    raw_vals = doc_sb.get(doc_id)
    if not isinstance(raw_vals, (list, tuple, set)):
        return []
    return sorted({str(v) for v in raw_vals if isinstance(v, str) and v})


def _emit_role_result(role: str, ok: bool, payload: Mapping[str, Any]) -> None:
    sys.stdout.write(
        canonical_json({"role": role, "ok": ok, "payload": dict(payload)}) + "\n"
    )


def _cmd_explorer(args: argparse.Namespace) -> int:
    storage, _meta = _open_readonly_storage(args.db)
    try:
        res = service.query(
            args.db,
            args.text,
            filters={
                "project": args.project,
                "status": None,
                "document_type": None,
                "include_inactive": False,
            },
            limit=args.limit,
            docs_path=args.docs_path,
            repo_path=args.repo_path,
            read_only=True,
            backend=storage,
        )
    finally:
        storage.close()

    _emit_role_result(
        "explorer",
        True,
        {
            "query": res["query"],
            "result": res["result"],
            "index": res["index"],
            "hits": res["hits"],
            "warnings": res["warnings"],
        },
    )
    return EXIT_OK


def _classify_planner_exclusion(
    hit: Mapping[str, Any],
    approved_status: str,
) -> str | None:
    status = str(hit.get("status") or "")
    presentation = str(hit.get("presentation") or "")
    ver_state = str(hit.get("verification_state") or "")
    superseded_by = hit.get("superseded_by") or ()

    if (
        status == approved_status
        and presentation == PRESENTATION_ACTIVE
        and ver_state in (STATE_VERIFIED, STATE_NOT_APPLICABLE)
    ):
        return None
    if (
        presentation == PRESENTATION_SUPERSEDED
        or status == PRESENTATION_SUPERSEDED
        or bool(superseded_by)
    ):
        return "superseded"
    if status != approved_status or presentation != PRESENTATION_ACTIVE:
        return "not_approved"
    return "verification_failed"


def _cmd_planner(args: argparse.Namespace) -> int:
    storage, meta_dict = _open_readonly_storage(args.db)
    try:
        raw_pmeta = meta_dict.get("profiles_meta")
        profiles_meta: Mapping[str, Any] = (
            raw_pmeta if isinstance(raw_pmeta, Mapping) else {}
        )
        res = service.query(
            args.db,
            args.text,
            filters={
                "project": args.project,
                "status": None,
                "document_type": None,
                "include_inactive": True,
            },
            limit=args.limit,
            docs_path=args.docs_path,
            repo_path=args.repo_path,
            read_only=True,
            backend=storage,
        )
    finally:
        storage.close()

    constraints: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for hit in res.get("hits", ()):
        project = str(hit.get("project") or "")
        approved_status, _inactive = _project_policy(profiles_meta, project)
        reason = _classify_planner_exclusion(hit, approved_status)
        if reason is None:
            constraints.append(dict(hit))
        else:
            item = dict(hit)
            item["reason"] = reason
            excluded.append(item)

    _emit_role_result(
        "planner",
        True,
        {
            "query": res["query"],
            "index": res["index"],
            "constraints": constraints,
            "excluded": excluded,
            "warnings": res["warnings"],
        },
    )
    return EXIT_OK


def _load_entry_lookup(
    storage: SqliteFtsStorage,
    project: str | None,
    label: str,
) -> dict[str, list[tuple[str, str]]]:
    where_sql = "WHERE project = ? AND kind = ? " if project else "WHERE kind = ? "
    params: tuple[Any, ...] = (
        (project, CHUNK_KIND_FENCED_ENTRY)
        if project
        else (CHUNK_KIND_FENCED_ENTRY,)
    )
    try:
        rows = storage.conn.execute(
            f"SELECT project, doc_id, attrs_json FROM chunk_meta {where_sql}"
            "ORDER BY project ASC, doc_id ASC, ord ASC",
            params,
        ).fetchall()
    except sqlite3.DatabaseError as exc:
        raise RagError(
            ERR_INDEX_UNAVAILABLE, f"index entry lookup query failed: {label}"
        ) from exc

    entries_index: dict[str, list[tuple[str, str]]] = {}
    seen_pairs: dict[str, set[tuple[str, str]]] = {}
    for row in rows:
        try:
            attrs = json.loads(row["attrs_json"])
        except ValueError:
            continue
        if not isinstance(attrs, Mapping):
            continue
        eid = attrs.get("id") or attrs.get("entry_id")
        if not isinstance(eid, str) or not eid:
            continue
        pair = (str(row["project"] or ""), str(row["doc_id"] or ""))
        seen = seen_pairs.setdefault(eid, set())
        if pair not in seen:
            seen.add(pair)
            entries_index.setdefault(eid, []).append(pair)
    return entries_index


def _evaluate_doc_ids(
    storage: SqliteFtsStorage,
    meta_dict: Mapping[str, Any],
    db_path: str,
    doc_ids: Sequence[str],
    *,
    project: str | None,
    docs_path: str | None,
    repo_path: str | None,
    strict_citation: bool = False,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    raw_pmeta = meta_dict.get("profiles_meta")
    profiles_meta: Mapping[str, Any] = (
        raw_pmeta if isinstance(raw_pmeta, Mapping) else {}
    )

    unique_ids: list[str] = []
    seen_ids: set[str] = set()
    for raw_id in doc_ids:
        clean_id = str(raw_id).strip()
        if clean_id and clean_id not in seen_ids:
            seen_ids.add(clean_id)
            unique_ids.append(clean_id)

    entries_index: dict[str, list[tuple[str, str]]] = (
        _load_entry_lookup(storage, project, _safe_label(db_path))
        if strict_citation
        else {}
    )

    checked: list[dict[str, Any]] = []
    failures: list[dict[str, Any]] = []

    for target_id in unique_ids:
        if strict_citation:
            ver = service.verify(
                db_path,
                doc_id=target_id,
                project=project,
                docs_path=docs_path,
                repo_path=repo_path,
                read_only=True,
                backend=storage,
                include_citation_eligibility=True,
            )
            docs_list = ver.get("documents") or []
            if docs_list:
                for doc_rec in docs_list:
                    doc_proj = str(doc_rec.get("project") or "")
                    doc_id = str(doc_rec.get("doc_id") or "")
                    doc_status = str(doc_rec.get("status") or "")
                    ver_state = str(doc_rec.get("verification_state") or "")
                    superseded_by = list(doc_rec.get("superseded_by") or ())
                    doc_elig = dict(doc_rec.get("citation_eligibility") or {})
                    doc_reasons = set(doc_elig.get("reasons") or ())
                    doc_warnings = [
                        w
                        for w in (ver.get("warnings") or ())
                        if w.get("doc_id") == doc_id
                    ]

                    doc_ok = True
                    if "superseded" in doc_reasons:
                        doc_ok = False
                        failures.append(
                            {
                                "doc_id": doc_id,
                                "project": doc_proj,
                                "code": "DOC_SUPERSEDED",
                                "reason": "superseded",
                                "status": doc_status,
                                "superseded_by": superseded_by,
                                "detail": f"document is superseded: {doc_id}",
                            }
                        )
                    elif "inactive" in doc_reasons:
                        doc_ok = False
                        failures.append(
                            {
                                "doc_id": doc_id,
                                "project": doc_proj,
                                "code": "DOC_INACTIVE",
                                "reason": "inactive",
                                "status": doc_status,
                                "superseded_by": superseded_by,
                                "detail": f"document has inactive status '{doc_status}': {doc_id}",
                            }
                        )

                    if "not_approved" in doc_reasons:
                        doc_ok = False
                        failures.append(
                            {
                                "doc_id": doc_id,
                                "project": doc_proj,
                                "code": "DOC_NOT_APPROVED",
                                "reason": "not_approved",
                                "status": doc_status,
                                "detail": f"document is not approved ('{doc_status}'): {doc_id}",
                            }
                        )

                    if ver_state in (
                        STATE_SOURCE_HASH_MISMATCH,
                        STATE_LINES_OUT_OF_RANGE,
                        STATE_SOURCE_UNAVAILABLE,
                    ):
                        doc_ok = False
                        failures.append(
                            {
                                "doc_id": doc_id,
                                "project": doc_proj,
                                "code": ver_state,
                                "reason": (
                                    "source_unavailable"
                                    if ver_state == STATE_SOURCE_UNAVAILABLE
                                    else "provenance_violation"
                                ),
                                "verification_state": ver_state,
                                "warnings": doc_warnings,
                                "detail": f"provenance check failed ({ver_state}): {doc_id}",
                            }
                        )

                    for entry_rec in doc_rec.get("entries") or ():
                        entry_elig = entry_rec.get("citation_eligibility") or {}
                        if not entry_elig.get("citable"):
                            doc_ok = False
                            failures.append(
                                {
                                    "doc_id": doc_id,
                                    "entry_id": entry_rec["entry_id"],
                                    "project": doc_proj,
                                    "code": "ENTRY_NOT_CITABLE",
                                    "reason": "embedded_entry_not_citable",
                                    "status": entry_rec["status"],
                                    "reasons": list(entry_elig.get("reasons") or ()),
                                    "detail": (
                                        f"embedded entry '{entry_rec['entry_id']}' "
                                        f"is not citable: {doc_id}"
                                    ),
                                }
                            )

                    checked.append(
                        {
                            "project": doc_proj,
                            "doc_id": doc_id,
                            "status": doc_status,
                            "superseded_by": superseded_by,
                            "verification_state": ver_state,
                            "citation_eligibility": doc_elig,
                            "ok": doc_ok,
                        }
                    )
            elif target_id in entries_index:
                for entry_proj, parent_doc_id in entries_index[target_id]:
                    p_ver = service.verify(
                        db_path,
                        doc_id=parent_doc_id,
                        project=entry_proj,
                        docs_path=docs_path,
                        repo_path=repo_path,
                        read_only=True,
                        backend=storage,
                        include_citation_eligibility=True,
                    )
                    p_docs = p_ver.get("documents") or []
                    if not p_docs:
                        continue
                    for entry_rec in p_docs[0].get("entries") or ():
                        if entry_rec.get("entry_id") != target_id:
                            continue
                        entry_elig = entry_rec["citation_eligibility"]
                        entry_ok = bool(entry_elig["citable"])
                        if not entry_ok:
                            failures.append(
                                {
                                    "doc_id": target_id,
                                    "parent_doc_id": parent_doc_id,
                                    "project": entry_proj,
                                    "code": "ENTRY_NOT_CITABLE",
                                    "reason": "entry_not_citable",
                                    "status": entry_rec["status"],
                                    "verification_state": entry_rec[
                                        "verification_state"
                                    ],
                                    "reasons": list(entry_elig["reasons"]),
                                    "detail": f"entry is not citable: {target_id}",
                                }
                            )
                        checked.append(
                            {
                                "project": entry_proj,
                                "doc_id": target_id,
                                "parent_doc_id": parent_doc_id,
                                "status": entry_rec["status"],
                                "superseded_by": entry_rec["superseded_by"],
                                "verification_state": entry_rec["verification_state"],
                                "citation_eligibility": entry_elig,
                                "ok": entry_ok,
                            }
                        )
            else:
                failures.append(
                    {
                        "doc_id": target_id,
                        "project": project,
                        "code": "DOC_NOT_FOUND",
                        "reason": "not_found",
                        "detail": f"document not found in index: {target_id}",
                    }
                )
            continue

        ver = service.verify(
            db_path,
            doc_id=target_id,
            project=project,
            docs_path=docs_path,
            repo_path=repo_path,
            read_only=True,
            backend=storage,
        )
        docs_list = ver.get("documents") or []
        if not docs_list:
            failures.append(
                {
                    "doc_id": target_id,
                    "project": project,
                    "code": "DOC_NOT_FOUND",
                    "reason": "not_found",
                    "detail": f"document not found in index: {target_id}",
                }
            )
            continue

        for doc_rec in docs_list:
            doc_proj = str(doc_rec.get("project") or "")
            doc_id = str(doc_rec.get("doc_id") or "")
            doc_status = str(doc_rec.get("status") or "")
            ver_state = str(doc_rec.get("verification_state") or "")
            _approved, inactive_statuses = _project_policy(profiles_meta, doc_proj)
            superseded_by = _doc_superseded_by(meta_dict, doc_proj, doc_id)
            doc_warnings = [
                w for w in (ver.get("warnings") or ()) if w.get("doc_id") == doc_id
            ]

            doc_ok = True
            if bool(superseded_by) or doc_status == PRESENTATION_SUPERSEDED:
                doc_ok = False
                failures.append(
                    {
                        "doc_id": doc_id,
                        "project": doc_proj,
                        "code": "DOC_SUPERSEDED",
                        "reason": "superseded",
                        "status": doc_status,
                        "superseded_by": superseded_by,
                        "detail": f"document is superseded: {doc_id}",
                    }
                )
            elif doc_status in inactive_statuses:
                doc_ok = False
                failures.append(
                    {
                        "doc_id": doc_id,
                        "project": doc_proj,
                        "code": "DOC_INACTIVE",
                        "reason": "inactive",
                        "status": doc_status,
                        "superseded_by": superseded_by,
                        "detail": f"document has inactive status '{doc_status}': {doc_id}",
                    }
                )

            if ver_state in (STATE_SOURCE_HASH_MISMATCH, STATE_LINES_OUT_OF_RANGE):
                doc_ok = False
                failures.append(
                    {
                        "doc_id": doc_id,
                        "project": doc_proj,
                        "code": ver_state,
                        "reason": "provenance_violation",
                        "verification_state": ver_state,
                        "warnings": doc_warnings,
                        "detail": f"provenance check failed ({ver_state}): {doc_id}",
                    }
                )

            checked.append(
                {
                    "project": doc_proj,
                    "doc_id": doc_id,
                    "status": doc_status,
                    "superseded_by": superseded_by,
                    "verification_state": ver_state,
                    "ok": doc_ok,
                }
            )

    return checked, failures


def _cmd_builder(args: argparse.Namespace) -> int:
    storage, meta_dict = _open_readonly_storage(args.db)
    try:
        checked, failures = _evaluate_doc_ids(
            storage,
            meta_dict,
            args.db,
            args.doc_ids,
            project=args.project,
            docs_path=args.docs_path,
            repo_path=args.repo_path,
            strict_citation=bool(getattr(args, "strict_citation", False)),
        )
    finally:
        storage.close()

    ok = len(failures) == 0
    _emit_role_result(
        "builder",
        ok,
        {
            "checked": checked,
            "failures": failures,
        },
    )
    return EXIT_OK if ok else EXIT_VERIFY_FAILED


def _load_indexed_identifiers(
    storage: SqliteFtsStorage,
    project: str | None,
    label: str,
) -> tuple[set[str], set[str]]:
    where_sql = "WHERE project = ? " if project else ""
    params: tuple[Any, ...] = (project,) if project else ()
    try:
        doc_rows = storage.conn.execute(
            f"SELECT doc_id FROM docs {where_sql}ORDER BY doc_id ASC",
            params,
        ).fetchall()
        entry_rows = storage.conn.execute(
            f"SELECT attrs_json FROM chunk_meta "
            f"{'WHERE project = ? AND ' if project else 'WHERE '}kind = ?",
            (*params, CHUNK_KIND_FENCED_ENTRY),
        ).fetchall()
    except sqlite3.DatabaseError as exc:
        raise RagError(
            ERR_INDEX_UNAVAILABLE, f"index identifier query failed: {label}"
        ) from exc

    doc_ids = {str(row["doc_id"]) for row in doc_rows if row["doc_id"]}
    entry_ids: set[str] = set()
    for row in entry_rows:
        try:
            attrs = json.loads(row["attrs_json"])
        except ValueError:
            continue
        if isinstance(attrs, Mapping):
            eid = attrs.get("id") or attrs.get("entry_id")
            if isinstance(eid, str) and eid:
                entry_ids.add(eid)
    return doc_ids, entry_ids


def _extract_doc_citations(
    report_text: str,
    indexed_doc_ids: set[str],
    indexed_entry_ids: set[str],
    *,
    include_entries: bool = False,
) -> list[str]:
    citations: set[str] = set()

    for match in _DOC_MARKER_RE.finditer(report_text):
        citations.add(match.group(1))
    for match in _DOC_JSON_RE.finditer(report_text):
        citations.add(match.group(1))
    for match in _DOC_KV_RE.finditer(report_text):
        citations.add(match.group(1))

    match_ids = set(indexed_doc_ids)
    if include_entries:
        match_ids |= indexed_entry_ids

    for did in sorted(match_ids, key=lambda item: (-len(item), item)):
        pattern = re.compile(
            r"(?<![A-Za-z0-9_-])" + re.escape(did) + r"(?![A-Za-z0-9_-])"
        )
        if pattern.search(report_text):
            citations.add(did)

    for match in _BARE_UPPER_DOC_RE.finditer(report_text):
        token = match.group(1)
        if token in _IGNORED_TECH_TOKENS and token not in match_ids:
            continue
        if (
            not include_entries
            and token in indexed_entry_ids
            and token not in indexed_doc_ids
        ):
            continue
        citations.add(token)

    return sorted(citations)


def _cmd_auditor(args: argparse.Namespace) -> int:
    if not os.path.isfile(args.report):
        raise RagError(ERR_SOURCE_UNAVAILABLE, "report file not found")
    try:
        with open(args.report, "r", encoding="utf-8") as handle:
            report_text = handle.read()
    except UnicodeDecodeError as exc:
        raise RagError(
            ERR_CORPUS_PARSE_ERROR, "report file is not valid UTF-8"
        ) from exc
    except OSError as exc:
        raise RagError(
            ERR_SOURCE_UNAVAILABLE,
            f"cannot read report file: {type(exc).__name__}",
        ) from exc

    strict_citation = bool(getattr(args, "strict_citation", False))
    storage, meta_dict = _open_readonly_storage(args.db)
    try:
        indexed_doc_ids, indexed_entry_ids = _load_indexed_identifiers(
            storage, args.project, _safe_label(args.db)
        )
        cited_ids = _extract_doc_citations(
            report_text,
            indexed_doc_ids,
            indexed_entry_ids,
            include_entries=strict_citation,
        )
        checked, failures = _evaluate_doc_ids(
            storage,
            meta_dict,
            args.db,
            cited_ids,
            project=args.project,
            docs_path=args.docs_path,
            repo_path=args.repo_path,
            strict_citation=strict_citation,
        )
    finally:
        storage.close()

    ok = len(failures) == 0
    _emit_role_result(
        "auditor",
        ok,
        {
            "citations": cited_ids,
            "checked": checked,
            "failures": failures,
        },
    )
    return EXIT_OK if ok else EXIT_VERIFY_FAILED


def _cmd_sentinel(args: argparse.Namespace) -> int:
    prof = profile_mod.load_profile(args.profile)
    loaded_corpus = (
        corpus_mod.load_corpus(prof, args.corpus_root)
        if args.corpus_root is not None
        else None
    )
    effective_repo_root = (
        args.repo_root if args.repo_root is not None else args.corpus_root
    )
    violations = writeback.check_draft(
        args.file,
        prof,
        corpus=loaded_corpus,
        staging_dir=args.staging_dir,
        repo_root=effective_repo_root,
    )
    violation_codes = sorted({item["code"] for item in violations})
    ok = len(violations) == 0
    _emit_role_result(
        "sentinel",
        ok,
        {
            "profile": str(prof["project_id"]),
            "violations": violations,
            "violation_codes": violation_codes,
        },
    )
    return EXIT_OK if ok else EXIT_VERIFY_FAILED


def _run(argv: Sequence[str]) -> int:
    parser = build_parser(sensitive_paths=argv)
    args = parser.parse_args(list(argv))
    if not args.command:
        raise RagError(
            ERR_USAGE_ERROR,
            "subcommand required: explorer, planner, builder, auditor, or sentinel",
        )
    if args.command == "explorer":
        return _cmd_explorer(args)
    if args.command == "planner":
        return _cmd_planner(args)
    if args.command == "builder":
        return _cmd_builder(args)
    if args.command == "auditor":
        return _cmd_auditor(args)
    if args.command == "sentinel":
        return _cmd_sentinel(args)
    raise RagError(ERR_USAGE_ERROR, "unknown subcommand")


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point returning a stable contract exit code."""
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        return _run(raw_argv)
    except RagError as err:
        msg = _sanitize_text(err.format_stderr(), raw_argv)
        sys.stderr.write(msg + "\n")
        return err.exit_code


if __name__ == "__main__":
    sys.exit(main())
