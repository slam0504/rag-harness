#!/usr/bin/env python3
"""Executable CLI entrypoint for the generic RAG engine (pure stdlib)."""

from __future__ import annotations

import os
import sys

_RAG_LIB_DIR = os.path.dirname(os.path.abspath(__file__))

if _RAG_LIB_DIR not in sys.path:
    sys.path.insert(0, _RAG_LIB_DIR)

from ragcore.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
