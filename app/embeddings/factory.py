"""Thread-safe singleton factory for the embedding provider."""

import threading

from app.config import Settings, get_settings
from app.embeddings.base import EmbeddingProvider

_provider: EmbeddingProvider | None = None
_lock = threading.Lock()


def create_embedding_provider(settings: Settings | None = None) -> EmbeddingProvider:
    cfg = settings or get_settings()
    if cfg.embedding_provider == "onnx":
        from app.embeddings.onnx_provider import OnnxEmbeddingProvider

        return OnnxEmbeddingProvider(
            model_name=cfg.embedding_model_name,
            onnx_file=cfg.embedding_onnx_file,
            cache_dir=cfg.embedding_cache_dir,
            model_version=cfg.embedding_model_version,
            expected_dim=cfg.embedding_dim,
        )
    if cfg.embedding_provider == "sentence_transformers":
        from app.embeddings.st_provider import SentenceTransformerProvider

        return SentenceTransformerProvider(
            model_name=cfg.embedding_model_name,
            model_version=cfg.embedding_model_version,
            expected_dim=cfg.embedding_dim,
        )
    if cfg.embedding_provider == "mock":
        from app.embeddings.mock_provider import MockEmbeddingProvider

        return MockEmbeddingProvider(dim=cfg.embedding_dim, model_version=cfg.embedding_model_version)
    raise ValueError(f"Unsupported embedding provider: {cfg.embedding_provider}")


def get_embedding_provider() -> EmbeddingProvider:
    global _provider
    if _provider is None:
        with _lock:
            if _provider is None:
                _provider = create_embedding_provider()
    return _provider


def set_embedding_provider(provider: EmbeddingProvider | None) -> None:
    """Inject a custom/mock provider (used in tests)."""
    global _provider
    with _lock:
        _provider = provider
