"""Abstract interface for text embedding providers."""

from abc import ABC, abstractmethod


class EmbeddingProvider(ABC):
    """Generates normalized dense vector embeddings."""

    @property
    @abstractmethod
    def dimension(self) -> int:
        """Vector dimensionality."""

    @property
    @abstractmethod
    def model_version(self) -> str:
        """Version identifier stored alongside cached vectors."""

    @abstractmethod
    def embed(self, text: str) -> list[float]:
        """Embed a single text string into an L2-normalized float vector."""

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """Embed multiple strings (override for batched efficiency)."""
        return [self.embed(t) for t in texts]
