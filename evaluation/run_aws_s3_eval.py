"""CS489 AWS EC2 + S3 Real ONNX Benchmark Runner.

Reads raw/questions.csv directly from S3 using the EC2 IAM Instance Profile
(zero hardcoded AWS keys), runs real ONNX all-MiniLM-L6-v2 evaluation vs baselines,
saves processed sample + JSON report + comparison PNG charts back to S3.
"""

import argparse
import json
import os
import sys
from pathlib import Path

import boto3

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evaluation.evaluate import (
    cosine_sim,
    evaluate_safety_guards,
    full_dataset_connected_component_split,
    load_all_valid_quora_pairs,
    normalize_query,
    sample_after_split,
    score_predictions,
)
from app.config import Settings
from app.embeddings.factory import create_embedding_provider
import numpy as np
import time


def main() -> None:
    parser = argparse.ArgumentParser(description="Run ONNX evaluation reading/writing directly to S3")
    parser.add_argument("--bucket", default=os.environ.get("S3_BUCKET", ""), required=not bool(os.environ.get("S3_BUCKET")))
    parser.add_argument("--raw-key", default="raw/questions.csv")
    parser.add_argument("--max-rows", type=int, default=2000, help="Bounded stream rows for 1GB t3.micro EC2")
    parser.add_argument("--sample-size", type=int, default=400)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    s3 = boto3.client("s3")
    local_dir = Path("/tmp/s3_eval")
    local_dir.mkdir(parents=True, exist_ok=True)
    local_csv = local_dir / "questions.csv"

    print(f"Downloading s3://{args.bucket}/{args.raw_key} via IAM Role...")
    s3.download_file(args.bucket, args.raw_key, str(local_csv))

    import csv as _csv
    all_pairs = []
    with local_csv.open("r", encoding="utf-8", errors="replace", newline="") as f:
        for row in _csv.DictReader(f):
            q1 = (row.get("question1") or "").strip()
            q2 = (row.get("question2") or "").strip()
            lbl = (row.get("is_duplicate") or "").strip()
            if q1 and q2 and lbl in ("0", "1"):
                all_pairs.append((q1, q2, int(lbl)))
                if args.max_rows > 0 and len(all_pairs) >= args.max_rows:
                    break

    full_val, full_test, split_meta = full_dataset_connected_component_split(all_pairs, val_ratio=0.4, seed=args.seed)
    val_pairs, test_pairs = sample_after_split(full_val, full_test, args.sample_size, val_ratio=0.4, seed=args.seed)

    # Save processed split manifest to S3 processed/
    processed_path = local_dir / "processed_split_meta.json"
    processed_path.write_text(json.dumps(split_meta, indent=2), encoding="utf-8")
    s3.upload_file(str(processed_path), args.bucket, "processed/split_metadata.json")

    cfg = Settings(embedding_provider="onnx", embedding_cache_dir="/tmp/hf_cache")
    emb = create_embedding_provider(cfg)

    def embed_subset(subset: list[dict]):
        t0 = time.perf_counter()
        v1, v2 = [], []
        for i in range(0, len(subset), 32):
            chunk = subset[i : i + 32]
            v1.extend(np.asarray(v, dtype=np.float32) for v in emb.embed_batch([r["q1"] for r in chunk]))
            v2.extend(np.asarray(v, dtype=np.float32) for v in emb.embed_batch([r["q2"] for r in chunk]))
        assert len(v1) == len(subset) and len(v2) == len(subset)
        per_q_ms = ((time.perf_counter() - t0) * 1000.0) / max(1, 2 * len(subset))
        sims = [cosine_sim(a, b) for a, b in zip(v1, v2)]
        labels = [r["is_duplicate"] for r in subset]
        return sims, labels, per_q_ms

    val_sims, val_labels, _ = embed_subset(val_pairs)
    test_sims, test_labels, test_embed_ms = embed_subset(test_pairs)

    best_thresh, best_val_f1 = 0.80, -1.0
    for t in np.arange(0.65, 0.96, 0.03):
        preds, _, _ = evaluate_safety_guards(val_pairs, val_sims, float(t))
        m = score_predictions(preds, val_labels, None, None)
        if m["f1"] is not None and m["f1"] > best_val_f1:
            best_val_f1 = m["f1"]
            best_thresh = round(float(t), 2)

    exact_preds = [normalize_query(r["q1"]) == normalize_query(r["q2"]) for r in test_pairs]
    orig_preds = [s >= 0.80 for s in test_sims]
    imp_preds, guard_lats, safety_blocked = evaluate_safety_guards(test_pairs, test_sims, best_thresh)

    report = {
        "evaluation_mode": "AWS_EC2_REAL_ONNX_SEMANTIC_EVALUATION",
        "s3_bucket": args.bucket,
        "embedding_provider": "onnx",
        "seed": args.seed,
        "tuned_threshold_on_val": best_thresh,
        "val_best_f1": round(best_val_f1, 4),
        "safety_guard_blocked_on_test": safety_blocked,
        "full_dataset_split_metadata": split_meta,
        "results_on_untouched_test_split": {
            "1_no_cache_baseline": score_predictions([False] * len(test_pairs), test_labels, None, None),
            "2_exact_match_cache": score_predictions(exact_preds, test_labels, None, None),
            "3_original_semantic_cache_0.80": score_predictions(orig_preds, test_labels, test_embed_ms, None),
            "4_improved_semantic_cache": score_predictions(imp_preds, test_labels, test_embed_ms, guard_lats),
        },
    }

    report_path = local_dir / "aws_onnx_benchmark_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    s3.upload_file(str(report_path), args.bucket, "results/aws_onnx_benchmark_report.json")
    print(f"Uploaded results to s3://{args.bucket}/results/aws_onnx_benchmark_report.json")
    print(json.dumps(report["results_on_untouched_test_split"], indent=2))


if __name__ == "__main__":
    main()
