#!/usr/bin/env python3
"""通用出處雜湊核對（stdlib only）。
local_owner_doc／git_snapshot → verified | SOURCE_UNAVAILABLE | SOURCE_HASH_MISMATCH，
若雜湊一致但 lines 超出檔案行數則回 LINES_OUT_OF_RANGE；其餘來源類型回 not-applicable（無檔可核）。
grep_at_sha 於指定 git commit SHA 內執行大小寫不分搜尋；commit 或 path 取不到回 SOURCE_UNAVAILABLE，
僅在完成搜尋仍無命中時回 NOT_FOUND_AT_SHA。所有 OSError 皆轉為 SOURCE_UNAVAILABLE，不拋例外。"""

from __future__ import annotations

from collections import OrderedDict
import hashlib, os, re, subprocess

_LINES = re.compile(r"^L([1-9][0-9]*)(?:-L([1-9][0-9]*))?$")
_FULL_SHA_RE = re.compile(r"^[0-9a-fA-F]{40}$")


class GitSnapshotCache:
    """Bounded per-request LRU cache for immutable Git commit and blob snapshots."""

    def __init__(self, max_entries: int = 256, max_total_bytes: int = 64 * 1024 * 1024) -> None:
        self._max_entries = max(0, int(max_entries))
        self._max_total_bytes = max(0, int(max_total_bytes))
        self._commits: OrderedDict[tuple[str, str], bool] = OrderedDict()
        self._blobs: OrderedDict[tuple[str, str, str], bytes | None] = OrderedDict()
        self._total_blob_bytes = 0

    @property
    def commit_count(self) -> int:
        return len(self._commits)

    @property
    def blob_count(self) -> int:
        return len(self._blobs)

    @property
    def total_blob_bytes(self) -> int:
        return self._total_blob_bytes

    def clear(self) -> None:
        self._commits.clear()
        self._blobs.clear()
        self._total_blob_bytes = 0

    @staticmethod
    def _normalize_commit_key(repo_path: object, commit: object) -> tuple[str, str] | None:
        if not isinstance(repo_path, str) or not repo_path:
            return None
        if not isinstance(commit, str) or not _FULL_SHA_RE.match(commit):
            return None
        repo_key = os.path.realpath(os.path.abspath(repo_path))
        return (repo_key, commit.lower())

    def get_commit(self, repo_path: object, commit: object) -> bool | None:
        key = self._normalize_commit_key(repo_path, commit)
        if key is None or key not in self._commits:
            return None
        self._commits.move_to_end(key)
        return self._commits[key]

    def put_commit(self, repo_path: object, commit: object, exists: bool) -> None:
        if self._max_entries <= 0:
            return
        key = self._normalize_commit_key(repo_path, commit)
        if key is None:
            return
        if key in self._commits:
            self._commits.move_to_end(key)
        self._commits[key] = bool(exists)
        while len(self._commits) > self._max_entries:
            self._commits.popitem(last=False)

    def get_blob(self, repo_path: object, commit: object, path: object) -> tuple[bool, bytes | None]:
        base_key = self._normalize_commit_key(repo_path, commit)
        if base_key is None or not isinstance(path, str):
            return False, None
        key = (base_key[0], base_key[1], path)
        if key not in self._blobs:
            return False, None
        self._blobs.move_to_end(key)
        return True, self._blobs[key]

    def put_blob(self, repo_path: object, commit: object, path: object, blob: bytes | None) -> None:
        if self._max_entries <= 0:
            return
        base_key = self._normalize_commit_key(repo_path, commit)
        if base_key is None or not isinstance(path, str):
            return
        blob_size = len(blob) if blob is not None else 0
        if blob_size > self._max_total_bytes:
            return
        key = (base_key[0], base_key[1], path)
        if key in self._blobs:
            old_blob = self._blobs[key]
            if old_blob is not None:
                self._total_blob_bytes -= len(old_blob)
            self._blobs.move_to_end(key)
        self._blobs[key] = blob
        self._total_blob_bytes += blob_size
        while len(self._blobs) > self._max_entries or self._total_blob_bytes > self._max_total_bytes:
            _evicted_key, evicted_blob = self._blobs.popitem(last=False)
            if evicted_blob is not None:
                self._total_blob_bytes -= len(evicted_blob)

def sha256_bytes(b):
    return hashlib.sha256(b).hexdigest()

def line_count(b):
    return b.count(b"\n") + (1 if b and not b.endswith(b"\n") else 0)

def parse_lines(spec):
    if not isinstance(spec, str): return None
    m = _LINES.match(spec)
    if not m: return None
    a, b = int(m.group(1)), int(m.group(2) or m.group(1))
    return (a, b) if a <= b else None

def _run_git(repo_path, *args):
    try:
        return subprocess.run(["git", "-C", repo_path, *args], capture_output=True)
    except OSError:
        return None

def commit_exists(repo_path, commit, *, cache: GitSnapshotCache | None = None):
    if cache is not None:
        cached = cache.get_commit(repo_path, commit)
        if cached is not None:
            return cached
    p = _run_git(repo_path, "cat-file", "-e", f"{commit}^{{commit}}")
    exists = p is not None and p.returncode == 0
    if cache is not None:
        cache.put_commit(repo_path, commit, exists)
    return exists

def git_blob(repo_path, commit, path, *, cache: GitSnapshotCache | None = None):
    if cache is not None:
        hit, cached = cache.get_blob(repo_path, commit, path)
        if hit:
            return cached
    p = _run_git(repo_path, "show", f"{commit}:{path}")
    blob = p.stdout if p is not None and p.returncode == 0 else None
    if cache is not None:
        cache.put_blob(repo_path, commit, path, blob)
    return blob

def _finish(base, content, src):
    actual = sha256_bytes(content)
    if actual != src.get("sha256"): return dict(base, state="SOURCE_HASH_MISMATCH", actual_sha256=actual)
    rng = parse_lines(src.get("lines"))
    if src.get("lines") is not None and (rng is None or rng[1] > line_count(content)):
        return dict(base, state="LINES_OUT_OF_RANGE", line_count=line_count(content))
    return dict(base, state="verified")

def _local(src, docs_path):
    ref = src.get("ref", ""); base = {"path": ref}
    if not docs_path or not os.path.isdir(docs_path): return dict(base, state="SOURCE_UNAVAILABLE", reason="docs-path-missing")
    full = os.path.join(docs_path, ref)
    if not os.path.isfile(full): return dict(base, state="SOURCE_UNAVAILABLE", reason="file-missing")
    try:
        with open(full, "rb") as f: content = f.read()
    except OSError:
        return dict(base, state="SOURCE_UNAVAILABLE", reason="unreadable")
    return _finish(base, content, src)

def _git(src, repo_path, *, cache: GitSnapshotCache | None = None):
    path, commit = src.get("path", ""), src.get("commit", ""); base = {"path": path, "commit": commit}
    if not repo_path or not os.path.isdir(repo_path): return dict(base, state="SOURCE_UNAVAILABLE", reason="repo-path-missing")
    if not commit_exists(repo_path, commit, cache=cache): return dict(base, state="SOURCE_UNAVAILABLE", reason="commit-missing")
    blob = git_blob(repo_path, commit, path, cache=cache)
    if blob is None: return dict(base, state="SOURCE_UNAVAILABLE", reason="blob-missing")
    return _finish(base, blob, src)

def verify_source(src, docs_path, repo_path, *, cache: GitSnapshotCache | None = None):
    kind = src.get("kind")
    if kind == "local_owner_doc": return _local(src, docs_path)
    if kind == "git_snapshot": return _git(src, repo_path, cache=cache)
    return {"state": "not-applicable", "path": "", "kind": kind}

def grep_at_sha(repo_path, commit, paths, needle, *, cache: GitSnapshotCache | None = None):
    if not repo_path or not os.path.isdir(repo_path) or not commit_exists(repo_path, commit, cache=cache):
        return {"state": "SOURCE_UNAVAILABLE", "commit": commit, "path": ""}
    hits, low = [], needle.lower()
    for p in paths:
        blob = git_blob(repo_path, commit, p, cache=cache)
        if blob is None: return {"state": "SOURCE_UNAVAILABLE", "commit": commit, "path": p}
        for i, line in enumerate(blob.decode("utf-8", "replace").split("\n"), 1):
            if low in line.lower(): hits.append({"path": p, "line": i})
    if hits: return {"state": "found", "hits": hits}
    return {"state": "NOT_FOUND_AT_SHA", "commit": commit, "paths": list(paths), "needle": needle}
