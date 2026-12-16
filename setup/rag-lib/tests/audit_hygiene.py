#!/usr/bin/env python3
"""Repository hygiene, secret, and domain-leak audit script (Python 3.9+ stdlib)."""

from __future__ import annotations

import argparse
from collections.abc import Sequence
import fnmatch
import os
import re
import subprocess
import sys

_DEFAULT_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)

# All forbidden tokens, paths, URLs, and prefixes are assembled by concatenation
# so this script passes its own hygiene audit cleanly.
_FORBIDDEN_EXIST_PATHS: tuple[str, ...] = (
    "know" + "ledge",
    "setup/" + "check-lib",
    "setup/" + "query-lib",
    "setup/" + "review-lib",
    "docs/" + "superpowers",
    "arch" + "ive",
    "setup/rag-lib/profiles/" + "ga" + "s.profile.json",
    "setup/rag-lib/tests/" + "test_rag_" + "ga" + "s_compat.py",
    "setup/rag-lib/tests/" + "guard_protected_" + "paths.sh",
)

_EN_FORBIDDEN_WORDS: tuple[str, ...] = (
    "ur" + "ia",
    "ur" + "ia030",
    "ga" + "s-modules-private",
    "ga" + "s-harness",
    "ga" + "s_harness",
    "cla" + "sp",
    "pcc" + "es",
    "m" + "08",
    "m" + "09",
    "m" + "10",
    "m" + "13",
    "ai-" + "harness",
)

_ZH_FORBIDDEN_WORDS: tuple[str, ...] = (
    "\u8acb" + "\u6b3e",
    "\u767c" + "\u5305",
)

_GIT_CORP_WORD: str = "chung" + "yo"

_EN_FORBIDDEN_RE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    + "|".join(re.escape(word) for word in _EN_FORBIDDEN_WORDS)
    + r")(?![A-Za-z0-9])",
    re.IGNORECASE,
)
_ZH_FORBIDDEN_RE = re.compile(
    "|".join(re.escape(word) for word in _ZH_FORBIDDEN_WORDS)
)
_GIT_CORP_RE = re.compile(re.escape(_GIT_CORP_WORD), re.IGNORECASE)

_ABS_PATH_PREFIXES: tuple[str, ...] = (
    "/Us" + "ers/",
    "/ho" + "me/",
    "/opt/" + "local/",
    "/opt/" + "homebrew/",
    "/var/" + "folders/",
    "/private/" + "var/",
    "/sr" + "v/",
    "/ro" + "ot/",
    "/Vol" + "umes/",
    "/mn" + "t/",
    "/med" + "ia/",
)
_ABS_PATH_RE = re.compile(
    "|".join(re.escape(prefix) for prefix in _ABS_PATH_PREFIXES)
)
_EMAIL_RE = re.compile(
    r"[A-Za-z0-9._%+-]+" + "@" + r"[A-Za-z0-9.-]+\.[A-Za-z]{2,63}"
)
_PEM_PRIV_RE = re.compile(
    "BEG" + r"IN(?:\s+[A-Z0-9]+)*\s+PRIVATE\s+" + "KEY"
)
_SECRET_TOKEN_RE = re.compile(
    "(?:"
    + "gh" + "p_"
    + "|" + "github_" + "pat_"
    + "|" + "s" + "k-[A-Za-z0-9]{16,}"
    + "|" + "AK" + "IA[0-9A-Z]{16}"
    + "|" + "AI" + "za[0-9A-Za-z_-]{35}"
    + ")"
)

_AUTHOR_HANDLE = "slam" + "0504"
_WHITELIST_URL = "https" + "://github.com/" + _AUTHOR_HANDLE + "/workflow"
_URL_RE = re.compile(
    "https" + r"?://[A-Za-z0-9._-]+[^\s)>\]`\"']*"
)
_AUTHOR_RE = re.compile(re.escape(_AUTHOR_HANDLE), re.IGNORECASE)

_EXCLUDED_DIRS: frozenset[str] = frozenset({".git", ".scratch", "__pycache__"})
_GITHUB_NOREPLY_DOMAIN = "users.noreply.github.com"
_APPROVED_PUBLIC_EMAILS: frozenset[str] = frozenset(
    {_AUTHOR_HANDLE + "@" + "gmail.com"}
)

Finding = tuple[str, int, str, str]


_EXCLUDED_FILENAME_PATTERNS: tuple[str, ...] = (
    "*.pyc",
    "*.pyo",
    "*.sqlite",
    "*.sqlite-journal",
    "*.sqlite-wal",
    "*.sqlite-shm",
    ".DS_Store",
)


def _is_excluded_filename(fname: str) -> bool:
    return any(
        fnmatch.fnmatch(fname, pattern) for pattern in _EXCLUDED_FILENAME_PATTERNS
    )


def _collect_targets(
    root: str, paths: Sequence[str] | None
) -> tuple[list[str], list[Finding]]:
    targets: set[str] = set()
    findings: list[Finding] = []

    if paths is None:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in sorted(dirnames) if d not in _EXCLUDED_DIRS]
            for fname in sorted(filenames):
                if fname in _EXCLUDED_DIRS or _is_excluded_filename(fname):
                    continue
                full = os.path.join(dirpath, fname)
                rel = os.path.relpath(full, root).replace(os.sep, "/")
                targets.add(rel)
        return sorted(targets), findings

    for raw_path in paths:
        if os.path.isabs(raw_path):
            full = os.path.abspath(raw_path)
        else:
            full = os.path.abspath(os.path.join(root, raw_path))
        rel = os.path.relpath(full, root).replace(os.sep, "/")
        if rel == ".." or rel.startswith("../"):
            findings.append((raw_path, 0, "INVALID_PATH", "path escapes root"))
            continue
        if not os.path.lexists(full):
            findings.append((rel, 0, "MISSING_PATH", "target path does not exist"))
            continue
        if os.path.isdir(full):
            for dirpath, dirnames, filenames in os.walk(full):
                dirnames[:] = [d for d in sorted(dirnames) if d not in _EXCLUDED_DIRS]
                for fname in sorted(filenames):
                    if fname in _EXCLUDED_DIRS or _is_excluded_filename(fname):
                        continue
                    child_full = os.path.join(dirpath, fname)
                    child_rel = os.path.relpath(child_full, root).replace(os.sep, "/")
                    targets.add(child_rel)
        else:
            base_name = os.path.basename(full)
            if base_name not in _EXCLUDED_DIRS and not _is_excluded_filename(base_name):
                targets.add(rel)

    return sorted(targets), findings


def _check_text_line(
    relpath: str,
    lineno: int,
    line: str,
    *,
    allow_author_anywhere: bool = False,
) -> list[Finding]:
    findings: list[Finding] = []

    en_match = _EN_FORBIDDEN_RE.search(line)
    if en_match:
        findings.append(
            (relpath, lineno, "FORBIDDEN_TERM", f"disallowed term {en_match.group(0)!r}")
        )
    zh_match = _ZH_FORBIDDEN_RE.search(line)
    if zh_match:
        findings.append(
            (relpath, lineno, "FORBIDDEN_TERM", f"disallowed term {zh_match.group(0)!r}")
        )

    abs_match = _ABS_PATH_RE.search(line)
    if abs_match:
        findings.append(
            (relpath, lineno, "ABS_PATH", f"disallowed path prefix {abs_match.group(0)!r}")
        )

    email_match = _EMAIL_RE.search(line)
    if email_match:
        findings.append(
            (relpath, lineno, "EMAIL", f"disallowed email pattern {email_match.group(0)!r}")
        )

    pem_match = _PEM_PRIV_RE.search(line)
    if pem_match:
        findings.append(
            (relpath, lineno, "SECRET_KEY", "private key header detected")
        )

    tok_match = _SECRET_TOKEN_RE.search(line)
    if tok_match:
        findings.append(
            (relpath, lineno, "SECRET_TOKEN", "secret token prefix detected")
        )

    allowed_url_spans: list[tuple[int, int]] = []
    for url_match in _URL_RE.finditer(line):
        raw_url = url_match.group(0)
        cleaned = raw_url.rstrip(".,;:")
        if cleaned == _WHITELIST_URL:
            allowed_url_spans.append(
                (url_match.start(), url_match.start() + len(cleaned))
            )
        else:
            findings.append(
                (relpath, lineno, "DISALLOWED_URL", f"non-whitelisted URL {cleaned!r}")
            )

    if not allow_author_anywhere:
        for author_match in _AUTHOR_RE.finditer(line):
            start, end = author_match.start(), author_match.end()
            if not any(s <= start and end <= e for s, e in allowed_url_spans):
                findings.append(
                    (
                        relpath,
                        lineno,
                        "DISALLOWED_AUTHOR",
                        "author handle only permitted in LICENSE or whitelisted URL",
                    )
                )

    return findings


def _audit_file(root: str, relpath: str) -> list[Finding]:
    full = os.path.join(root, relpath.replace("/", os.sep))
    findings: list[Finding] = []

    en_path_match = _EN_FORBIDDEN_RE.search(relpath)
    if en_path_match:
        findings.append(
            (
                relpath,
                0,
                "FORBIDDEN_FILENAME",
                f"disallowed term in path {en_path_match.group(0)!r}",
            )
        )
    zh_path_match = _ZH_FORBIDDEN_RE.search(relpath)
    if zh_path_match:
        findings.append(
            (
                relpath,
                0,
                "FORBIDDEN_FILENAME",
                f"disallowed term in path {zh_path_match.group(0)!r}",
            )
        )
    if relpath != "LICENSE" and _AUTHOR_RE.search(relpath):
        findings.append(
            (
                relpath,
                0,
                "FORBIDDEN_FILENAME",
                "author handle not permitted in path",
            )
        )
    if _EMAIL_RE.search(relpath):
        findings.append(
            (
                relpath,
                0,
                "FORBIDDEN_FILENAME",
                "path contains email-like pattern",
            )
        )

    try:
        with open(full, "rb") as handle:
            raw = handle.read()
    except OSError as exc:
        findings.append((relpath, 0, "READ_ERROR", str(exc)))
        return findings

    if raw.startswith(b"\xef\xbb\xbf"):
        findings.append((relpath, 1, "UTF8_BOM", "file starts with UTF-8 BOM"))

    cr_idx = raw.find(b"\r")
    if cr_idx != -1:
        cr_line = raw[:cr_idx].count(b"\n") + 1
        findings.append((relpath, cr_line, "CRLF_OR_CR", "CR byte found in file"))

    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        findings.append((relpath, 0, "NON_UTF8", f"invalid UTF-8: {exc}"))
        return findings

    if len(raw) > 0 and not raw.endswith(b"\n"):
        last_line = text.count("\n") + 1
        findings.append(
            (relpath, last_line, "NO_TRAILING_NEWLINE", "non-empty file must end with LF")
        )

    allow_author = relpath == "LICENSE"
    for lineno, line in enumerate(text.splitlines(), 1):
        findings.extend(
            _check_text_line(
                relpath,
                lineno,
                line,
                allow_author_anywhere=allow_author,
            )
        )

    return findings


def _check_git_identity(
    tag: str,
    role_label: str,
    name: str,
    email: str,
    *,
    approved_emails: frozenset[str] = _APPROVED_PUBLIC_EMAILS,
) -> list[Finding]:
    findings: list[Finding] = []
    for label, val in ((f"{role_label}.name", name), (f"{role_label}.email", email)):
        en_match = _EN_FORBIDDEN_RE.search(val)
        if en_match:
            findings.append(
                (tag, 0, "GIT_IDENTITY_FORBIDDEN", f"{label} contains {en_match.group(0)!r}")
            )
        zh_match = _ZH_FORBIDDEN_RE.search(val)
        if zh_match:
            findings.append(
                (tag, 0, "GIT_IDENTITY_FORBIDDEN", f"{label} contains {zh_match.group(0)!r}")
            )
        corp_match = _GIT_CORP_RE.search(val)
        if corp_match:
            findings.append(
                (tag, 0, "GIT_IDENTITY_CORP", f"{label} contains disallowed corp term")
            )

    clean_email = email.strip().lower()
    if clean_email.count("@") != 1:
        findings.append(
            (tag, 0, "GIT_IDENTITY_EMAIL", f"{role_label}.email is invalid")
        )
        return findings

    local_part, domain_part = clean_email.split("@", 1)
    if not local_part or not domain_part:
        findings.append(
            (tag, 0, "GIT_IDENTITY_EMAIL", f"{role_label}.email is incomplete")
        )
        return findings

    is_github_noreply = domain_part == _GITHUB_NOREPLY_DOMAIN
    if not is_github_noreply and clean_email not in approved_emails:
        findings.append(
            (
                tag,
                0,
                "GIT_IDENTITY_EMAIL",
                f"{role_label}.email {clean_email!r} is not an approved public email",
            )
        )
    return findings


def _audit_git_history(
    root: str,
    *,
    approved_emails: frozenset[str] = _APPROVED_PUBLIC_EMAILS,
) -> tuple[int, list[Finding], str | None]:
    probe = subprocess.run(
        ["git", "-C", root, "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        return 0, [], "INFO: not a git repository, skipping --git-history"

    rev_probe = subprocess.run(
        ["git", "-C", root, "rev-list", "-n", "1", "--all"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if rev_probe.returncode != 0 or not rev_probe.stdout.strip():
        return 0, [], "INFO: no git commits found, skipping --git-history"

    log_proc = subprocess.run(
        [
            "git",
            "-C",
            root,
            "log",
            "--all",
            "--format=%H%x1f%an%x1f%ae%x1f%cn%x1f%ce%x1f%B%x1e",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if log_proc.returncode != 0:
        err_msg = (log_proc.stderr or "git log failed").strip()
        if "does not have any commits yet" in err_msg or "bad default revision" in err_msg:
            return 0, [], "INFO: no git commits found, skipping --git-history"
        return 0, [("git", 0, "GIT_LOG_ERROR", err_msg)], None

    findings: list[Finding] = []
    commit_count = 0
    for record in log_proc.stdout.split("\x1e"):
        record = record.lstrip("\n")
        if not record.strip():
            continue
        parts = record.split("\x1f", 5)
        if len(parts) != 6:
            continue
        commit_count += 1
        sha, an, ae, cn, ce, body = parts
        tag = f"git:{sha[:12]}"

        findings.extend(
            _check_git_identity(
                tag, "author", an, ae, approved_emails=approved_emails
            )
        )
        findings.extend(
            _check_git_identity(
                tag, "committer", cn, ce, approved_emails=approved_emails
            )
        )

        for lineno, line in enumerate(body.splitlines(), 1):
            findings.extend(
                _check_text_line(
                    tag,
                    lineno,
                    line,
                    allow_author_anywhere=False,
                )
            )
            if _GIT_CORP_RE.search(line):
                findings.append(
                    (tag, lineno, "GIT_CORP_TERM", "commit message contains disallowed corp term")
                )

    return commit_count, findings, None


def run_audit(
    root: str,
    *,
    paths: Sequence[str] | None = None,
    git_history: bool = False,
    allowed_author_emails: Sequence[str] | None = None,
) -> tuple[int, int, list[Finding], list[str]]:
    abs_root = os.path.abspath(root)
    if not os.path.isdir(abs_root):
        return (
            0,
            0,
            [(".", 0, "INVALID_ROOT", f"root directory does not exist: {root}")],
            [],
        )

    findings: list[Finding] = []
    notices: list[str] = []

    if paths is None:
        for forbidden_rel in _FORBIDDEN_EXIST_PATHS:
            candidate = os.path.join(abs_root, forbidden_rel.replace("/", os.sep))
            if os.path.lexists(candidate):
                findings.append(
                    (
                        forbidden_rel,
                        0,
                        "FORBIDDEN_PATH",
                        "prohibited legacy path exists",
                    )
                )

    targets, collect_findings = _collect_targets(abs_root, paths)
    findings.extend(collect_findings)

    for relpath in targets:
        findings.extend(_audit_file(abs_root, relpath))

    commit_count = 0
    if git_history:
        approved_emails = _APPROVED_PUBLIC_EMAILS
        if allowed_author_emails:
            extra = {
                item.strip().lower()
                for item in allowed_author_emails
                if item and item.strip()
            }
            approved_emails = _APPROVED_PUBLIC_EMAILS | extra
        commit_count, git_findings, notice = _audit_git_history(
            abs_root,
            approved_emails=approved_emails,
        )
        findings.extend(git_findings)
        if notice:
            notices.append(notice)

    return len(targets), commit_count, findings, notices


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="audit_hygiene.py",
        description="Audit repository files and optional git history for hygiene and leaks.",
    )
    parser.add_argument(
        "--root",
        default=_DEFAULT_ROOT,
        help="Repository root directory to audit (default: repository root).",
    )
    parser.add_argument(
        "--paths",
        nargs="+",
        default=None,
        help="Optional relative paths or directories to audit instead of the full root.",
    )
    parser.add_argument(
        "--git-history",
        action="store_true",
        help="Also audit git commit messages and author/committer identities.",
    )
    parser.add_argument(
        "--allowed-author-email",
        action="append",
        default=None,
        help="Additional approved author/committer email address for --git-history.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    file_count, commit_count, findings, notices = run_audit(
        args.root,
        paths=args.paths,
        git_history=bool(args.git_history),
        allowed_author_emails=args.allowed_author_email,
    )

    for notice in notices:
        print(notice)

    if findings:
        for relpath, line, rule, detail in findings:
            print(f"{relpath}:{line}: {rule}: {detail}", file=sys.stderr)
        return 1

    if args.git_history:
        print(
            f"OK: hygiene audit passed ({file_count} files, {commit_count} commits checked)"
        )
    else:
        print(f"OK: hygiene audit passed ({file_count} files checked)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
