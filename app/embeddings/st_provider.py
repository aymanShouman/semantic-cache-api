"""Optional Sentence-Transformers embedding provider (local dev / comparison)."""

import numpy as np

from app.embeddings.base import EmbeddingProvider


class SentenceTransformerProvider(EmbeddingProvider):
    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        model_version: str = "all-MiniLM-L6-v2-st-v1",
        expected_dim: int = 384,
    ) -> None:
        from sentence_transformers import SentenceTransformer

        self._model = SentenceTransformer(model_name, device="cpu")
        self._model_version = model_version
        self._dim = expected_dim

    @property
    def dimension(self) -> int:
        return self._dim

    @property
    def model_version(self) -> str:
        return self._model_version

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        vecs = self._model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(vecs, dtype=np.float32).tolist()

    def embed(self, text: str) -> list[float]:
        return self.embed_batch([text])[0]
