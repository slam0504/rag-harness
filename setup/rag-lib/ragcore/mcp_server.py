"""Read-only stdio NDJSON MCP server for generic-rag (pure stdlib, Python 3.9+)."""

from __future__ import annotations

import copy
import json
import os
import re
import sys
from typing import Any, TextIO

from ragcore import __version__, service
from ragcore.contracts import (
    ERR_USAGE_ERROR,
    RagError,
    canonical_json,
)

JSONRPC_VERSION: str = "2.0"

PARSE_ERROR: int = -32700
INVALID_REQUEST: int = -32600
METHOD_NOT_FOUND: int = -32601
INVALID_PARAMS: int = -32602

SUPPORTED_PROTOCOL_VERSIONS: tuple[str, ...] = (
    "2024-11-05",
    "2025-03-26",
    "2025-06-18",
)
LATEST_PROTOCOL_VERSION: str = SUPPORTED_PROTOCOL_VERSIONS[-1]

SERVER_INFO: dict[str, str] = {
    "name": "rag-harness",
    "version": __version__,
}

TOOLS_LIST: tuple[dict[str, Any], ...] = (
    {
        "name": "rag_query",
        "description": (
            "Search the read-only knowledge index and return provenance-verified hits."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "description": "Search query text.",
                },
                "project": {
                    "type": "string",
                    "description": "Optional project filter.",
                },
                "status": {
                    "type": "string",
                    "description": "Optional status filter.",
                },
                "document_type": {
                    "type": "string",
                    "description": "Optional document_type filter.",
                },
                "include_inactive": {
                    "type": "boolean",
                    "description": "Include inactive statuses such as superseded or deprecated.",
                    "default": False,
                },
                "limit": {
                    "type": "integer",
                    "description": "Maximum number of hits to return.",
                    "default": 10,
                    "minimum": 0,
                },
                "docs_path": {
                    "type": "string",
                    "description": "Optional local owner docs directory override.",
                },
                "repo_path": {
                    "type": "string",
                    "description": "Optional git repository root override.",
                },
                "compact": {
                    "type": "boolean",
                    "description": "Return reversible compact query format deduplicating repeated sources.",
                    "default": False,
                },
                "doc_id": {
                    "type": "string",
                    "description": "Exact document ID lookup (requires project).",
                },
                "chunk_id": {
                    "type": "string",
                    "description": "Exact chunk ID lookup (requires project).",
                },
                "chunk_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Exact chunk IDs list for lookup or expand (requires project).",
                },
                "entry_id": {
                    "type": "string",
                    "description": "Exact fenced-entry ID lookup (requires project).",
                },
                "mode": {
                    "type": "string",
                    "enum": ["preview", "expand"],
                    "description": "Optional two-stage retrieval mode.",
                },
                "preview_chars": {
                    "type": "integer",
                    "minimum": 1,
                    "default": 160,
                    "description": "Maximum preview snippet character length when mode is preview.",
                },
                "expected_fingerprint": {
                    "type": "string",
                    "description": (
                        "Expected expand_fingerprint from preview "
                        "(index.input_manifest_fingerprint, or index.fingerprint for legacy indexes) "
                        "required when mode is expand."
                    ),
                },
            },
            "required": [],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
        },
    },
    {
        "name": "rag_verify",
        "description": (
            "Verify provenance sources across indexed documents in read-only mode."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "doc_id": {
                    "type": "string",
                    "description": "Optional document ID filter.",
                },
                "project": {
                    "type": "string",
                    "description": "Optional project filter.",
                },
                "docs_path": {
                    "type": "string",
                    "description": "Optional local owner docs directory override.",
                },
                "repo_path": {
                    "type": "string",
                    "description": "Optional git repository root override.",
                },
                "include_citation_eligibility": {
                    "type": "boolean",
                    "default": False,
                    "description": "Include structured citation eligibility and entry-level verification.",
                },
                "check_stale": {
                    "type": "boolean",
                    "default": False,
                    "description": "Check read-only index staleness against corpora specs.",
                },
                "corpora": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Corpus pairs <profile>:<root> used with check_stale.",
                },
            },
            "required": [],
            "additionalProperties": False,
        },
        "annotations": {
            "readOnlyHint": True,
        },
    },
)

_RAG_QUERY_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "text",
        "project",
        "status",
        "document_type",
        "include_inactive",
        "limit",
        "docs_path",
        "repo_path",
        "compact",
        "doc_id",
        "chunk_id",
        "chunk_ids",
        "entry_id",
        "mode",
        "preview_chars",
        "expected_fingerprint",
    }
)
_RAG_VERIFY_ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "doc_id",
        "project",
        "docs_path",
        "repo_path",
        "include_citation_eligibility",
        "check_stale",
        "corpora",
    }
)

_ABS_PATH_TOKEN_RE = re.compile(
    r"(?:[A-Za-z]:\\[^\s'\"`]+|(?:^|(?<=[\s'\"`:=]))/(?:[^\s/'\"`]+(?:/[^\s/'\"`]*)*))"
)


def sanitize_error_text(text: str, sensitive_paths: tuple[str, ...] = ()) -> str:
    """Collapse newlines and strip local absolute paths from error text."""
    clean = " ".join((text or "").splitlines()).strip()
    candidates: set[str] = {os.getcwd()}
    for raw in sensitive_paths:
        if raw:
            candidates.add(raw)
            candidates.add(os.path.abspath(raw))
            candidates.add(os.path.realpath(raw))
    for item in sorted(candidates, key=len, reverse=True):
        if item and len(item) > 1:
            clean = clean.replace(item, "<path>")
    clean = _ABS_PATH_TOKEN_RE.sub("<path>", clean)
    return clean


def _is_valid_jsonrpc_id(value: Any) -> bool:
    if value is None:
        return True
    if isinstance(value, bool):
        return False
    return isinstance(value, (str, int))


def _result_response(req_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {
        "jsonrpc": JSONRPC_VERSION,
        "id": req_id,
        "result": result,
    }


def _error_response(
    req_id: Any,
    code: int,
    message: str,
    data: Any = None,
) -> dict[str, Any]:
    err: dict[str, Any] = {
        "code": code,
        "message": message,
    }
    if data is not None:
        err["data"] = data
    return {
        "jsonrpc": JSONRPC_VERSION,
        "id": req_id,
        "error": err,
    }


def _optional_str_arg(arguments: dict[str, Any], key: str) -> str | None:
    if key not in arguments or arguments[key] is None:
        return None
    val = arguments[key]
    if not isinstance(val, str):
        raise RagError(ERR_USAGE_ERROR, f"argument '{key}' must be a string")
    return val


def _optional_bool_arg(
    arguments: dict[str, Any], key: str, default: bool = False
) -> bool:
    if key not in arguments or arguments[key] is None:
        return default
    val = arguments[key]
    if not isinstance(val, bool):
        raise RagError(ERR_USAGE_ERROR, f"argument '{key}' must be a boolean")
    return val


def _optional_int_arg(
    arguments: dict[str, Any], key: str, default: int = 10
) -> int:
    if key not in arguments or arguments[key] is None:
        return default
    val = arguments[key]
    if isinstance(val, bool) or not isinstance(val, int):
        raise RagError(ERR_USAGE_ERROR, f"argument '{key}' must be an integer")
    if val < 0:
        raise RagError(ERR_USAGE_ERROR, f"argument '{key}' must be non-negative")
    return val


class ReadOnlyMcpServer:
    """Stdio JSON-RPC 2.0 MCP server exposing read-only RAG query and verify tools."""

    def __init__(
        self,
        db_path: str,
        *,
        docs_path: str | None = None,
        repo_path: str | None = None,
        stderr: TextIO | None = None,
    ) -> None:
        self._db_path = db_path
        self._docs_path = docs_path
        self._repo_path = repo_path
        self._stderr = stderr if stderr is not None else sys.stderr

    def _sensitive_paths(
        self,
        extra_docs_path: str | None = None,
        extra_repo_path: str | None = None,
        extra_paths: tuple[str, ...] = (),
    ) -> tuple[str, ...]:
        paths: list[str] = [self._db_path]
        for candidate in (
            self._docs_path,
            self._repo_path,
            extra_docs_path,
            extra_repo_path,
            *extra_paths,
        ):
            if isinstance(candidate, str) and candidate:
                paths.append(candidate)
        return tuple(paths)

    def _log_stderr(self, message: str) -> None:
        clean = sanitize_error_text(message, self._sensitive_paths())
        self._stderr.write(clean + "\n")
        self._stderr.flush()

    def _validate_dict_params(self, raw_params: Any, req_id: Any) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
        if raw_params is None:
            return {}, None
        if not isinstance(raw_params, dict):
            return None, _error_response(
                req_id, INVALID_PARAMS, "Invalid params: expected JSON object"
            )
        return raw_params, None

    def _handle_initialize(self, params: dict[str, Any], req_id: Any) -> dict[str, Any]:
        requested = params.get("protocolVersion")
        if requested is not None and not isinstance(requested, str):
            return _error_response(
                req_id,
                INVALID_PARAMS,
                "Invalid params: protocolVersion must be a string",
            )
        if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
            protocol_version = requested
        else:
            protocol_version = LATEST_PROTOCOL_VERSION
        return _result_response(
            req_id,
            {
                "protocolVersion": protocol_version,
                "capabilities": {"tools": {}},
                "serverInfo": dict(SERVER_INFO),
            },
        )

    def _call_rag_query(self, arguments: dict[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(arguments.keys()) - _RAG_QUERY_ALLOWED_KEYS)
        if unknown:
            raise RagError(
                ERR_USAGE_ERROR,
                f"unexpected arguments for rag_query: {', '.join(unknown)}",
            )

        raw_text = arguments.get("text")
        if raw_text is not None and not isinstance(raw_text, str):
            raise RagError(ERR_USAGE_ERROR, "argument 'text' must be a string")

        project = _optional_str_arg(arguments, "project")
        status = _optional_str_arg(arguments, "status")
        document_type = _optional_str_arg(arguments, "document_type")
        include_inactive = _optional_bool_arg(arguments, "include_inactive", False)
        limit = _optional_int_arg(arguments, "limit", 10)
        docs_override = _optional_str_arg(arguments, "docs_path")
        repo_override = _optional_str_arg(arguments, "repo_path")

        compact = _optional_bool_arg(arguments, "compact", False)
        doc_id = _optional_str_arg(arguments, "doc_id")
        chunk_id = _optional_str_arg(arguments, "chunk_id")
        entry_id = _optional_str_arg(arguments, "entry_id")
        mode = _optional_str_arg(arguments, "mode")
        expected_fingerprint = _optional_str_arg(arguments, "expected_fingerprint")

        chunk_ids: list[str] | None = None
        if "chunk_ids" in arguments and arguments["chunk_ids"] is not None:
            raw_cids = arguments["chunk_ids"]
            if not isinstance(raw_cids, list) or not raw_cids:
                raise RagError(
                    ERR_USAGE_ERROR,
                    "argument 'chunk_ids' must be a non-empty list of strings",
                )
            dedup_cids: list[str] = []
            seen_cids: set[str] = set()
            for item in raw_cids:
                if not isinstance(item, str) or not item.strip():
                    raise RagError(
                        ERR_USAGE_ERROR,
                        "argument 'chunk_ids' elements must be non-empty strings",
                    )
                if item not in seen_cids:
                    seen_cids.add(item)
                    dedup_cids.append(item)
            chunk_ids = dedup_cids

        if "preview_chars" in arguments and arguments["preview_chars"] is not None:
            raw_pc = arguments["preview_chars"]
            if isinstance(raw_pc, bool) or not isinstance(raw_pc, int) or raw_pc < 1:
                raise RagError(
                    ERR_USAGE_ERROR,
                    "argument 'preview_chars' must be a positive integer",
                )
            if mode != "preview":
                raise RagError(
                    ERR_USAGE_ERROR,
                    "argument 'preview_chars' is only valid with mode='preview'",
                )
            preview_chars = raw_pc
        else:
            preview_chars = 160

        has_exact_id = any(
            v is not None for v in (doc_id, chunk_id, chunk_ids, entry_id)
        )
        if raw_text is None and not has_exact_id and mode != "expand":
            raise RagError(ERR_USAGE_ERROR, "missing required argument: text")
        text = "" if raw_text is None else raw_text

        effective_docs = docs_override if docs_override is not None else self._docs_path
        effective_repo = repo_override if repo_override is not None else self._repo_path

        filters: dict[str, Any] = {
            "project": project,
            "status": status,
            "document_type": document_type,
            "include_inactive": include_inactive,
        }
        return service.query(
            self._db_path,
            text,
            filters=filters,
            limit=limit,
            docs_path=effective_docs,
            repo_path=effective_repo,
            read_only=True,
            compact=compact,
            doc_id=doc_id,
            chunk_id=chunk_id,
            chunk_ids=chunk_ids,
            entry_id=entry_id,
            mode=mode,
            preview_chars=preview_chars,
            expected_fingerprint=expected_fingerprint,
        )

    def _call_rag_verify(self, arguments: dict[str, Any]) -> dict[str, Any]:
        unknown = sorted(set(arguments.keys()) - _RAG_VERIFY_ALLOWED_KEYS)
        if unknown:
            raise RagError(
                ERR_USAGE_ERROR,
                f"unexpected arguments for rag_verify: {', '.join(unknown)}",
            )

        doc_id = _optional_str_arg(arguments, "doc_id")
        project = _optional_str_arg(arguments, "project")
        docs_override = _optional_str_arg(arguments, "docs_path")
        repo_override = _optional_str_arg(arguments, "repo_path")
        include_citation_eligibility = _optional_bool_arg(
            arguments, "include_citation_eligibility", False
        )
        check_stale_flag = _optional_bool_arg(arguments, "check_stale", False)

        corpora_list: list[str] = []
        if "corpora" in arguments and arguments["corpora"] is not None:
            raw_corpora = arguments["corpora"]
            if not isinstance(raw_corpora, list):
                raise RagError(
                    ERR_USAGE_ERROR, "argument 'corpora' must be a list of strings"
                )
            for item in raw_corpora:
                if not isinstance(item, str) or not item.strip():
                    raise RagError(
                        ERR_USAGE_ERROR,
                        "argument 'corpora' entries must be non-empty strings",
                    )
            corpora_list = list(raw_corpora)

        if corpora_list and not check_stale_flag:
            raise RagError(
                ERR_USAGE_ERROR, "corpora is only valid with check_stale=true"
            )
        if check_stale_flag and not corpora_list:
            raise RagError(
                ERR_USAGE_ERROR, "check_stale requires non-empty corpora"
            )

        effective_docs = docs_override if docs_override is not None else self._docs_path
        effective_repo = repo_override if repo_override is not None else self._repo_path

        result = service.verify(
            self._db_path,
            doc_id=doc_id,
            project=project,
            docs_path=effective_docs,
            repo_path=effective_repo,
            read_only=True,
            include_citation_eligibility=include_citation_eligibility,
        )
        if check_stale_flag:
            from ragcore.cli import parse_corpus_spec
            from ragcore.profile import load_profile

            parsed_corpora = [
                (load_profile(profile_spec), root)
                for profile_spec, root in (
                    parse_corpus_spec(spec) for spec in corpora_list
                )
            ]
            st = service.check_stale(self._db_path, parsed_corpora, read_only=True)
            result["index"] = st["index"]
            result["staleness"] = {
                "stale": st["stale"],
                "reasons": st["reasons"],
                "stored_input_manifest_fingerprint": st[
                    "stored_input_manifest_fingerprint"
                ],
                "current_input_manifest_fingerprint": st[
                    "current_input_manifest_fingerprint"
                ],
            }
        return result

    def _call_tool(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        arg_docs = arguments.get("docs_path") if isinstance(arguments.get("docs_path"), str) else None
        arg_repo = arguments.get("repo_path") if isinstance(arguments.get("repo_path"), str) else None
        extra_paths: list[str] = []
        raw_corpora = arguments.get("corpora")
        if isinstance(raw_corpora, list):
            for item in raw_corpora:
                if isinstance(item, str) and item:
                    if "/" in item or "\\" in item or os.path.isabs(item):
                        extra_paths.append(item)
                    for part in item.split(":"):
                        if part and ("/" in part or "\\" in part or os.path.isabs(part)):
                            extra_paths.append(part)
        sensitive = self._sensitive_paths(arg_docs, arg_repo, tuple(extra_paths))

        try:
            if name == "rag_query":
                payload = self._call_rag_query(arguments)
            elif name == "rag_verify":
                payload = self._call_rag_verify(arguments)
            else:
                raise RagError(ERR_USAGE_ERROR, f"unknown tool: {name}")
        except RagError as err:
            text = sanitize_error_text(err.format_stderr(), sensitive)
            return {
                "content": [{"type": "text", "text": text}],
                "isError": True,
            }
        except Exception as exc:
            detail = sanitize_error_text(f"{type(exc).__name__}: {exc}", sensitive)
            self._log_stderr(f"INTERNAL_ERROR: {detail}")
            return {
                "content": [{"type": "text", "text": f"INTERNAL_ERROR: {detail}"}],
                "isError": True,
            }

        return {
            "content": [{"type": "text", "text": canonical_json(payload)}],
            "isError": False,
        }

    def _handle_tools_call(self, raw_params: Any, req_id: Any) -> dict[str, Any]:
        if not isinstance(raw_params, dict):
            return _error_response(
                req_id, INVALID_PARAMS, "Invalid params: expected JSON object"
            )
        name = raw_params.get("name")
        if not isinstance(name, str) or not name:
            return _error_response(
                req_id, INVALID_PARAMS, "Invalid params: missing tool name"
            )
        raw_args = raw_params.get("arguments")
        if raw_args is None:
            arguments: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            arguments = raw_args
        else:
            return _error_response(
                req_id, INVALID_PARAMS, "Invalid params: arguments must be an object"
            )
        return _result_response(req_id, self._call_tool(name, arguments))

    def handle_message(self, raw_line: str) -> dict[str, Any] | None:
        """Process one NDJSON line and return a JSON-RPC 2.0 response dict or None."""
        try:
            msg = json.loads(raw_line)
        except json.JSONDecodeError:
            return _error_response(None, PARSE_ERROR, "Parse error")

        if not isinstance(msg, dict):
            return _error_response(
                None, INVALID_REQUEST, "Invalid Request: expected JSON object"
            )

        has_id = "id" in msg
        if has_id:
            req_id = msg["id"]
            if not _is_valid_jsonrpc_id(req_id):
                return _error_response(
                    None, INVALID_REQUEST, "Invalid Request: invalid id"
                )
        else:
            req_id = None

        if msg.get("jsonrpc") != JSONRPC_VERSION:
            return _error_response(
                req_id,
                INVALID_REQUEST,
                "Invalid Request: jsonrpc version must be '2.0'",
            )

        method = msg.get("method")
        if not isinstance(method, str) or not method:
            return _error_response(
                req_id, INVALID_REQUEST, "Invalid Request: missing or invalid method"
            )

        if not has_id or method == "notifications/initialized":
            return None

        raw_params = msg.get("params")

        if method == "initialize":
            params, err_resp = self._validate_dict_params(raw_params, req_id)
            if err_resp is not None or params is None:
                return err_resp
            return self._handle_initialize(params, req_id)

        if method == "ping":
            _params, err_resp = self._validate_dict_params(raw_params, req_id)
            if err_resp is not None:
                return err_resp
            return _result_response(req_id, {})

        if method == "tools/list":
            _params, err_resp = self._validate_dict_params(raw_params, req_id)
            if err_resp is not None:
                return err_resp
            return _result_response(req_id, {"tools": copy.deepcopy(list(TOOLS_LIST))})

        if method == "tools/call":
            return self._handle_tools_call(raw_params, req_id)

        return _error_response(
            req_id, METHOD_NOT_FOUND, f"Method not found: {method}"
        )

    def serve_stdio(
        self,
        stdin: TextIO | None = None,
        stdout: TextIO | None = None,
    ) -> int:
        """Read NDJSON requests from stdin and emit single-line JSON-RPC responses."""
        in_stream = stdin if stdin is not None else sys.stdin
        out_stream = stdout if stdout is not None else sys.stdout

        while True:
            raw_line = in_stream.readline()
            if raw_line == "":
                break
            stripped = raw_line.strip()
            if not stripped:
                continue
            response = self.handle_message(stripped)
            if response is not None:
                line = json.dumps(response, ensure_ascii=False, sort_keys=True)
                out_stream.write(line + "\n")
                out_stream.flush()

        return 0
