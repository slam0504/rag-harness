"""Deterministic mock and null embedding providers (pure stdlib, Python 3.9+)."""

from __future__ import annotations

import hashlib
import math

from ragcore.contracts import EmbeddingProvider
from ragcore.tokenize import tokenize


class MockEmbeddingProvider(EmbeddingProvider):
    """Deterministic hash-based embedding provider for offline testing."""

    def __init__(self, dim: int = 16, name: str = "mock-hash-v1") -> None:
        if isinstance(dim, bool) or not isinstance(dim, int) or dim <= 0:
            raise ValueError(f"dim must be a positive integer, got {dim!r}")
        if not isinstance(name, str) or not name:
            raise ValueError(f"name must be a non-empty string, got {name!r}")
        self.dim: int = dim
        self.name: str = name

    def _embed_one(self, text: str) -> list[float]:
        tokens = tokenize(text)
        if not tokens:
            return [0.0] * self.dim
        vec = [0.0] * self.dim
        for tok in tokens:
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec))
        if norm == 0.0:
            return [0.0] * self.dim
        return [0.0 if (v / norm) == 0.0 else (v / norm) for v in vec]

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts deterministically into L2-normalized vectors of length `dim`."""
        return [self._embed_one(text) for text in texts]


class NullEmbeddingProvider(EmbeddingProvider):
    """No-op embedding provider returning empty vectors for lexical-only backends."""

    def __init__(self, name: str = "null", dim: int = 0) -> None:
        if isinstance(dim, bool) or not isinstance(dim, int) or dim < 0:
            raise ValueError(f"dim must be a non-negative integer, got {dim!r}")
        if not isinstance(name, str) or not name:
            raise ValueError(f"name must be a non-empty string, got {name!r}")
        self.name: str = name
        self.dim: int = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return an empty vector list for each input text."""
        return [[] for _ in texts]
