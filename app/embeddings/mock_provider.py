"""Deterministic mock embedding provider for fast unit tests.

Produces normalized bag-of-words hashed vectors so semantically similar
strings (overlapping tokens) naturally have high cosine similarity.
"""

import hashlib
import re

import numpy as np

from app.embeddings.base import EmbeddingProvider

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class MockEmbeddingProvider(EmbeddingProvider):
    def __init__(self, dim: int = 384, model_version: str = "mock-v1") -> None:
        self._dim = dim
        self._model_version = model_version

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def model_version(self) -> str:
        return self._model_version

    def embed(self, text: str) -> list[float]:
        vec = np.zeros(self._dim, dtype=np.float32)
        tokens = _TOKEN_RE.findall(text.lower())
        if not tokens:
            vec[0] = 1.0
            return vec.tolist()
        for tok in tokens:
            digest = hashlib.sha256(tok.encode("utf-8")).digest()
            idx = int.from_bytes(digest[:4], "big") % self._dim
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vec[idx] += sign
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        else:
            vec[0] = 1.0
        return vec.tolist()
