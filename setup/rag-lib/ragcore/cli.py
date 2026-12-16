"""Command-line interface for the generic RAG engine (pure stdlib, Python 3.9+)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import os
import re
import sys
from typing import Any, NoReturn

from ragcore import indexer, service
from ragcore.contracts import (
    ERR_USAGE_ERROR,
    EXIT_OK,
    EXIT_VERIFY_FAILED,
    RagError,
    canonical_json,
)
from ragcore.profile import load_profile

_RAG_LIB_DIR = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
)
_HARNESS_ROOT = os.path.abspath(os.path.join(_RAG_LIB_DIR, "..", ".."))

_BUILTIN_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_WIN_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:[\\/]")
_ABS_PATH_TOKEN_RE = re.compile(
    r"(?:^|(?<=[\s'\"`=:(]))(?:[A-Za-z]:[\\/][^\s'\"`]+|/(?:[^\s/'\"`]+/)+[^\s/'\"`]*)"
)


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
    """Collapse text to a single line and redact any absolute filesystem paths."""
    clean = " ".join(text.splitlines()).strip()
    candidates: set[str] = set()
    try:
        cwd = os.getcwd()
    except OSError:
        cwd = ""
    for base in (
        cwd,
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
    """ArgumentParser converting CLI syntax failures into single-line USAGE_ERROR."""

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


def _is_windows_drive_colon(spec: str, idx: int, total_colons: int) -> bool:
    """Return True if the colon at `idx` belongs to a Windows drive prefix."""
    if idx == 1 and spec[0].isalpha() and spec[2:3] in ("\\", "/"):
        if (
            spec[2:3] == "\\"
            or spec[0].isupper()
            or total_colons > 1
            or os.name == "nt"
        ):
            return True
    if (
        idx >= 2
        and spec[idx - 2] == ":"
        and spec[idx - 1].isalpha()
        and spec[idx + 1 : idx + 2] in ("\\", "/")
    ):
        return True
    return False


def parse_corpus_spec(spec: str) -> tuple[str, str]:
    """Split `<profile>:<root>` safely, handling Windows drive letters and colons."""
    if not isinstance(spec, str) or ":" not in spec:
        raise RagError(
            ERR_USAGE_ERROR,
            "invalid --corpus specification; expected <profile>:<root>",
        )

    colons = [i for i, ch in enumerate(spec) if ch == ":"]
    candidates: list[tuple[int, int, str, str]] = []
    for idx in colons:
        if _is_windows_drive_colon(spec, idx, len(colons)):
            continue
        left = spec[:idx]
        right = spec[idx + 1 :]
        if not left.strip() or not right.strip():
            continue

        is_builtin = bool(_BUILTIN_NAME_RE.match(left))
        is_json_ext = left.lower().endswith(".json")
        is_existing_file = os.path.isfile(left)
        is_existing_dir = os.path.isdir(right)

        if (is_builtin or (is_json_ext and is_existing_file)) and is_existing_dir:
            rank = 0
        elif is_builtin or (is_json_ext and is_existing_file):
            rank = 1
        elif is_json_ext and is_existing_dir:
            rank = 2
        elif is_json_ext:
            rank = 3
        elif is_existing_file and is_existing_dir:
            rank = 4
        elif is_existing_file or is_existing_dir:
            rank = 5
        else:
            rank = 6
        candidates.append((rank, idx, left, right))

    if not candidates:
        raise RagError(
            ERR_USAGE_ERROR,
            "invalid --corpus specification; expected <profile>:<root>",
        )

    candidates.sort(key=lambda item: (item[0], item[1]))
    _rank, _idx, profile_spec, root = candidates[0]
    return profile_spec, root


def build_parser(sensitive_paths: Sequence[str] = ()) -> argparse.ArgumentParser:
    """Construct the CLI argument parser for `rag.py`."""
    parser = _ContractArgumentParser(
        prog="rag.py",
        description="Generic RAG engine CLI (index, query, verify).",
        sensitive_paths=sensitive_paths,
    )
    sub = parser.add_subparsers(dest="command")

    p_index = sub.add_parser(
        "index",
        prog="rag.py index",
        help="Build or rebuild an index database from one or more corpora.",
    )
    p_index.add_argument(
        "--db",
        required=True,
        help="Target SQLite index database path (required).",
    )
    p_index.add_argument(
        "--corpus",
        action="append",
        required=True,
        help="Corpus pair `<profile>:<root>` (repeatable).",
    )
    p_index.add_argument(
        "--include-manifest",
        dest="include_manifest",
        action="store_true",
        default=False,
        help="Include input_manifest_fingerprint in the index summary output.",
    )

    p_query = sub.add_parser(
        "query",
        prog="rag.py query",
        help="Search an index database and verify provenance of hits.",
    )
    p_query.add_argument(
        "--db",
        required=True,
        help="SQLite index database path (required).",
    )
    p_query.add_argument(
        "--text",
        required=False,
        default=None,
        help="Search query text (required unless exact ID or --mode expand is used).",
    )
    p_query.add_argument("--project", default=None, help="Filter by project ID.")
    p_query.add_argument("--status", default=None, help="Filter by effective status.")
    p_query.add_argument(
        "--document-type",
        dest="document_type",
        default=None,
        help="Filter by document type.",
    )
    p_query.add_argument(
        "--include-inactive",
        action="store_true",
        default=False,
        help="Include inactive/superseded hits.",
    )
    p_query.add_argument(
        "--limit",
        type=int,
        default=10,
        help="Maximum number of hits to return (default: 10).",
    )
    p_query.add_argument(
        "--docs-path",
        dest="docs_path",
        default=None,
        help="Override local owner docs directory.",
    )
    p_query.add_argument(
        "--repo-path",
        dest="repo_path",
        default=None,
        help="Override git repository path for snapshot verification.",
    )
    p_query.add_argument(
        "--compact",
        action="store_true",
        default=False,
        help="Return reversible compact query format deduplicating repeated sources.",
    )
    p_query.add_argument(
        "--doc-id",
        dest="doc_id",
        default=None,
        help="Exact document ID lookup (requires --project).",
    )
    p_query.add_argument(
        "--chunk-id",
        dest="chunk_ids_raw",
        action="append",
        default=None,
        help="Exact chunk ID lookup (repeatable; requires --project).",
    )
    p_query.add_argument(
        "--entry-id",
        dest="entry_id",
        default=None,
        help="Exact fenced-entry ID lookup (requires --project).",
    )
    p_query.add_argument(
        "--mode",
        default=None,
        help="Optional two-stage retrieval mode ('preview' or 'expand').",
    )
    p_query.add_argument(
        "--preview-chars",
        dest="preview_chars",
        type=int,
        default=None,
        help="Maximum preview snippet character length when --mode preview is set.",
    )
    p_query.add_argument(
        "--expected-fingerprint",
        dest="expected_fingerprint",
        default=None,
        help=(
            "Expected expand_fingerprint from preview "
            "(index.input_manifest_fingerprint, or index.fingerprint for legacy indexes) "
            "required when --mode expand is set."
        ),
    )

    p_verify = sub.add_parser(
        "verify",
        prog="rag.py verify",
        help="Verify provenance sources across indexed documents.",
    )
    p_verify.add_argument(
        "--db",
        required=True,
        help="SQLite index database path (required).",
    )
    p_verify.add_argument(
        "--doc-id",
        dest="doc_id",
        default=None,
        help="Filter verification to a specific document ID.",
    )
    p_verify.add_argument("--project", default=None, help="Filter by project ID.")
    p_verify.add_argument(
        "--docs-path",
        dest="docs_path",
        default=None,
        help="Override local owner docs directory.",
    )
    p_verify.add_argument(
        "--repo-path",
        dest="repo_path",
        default=None,
        help="Override git repository path for snapshot verification.",
    )
    p_verify.add_argument(
        "--check-stale",
        dest="check_stale",
        action="store_true",
        default=False,
        help="Check whether the index is stale relative to --corpus inputs (read-only).",
    )
    p_verify.add_argument(
        "--corpus",
        action="append",
        default=None,
        help="Corpus pair `<profile>:<root>` (repeatable, used with --check-stale).",
    )
    p_verify.add_argument(
        "--citation-eligibility",
        dest="include_citation_eligibility",
        action="store_true",
        default=False,
        help="Include structured citation eligibility and entry-level verification.",
    )

    return parser


def _cmd_index(args: argparse.Namespace) -> int:
    corpora: list[tuple[dict[str, Any], str]] = []
    for spec in args.corpus:
        profile_spec, root = parse_corpus_spec(spec)
        prof = load_profile(profile_spec)
        corpora.append((prof, root))
    summary = indexer.build_index(
        args.db,
        corpora,
        include_manifest=bool(args.include_manifest),
    )
    sys.stdout.write(canonical_json(summary) + "\n")
    return EXIT_OK


def _cmd_query(args: argparse.Namespace) -> int:
    if args.limit < 0:
        raise RagError(ERR_USAGE_ERROR, "--limit must be non-negative")

    raw_chunk_ids = args.chunk_ids_raw
    if raw_chunk_ids is None:
        chunk_id: str | None = None
        chunk_ids: list[str] | None = None
    elif len(raw_chunk_ids) == 1:
        chunk_id = raw_chunk_ids[0]
        chunk_ids = None
    else:
        chunk_id = None
        chunk_ids = list(raw_chunk_ids)

    has_exact_id = any(
        v is not None for v in (args.doc_id, chunk_id, chunk_ids, args.entry_id)
    )
    if args.text is None and not has_exact_id and args.mode != "expand":
        raise RagError(ERR_USAGE_ERROR, "missing required argument: --text")

    if args.preview_chars is not None and args.mode != "preview":
        raise RagError(
            ERR_USAGE_ERROR, "--preview-chars is only valid with --mode preview"
        )
    preview_chars = 160 if args.preview_chars is None else args.preview_chars
    text_arg = "" if args.text is None else args.text

    filters: dict[str, Any] = {
        "project": args.project,
        "status": args.status,
        "document_type": args.document_type,
        "include_inactive": bool(args.include_inactive),
    }
    result = service.query(
        args.db,
        text_arg,
        filters=filters,
        limit=args.limit,
        docs_path=args.docs_path,
        repo_path=args.repo_path,
        read_only=True,
        compact=bool(args.compact),
        doc_id=args.doc_id,
        chunk_id=chunk_id,
        chunk_ids=chunk_ids,
        entry_id=args.entry_id,
        mode=args.mode,
        preview_chars=preview_chars,
        expected_fingerprint=args.expected_fingerprint,
    )
    sys.stdout.write(canonical_json(result) + "\n")
    return EXIT_OK


def _cmd_verify(args: argparse.Namespace) -> int:
    if args.corpus and not args.check_stale:
        raise RagError(ERR_USAGE_ERROR, "--corpus is only valid with --check-stale")
    if args.check_stale and not args.corpus:
        raise RagError(
            ERR_USAGE_ERROR,
            "--check-stale requires at least one --corpus <profile>:<root>",
        )
    result = service.verify(
        args.db,
        doc_id=args.doc_id,
        project=args.project,
        docs_path=args.docs_path,
        repo_path=args.repo_path,
        read_only=True,
        include_citation_eligibility=bool(args.include_citation_eligibility),
    )
    if args.check_stale:
        corpora = [
            (load_profile(profile_spec), root)
            for profile_spec, root in (parse_corpus_spec(spec) for spec in args.corpus)
        ]
        st = service.check_stale(args.db, corpora, read_only=True)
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
    sys.stdout.write(canonical_json(result) + "\n")
    return EXIT_VERIFY_FAILED if result.get("has_violation") else EXIT_OK


def _run(argv: Sequence[str]) -> int:
    parser = build_parser(sensitive_paths=argv)
    args = parser.parse_args(list(argv))
    if not args.command:
        raise RagError(ERR_USAGE_ERROR, "subcommand required: index, query, or verify")
    if args.command == "index":
        return _cmd_index(args)
    if args.command == "query":
        return _cmd_query(args)
    if args.command == "verify":
        return _cmd_verify(args)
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
