"""Phase 2.2.2: Full-Dataset Connected-Component Evaluation on Quora Question Pairs.

Guarantees:
1. Reads ALL valid rows of questions.csv (read-only) before building the graph.
2. Uses integer-indexed Union-Find to compute connected components over the ENTIRE dataset.
3. Assigns entire connected components to validation or test (zero direct AND zero transitive leakage).
4. Never splits a component and never discards valid pairs.
5. Applies --sample-size ONLY AFTER full-dataset component assignment.
6. Records safety-guard latency ONLY when check_semantic_match_safety() is actually invoked.
   Returns null when zero invocations occur.
7. Clearly separates embedding, similarity/DB lookup, safety guard, E2E request, and live LLM latency.
"""

import argparse
import csv
import json
import math
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.cache.engine import normalize_query
from app.cache.safety import check_semantic_match_safety
from app.config import Settings
from app.embeddings.factory import create_embedding_provider


class IntUnionFind:
    """Memory-efficient integer-indexed Union-Find with path compression & union by rank."""

    def __init__(self) -> None:
        self.parent: list[int] = []
        self.rank: list[int] = []

    def add(self) -> int:
        idx = len(self.parent)
        self.parent.append(idx)
        self.rank.append(0)
        return idx

    def find(self, x: int) -> int:
        root = x
        while self.parent[root] != root:
            root = self.parent[root]
        while self.parent[x] != root:
            nxt = self.parent[x]
            self.parent[x] = root
            x = nxt
        return root

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return
        if self.rank[ra] < self.rank[rb]:
            self.parent[ra] = rb
        elif self.rank[ra] > self.rank[rb]:
            self.parent[rb] = ra
        else:
            self.parent[rb] = ra
            self.rank[ra] += 1


def load_all_valid_quora_pairs(csv_path: Path) -> list[tuple[str, str, int]]:
    """Load all valid (question1, question2, is_duplicate) tuples (read-only)."""
    pairs: list[tuple[str, str, int]] = []
    with csv_path.open("r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.DictReader(f)
        for row in reader:
            q1 = (row.get("question1") or "").strip()
            q2 = (row.get("question2") or "").strip()
            label_raw = (row.get("is_duplicate") or "").strip()
            if not q1 or not q2 or label_raw not in ("0", "1"):
                continue
            pairs.append((q1, q2, int(label_raw)))
    return pairs


def full_dataset_connected_component_split(
    pairs: list[tuple[str, str, int]],
    val_ratio: float = 0.4,
    seed: int = 42,
) -> tuple[list[dict], list[dict], dict]:
    """Compute connected components on ALL pairs and assign entire components to val or test."""
    uf = IntUnionFind()
    node_id: dict[str, int] = {}

    def get_id(norm_q: str) -> int:
        nid = node_id.get(norm_q)
        if nid is None:
            nid = uf.add()
            node_id[norm_q] = nid
        return nid

    # Store normalized node id for q1 per pair so grouping is O(N)
    pair_node_ids: list[int] = []
    for q1, q2, _ in pairs:
        id1 = get_id(normalize_query(q1))
        id2 = get_id(normalize_query(q2))
        uf.union(id1, id2)
        pair_node_ids.append(id1)

    comp_pair_counts: dict[int, int] = defaultdict(int)
    for id1 in pair_node_ids:
        comp_pair_counts[uf.find(id1)] += 1

    # Component-size distribution (by number of pairs per component)
    size_dist = {"1_pair": 0, "2_to_5_pairs": 0, "6_to_20_pairs": 0, "gt_20_pairs": 0}
    max_comp_size = 0
    for sz in comp_pair_counts.values():
        if sz > max_comp_size:
            max_comp_size = sz
        if sz == 1:
            size_dist["1_pair"] += 1
        elif sz <= 5:
            size_dist["2_to_5_pairs"] += 1
        elif sz <= 20:
            size_dist["6_to_20_pairs"] += 1
        else:
            size_dist["gt_20_pairs"] += 1

    comp_ids = sorted(comp_pair_counts.keys())
    rng = random.Random(seed)
    rng.shuffle(comp_ids)

    target_val = int(len(pairs) * val_ratio)
    comp_split: dict[int, str] = {}
    val_count = 0
    val_comps = 0
    test_comps = 0

    for cid in comp_ids:
        sz = comp_pair_counts[cid]
        if val_count < target_val:
            comp_split[cid] = "val"
            val_count += sz
            val_comps += 1
        else:
            comp_split[cid] = "test"
            test_comps += 1

    val_pairs: list[dict] = []
    test_pairs: list[dict] = []
    for (q1, q2, label), id1 in zip(pairs, pair_node_ids):
        root = uf.find(id1)
        item = {"q1": q1, "q2": q2, "is_duplicate": label, "component_id": root}
        if comp_split[root] == "val":
            val_pairs.append(item)
        else:
            test_pairs.append(item)

    # Strict invariants over the FULL dataset
    val_comp_set = {p["component_id"] for p in val_pairs}
    test_comp_set = {p["component_id"] for p in test_pairs}
    assert len(val_comp_set & test_comp_set) == 0, "Transitive component overlap detected!"
    assert len(val_pairs) + len(test_pairs) == len(pairs), "Pairs were dropped during split!"

    # Verify direct question overlap == 0
    val_q = {normalize_query(p["q1"]) for p in val_pairs} | {normalize_query(p["q2"]) for p in val_pairs}
    test_q = {normalize_query(p["q1"]) for p in test_pairs} | {normalize_query(p["q2"]) for p in test_pairs}
    direct_overlap = len(val_q & test_q)
    assert direct_overlap == 0, f"Direct question overlap detected: {direct_overlap}"

    total = len(pairs)
    val_pos = sum(1 for p in val_pairs if p["is_duplicate"] == 1)
    val_neg = len(val_pairs) - val_pos
    test_pos = sum(1 for p in test_pairs if p["is_duplicate"] == 1)
    test_neg = len(test_pairs) - test_pos

    meta = {
        "full_dataset_valid_pairs": total,
        "full_dataset_unique_normalized_questions": len(node_id),
        "full_dataset_connected_components": len(comp_ids),
        "component_size_distribution_by_pairs": size_dist,
        "max_component_size_pairs": max_comp_size,
        "val_component_count": val_comps,
        "test_component_count": test_comps,
        "val_pair_count": len(val_pairs),
        "test_pair_count": len(test_pairs),
        "val_label_distribution": {
            "positive": val_pos,
            "negative": val_neg,
            "positive_ratio": round(val_pos / len(val_pairs), 4) if val_pairs else None,
            "negative_ratio": round(val_neg / len(val_pairs), 4) if val_pairs else None,
        },
        "test_label_distribution": {
            "positive": test_pos,
            "negative": test_neg,
            "positive_ratio": round(test_pos / len(test_pairs), 4) if test_pairs else None,
            "negative_ratio": round(test_neg / len(test_pairs), 4) if test_pairs else None,
        },
        "direct_question_overlap": direct_overlap,
        "transitive_component_overlap": len(val_comp_set & test_comp_set),
        "dropped_pair_count": total - (len(val_pairs) + len(test_pairs)),
        "actual_val_ratio": round(len(val_pairs) / total, 4) if total else 0.0,
        "actual_test_ratio": round(len(test_pairs) / total, 4) if total else 0.0,
    }
    return val_pairs, test_pairs, meta


def sample_after_split(
    val_pairs: list[dict],
    test_pairs: list[dict],
    sample_size: int | None,
    val_ratio: float,
    seed: int,
) -> tuple[list[dict], list[dict]]:
    """Deterministically sample from already-isolated val and test splits."""
    if sample_size is None or sample_size <= 0 or sample_size >= len(val_pairs) + len(test_pairs):
        return val_pairs, test_pairs

    rng = random.Random(seed)
    target_val = min(len(val_pairs), int(sample_size * val_ratio))
    target_test = min(len(test_pairs), sample_size - target_val)
    sampled_val = rng.sample(val_pairs, target_val)
    sampled_test = rng.sample(test_pairs, target_test)
    return sampled_val, sampled_test


def wilson_ci_95(successes: int, total: int) -> list[float] | None:
    if total == 0:
        return None
    z = 1.959963984540054
    p = successes / total
    denom = 1.0 + (z * z) / total
    center = (p + (z * z) / (2 * total)) / denom
    half = (z * math.sqrt((p * (1 - p) + (z * z) / (4 * total)) / total)) / denom
    return [round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)]


def cosine_sim(v1: np.ndarray, v2: np.ndarray) -> float:
    denom = float(np.linalg.norm(v1) * np.linalg.norm(v2))
    if denom == 0.0:
        return 0.0
    return float(np.dot(v1, v2) / denom)


def evaluate_safety_guards(
    pairs: list[dict],
    sims: list[float],
    threshold: float,
) -> tuple[list[bool], list[float], int]:
    """Run safety guard ONLY for pairs >= threshold and record latency ONLY for invocations."""
    preds: list[bool] = []
    guard_latencies_ms: list[float] = []
    blocked = 0

    for item, sim in zip(pairs, sims):
        if sim < threshold:
            preds.append(False)
            continue
        # Only time actual check_semantic_match_safety() invocations
        t0 = time.perf_counter()
        result = check_semantic_match_safety(item["q2"], item["q1"], sim)
        guard_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        if not result.safe:
            blocked += 1
        preds.append(result.safe)

    return preds, guard_latencies_ms, blocked


def score_predictions(
    preds: list[bool],
    labels: list[int],
    batch_avg_embedding_latency_ms: float | None,
    safety_guard_latencies_ms: list[float] | None,
    similarity_db_lookup_latency_ms: float | None = None,
    full_request_e2e_latency_ms: float | None = None,
    live_llm_latency_ms: float | None = None,
) -> dict:
    assert len(preds) == len(labels), f"Prediction/label length mismatch: {len(preds)} vs {len(labels)}"

    tp = sum(1 for p, y in zip(preds, labels) if p and y == 1)
    fp = sum(1 for p, y in zip(preds, labels) if p and y == 0)
    tn = sum(1 for p, y in zip(preds, labels) if not p and y == 0)
    fn = sum(1 for p, y in zip(preds, labels) if not p and y == 1)
    n = len(labels)
    positives = tp + fn
    hits = tp + fp

    # Statistically undefined metrics MUST return None (JSON null) when denominator is 0
    precision: float | None = round(tp / hits, 4) if hits > 0 else None
    precision_ci95 = wilson_ci_95(tp, hits)
    false_hit_rate_pct: float | None = round((fp / hits) * 100.0, 2) if hits > 0 else None
    raw_fhr_ci = wilson_ci_95(fp, hits)
    false_hit_rate_ci95 = [round(x * 100.0, 2) for x in raw_fhr_ci] if raw_fhr_ci is not None else None

    recall: float | None = round(tp / positives, 4) if positives > 0 else None
    f1: float | None = (
        round(2 * (tp / hits) * (tp / positives) / ((tp / hits) + (tp / positives)), 4)
        if (hits > 0 and positives > 0 and ((tp / hits) + (tp / positives)) > 0)
        else (0.0 if (hits > 0 and positives > 0) else None)
    )

    invocations = len(safety_guard_latencies_ms) if safety_guard_latencies_ms is not None else 0
    safety_avg: float | None = None
    safety_p95: float | None = None
    if invocations > 0 and safety_guard_latencies_ms is not None:
        arr = np.asarray(safety_guard_latencies_ms, dtype=np.float64)
        safety_avg = round(float(np.mean(arr)), 4)
        safety_p95 = round(float(np.percentile(arr, 95)), 4)

    return {
        "pairs_evaluated": n,
        "positive_class_count": positives,
        "cache_hits": hits,
        "cache_misses": n - hits,
        "hit_rate_pct": round((hits / n) * 100.0, 2) if n else None,
        "miss_rate_pct": round(((n - hits) / n) * 100.0, 2) if n else None,
        "false_semantic_cache_hits": fp,
        "false_cache_hit_rate_pct": false_hit_rate_pct,
        "false_cache_hit_rate_ci95": false_hit_rate_ci95,
        "precision": precision,
        "precision_ci95": precision_ci95,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "llm_call_reduction_pct": round((hits / n) * 100.0, 2) if n else None,
        "safety_guard_invocations": invocations if safety_guard_latencies_ms is not None else None,
        "latency_breakdown_ms": {
            "batch_avg_embedding_per_query_ms": (
                round(batch_avg_embedding_latency_ms, 4)
                if batch_avg_embedding_latency_ms is not None
                else None
            ),
            "similarity_db_lookup_ms": similarity_db_lookup_latency_ms,
            "avg_safety_guard_ms": safety_avg,
            "p95_safety_guard_ms": safety_p95,
            "full_request_e2e_ms": full_request_e2e_latency_ms,
            "live_llm_ms": live_llm_latency_ms,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Full-dataset connected-component Quora evaluation")
    parser.add_argument(
        "--csv",
        default=r"C:\Users\sayma\.gemini\antigravity\scratch\CloudProject\Dataset\questions.csv",
    )
    parser.add_argument("--val-ratio", type=float, default=0.4)
    parser.add_argument("--sample-size", type=int, default=600, help="Sample size applied AFTER full-dataset split")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--provider", choices=["onnx", "sentence_transformers", "mock"], default="mock")
    parser.add_argument("--output", default="evaluation/results/benchmark_report_v2_2_2.json")
    args = parser.parse_args()

    csv_path = Path(args.csv)
    all_pairs = load_all_valid_quora_pairs(csv_path)
    full_val, full_test, full_split_meta = full_dataset_connected_component_split(
        all_pairs, val_ratio=args.val_ratio, seed=args.seed
    )
    val_pairs, test_pairs = sample_after_split(
        full_val, full_test, args.sample_size, val_ratio=args.val_ratio, seed=args.seed
    )

    cfg = Settings(embedding_provider=args.provider, embedding_cache_dir="/tmp/hf_cache")
    emb = create_embedding_provider(cfg)

    def _get_os_peak_memory_mb() -> tuple[float | None, str]:
        """Return OS-kernel-tracked lifetime peak memory for the entire process (incl. graph build)."""
        try:
            import os
            import psutil

            mi = psutil.Process(os.getpid()).memory_info()
            if hasattr(mi, "peak_wset"):
                return round(mi.peak_wset / (1024 * 1024), 2), "windows_psutil_peak_wset"
        except Exception:
            pass
        try:
            import resource

            return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0, 2), "posix_rusage_ru_maxrss"
        except Exception:
            pass
        try:
            import os
            import psutil

            return round(psutil.Process(os.getpid()).memory_info().rss / (1024 * 1024), 2), "psutil_rss_snapshot"
        except Exception:
            return None, "unavailable"

    def embed_subset(subset: list[dict]) -> tuple[list[float], list[int], float]:
        t0 = time.perf_counter()
        v1 = [np.asarray(v, dtype=np.float32) for v in emb.embed_batch([r["q1"] for r in subset])]
        v2 = [np.asarray(v, dtype=np.float32) for v in emb.embed_batch([r["q2"] for r in subset])]
        assert len(v1) == len(subset), f"Embedding count mismatch for q1: {len(v1)} vs {len(subset)}"
        assert len(v2) == len(subset), f"Embedding count mismatch for q2: {len(v2)} vs {len(subset)}"
        per_query_ms = ((time.perf_counter() - t0) * 1000.0) / max(1, 2 * len(subset))
        sims = [cosine_sim(a, b) for a, b in zip(v1, v2)]
        labels = [r["is_duplicate"] for r in subset]
        assert len(sims) == len(labels), f"Similarity/label length mismatch: {len(sims)} vs {len(labels)}"
        return sims, labels, per_query_ms

    val_sims, val_labels, _ = embed_subset(val_pairs)
    test_sims, test_labels, test_embed_ms = embed_subset(test_pairs)

    # Tune strictly on validation split only
    best_thresh = 0.80
    best_val_f1 = -1.0
    for t in np.arange(0.65, 0.96, 0.03):
        preds, _, _ = evaluate_safety_guards(val_pairs, val_sims, float(t))
        m = score_predictions(preds, val_labels, None, None)
        if m["f1"] is not None and m["f1"] > best_val_f1:
            best_val_f1 = m["f1"]
            best_thresh = round(float(t), 2)

    # Final evaluation on untouched test split
    exact_preds = [normalize_query(r["q1"]) == normalize_query(r["q2"]) for r in test_pairs]
    orig_preds = [s >= 0.80 for s in test_sims]
    imp_preds, guard_latencies, safety_blocked = evaluate_safety_guards(test_pairs, test_sims, best_thresh)

    peak_mem_mb, peak_mem_method = _get_os_peak_memory_mb()

    val_sample_pos = sum(1 for p in val_pairs if p["is_duplicate"] == 1)
    test_sample_pos = sum(1 for p in test_pairs if p["is_duplicate"] == 1)

    mode = "FUNCTIONAL_SMOKE_TEST_ONLY" if args.provider == "mock" else "OFFLINE_PAIR_LEVEL_SEMANTIC_EVALUATION"
    report = {
        "evaluation_mode": mode,
        "dataset": str(csv_path),
        "embedding_provider": args.provider,
        "seed": args.seed,
        "peak_memory_mb_lifetime": peak_mem_mb,
        "peak_memory_method": peak_mem_method,
        "split_method": "full_dataset_connected_components_int_union_find",
        "full_dataset_split_metadata": full_split_meta,
        "evaluated_sample": {
            "requested_sample_size": args.sample_size,
            "val_sample_size": len(val_pairs),
            "val_positive": val_sample_pos,
            "val_negative": len(val_pairs) - val_sample_pos,
            "test_sample_size": len(test_pairs),
            "test_positive": test_sample_pos,
            "test_negative": len(test_pairs) - test_sample_pos,
        },
        "tuned_threshold_on_val": best_thresh,
        "val_best_f1": round(best_val_f1, 4) if best_val_f1 >= 0 else None,
        "safety_guard_blocked_on_test": safety_blocked,
        "results_on_untouched_test_split": {
            "1_no_cache_baseline": score_predictions([False] * len(test_pairs), test_labels, None, None),
            "2_exact_match_cache": score_predictions(exact_preds, test_labels, None, None),
            "3_original_semantic_cache_0.80": score_predictions(orig_preds, test_labels, test_embed_ms, None),
            "4_improved_semantic_cache": score_predictions(
                imp_preds, test_labels, test_embed_ms, guard_latencies
            ),
        },
        "disclaimer": (
            "Offline pair-level evaluation only (NOT production API E2E latency). "
            "similarity_db_lookup_ms, full_request_e2e_ms, and live_llm_ms are null because "
            "no PostgreSQL pgvector queries or live Groq calls occurred here. "
            "Safety guard latency covers ONLY pairs where similarity >= threshold (actual invocations). "
            "Mock embeddings do NOT measure real semantic accuracy."
        ),
    }

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
