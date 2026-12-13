#!/usr/bin/env python3
"""Read-only stdio MCP server entrypoint for generic-rag (pure stdlib, Python 3.9+)."""

from __future__ import annotations

import argparse
import os
import sys
from typing import NoReturn

_RAG_LIB_DIR = os.path.dirname(os.path.abspath(__file__))

if _RAG_LIB_DIR not in sys.path:
    sys.path.insert(0, _RAG_LIB_DIR)

from ragcore.contracts import ERR_USAGE_ERROR, EXIT_OK, RagError  # noqa: E402
from ragcore.mcp_server import ReadOnlyMcpServer, sanitize_error_text  # noqa: E402


class _ContractArgumentParser(argparse.ArgumentParser):
    """ArgumentParser converting CLI syntax errors into single-line RagError."""

    def error(self, message: str) -> NoReturn:
        clean = sanitize_error_text(message, tuple(sys.argv[1:]))
        raise RagError(ERR_USAGE_ERROR, clean)


def _build_parser() -> argparse.ArgumentParser:
    parser = _ContractArgumentParser(
        prog="rag_mcp.py",
        description="Run the read-only stdio JSON-RPC 2.0 MCP server for generic-rag.",
    )
    parser.add_argument(
        "--db",
        required=True,
        help="Path to the SQLite RAG index database (opened read-only).",
    )
    parser.add_argument(
        "--docs-path",
        default=None,
        help="Optional local owner docs directory for provenance verification.",
    )
    parser.add_argument(
        "--repo-path",
        default=None,
        help="Optional git repository root for snapshot provenance verification.",
    )
    return parser


def _run(argv: list[str]) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not isinstance(args.db, str) or not args.db.strip():
        raise RagError(ERR_USAGE_ERROR, "argument '--db' must not be empty")

    server = ReadOnlyMcpServer(
        args.db,
        docs_path=args.docs_path,
        repo_path=args.repo_path,
        stderr=sys.stderr,
    )
    return server.serve_stdio(stdin=sys.stdin, stdout=sys.stdout)


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        return _run(raw_argv)
    except RagError as err:
        msg = sanitize_error_text(err.format_stderr(), tuple(raw_argv))
        sys.stderr.write(msg + "\n")
        sys.stderr.flush()
        return err.exit_code
    except Exception as exc:
        msg = sanitize_error_text(
            f"INTERNAL_ERROR: {type(exc).__name__}: {exc}", tuple(raw_argv)
        )
        sys.stderr.write(msg + "\n")
        sys.stderr.flush()
        return 1
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
