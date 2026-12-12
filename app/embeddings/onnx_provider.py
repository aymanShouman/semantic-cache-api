"""Lightweight ONNX Runtime embedding provider for all-MiniLM-L6-v2.

Runs without PyTorch so the entire FastAPI service fits comfortably
inside Render Free's 512 MB RAM budget.

Handles both download failures AND ONNX session/warmup failures (e.g., AVX2
instructions unavailable on the host CPU) by falling back to the portable
`onnx/model.onnx` artifact.
"""

import logging
import os

import numpy as np

from app.embeddings.base import EmbeddingProvider

logger = logging.getLogger(__name__)


class OnnxEmbeddingProvider(EmbeddingProvider):
    """Mean-pooled, L2-normalized sentence embeddings via onnxruntime + tokenizers."""

    def __init__(
        self,
        model_name: str = "sentence-transformers/all-MiniLM-L6-v2",
        onnx_file: str = "onnx/model_quint8_avx2.onnx",
        fallback_onnx_file: str = "onnx/model.onnx",
        cache_dir: str = "/tmp/hf_cache",
        model_version: str = "all-MiniLM-L6-v2-onnx-v1",
        expected_dim: int = 384,
        max_length: int = 256,
    ) -> None:
        from huggingface_hub import hf_hub_download
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self._model_name = model_name
        self._model_version = model_version
        self._expected_dim = expected_dim
        self._max_length = max_length
        self.loaded_onnx_file: str = ""

        os.makedirs(cache_dir, exist_ok=True)
        tokenizer_path = hf_hub_download(
            repo_id=model_name,
            filename="tokenizer.json",
            cache_dir=cache_dir,
        )

        self._tokenizer = Tokenizer.from_file(tokenizer_path)
        self._tokenizer.enable_truncation(max_length=self._max_length)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        sess_options = ort.SessionOptions()
        sess_options.intra_op_num_threads = 1
        sess_options.inter_op_num_threads = 1
        sess_options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL

        candidates = [onnx_file]
        if fallback_onnx_file and fallback_onnx_file != onnx_file:
            candidates.append(fallback_onnx_file)

        last_error: Exception | None = None
        for candidate in candidates:
            try:
                logger.info("Attempting to load ONNX model %s (%s)", model_name, candidate)
                model_path = hf_hub_download(
                    repo_id=model_name,
                    filename=candidate,
                    cache_dir=cache_dir,
                )
                session = ort.InferenceSession(
                    model_path,
                    sess_options=sess_options,
                    providers=["CPUExecutionProvider"],
                )
                self._session = session
                self._input_names = {inp.name for inp in session.get_inputs()}

                # Validate actual inference & embedding dimension before declaring ready
                test_vec = self.embed("warmup")
                if len(test_vec) != self._expected_dim:
                    raise ValueError(
                        f"Unexpected embedding dimension {len(test_vec)} (expected {self._expected_dim})"
                    )
                self.loaded_onnx_file = candidate
                logger.info(
                    "ONNX embedding model ready (file=%s, dim=%d)",
                    candidate,
                    len(test_vec),
                )
                return
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "ONNX candidate %s failed (%s: %s); trying next candidate if available",
                    candidate,
                    type(exc).__name__,
                    exc,
                )

        raise RuntimeError(
            f"All ONNX embedding model candidates failed for {model_name}: {type(last_error).__name__}"
        ) from last_error

    @property
    def dimension(self) -> int:
        return self._expected_dim

    @property
    def model_version(self) -> str:
        return self._model_version

    def _pool_and_normalize(self, token_embeddings: np.ndarray, attention_mask: np.ndarray) -> np.ndarray:
        mask_expanded = np.expand_dims(attention_mask, axis=-1).astype(np.float32)
        sum_embeddings = np.sum(token_embeddings * mask_expanded, axis=1)
        sum_mask = np.clip(np.sum(mask_expanded, axis=1), a_min=1e-9, a_max=None)
        pooled = sum_embeddings / sum_mask
        norms = np.clip(np.linalg.norm(pooled, axis=1, keepdims=True), a_min=1e-12, a_max=None)
        return pooled / norms

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        encodings = self._tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)

        feed: dict[str, np.ndarray] = {
            "input_ids": input_ids,
            "attention_mask": attention_mask,
        }
        if "token_type_ids" in self._input_names:
            feed["token_type_ids"] = np.array([e.type_ids for e in encodings], dtype=np.int64)

        outputs = self._session.run(None, feed)
        token_embeddings = outputs[0]
        normalized = self._pool_and_normalize(token_embeddings, attention_mask)
        return normalized.astype(np.float32).tolist()

    def embed(self, text: str) -> list[float]:
        return self.embed_batch([text])[0]
