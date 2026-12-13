"""Isolated draft writeback guardrails and atomic non-overwriting staging (pure stdlib).

Enforces W001-W008 validation rules across outer frontmatter and embedded
fenced-entry blocks before writing to a temporary file and atomically publishing
via `os.link`. Contains no deletion or overwrite primitives.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
import hashlib
import os
import re
import tempfile
from typing import Any

from ragcore.chunking import _is_fence_close, _parse_fence_open
from ragcore.contracts import (
    ERR_CONFIG_ERROR,
    ERR_CORPUS_PARSE_ERROR,
    ERR_DRAFT_VIOLATION,
    ERR_PROFILE_INVALID,
    ERR_PROFILE_VIOLATION,
    ERR_SOURCE_UNAVAILABLE,
    RagError,
)
from ragcore.corpus import load_corpus
from ragcore.profile import load_profile, validate_profile

from . import yamlsubset

_RAG_LIB_DIR = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
)
_HARNESS_ROOT = os.path.abspath(os.path.join(_RAG_LIB_DIR, "..", ".."))

_REQUIRED_DRAFT_STATUS: str = "draft"
_EXACT_DRAFT_STATUS_LINE: str = "status: draft"
_FORBIDDEN_APPROVAL_KEYS: frozenset[str] = frozenset(
    {"approved_by", "approved_at", "approval_ref"}
)
_DEFAULT_DENY_PATTERNS: tuple[str, ...] = (
    "https?://",
    r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}",
)

_YAML_KEY_LINE_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:(?:\s*(.*))?$")
_SAFE_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SAFE_DOC_ID_RE = re.compile(r"^[A-Za-z0-9._-]+$")


def _ensure_writeback_profile(prof: Mapping[str, Any]) -> None:
    """Enforce literal 'draft' writeback authority independent of profile renames."""
    statuses = prof.get("statuses")
    if (
        prof.get("draft_status") != _REQUIRED_DRAFT_STATUS
        or not isinstance(statuses, Sequence)
        or isinstance(statuses, (str, bytes))
        or _REQUIRED_DRAFT_STATUS not in statuses
        or prof.get("approved_status") == _REQUIRED_DRAFT_STATUS
    ):
        raise RagError(
            ERR_PROFILE_VIOLATION,
            "writeback requires profile draft_status='draft' in statuses distinct from approved_status",
        )


def _resolve_profile(profile_or_name: Mapping[str, Any] | str) -> dict[str, Any]:
    if isinstance(profile_or_name, str):
        prof = load_profile(profile_or_name)
        _ensure_writeback_profile(prof)
        return prof
    if not isinstance(profile_or_name, Mapping):
        raise RagError(
            ERR_PROFILE_INVALID, "profile must be a mapping or profile identifier"
        )
    prof = dict(profile_or_name)
    errs = validate_profile(prof)
    if errs:
        raise RagError(
            ERR_PROFILE_INVALID,
            f"invalid profile: {'; '.join(errs)}",
            details=errs,
        )
    _ensure_writeback_profile(prof)
    return prof


def _is_within_dir(target_real: str, base_real: str) -> bool:
    if target_real == base_real:
        return False
    try:
        return os.path.commonpath([base_real, target_real]) == base_real
    except ValueError:
        return False


def _is_same_or_within_dir(target_real: str, base_real: str) -> bool:
    if target_real == base_real:
        return True
    try:
        return os.path.commonpath([base_real, target_real]) == base_real
    except ValueError:
        return False


def _knowledge_root_reals(
    profile: Mapping[str, Any],
    repo_root: str | os.PathLike[str] | None,
    extra_roots: Sequence[str] = (),
) -> list[str]:
    base_candidates: list[str] = []
    if repo_root is not None:
        root_str = os.fspath(repo_root)
        if not isinstance(root_str, str) or not root_str.strip():
            raise RagError(ERR_CONFIG_ERROR, "repo_root must be a non-empty path")
        raw_candidates: tuple[str, ...] = (root_str, *extra_roots)
    else:
        raw_candidates = (os.getcwd(), _HARNESS_ROOT, *extra_roots)

    for candidate in raw_candidates:
        real_c = os.path.realpath(candidate)
        if real_c not in base_candidates:
            base_candidates.append(real_c)

    roots: list[str] = []
    for raw_kr in profile.get("knowledge_roots") or ():
        if not isinstance(raw_kr, str) or not raw_kr.strip():
            continue
        kr_rel = raw_kr.strip("/")
        parts = [p for p in kr_rel.split("/") if p]
        for base_real in base_candidates:
            kr_abs = os.path.join(base_real, *parts) if parts else base_real
            kr_real = os.path.realpath(kr_abs)
            if kr_real not in roots:
                roots.append(kr_real)
    return roots


def _resolve_deny_regexes(profile: Mapping[str, Any]) -> list[re.Pattern[str]]:
    if "deny_patterns" not in profile or profile.get("deny_patterns") is None:
        raw_patterns: Sequence[Any] = _DEFAULT_DENY_PATTERNS
    else:
        raw_patterns = profile["deny_patterns"]
    compiled: list[re.Pattern[str]] = []
    for pat in raw_patterns:
        if not isinstance(pat, str):
            raise RagError(ERR_PROFILE_INVALID, "deny_patterns entries must be strings")
        try:
            compiled.append(re.compile(pat))
        except re.error as exc:
            raise RagError(
                ERR_PROFILE_INVALID, "invalid regex in profile deny_patterns"
            ) from exc
    return compiled


def _extract_corpus_docs(
    corpus: Any,
    profile: Mapping[str, Any],
    repo_root: str | os.PathLike[str] | None = None,
) -> tuple[list[tuple[str, str]], list[str]]:
    """Return `([(doc_id, status), ...], extra_repo_roots)` from a corpus argument."""
    if corpus is None:
        return [], []

    extra_roots: list[str] = []
    if isinstance(corpus, (str, os.PathLike)):
        corpus_root = os.fspath(corpus)
        if not isinstance(corpus_root, str) or not corpus_root.strip():
            raise RagError(ERR_CONFIG_ERROR, "corpus root directory not found")
        extra_roots.append(corpus_root)
        corpus = load_corpus(dict(profile), corpus_root)
    else:
        if not isinstance(corpus, Mapping) and (
            not isinstance(corpus, Iterable) or isinstance(corpus, (bytes, bytearray))
        ):
            raise RagError(
                ERR_CONFIG_ERROR, "corpus must be a load_corpus dict, iterable, or path"
            )
        root_val = corpus.get("root") if isinstance(corpus, Mapping) else None
        if isinstance(root_val, str) and root_val.strip():
            extra_roots.append(root_val)
        elif repo_root is None:
            raise RagError(
                ERR_CONFIG_ERROR,
                "repo_root is required when passing a preloaded corpus without root",
            )

    records: list[tuple[str, str]] = []
    if isinstance(corpus, Mapping):
        if "documents" in corpus:
            items: Iterable[Any] = corpus["documents"]
        else:
            for k, v in corpus.items():
                if k == "root":
                    continue
                if isinstance(v, str) and isinstance(k, str) and k:
                    records.append((k, v))
                elif isinstance(v, Mapping):
                    did = v.get("doc_id") or (k if isinstance(k, str) else None)
                    st = v.get("status")
                    if isinstance(did, str) and did and isinstance(st, str):
                        records.append((did, st))
                else:
                    did = getattr(v, "doc_id", None) or (k if isinstance(k, str) else None)
                    st = getattr(v, "status", None)
                    if isinstance(did, str) and did and isinstance(st, str):
                        records.append((did, st))
            return records, extra_roots
    elif isinstance(corpus, Iterable) and not isinstance(corpus, (bytes, bytearray)):
        items = corpus
    else:
        raise RagError(
            ERR_CONFIG_ERROR, "corpus must be a load_corpus dict, iterable, or path"
        )

    for item in items:
        if isinstance(item, Mapping):
            did = item.get("doc_id")
            st = item.get("status")
        else:
            did = getattr(item, "doc_id", None)
            st = getattr(item, "status", None)
        if isinstance(did, str) and did and isinstance(st, str):
            records.append((did, st))
    return records, extra_roots


def _find_forbidden_keys_in_obj(obj: Any, found: set[str]) -> None:
    if isinstance(obj, Mapping):
        for key, val in obj.items():
            if isinstance(key, str) and key in _FORBIDDEN_APPROVAL_KEYS:
                found.add(key)
            _find_forbidden_keys_in_obj(val, found)
    elif isinstance(obj, (list, tuple)):
        for item in obj:
            _find_forbidden_keys_in_obj(item, found)


def _strip_optional_quotes(raw_val: str) -> str | None:
    trimmed = raw_val.strip()
    if not trimmed:
        return None
    if len(trimmed) >= 2 and trimmed.startswith('"') and trimmed.endswith('"'):
        return trimmed[1:-1]
    if any(ch in trimmed for ch in ("'", '"', "[", "]", "{", "}", " ")):
        return None
    return trimmed


def _dedupe_block_syntax_check(
    lines: Sequence[str], dup_indents: Mapping[int, int]
) -> bool:
    """Return True if remaining lines and skipped duplicate snippets parse cleanly."""
    filtered: list[str] = []
    skipped_blocks: list[list[str]] = []
    current_skip: list[str] | None = None
    skip_below: int | None = None

    for idx, raw_line in enumerate(lines):
        stripped_right = raw_line.rstrip()
        if stripped_right.strip() == "" or stripped_right.lstrip().startswith("#"):
            if skip_below is None:
                filtered.append(raw_line)
            continue

        leading = len(raw_line) - len(raw_line.lstrip(" "))
        if skip_below is not None:
            if leading > skip_below:
                if current_skip is not None:
                    current_skip.append(raw_line[skip_below:])
                continue
            if current_skip is not None:
                skipped_blocks.append(current_skip)
                current_skip = None
            skip_below = None

        if idx in dup_indents:
            skip_below = dup_indents[idx]
            current_skip = [raw_line[skip_below:]]
            continue

        filtered.append(raw_line)

    if current_skip is not None:
        skipped_blocks.append(current_skip)

    try:
        parsed = yamlsubset.parse("\n".join(filtered))
    except yamlsubset.YamlError:
        return False
    if not isinstance(parsed, dict):
        return False

    for block in skipped_blocks:
        if not block:
            continue
        first_clean = block[0].lstrip()
        if first_clean.startswith("- "):
            block_text = "\n".join(
                [first_clean[2:]] + [ln[2:] if ln.startswith("  ") else ln for ln in block[1:]]
            )
        else:
            block_text = "\n".join(block)
        try:
            sub_parsed = yamlsubset.parse(block_text)
        except yamlsubset.YamlError:
            return False
        if not isinstance(sub_parsed, dict):
            return False
    return True


def _inspect_yaml_block(
    lines: Sequence[str],
    *,
    scope_label: str,
) -> tuple[list[dict[str, str]], dict[str, Any] | None, str | None]:
    """Inspect a YAML-subset block for W001, W002, W003, and W008."""
    violations: list[dict[str, str]] = []
    scopes: list[tuple[int, set[str]]] = []
    dup_indents: dict[int, int] = {}
    dup_reported: set[str] = set()
    forbidden_reported: set[str] = set()
    top_status_lines: list[tuple[int, str]] = []
    raw_doc_id: str | None = None

    for idx, raw_line in enumerate(lines):
        stripped_right = raw_line.rstrip()
        if stripped_right.strip() == "" or stripped_right.lstrip().startswith("#"):
            continue

        leading = len(raw_line) - len(raw_line.lstrip(" "))
        content_no_trail = stripped_right[leading:]
        content_stripped = content_no_trail.lstrip("\t")

        if content_stripped == "-" or content_stripped.startswith("- "):
            while scopes and scopes[-1][0] >= leading:
                scopes.pop()
            if content_stripped.startswith("- "):
                item_body = content_stripped[2:]
                m_item = _YAML_KEY_LINE_RE.match(item_body)
                if m_item:
                    key = m_item.group(1)
                    scopes.append((leading + 2, {key}))
                    if key in _FORBIDDEN_APPROVAL_KEYS and key not in forbidden_reported:
                        forbidden_reported.add(key)
                        violations.append(
                            {
                                "code": "W003",
                                "message": f"forbidden approval key '{key}' in {scope_label}",
                            }
                        )
            continue

        while scopes and scopes[-1][0] > leading:
            scopes.pop()

        m_key = _YAML_KEY_LINE_RE.match(content_stripped)
        if m_key:
            key = m_key.group(1)
            val_part = m_key.group(2) or ""
            if not scopes or scopes[-1][0] < leading:
                scopes.append((leading, {key}))
            elif scopes[-1][0] == leading:
                if key in scopes[-1][1]:
                    dup_indents[idx] = leading
                    if key not in dup_reported:
                        dup_reported.add(key)
                        violations.append(
                            {
                                "code": "W008",
                                "message": f"duplicate key '{key}' in {scope_label}",
                            }
                        )
                else:
                    scopes[-1][1].add(key)
            else:
                scopes.append((leading, {key}))

            if key in _FORBIDDEN_APPROVAL_KEYS and key not in forbidden_reported:
                forbidden_reported.add(key)
                violations.append(
                    {
                        "code": "W003",
                        "message": f"forbidden approval key '{key}' in {scope_label}",
                    }
                )

            if leading == 0 and not raw_line.startswith("\t") and key == "status":
                top_status_lines.append((idx + 1, raw_line))
            if (
                leading == 0
                and not raw_line.startswith("\t")
                and key == "doc_id"
                and raw_doc_id is None
            ):
                raw_doc_id = _strip_optional_quotes(val_part)

    w002_emitted = False
    if not top_status_lines:
        w002_emitted = True
        violations.append(
            {
                "code": "W002",
                "message": f"missing required 'status' in {scope_label}; expected '{_REQUIRED_DRAFT_STATUS}'",
            }
        )
    else:
        for lineno, raw_status_line in top_status_lines:
            if raw_status_line != _EXACT_DRAFT_STATUS_LINE:
                w002_emitted = True
                violations.append(
                    {
                        "code": "W002",
                        "message": (
                            f"non-draft or non-exact 'status' in {scope_label} "
                            f"at line {lineno}; expected exact '{_EXACT_DRAFT_STATUS_LINE}'"
                        ),
                    }
                )

    parsed_dict: dict[str, Any] | None = None
    raw_text = "\n".join(lines)
    try:
        parsed = yamlsubset.parse(raw_text)
    except yamlsubset.YamlError as exc:
        if exc.message.startswith("duplicate key ") and dup_indents:
            if not _dedupe_block_syntax_check(lines, dup_indents):
                violations.append(
                    {
                        "code": "W001",
                        "message": f"invalid YAML syntax in {scope_label} at line {exc.line}",
                    }
                )
        else:
            violations.append(
                {
                    "code": "W001",
                    "message": f"invalid YAML syntax in {scope_label} at line {exc.line}",
                }
            )
    else:
        if not isinstance(parsed, dict):
            violations.append(
                {
                    "code": "W001",
                    "message": f"expected YAML mapping in {scope_label}",
                }
            )
        else:
            parsed_dict = parsed
            obj_forbidden: set[str] = set()
            _find_forbidden_keys_in_obj(parsed_dict, obj_forbidden)
            for fkey in sorted(obj_forbidden):
                if fkey not in forbidden_reported:
                    forbidden_reported.add(fkey)
                    violations.append(
                        {
                            "code": "W003",
                            "message": f"forbidden approval key '{fkey}' in {scope_label}",
                        }
                    )
            if parsed_dict.get("status") != _REQUIRED_DRAFT_STATUS and not w002_emitted:
                violations.append(
                    {
                        "code": "W002",
                        "message": f"status in {scope_label} must equal '{_REQUIRED_DRAFT_STATUS}'",
                    }
                )
            if isinstance(parsed_dict.get("doc_id"), str) and parsed_dict["doc_id"]:
                raw_doc_id = parsed_dict["doc_id"]

    return violations, parsed_dict, raw_doc_id


def _inspect_embedded_fenced_entries(
    body_lines: Sequence[str],
    *,
    entry_langs: set[str],
) -> list[dict[str, str]]:
    """Scan body for `fenced_entry_langs` blocks and enforce W001/W002/W003/W008."""
    if not entry_langs:
        return []

    violations: list[dict[str, str]] = []
    idx = 0
    total = len(body_lines)
    entry_seq = 0

    while idx < total:
        fence = _parse_fence_open(body_lines[idx])
        if fence is None:
            idx += 1
            continue

        fence_char, fence_len, lang = fence
        start_idx = idx
        idx += 1
        closed = False
        while idx < total:
            if _is_fence_close(body_lines[idx], fence_char, fence_len):
                closed = True
                break
            idx += 1

        if lang in entry_langs:
            entry_seq += 1
            scope_label = f"{lang} fenced-entry #{entry_seq}"
            if not closed:
                violations.append(
                    {
                        "code": "W001",
                        "message": f"unterminated {scope_label}",
                    }
                )
                break
            inner_lines = body_lines[start_idx + 1 : idx]
            entry_violations, _, _ = _inspect_yaml_block(
                inner_lines,
                scope_label=scope_label,
            )
            violations.extend(entry_violations)
        elif not closed:
            break

        idx += 1

    return violations


def _check_content_text(
    raw_text: str,
    profile: Mapping[str, Any],
    *,
    corpus_docs: Sequence[tuple[str, str]],
    explicit_doc_id: str | None = None,
) -> list[dict[str, str]]:
    """Validate draft raw text (W001, W002, W003, W004, W007, W008) in memory."""
    violations: list[dict[str, str]] = []
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")

    deny_regexes = _resolve_deny_regexes(profile)
    for idx, rx in enumerate(deny_regexes, 1):
        if rx.search(raw_text) or rx.search(normalized):
            violations.append(
                {
                    "code": "W007",
                    "message": f"draft content matches deny_patterns rule #{idx}",
                }
            )

    lines = normalized.split("\n")
    entry_langs = {
        str(lang).strip()
        for lang in (profile.get("chunking") or {}).get("fenced_entry_langs") or ()
        if str(lang).strip()
    }

    extracted_doc_id: str | None = None
    body_lines: Sequence[str] = ()

    if not lines or lines[0] != "---":
        violations.append(
            {
                "code": "W001",
                "message": "missing leading frontmatter delimiter '---'",
            }
        )
        body_lines = lines
    else:
        end_idx: int | None = None
        for idx in range(1, len(lines)):
            if lines[idx] == "---":
                end_idx = idx
                break
        if end_idx is None:
            violations.append(
                {
                    "code": "W001",
                    "message": "unterminated frontmatter block",
                }
            )
        else:
            fm_lines = lines[1:end_idx]
            body_lines = lines[end_idx + 1 :]
            fm_violations, _, extracted_doc_id = _inspect_yaml_block(
                fm_lines,
                scope_label="outer frontmatter",
            )
            violations.extend(fm_violations)

    violations.extend(
        _inspect_embedded_fenced_entries(
            body_lines,
            entry_langs=entry_langs,
        )
    )

    candidate_ids: list[str] = []
    for cid in (explicit_doc_id, extracted_doc_id):
        if isinstance(cid, str) and cid and cid not in candidate_ids:
            candidate_ids.append(cid)

    for cid in candidate_ids:
        for existing_id, existing_status in corpus_docs:
            if existing_id == cid and existing_status != _REQUIRED_DRAFT_STATUS:
                safe_id = cid if _SAFE_DOC_ID_RE.match(cid) else "<doc_id>"
                violations.append(
                    {
                        "code": "W004",
                        "message": (
                            f"doc_id '{safe_id}' conflicts with non-draft document "
                            f"(status '{existing_status}') in corpus"
                        ),
                    }
                )
                break

    return violations


def _dedupe_and_sort_violations(
    violations: Iterable[dict[str, str]]
) -> list[dict[str, str]]:
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, str]] = []
    for item in violations:
        pair = (item["code"], item["message"])
        if pair not in seen:
            seen.add(pair)
            out.append({"code": item["code"], "message": item["message"]})
    out.sort(key=lambda item: (item["code"], item["message"]))
    return out


def _format_scalar(val: Any, *, unquoted_exact: bool = False) -> str:
    if val is None:
        return "null"
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, int):
        return str(val)
    if isinstance(val, str):
        if "\n" in val or "\r" in val:
            raise ValueError("multiline string unsupported in yamlsubset")
        if unquoted_exact and re.fullmatch(r"[A-Za-z0-9_-]+", val):
            return val
        escaped = val.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    raise ValueError(f"unsupported frontmatter value type: {type(val).__name__}")


def _emit_mapping_lines(
    mapping: Mapping[str, Any],
    indent: int,
    *,
    out: list[str],
) -> None:
    prefix = " " * indent
    for key, val in mapping.items():
        if not isinstance(key, str) or not _SAFE_KEY_RE.match(key):
            raise ValueError("invalid frontmatter key")
        if isinstance(val, Mapping):
            if not val:
                raise ValueError("empty mapping unsupported in yamlsubset")
            out.append(f"{prefix}{key}:")
            _emit_mapping_lines(val, indent + 2, out=out)
        elif isinstance(val, list):
            if not val:
                out.append(f"{prefix}{key}: []")
            else:
                out.append(f"{prefix}{key}:")
                _emit_list_lines(val, indent + 2, out=out)
        else:
            unquoted = indent == 0 and key == "status" and val == _REQUIRED_DRAFT_STATUS
            out.append(f"{prefix}{key}: {_format_scalar(val, unquoted_exact=unquoted)}")


def _emit_list_lines(
    seq: Sequence[Any],
    indent: int,
    *,
    out: list[str],
) -> None:
    prefix = " " * indent
    for item in seq:
        if isinstance(item, Mapping):
            if not item:
                raise ValueError("empty mapping list item unsupported in yamlsubset")
            entries = list(item.items())
            first_k, first_v = entries[0]
            if not isinstance(first_k, str) or not _SAFE_KEY_RE.match(first_k):
                raise ValueError("invalid frontmatter key")
            if isinstance(first_v, Mapping):
                if not first_v:
                    raise ValueError("empty mapping unsupported in yamlsubset")
                out.append(f"{prefix}- {first_k}:")
                _emit_mapping_lines(first_v, indent + 4, out=out)
            elif isinstance(first_v, list):
                if not first_v:
                    out.append(f"{prefix}- {first_k}: []")
                else:
                    out.append(f"{prefix}- {first_k}:")
                    _emit_list_lines(first_v, indent + 4, out=out)
            else:
                out.append(f"{prefix}- {first_k}: {_format_scalar(first_v)}")
            if len(entries) > 1:
                rest = {k: v for k, v in entries[1:]}
                _emit_mapping_lines(rest, indent + 2, out=out)
        elif isinstance(item, list):
            flow_items = ", ".join(_format_scalar(sub) for sub in item)
            out.append(f"{prefix}- [{flow_items}]")
        else:
            out.append(f"{prefix}- {_format_scalar(item)}")


def _serialize_frontmatter(frontmatter: Mapping[str, Any]) -> str:
    lines: list[str] = []
    _emit_mapping_lines(frontmatter, 0, out=lines)
    return "\n".join(lines)


def _assemble_markdown(fm_raw: str, body: str) -> str:
    body_clean = body.replace("\r\n", "\n").replace("\r", "\n").lstrip("\n")
    fm_clean = fm_raw.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if body_clean:
        if not body_clean.endswith("\n"):
            body_clean += "\n"
        if fm_clean:
            return f"---\n{fm_clean}\n---\n\n{body_clean}"
        return f"---\n---\n\n{body_clean}"
    if fm_clean:
        return f"---\n{fm_clean}\n---\n"
    return "---\n---\n"


def check_draft(
    path: str | os.PathLike[str],
    profile: Mapping[str, Any] | str,
    corpus: Any = None,
    staging_dir: str | os.PathLike[str] | None = None,
    repo_root: str | os.PathLike[str] | None = None,
) -> list[dict[str, str]]:
    """Validate a draft Markdown file against W001-W008 without modifying disk.

    Returns a deterministic list of `{"code": "W00x", "message": "..."}` dicts
    never containing absolute filesystem paths.
    """
    prof = _resolve_profile(profile)
    path_str = os.fspath(path)
    if not isinstance(path_str, str) or not path_str.strip():
        raise RagError(ERR_CONFIG_ERROR, "draft path must be non-empty")

    corpus_docs, extra_roots = _extract_corpus_docs(corpus, prof, repo_root=repo_root)
    violations: list[dict[str, str]] = []

    target_real = os.path.realpath(path_str)

    if staging_dir is not None:
        staging_str = os.fspath(staging_dir)
        if not isinstance(staging_str, str) or not staging_str.strip():
            raise RagError(ERR_CONFIG_ERROR, "staging_dir must be non-empty")
        staging_real = os.path.realpath(staging_str)
        if not _is_within_dir(target_real, staging_real):
            violations.append(
                {
                    "code": "W005",
                    "message": "target path resolves outside staging_dir",
                }
            )

    kr_reals = _knowledge_root_reals(prof, repo_root, extra_roots=extra_roots)
    if any(_is_same_or_within_dir(target_real, kr) for kr in kr_reals):
        violations.append(
            {
                "code": "W006",
                "message": "target path resolves inside profile knowledge_roots",
            }
        )

    if not os.path.exists(path_str) and not os.path.islink(path_str):
        if violations:
            return _dedupe_and_sort_violations(violations)
        raise RagError(ERR_SOURCE_UNAVAILABLE, "draft file not found")

    if not os.path.isfile(path_str):
        if violations:
            return _dedupe_and_sort_violations(violations)
        raise RagError(ERR_SOURCE_UNAVAILABLE, "draft path is not a regular file")

    try:
        with open(path_str, "r", encoding="utf-8") as handle:
            raw_text = handle.read()
    except UnicodeDecodeError as exc:
        raise RagError(
            ERR_CORPUS_PARSE_ERROR, "draft file is not valid UTF-8"
        ) from exc
    except OSError as exc:
        raise RagError(
            ERR_SOURCE_UNAVAILABLE, f"cannot read draft file: {type(exc).__name__}"
        ) from exc

    violations.extend(
        _check_content_text(
            raw_text,
            prof,
            corpus_docs=corpus_docs,
        )
    )
    return _dedupe_and_sort_violations(violations)


def stage_draft(
    profile: Mapping[str, Any] | str,
    staging_dir: str | os.PathLike[str],
    doc_id: str,
    frontmatter: Mapping[str, Any] | str,
    body: str,
    corpus: Any = None,
    repo_root: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Validate draft in memory (W001-W008) and atomically stage `<staging_dir>/<doc_id>.md`.

    Writes UTF-8 bytes to a temporary file (`NamedTemporaryFile`), flushes and calls
    `os.fsync`, then atomically publishes via `os.link`. Never overwrites existing
    files or writes into `knowledge_roots`.
    Raises `RagError(ERR_DRAFT_VIOLATION, ...)` on any guardrail violation or collision.
    """
    prof = _resolve_profile(profile)

    if staging_dir is None:
        raise RagError(ERR_CONFIG_ERROR, "staging_dir is required")
    staging_str = os.fspath(staging_dir)
    if not isinstance(staging_str, str) or not staging_str.strip():
        raise RagError(ERR_CONFIG_ERROR, "staging_dir must be a non-empty path")

    if not isinstance(doc_id, str) or not doc_id.strip() or "\x00" in doc_id:
        raise RagError(ERR_DRAFT_VIOLATION, "doc_id must be a non-empty identifier")

    if not isinstance(body, str):
        raise RagError(ERR_DRAFT_VIOLATION, "body must be a string")

    corpus_docs, extra_roots = _extract_corpus_docs(corpus, prof, repo_root=repo_root)
    violations: list[dict[str, str]] = []

    staging_real = os.path.realpath(staging_str)
    dest_candidate = os.path.join(staging_str, f"{doc_id}.md")
    dest_real = os.path.realpath(dest_candidate)

    w005_failed = False
    if not _is_within_dir(dest_real, staging_real):
        w005_failed = True
        violations.append(
            {
                "code": "W005",
                "message": "target path resolves outside staging_dir",
            }
        )

    kr_reals = _knowledge_root_reals(prof, repo_root, extra_roots=extra_roots)
    if any(_is_same_or_within_dir(dest_real, kr) for kr in kr_reals):
        violations.append(
            {
                "code": "W006",
                "message": "target path resolves inside profile knowledge_roots",
            }
        )

    if not w005_failed and ("/" in doc_id or "\\" in doc_id):
        violations.append(
            {
                "code": "W005",
                "message": "doc_id must not contain directory separators",
            }
        )

    full_text = ""
    if isinstance(frontmatter, Mapping):
        if "doc_id" in frontmatter and frontmatter["doc_id"] != doc_id:
            violations.append(
                {
                    "code": "W001",
                    "message": "frontmatter doc_id does not match doc_id argument",
                }
            )
        fm_copy = dict(frontmatter)
        if "doc_id" not in fm_copy:
            fm_copy["doc_id"] = doc_id

        obj_forbidden: set[str] = set()
        _find_forbidden_keys_in_obj(fm_copy, obj_forbidden)
        for fkey in sorted(obj_forbidden):
            violations.append(
                {
                    "code": "W003",
                    "message": f"forbidden approval key '{fkey}' in outer frontmatter",
                }
            )
        if fm_copy.get("status") != _REQUIRED_DRAFT_STATUS:
            violations.append(
                {
                    "code": "W002",
                    "message": f"outer frontmatter 'status' must be exact '{_REQUIRED_DRAFT_STATUS}'",
                }
            )

        try:
            fm_raw = _serialize_frontmatter(fm_copy)
        except ValueError:
            violations.append(
                {
                    "code": "W001",
                    "message": "frontmatter contains structure unsupported by yamlsubset",
                }
            )
            full_text = body
        else:
            full_text = _assemble_markdown(fm_raw, body)
        violations.extend(
            _check_content_text(
                full_text,
                prof,
                corpus_docs=corpus_docs,
                explicit_doc_id=doc_id,
            )
        )
    elif isinstance(frontmatter, str):
        fm_norm = frontmatter.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
        fm_lines = fm_norm.split("\n")
        if fm_lines and fm_lines[0] == "---":
            if len(fm_lines) >= 2 and fm_lines[-1] == "---":
                fm_norm = "\n".join(fm_lines[1:-1])
            else:
                violations.append(
                    {
                        "code": "W001",
                        "message": "unterminated frontmatter block",
                    }
                )
                fm_norm = "\n".join(fm_lines[1:])

        prelim_text = _assemble_markdown(fm_norm, body)
        content_violations = _check_content_text(
            prelim_text,
            prof,
            corpus_docs=corpus_docs,
            explicit_doc_id=doc_id,
        )
        violations.extend(content_violations)

        # Check frontmatter doc_id match if present, or inject doc_id if absent & valid.
        try:
            parsed_fm = yamlsubset.parse(fm_norm)
        except yamlsubset.YamlError:
            parsed_fm = None

        if isinstance(parsed_fm, dict) and "doc_id" in parsed_fm:
            if parsed_fm["doc_id"] != doc_id:
                violations.append(
                    {
                        "code": "W001",
                        "message": "frontmatter doc_id does not match doc_id argument",
                    }
                )
            full_text = prelim_text
        elif isinstance(parsed_fm, dict) and _SAFE_DOC_ID_RE.match(doc_id):
            injected = f'doc_id: "{doc_id}"\n{fm_norm}' if fm_norm.strip() else f'doc_id: "{doc_id}"'
            full_text = _assemble_markdown(injected, body)
            # Re-verify deny_patterns against assembled text including injected doc_id.
            for idx, rx in enumerate(_resolve_deny_regexes(prof), 1):
                if rx.search(full_text):
                    violations.append(
                        {
                            "code": "W007",
                            "message": f"draft content matches deny_patterns rule #{idx}",
                        }
                    )
        else:
            full_text = prelim_text
    else:
        violations.append(
            {
                "code": "W001",
                "message": "frontmatter must be a mapping or YAML string",
            }
        )
        violations.extend(
            _check_content_text(
                body,
                prof,
                corpus_docs=corpus_docs,
                explicit_doc_id=doc_id,
            )
        )

    final_violations = _dedupe_and_sort_violations(violations)
    if final_violations:
        details = [f"{item['code']}: {item['message']}" for item in final_violations]
        raise RagError(ERR_DRAFT_VIOLATION, "; ".join(details), details=details)

    if (os.path.exists(staging_real) or os.path.islink(staging_real)) and not os.path.isdir(
        staging_real
    ):
        raise RagError(ERR_CONFIG_ERROR, "staging_dir exists and is not a directory")

    try:
        os.makedirs(staging_real, exist_ok=True)
    except OSError as exc:
        raise RagError(
            ERR_CONFIG_ERROR, f"cannot prepare staging_dir: {type(exc).__name__}"
        ) from exc

    dest_path = os.path.join(staging_real, f"{doc_id}.md")
    dest_real_final = os.path.realpath(dest_path)
    if not _is_within_dir(dest_real_final, staging_real):
        raise RagError(
            ERR_DRAFT_VIOLATION, "W005: target path resolves outside staging_dir"
        )
    if any(_is_same_or_within_dir(dest_real_final, kr) for kr in kr_reals):
        raise RagError(
            ERR_DRAFT_VIOLATION,
            "W006: target path resolves inside profile knowledge_roots",
        )

    content_bytes = full_text.encode("utf-8")
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=staging_real,
            prefix=".rag-draft-",
            suffix=".tmp",
            delete=True,
        ) as tmp:
            written = tmp.write(content_bytes)
            if written != len(content_bytes):
                raise OSError("incomplete write while writing staged draft")
            tmp.flush()
            os.fsync(tmp.fileno())
            os.link(tmp.name, dest_path)
    except FileExistsError as exc:
        raise RagError(
            ERR_DRAFT_VIOLATION,
            "target draft file already exists; overwrite refused",
            details=["target draft file already exists"],
        ) from exc
    except OSError as exc:
        raise RagError(
            ERR_CONFIG_ERROR, f"cannot stage draft file: {type(exc).__name__}"
        ) from exc

    base_for_rel = os.path.realpath(
        os.fspath(repo_root) if repo_root is not None else _HARNESS_ROOT
    )
    if _is_within_dir(dest_real_final, base_for_rel):
        rel_path = os.path.relpath(dest_real_final, base_for_rel).replace(os.sep, "/")
    else:
        rel_path = f"{doc_id}.md"

    return {
        "staged": True,
        "project": str(prof["project_id"]),
        "doc_id": doc_id,
        "status": _REQUIRED_DRAFT_STATUS,
        "filename": f"{doc_id}.md",
        "path": rel_path,
        "sha256": hashlib.sha256(content_bytes).hexdigest(),
        "bytes": len(content_bytes),
    }
