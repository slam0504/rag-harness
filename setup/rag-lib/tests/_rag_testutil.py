"""Shared test utilities for generic-rag tests (stdlib only, Python 3.9+)."""

from __future__ import annotations

import os
import sqlite3
import sys

_REPO_ROOT = os.path.abspath(
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..")
)


def repo_root() -> str:
    """Return the absolute path to the repository root."""
    return _REPO_ROOT


def scratch_dir(name: str = "") -> str:
    """Return and create a scratch directory under RAG_SCRATCH or <repo_root>/.scratch/generic-rag."""
    base = os.environ.get("RAG_SCRATCH") or os.path.join(
        _REPO_ROOT, ".scratch", "generic-rag"
    )
    base = os.path.abspath(base)
    if name:
        clean_name = name.lstrip(os.sep + "/")
        target = os.path.abspath(os.path.join(base, clean_name))
        if target != base and not target.startswith(base + os.sep):
            raise ValueError(f"scratch_dir name escapes base directory: {name}")
    else:
        target = base
    os.makedirs(target, exist_ok=True)
    return target


def add_libs_to_path() -> str:
    """Insert setup/rag-lib into sys.path and return repo_root."""
    rag_lib_dir = os.path.join(_REPO_ROOT, "setup", "rag-lib")
    if rag_lib_dir not in sys.path:
        sys.path.insert(0, rag_lib_dir)
    return _REPO_ROOT


def fts5_available() -> bool:
    """Verify SQLite FTS5 virtual table creation works in an in-memory database."""
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute("CREATE VIRTUAL TABLE _fts5_probe USING fts5(content)")
        return True
    except sqlite3.Error:
        return False
    finally:
        conn.close()
