#!/usr/bin/env python3
"""通用出處雜湊核對（stdlib only）。
local_owner_doc／git_snapshot → verified | SOURCE_UNAVAILABLE | SOURCE_HASH_MISMATCH，
若雜湊一致但 lines 超出檔案行數則回 LINES_OUT_OF_RANGE；其餘來源類型回 not-applicable（無檔可核）。
grep_at_sha 於指定 git commit SHA 內執行大小寫不分搜尋；commit 或 path 取不到回 SOURCE_UNAVAILABLE，
僅在完成搜尋仍無命中時回 NOT_FOUND_AT_SHA。所有 OSError 皆轉為 SOURCE_UNAVAILABLE，不拋例外。"""
import hashlib, os, re, subprocess

_LINES = re.compile(r"^L([1-9][0-9]*)(?:-L([1-9][0-9]*))?$")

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

def commit_exists(repo_path, commit):
    p = _run_git(repo_path, "cat-file", "-e", f"{commit}^{{commit}}")
    return p is not None and p.returncode == 0

def git_blob(repo_path, commit, path):
    p = _run_git(repo_path, "show", f"{commit}:{path}")
    return p.stdout if p is not None and p.returncode == 0 else None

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

def _git(src, repo_path):
    path, commit = src.get("path", ""), src.get("commit", ""); base = {"path": path, "commit": commit}
    if not repo_path or not os.path.isdir(repo_path): return dict(base, state="SOURCE_UNAVAILABLE", reason="repo-path-missing")
    if not commit_exists(repo_path, commit): return dict(base, state="SOURCE_UNAVAILABLE", reason="commit-missing")
    blob = git_blob(repo_path, commit, path)
    if blob is None: return dict(base, state="SOURCE_UNAVAILABLE", reason="blob-missing")
    return _finish(base, blob, src)

def verify_source(src, docs_path, repo_path):
    kind = src.get("kind")
    if kind == "local_owner_doc": return _local(src, docs_path)
    if kind == "git_snapshot": return _git(src, repo_path)
    return {"state": "not-applicable", "path": "", "kind": kind}

def grep_at_sha(repo_path, commit, paths, needle):
    if not repo_path or not os.path.isdir(repo_path) or not commit_exists(repo_path, commit):
        return {"state": "SOURCE_UNAVAILABLE", "commit": commit, "path": ""}
    hits, low = [], needle.lower()
    for p in paths:
        blob = git_blob(repo_path, commit, p)
        if blob is None: return {"state": "SOURCE_UNAVAILABLE", "commit": commit, "path": p}
        for i, line in enumerate(blob.decode("utf-8", "replace").split("\n"), 1):
            if low in line.lower(): hits.append({"path": p, "line": i})
    if hits: return {"state": "found", "hits": hits}
    return {"state": "NOT_FOUND_AT_SHA", "commit": commit, "paths": list(paths), "needle": needle}
