"""Deterministic multi-corpus index builder with SQLite overwrite protection (stdlib only)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import hashlib
import inspect
import json
import os
import sqlite3
import tempfile
from typing import Any
import urllib.parse

from ragcore import corpus, profile as profile_mod
from ragcore.contracts import (
    CHUNK_KIND_FENCED_ENTRY,
    ERR_CONFIG_ERROR,
    ERR_PROFILE_INVALID,
    SCHEMA_VERSION,
    Chunk,
    Document,
    EmbeddingProvider,
    RagError,
    StorageBackend,
    build_supersede_index,
)
from ragcore.corpus import load_corpus
from ragcore.profile import load_profile, validate_profile
from ragcore.storage_sqlite import ENGINE_MARKER, SqliteFtsStorage


def _safe_label(path_str: str) -> str:
    """Return a path-safe label with directory and drive components stripped."""
    trimmed = (path_str or "").rstrip("/\\")
    if not trimmed:
        return "<index>"
    base = trimmed.replace("\\", "/").rsplit("/", 1)[-1]
    if len(base) >= 2 and base[1] == ":" and base[0].isalpha():
        base = base[2:]
    return base or "<index>"


def _readonly_sqlite_uri(abs_path: str) -> str:
    return "file:" + urllib.parse.quote(abs_path, safe="/") + "?mode=ro"


def _assert_safe_target_db(abs_db_path: str, label: str) -> None:
    """Verify existing target path is a SQLite DB carrying this engine's marker."""
    if not os.path.lexists(abs_db_path):
        return
    if os.path.isdir(abs_db_path) or not os.path.isfile(abs_db_path):
        raise RagError(
            ERR_CONFIG_ERROR,
            f"refusing to overwrite non-file target: {label}",
        )

    conn: sqlite3.Connection | None = None
    try:
        conn = sqlite3.connect(_readonly_sqlite_uri(abs_db_path), uri=True)
        row = conn.execute(
            "SELECT value FROM meta WHERE key = 'engine'"
        ).fetchone()
    except sqlite3.Error as exc:
        raise RagError(
            ERR_CONFIG_ERROR,
            f"refusing to overwrite non-engine file: {label}",
        ) from exc
    finally:
        if conn is not None:
            try:
                conn.close()
            except sqlite3.Error:
                pass

    if row is None:
        raise RagError(
            ERR_CONFIG_ERROR,
            f"refusing to overwrite database missing engine marker: {label}",
        )

    raw_val = row[0]
    if isinstance(raw_val, str):
        try:
            decoded = json.loads(raw_val)
        except ValueError:
            decoded = raw_val
    else:
        decoded = raw_val

    if decoded != ENGINE_MARKER:
        raise RagError(
            ERR_CONFIG_ERROR,
            f"refusing to overwrite foreign database: {label}",
        )


def _cleanup_temp_sqlite(tmp_path: str) -> None:
    """Remove temporary SQLite file and any journal/WAL sidecars."""
    for candidate in (
        tmp_path,
        tmp_path + "-journal",
        tmp_path + "-wal",
        tmp_path + "-shm",
    ):
        if os.path.lexists(candidate):
            try:
                os.unlink(candidate)
            except OSError:
                pass


def _factory_accepts_path(backend_factory: Any) -> bool:
    """Determine whether a callable `backend_factory` accepts a `db_path` positional arg."""
    try:
        sig = inspect.signature(backend_factory)
    except (TypeError, ValueError):
        return False
    for param in sig.parameters.values():
        if param.kind in (
            inspect.Parameter.POSITIONAL_ONLY,
            inspect.Parameter.POSITIONAL_OR_KEYWORD,
            inspect.Parameter.VAR_POSITIONAL,
        ):
            return True
    return False


def compute_corpus_fingerprint(chunks: Sequence[Chunk]) -> str:
    """Compute a deterministic SHA-256 over sorted `(chunk_id, sha256(text))` pairs."""
    pairs = sorted(
        (
            chunk.chunk_id,
            hashlib.sha256(chunk.text.encode("utf-8")).hexdigest(),
        )
        for chunk in chunks
    )
    payload = json.dumps(pairs, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _normalize_manifest_files(raw_files: Any) -> list[dict[str, str]]:
    if not isinstance(raw_files, Sequence) or isinstance(raw_files, (str, bytes)):
        return []
    normalized: list[dict[str, str]] = []
    for item in raw_files:
        if isinstance(item, Mapping):
            normalized.append(
                {
                    "path": str(item.get("path", "")),
                    "sha256": str(item.get("sha256", "")),
                }
            )
    normalized.sort(key=lambda entry: (entry["path"], entry["sha256"]))
    return normalized


def compute_input_manifest_fingerprint(manifests: Sequence[Mapping[str, Any]]) -> str:
    """Compute a deterministic SHA-256 over normalized input manifests."""
    normalized: list[dict[str, Any]] = []
    for item in manifests:
        normalized.append(
            {
                "project_id": str(item.get("project_id", "")),
                "profile_sha256": str(item.get("profile_sha256", "")),
                "parser_version": int(item.get("parser_version", 0)),
                "chunking_version": int(item.get("chunking_version", 0)),
                "profile_rule_version": int(item.get("profile_rule_version", 0)),
                "files": _normalize_manifest_files(item.get("files")),
            }
        )
    normalized.sort(key=lambda entry: entry["project_id"])
    payload = json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def check_index_staleness(
    meta: Mapping[str, Any],
    corpora: Sequence[tuple[dict[str, Any] | str, str]],
) -> dict[str, Any]:
    """Compare stored index input manifest metadata against current corpora (read-only)."""
    resolved = _resolve_corpora(corpora)
    manifests = [corpus.collect_corpus_manifest(prof, root) for prof, root in resolved]
    current_fp = compute_input_manifest_fingerprint(manifests)

    stored_fp = meta.get("input_manifest_fingerprint")
    stored_manifest = meta.get("input_manifest")
    if (
        not isinstance(stored_fp, str)
        or not stored_fp
        or not isinstance(stored_manifest, Mapping)
    ):
        return {
            "stale": True,
            "reasons": ["missing_input_manifest"],
            "stored_input_manifest_fingerprint": None,
            "current_input_manifest_fingerprint": current_fp,
        }

    reasons: set[str] = set()
    if (
        stored_manifest.get("parser_version") != int(corpus.CORPUS_PARSER_VERSION)
        or stored_manifest.get("chunking_version") != int(corpus.CHUNKING_RULE_VERSION)
        or stored_manifest.get("profile_rule_version") != int(profile_mod.PROFILE_RULE_VERSION)
    ):
        reasons.add("rule_version_changed")

    raw_stored_projects = stored_manifest.get("projects")
    stored_projects: Mapping[str, Any] = (
        raw_stored_projects if isinstance(raw_stored_projects, Mapping) else {}
    )
    curr_projects = {str(m["project_id"]): m for m in manifests}

    stored_keys = {str(k) for k in stored_projects.keys()}
    curr_keys = set(curr_projects.keys())

    for proj in sorted(curr_keys - stored_keys):
        reasons.add(f"project_added:{proj}")
    for proj in sorted(stored_keys - curr_keys):
        reasons.add(f"project_removed:{proj}")

    for proj in sorted(stored_keys & curr_keys):
        raw_s_proj = stored_projects.get(proj)
        s_proj = raw_s_proj if isinstance(raw_s_proj, Mapping) else {}
        c_proj = curr_projects[proj]
        if str(s_proj.get("profile_sha256", "")) != str(c_proj["profile_sha256"]):
            reasons.add(f"profile_changed:{proj}")

        s_files = {
            item["path"]: item["sha256"]
            for item in _normalize_manifest_files(s_proj.get("files"))
        }
        c_files = {
            str(item["path"]): str(item["sha256"])
            for item in c_proj["files"]
        }
        for fpath in sorted(set(c_files.keys()) - set(s_files.keys())):
            reasons.add(f"file_added:{proj}:{fpath}")
        for fpath in sorted(set(s_files.keys()) - set(c_files.keys())):
            reasons.add(f"file_removed:{proj}:{fpath}")
        for fpath in sorted(set(s_files.keys()) & set(c_files.keys())):
            if s_files[fpath] != c_files[fpath]:
                reasons.add(f"file_modified:{proj}:{fpath}")

    if stored_fp != current_fp and not reasons:
        reasons.add("manifest_fingerprint_mismatch")

    sorted_reasons = sorted(reasons)
    stale = bool(sorted_reasons) or (stored_fp != current_fp)
    return {
        "stale": stale,
        "reasons": sorted_reasons,
        "stored_input_manifest_fingerprint": stored_fp,
        "current_input_manifest_fingerprint": current_fp,
    }


def _resolve_corpora(
    corpora: Sequence[tuple[dict[str, Any] | str, str]],
) -> list[tuple[dict[str, Any], str]]:
    if corpora is None or isinstance(corpora, (str, bytes)):
        raise RagError(ERR_CONFIG_ERROR, "corpora must be a sequence of (profile, root) pairs")

    resolved: list[tuple[dict[str, Any], str]] = []
    seen_projects: set[str] = set()
    for entry in corpora:
        if not isinstance(entry, (tuple, list)) or len(entry) != 2:
            raise RagError(
                ERR_CONFIG_ERROR, "each corpus entry must be a (profile, root) pair"
            )
        profile_spec, root = entry
        profile = (
            load_profile(profile_spec)
            if isinstance(profile_spec, str)
            else profile_spec
        )
        profile_errs = validate_profile(profile)
        if profile_errs:
            raise RagError(
                ERR_PROFILE_INVALID,
                f"invalid profile: {'; '.join(profile_errs)}",
                details=profile_errs,
            )
        project_id = str(profile["project_id"])
        if project_id in seen_projects:
            raise RagError(
                ERR_CONFIG_ERROR,
                f"duplicate project_id '{project_id}' across corpora",
            )
        seen_projects.add(project_id)
        resolved.append((profile, root))

    resolved.sort(key=lambda pair: str(pair[0]["project_id"]))
    return resolved


def _build_profiles_meta(
    resolved_corpora: Sequence[tuple[dict[str, Any], str]],
) -> dict[str, dict[str, Any]]:
    profiles_meta: dict[str, dict[str, Any]] = {}
    for profile, _root in resolved_corpora:
        project_id = str(profile["project_id"])
        profiles_meta[project_id] = {
            "inactive_statuses": list(profile.get("inactive_statuses", ())),
            "approved_status": str(profile["approved_status"]),
            "draft_status": str(profile["draft_status"]),
            "config_binding": copy.deepcopy(profile.get("config_binding")),
            "hashable_source_kinds": list(
                profile.get(
                    "hashable_source_kinds", ["local_owner_doc", "git_snapshot"]
                )
            ),
        }
    return profiles_meta


def _serialize_project_supersede_map(
    project_id: str,
    raw_map: Mapping[tuple[str, str], set[str]],
) -> dict[str, list[str]]:
    serialized: dict[str, list[str]] = {}
    for (proj, target_id), values in sorted(
        raw_map.items(), key=lambda item: (item[0][0], item[0][1])
    ):
        if proj == project_id and target_id:
            sorted_values = sorted(str(v) for v in values if v)
            if sorted_values:
                serialized[str(target_id)] = sorted_values
    return serialized


def _build_project_supersede_meta(
    project_id: str,
    docs: Sequence[Document],
    chunks: Sequence[Chunk],
    *,
    approved_status: str,
) -> dict[str, dict[str, list[str]]]:
    entries: list[dict[str, Any]] = []
    for chunk in chunks:
        if chunk.kind != CHUNK_KIND_FENCED_ENTRY:
            continue
        entry_id = chunk.attrs.get("id") or chunk.attrs.get("entry_id")
        if not isinstance(entry_id, str) or not entry_id:
            continue
        entries.append(
            {
                "project": project_id,
                "doc_id": chunk.doc_id,
                "id": entry_id,
                "status": chunk.attrs.get("status"),
                "superseded_by": chunk.attrs.get("superseded_by"),
            }
        )

    raw_index = build_supersede_index(
        docs,
        entries,
        approved_status=approved_status,
    )
    return {
        "doc_superseded_by": _serialize_project_supersede_map(
            project_id, raw_index.get("reverse_doc_supersedes", {})
        ),
        "entry_superseded_by": _serialize_project_supersede_map(
            project_id, raw_index.get("entry_direct_superseded_by", {})
        ),
        "entry_supersedes": _serialize_project_supersede_map(
            project_id, raw_index.get("entry_reverse_supersedes", {})
        ),
    }


def _compute_vectors_if_supported(
    backend: StorageBackend,
    chunks: Sequence[Chunk],
    embedder: EmbeddingProvider | None,
) -> list[list[float]] | None:
    if backend.supports_vectors and embedder is not None:
        return embedder.embed([chunk.text for chunk in chunks])
    return None


def _rebuild_file_backend(
    db_path: str,
    create_backend: Any,
    chunks: Sequence[Chunk],
    docs: Sequence[Document],
    meta: dict[str, Any],
    embedder: EmbeddingProvider | None,
) -> None:
    label = _safe_label(db_path)
    abs_db_path = os.path.abspath(db_path)
    _assert_safe_target_db(abs_db_path, label)

    parent_dir = os.path.dirname(abs_db_path)
    try:
        if parent_dir:
            os.makedirs(parent_dir, exist_ok=True)
        fd, tmp_path = tempfile.mkstemp(
            prefix=f"{os.path.basename(abs_db_path)}.tmp.{os.getpid()}.",
            dir=parent_dir or None,
        )
        os.close(fd)
    except OSError as exc:
        raise RagError(
            ERR_CONFIG_ERROR,
            f"cannot prepare temporary index file for: {label}",
        ) from exc

    replaced = False
    backend: StorageBackend | None = None
    try:
        backend = create_backend(tmp_path)
        vectors = _compute_vectors_if_supported(backend, chunks, embedder)
        backend.rebuild(chunks, docs, meta, vectors=vectors)
        backend.close()
        backend = None

        # Re-verify target right before atomic replace to defeat concurrent swaps.
        _assert_safe_target_db(abs_db_path, label)
        try:
            os.replace(tmp_path, abs_db_path)
        except OSError as exc:
            raise RagError(
                ERR_CONFIG_ERROR,
                f"failed to atomically replace index database: {label}",
            ) from exc
        replaced = True
    finally:
        if backend is not None:
            try:
                backend.close()
            except Exception:
                pass
        if not replaced:
            _cleanup_temp_sqlite(tmp_path)


def build_index(
    db_path: str | None,
    corpora: list[tuple[dict[str, Any], str]],
    embedder: EmbeddingProvider | None = None,
    backend_factory: Any = None,
    *,
    include_manifest: bool = False,
) -> dict[str, Any]:
    """Load and validate corpora, compute deterministic fingerprint, and rebuild index."""
    if backend_factory is None:
        if not isinstance(db_path, str) or not db_path.strip():
            raise RagError(ERR_CONFIG_ERROR, "index db_path is required")
        use_file_backend = db_path != ":memory:"
    else:
        use_file_backend = (
            isinstance(db_path, str)
            and bool(db_path.strip())
            and db_path != ":memory:"
            and _factory_accepts_path(backend_factory)
        )

    if use_file_backend:
        assert isinstance(db_path, str)
        _assert_safe_target_db(os.path.abspath(db_path), _safe_label(db_path))

    resolved_corpora = _resolve_corpora(corpora)

    all_docs: list[Document] = []
    tagged_chunks: list[tuple[str, Chunk]] = []
    all_skipped: list[dict[str, str]] = []
    supersede_index_meta: dict[str, dict[str, dict[str, list[str]]]] = {}
    manifests: list[dict[str, Any]] = []

    for profile, root in resolved_corpora:
        project_id = str(profile["project_id"])
        loaded = corpus.load_corpus(profile, root, include_manifest=True)
        manifests.append(loaded["manifest"])
        project_docs: list[Document] = loaded["documents"]
        project_chunks: list[Chunk] = loaded["chunks"]
        all_docs.extend(project_docs)
        for chunk in project_chunks:
            tagged_chunks.append((project_id, chunk))
        for item in loaded["skipped"]:
            all_skipped.append(
                {
                    "path": str(item["path"]),
                    "reason": str(item["reason"]),
                }
            )
        supersede_index_meta[project_id] = _build_project_supersede_meta(
            project_id,
            project_docs,
            project_chunks,
            approved_status=str(profile["approved_status"]),
        )

    all_docs.sort(key=lambda doc: (doc.project, doc.doc_id))
    tagged_chunks.sort(key=lambda pair: (pair[0], pair[1].doc_id, pair[1].ord))
    all_chunks = [chunk for _proj, chunk in tagged_chunks]
    all_skipped.sort(key=lambda item: (item["path"], item["reason"]))

    fingerprint = compute_corpus_fingerprint(all_chunks)
    input_manifest_fp = compute_input_manifest_fingerprint(manifests)
    input_manifest_meta = {
        "parser_version": int(corpus.CORPUS_PARSER_VERSION),
        "chunking_version": int(corpus.CHUNKING_RULE_VERSION),
        "profile_rule_version": int(profile_mod.PROFILE_RULE_VERSION),
        "projects": {
            str(m["project_id"]): {
                "profile_sha256": str(m["profile_sha256"]),
                "files": list(m["files"]),
            }
            for m in sorted(manifests, key=lambda item: str(item["project_id"]))
        },
    }
    profiles_meta = _build_profiles_meta(resolved_corpora)
    projects = sorted(profiles_meta.keys())

    meta: dict[str, Any] = {
        "engine": ENGINE_MARKER,
        "schema_version": SCHEMA_VERSION,
        "fingerprint": fingerprint,
        "input_manifest_fingerprint": input_manifest_fp,
        "input_manifest": input_manifest_meta,
        "projects": projects,
        "profiles_meta": profiles_meta,
        "supersede_index": supersede_index_meta,
    }

    if use_file_backend:
        assert isinstance(db_path, str)
        factory = backend_factory if backend_factory is not None else SqliteFtsStorage
        _rebuild_file_backend(db_path, factory, all_chunks, all_docs, meta, embedder)
    elif backend_factory is None:
        backend = SqliteFtsStorage(":memory:")
        try:
            vectors = _compute_vectors_if_supported(backend, all_chunks, embedder)
            backend.rebuild(all_chunks, all_docs, meta, vectors=vectors)
        finally:
            backend.close()
    else:
        if db_path is not None and _factory_accepts_path(backend_factory):
            backend = backend_factory(db_path)
            vectors = _compute_vectors_if_supported(backend, all_chunks, embedder)
            try:
                backend.rebuild(all_chunks, all_docs, meta, vectors=vectors)
            finally:
                backend.close()
        else:
            backend = backend_factory()
            vectors = _compute_vectors_if_supported(backend, all_chunks, embedder)
            backend.rebuild(all_chunks, all_docs, meta, vectors=vectors)

    summary: dict[str, Any] = {
        "projects": projects,
        "doc_count": len(all_docs),
        "chunk_count": len(all_chunks),
        "fingerprint": fingerprint,
        "schema_version": SCHEMA_VERSION,
        "skipped": all_skipped,
    }
    if include_manifest:
        summary["input_manifest_fingerprint"] = input_manifest_fp
    return summary
