"""Phase 5: Embedding model memory & cold-start profiler.

Measures:
- Process startup RSS (MB)
- Model loading RSS delta (MB)
- Peak RSS during inference (MB)
- Cold-start duration (seconds)
- Single and batch inference latency (ms)
"""

import argparse
import json
import os
import time
from pathlib import Path

import psutil

# Ensure repo root is importable
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings
from app.embeddings.factory import create_embedding_provider


def rss_mb(proc: psutil.Process) -> float:
    return round(proc.memory_info().rss / (1024 * 1024), 2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Profile embedding provider RAM & cold-start")
    parser.add_argument("--provider", choices=["onnx", "sentence_transformers", "mock"], default="onnx")
    parser.add_argument("--onnx-file", default="onnx/model_quint8_avx2.onnx")
    parser.add_argument("--output", default="evaluation/results/memory_report.json")
    args = parser.parse_args()

    proc = psutil.Process(os.getpid())
    baseline_rss = rss_mb(proc)

    t0 = time.perf_counter()
    cfg = Settings(
        embedding_provider=args.provider,
        embedding_onnx_file=args.onnx_file,
        embedding_cache_dir="/tmp/hf_cache",
    )
    provider = create_embedding_provider(cfg)
    load_seconds = round(time.perf_counter() - t0, 3)
    after_load_rss = rss_mb(proc)

    sample_queries = [
        "What is the step by step guide to invest in share market in india?",
        "How can I increase the speed of my internet connection while using a VPN?",
        "Why am I mentally very lonely? How can I solve it?",
        "How can I be a good geologist?",
        "What is semantic caching for large language models?",
    ]

    latencies_ms = []
    peak_rss = after_load_rss
    for q in sample_queries:
        s = time.perf_counter()
        vec = provider.embed(q)
        latencies_ms.append(round((time.perf_counter() - s) * 1000.0, 2))
        assert len(vec) == 384, f"Expected 384-dim vector, got {len(vec)}"
        peak_rss = max(peak_rss, rss_mb(proc))

    # Batch test
    s_batch = time.perf_counter()
    vecs = provider.embed_batch(sample_queries)
    batch_ms = round((time.perf_counter() - s_batch) * 1000.0, 2)
    assert len(vecs) == len(sample_queries)
    peak_rss = max(peak_rss, rss_mb(proc))

    render_limit_mb = 512.0
    headroom_mb = round(render_limit_mb - peak_rss, 2)

    report = {
        "provider": args.provider,
        "onnx_file": args.onnx_file if args.provider == "onnx" else None,
        "embedding_dim": provider.dimension,
        "baseline_rss_mb": baseline_rss,
        "after_load_rss_mb": after_load_rss,
        "model_load_delta_mb": round(after_load_rss - baseline_rss, 2),
        "peak_rss_mb": peak_rss,
        "render_free_limit_mb": render_limit_mb,
        "render_free_headroom_mb": headroom_mb,
        "fits_render_free_512mb": peak_rss < 420.0,  # safe margin for FastAPI + OS overhead
        "cold_start_seconds": load_seconds,
        "single_query_latencies_ms": latencies_ms,
        "avg_single_latency_ms": round(sum(latencies_ms) / len(latencies_ms), 2),
        "batch_5_latency_ms": batch_ms,
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
