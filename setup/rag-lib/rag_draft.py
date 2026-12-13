#!/usr/bin/env python3
"""CLI entrypoint for draft writeback validation and staging (pure stdlib)."""

from __future__ import annotations

import argparse
import os
import re
import sys
from typing import Any, NoReturn

_RAG_LIB_DIR = os.path.dirname(os.path.abspath(__file__))
_HARNESS_ROOT = os.path.abspath(os.path.join(_RAG_LIB_DIR, "..", ".."))

if _RAG_LIB_DIR not in sys.path:
    sys.path.insert(0, _RAG_LIB_DIR)

from ragcore import corpus as corpus_mod  # noqa: E402
from ragcore import profile as profile_mod  # noqa: E402
from ragcore import writeback  # noqa: E402
from ragcore.contracts import (  # noqa: E402
    ERR_CORPUS_PARSE_ERROR,
    ERR_SOURCE_UNAVAILABLE,
    ERR_USAGE_ERROR,
    EXIT_OK,
    EXIT_VERIFY_FAILED,
    RagError,
    canonical_json,
)

_ABS_PATH_TOKEN_RE = re.compile(
    r"(?:[A-Za-z]:\\[^\s'\"`]+|/(?:[^\s/'\"`]+/)+[^\s/'\"`]*)"
)


def _sanitize_text(text: str, sensitive_paths: list[str]) -> str:
    clean = " ".join(text.splitlines()).strip()
    candidates: set[str] = {os.getcwd(), _HARNESS_ROOT}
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


class _ContractArgumentParser(argparse.ArgumentParser):
    """ArgumentParser converting CLI syntax failures to single-line RagError."""

    def error(self, message: str) -> NoReturn:  # pragma: no cover - exercised via CLI
        raise RagError(ERR_USAGE_ERROR, _sanitize_text(message, sys.argv[1:]))


def _build_parser() -> argparse.ArgumentParser:
    parser = _ContractArgumentParser(
        prog="rag_draft.py",
        description="Validate and stage knowledge drafts with W001-W008 guardrails.",
    )
    sub = parser.add_subparsers(dest="command")

    p_check = sub.add_parser(
        "check",
        prog="rag_draft.py check",
        help="Validate a draft markdown file against W001-W008.",
    )
    p_check.add_argument("--profile", required=True, help="Built-in profile name or JSON path")
    p_check.add_argument("--file", required=True, help="Draft markdown file path")
    p_check.add_argument("--staging-dir", default=None, help="Allowed staging directory")
    p_check.add_argument("--corpus-root", default=None, help="Corpus root for W004/W006 checks")

    p_stage = sub.add_parser(
        "stage",
        prog="rag_draft.py stage",
        help="Validate and stage a draft markdown file into staging_dir (O_EXCL).",
    )
    p_stage.add_argument("--profile", required=True, help="Built-in profile name or JSON path")
    p_stage.add_argument("--staging-dir", required=True, help="Target staging directory")
    p_stage.add_argument("--doc-id", required=True, help="Target draft document ID")
    p_stage.add_argument("--input", required=True, help="Input draft markdown file")
    p_stage.add_argument("--corpus-root", default=None, help="Corpus root for W004/W006 checks")

    return parser


def _split_input_draft(raw_text: str) -> tuple[str | None, str]:
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")
    if not lines or lines[0] != "---":
        return None, normalized
    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx] == "---":
            end_idx = idx
            break
    if end_idx is None:
        return normalized, ""
    return "\n".join(lines[1:end_idx]), "\n".join(lines[end_idx + 1 :])


def _load_optional_corpus(
    prof: dict[str, Any], corpus_root: str | None
) -> dict[str, Any] | None:
    if corpus_root is None:
        return None
    return corpus_mod.load_corpus(prof, corpus_root)


def _run(argv: list[str]) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    if not args.command:
        raise RagError(ERR_USAGE_ERROR, "subcommand required: check or stage")

    prof = profile_mod.load_profile(args.profile)
    loaded_corpus = _load_optional_corpus(prof, args.corpus_root)

    if args.command == "check":
        violations = writeback.check_draft(
            args.file,
            prof,
            corpus=loaded_corpus,
            staging_dir=args.staging_dir,
            repo_root=args.corpus_root,
        )
        sys.stdout.write(canonical_json(violations) + "\n")
        return EXIT_VERIFY_FAILED if violations else EXIT_OK

    if args.command == "stage":
        if not os.path.isfile(args.input):
            raise RagError(ERR_SOURCE_UNAVAILABLE, "input draft file not found")
        try:
            with open(args.input, "r", encoding="utf-8") as handle:
                raw_text = handle.read()
        except UnicodeDecodeError as exc:
            raise RagError(
                ERR_CORPUS_PARSE_ERROR, "input draft file is not valid UTF-8"
            ) from exc
        except OSError as exc:
            raise RagError(
                ERR_SOURCE_UNAVAILABLE,
                f"cannot read input draft file: {type(exc).__name__}",
            ) from exc

        fm_raw, body = _split_input_draft(raw_text)
        result = writeback.stage_draft(
            prof,
            args.staging_dir,
            args.doc_id,
            fm_raw,  # type: ignore[arg-type]
            body,
            corpus=loaded_corpus,
            repo_root=args.corpus_root,
        )
        sys.stdout.write(canonical_json(result) + "\n")
        return EXIT_OK

    raise RagError(ERR_USAGE_ERROR, "unknown subcommand")


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        return _run(raw_argv)
    except RagError as err:
        msg = _sanitize_text(err.format_stderr(), raw_argv)
        sys.stderr.write(msg + "\n")
        return err.exit_code


if __name__ == "__main__":
    sys.exit(main())
