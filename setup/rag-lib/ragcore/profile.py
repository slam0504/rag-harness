"""Profile loading, schema validation, and frontmatter validation (pure stdlib)."""

from __future__ import annotations

from collections.abc import Mapping
import hashlib
import json
import os
import re
from typing import Any

from ragcore.contracts import (
    ERR_PROFILE_INVALID,
    ERR_PROFILE_UNKNOWN,
    ERR_PROFILE_VIOLATION,
    RagError,
)

from . import minischema

_RAG_LIB_DIR = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
)

PROFILE_SCHEMA_PATH = os.path.join(_RAG_LIB_DIR, "profile.schema.json")
PROFILES_DIR = os.path.join(_RAG_LIB_DIR, "profiles")
PROFILE_RULE_VERSION: int = 2
_BUILTIN_NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
_FIELD_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SAFE_POINTER_RE = re.compile(r"^/(?:[A-Za-z0-9_]+(?:/[A-Za-z0-9_]+)*)?$")
_SAFE_SCHEMA_MESSAGES = frozenset(
    {
        "type mismatch",
        "not const",
        "not in enum",
        "pattern mismatch",
        "below minLength",
        "above maxLength",
        "below minimum",
        "below minItems",
        "items not unique",
        "not-schema matched",
        "anyOf failed",
    }
)


def _sanitize_schema_error(err: str) -> str:
    """Sanitize a minischema diagnostic so untrusted keys/paths are never echoed."""
    pointer, sep, message = err.partition(": ")
    if not sep:
        return "/: schema validation failed"
    safe_pointer = pointer if _SAFE_POINTER_RE.match(pointer) else "/"
    if message.startswith("additional property "):
        return f"{safe_pointer}: additional property not allowed"
    if message in _SAFE_SCHEMA_MESSAGES:
        return f"{safe_pointer}: {message}"
    if message.startswith("missing required "):
        field = message[len("missing required ") :]
        if _FIELD_NAME_RE.match(field):
            return f"{safe_pointer}: missing required {field}"
        return f"{safe_pointer}: missing required field"
    return f"{safe_pointer}: schema validation failed"


def _safe_label(name_or_path: str) -> str:
    """Return a path-safe label without any directory/absolute path components."""
    trimmed = name_or_path.rstrip("/\\")
    if not trimmed:
        return "<profile>"
    base = trimmed.replace("\\", "/").rsplit("/", 1)[-1]
    if len(base) >= 2 and base[1] == ":" and base[0].isalpha():
        base = base[2:]
    return base or "<profile>"


def load_profile_schema() -> dict[str, Any]:
    """Load `setup/rag-lib/profile.schema.json` and validate its shape."""
    try:
        with open(PROFILE_SCHEMA_PATH, "r", encoding="utf-8") as handle:
            schema = json.load(handle)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        raise RagError(
            ERR_PROFILE_INVALID, f"profile schema unreadable or invalid JSON: {type(exc).__name__}"
        ) from exc
    if not isinstance(schema, dict):
        raise RagError(ERR_PROFILE_INVALID, "profile schema failed minischema shape check")
    props = schema.get("properties")
    if isinstance(props, dict):
        chunking_schema = props.get("chunking")
        if isinstance(chunking_schema, dict):
            chunking_props = chunking_schema.get("properties")
            if isinstance(chunking_props, dict) and "split_tables" not in chunking_props:
                chunking_props["split_tables"] = {"type": "boolean"}
    if minischema.check_shape(schema):
        raise RagError(ERR_PROFILE_INVALID, "profile schema failed minischema shape check")
    return schema


def validate_profile(profile_dict: Any) -> list[str]:
    """Validate a profile dict against `profile.schema.json` and regex/status invariants."""
    if not isinstance(profile_dict, dict):
        return ["/: profile must be a JSON object"]

    schema = load_profile_schema()
    errs: list[str] = [
        _sanitize_schema_error(err) for err in minischema.validate(schema, profile_dict)
    ]

    doc_id_pattern = profile_dict.get("doc_id_pattern")
    if isinstance(doc_id_pattern, str) and doc_id_pattern:
        try:
            re.compile(doc_id_pattern)
        except re.error:
            errs.append("/doc_id_pattern: invalid regex")

    deny_patterns = profile_dict.get("deny_patterns")
    if isinstance(deny_patterns, list):
        for idx, pat in enumerate(deny_patterns):
            if isinstance(pat, str):
                try:
                    re.compile(pat)
                except re.error:
                    errs.append(f"/deny_patterns/{idx}: invalid regex")

    statuses = profile_dict.get("statuses")
    approved_status = profile_dict.get("approved_status")
    draft_status = profile_dict.get("draft_status")
    if isinstance(statuses, list):
        if isinstance(approved_status, str) and approved_status and approved_status not in statuses:
            errs.append("/approved_status: must be listed in statuses")
        if isinstance(draft_status, str) and draft_status and draft_status not in statuses:
            errs.append("/draft_status: must be listed in statuses")
    if (
        isinstance(approved_status, str)
        and isinstance(draft_status, str)
        and approved_status
        and approved_status == draft_status
    ):
        errs.append("/draft_status: must differ from approved_status")

    return errs


def canonical_profile_digest(profile: Mapping[str, Any]) -> str:
    """Validate `profile` and return its canonical JSON SHA-256 hex digest."""
    profile_dict: Any = dict(profile) if isinstance(profile, Mapping) else profile
    errs = validate_profile(profile_dict)
    if errs:
        raise RagError(
            ERR_PROFILE_INVALID,
            f"invalid profile: {'; '.join(errs)}",
            details=errs,
        )
    payload = json.dumps(
        profile_dict,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def load_profile(name_or_path: str) -> dict[str, Any]:
    """Load and validate a built-in profile name or JSON file path."""
    if not isinstance(name_or_path, str) or not name_or_path.strip():
        raise RagError(ERR_PROFILE_UNKNOWN, "profile name or path is empty")

    is_path_like = (
        "/" in name_or_path
        or "\\" in name_or_path
        or name_or_path.endswith(".json")
    )
    if not is_path_like:
        if not _BUILTIN_NAME_RE.match(name_or_path):
            raise RagError(ERR_PROFILE_UNKNOWN, "unknown builtin profile")
        target_path = os.path.join(PROFILES_DIR, f"{name_or_path}.profile.json")
        label = name_or_path
        if not os.path.isfile(target_path):
            raise RagError(ERR_PROFILE_UNKNOWN, f"unknown builtin profile '{label}'")
    else:
        target_path = name_or_path
        label = _safe_label(name_or_path)
        if not os.path.isfile(target_path):
            raise RagError(ERR_PROFILE_UNKNOWN, f"profile file not found: {label}")

    try:
        with open(target_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except OSError as exc:
        raise RagError(
            ERR_PROFILE_INVALID, f"cannot read profile '{label}': {type(exc).__name__}"
        ) from exc
    except (UnicodeDecodeError, ValueError) as exc:
        raise RagError(
            ERR_PROFILE_INVALID, f"invalid JSON in profile '{label}': {type(exc).__name__}"
        ) from exc

    errs = validate_profile(data)
    if errs:
        raise RagError(
            ERR_PROFILE_INVALID,
            f"invalid profile '{label}': {'; '.join(errs)}",
            details=errs,
        )
    return data


def validate_frontmatter(profile: Mapping[str, Any], fm: Any) -> list[str]:
    """Validate document frontmatter against profile rules, ignoring unknown keys.

    Checks only:
      - `required_frontmatter` presence and non-empty string values
      - `doc_id_pattern`
      - `owners`
      - `document_types`
      - `statuses`

    Returns deterministic `PROFILE_VIOLATION` messages containing field names and
    never containing absolute filesystem paths.
    """
    if not isinstance(fm, Mapping):
        return [f"{ERR_PROFILE_VIOLATION}: frontmatter must be an object"]

    pattern_raw = profile.get("doc_id_pattern")
    if not isinstance(pattern_raw, str) or not pattern_raw:
        raise RagError(ERR_PROFILE_INVALID, "profile missing valid doc_id_pattern")
    try:
        doc_id_re = re.compile(pattern_raw)
    except re.error as exc:
        raise RagError(ERR_PROFILE_INVALID, "invalid profile doc_id_pattern") from exc

    violations: list[str] = []
    missing_fields: set[str] = set()

    for req_field in profile.get("required_frontmatter", ()):
        if not isinstance(req_field, str) or not _FIELD_NAME_RE.match(req_field):
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: missing required field '<invalid-field-name>'"
            )
            continue
        if req_field not in fm or fm[req_field] is None:
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: missing required field '{req_field}'"
            )
            missing_fields.add(req_field)
        elif isinstance(fm[req_field], str) and not fm[req_field].strip():
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: field '{req_field}' must not be empty"
            )
            missing_fields.add(req_field)

    if "doc_id" in fm and "doc_id" not in missing_fields:
        doc_id = fm["doc_id"]
        if not isinstance(doc_id, str):
            violations.append(f"{ERR_PROFILE_VIOLATION}: field 'doc_id' must be a string")
        elif "\n" in doc_id or not doc_id_re.search(doc_id):
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: field 'doc_id' does not match doc_id_pattern"
            )

    owners = profile.get("owners", ())
    if "owner" in fm and "owner" not in missing_fields:
        owner = fm["owner"]
        if not isinstance(owner, str) or owner not in owners:
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: field 'owner' is not in allowed owners"
            )

    document_types = profile.get("document_types", ())
    if "document_type" in fm and "document_type" not in missing_fields:
        doc_type = fm["document_type"]
        if not isinstance(doc_type, str) or doc_type not in document_types:
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: field 'document_type' is not in allowed document_types"
            )

    statuses = profile.get("statuses", ())
    if "status" in fm and "status" not in missing_fields:
        status = fm["status"]
        if not isinstance(status, str) or status not in statuses:
            violations.append(
                f"{ERR_PROFILE_VIOLATION}: field 'status' is not in allowed statuses"
            )

    return violations
