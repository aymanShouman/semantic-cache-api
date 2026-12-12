"""Regression tests for Phase 2 & 3 audit fixes (AUD-01, AUD-02, AUD-03)."""

from concurrent.futures import ThreadPoolExecutor

from app.api import routes
from app.db.models import ApiKey
from app.embeddings import factory as embedding_factory
from app.security.auth import hash_api_key
from app.security.rate_limit import PersistentRateLimiter


def test_liveness_ok_and_readiness_fails_when_embedding_not_loaded(test_env):
    client = test_env["client"]
    orig_provider = embedding_factory._provider
    try:
        embedding_factory._provider = None
        # Pure liveness MUST stay 200 OK even without embedding model
        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        # Readiness MUST return 503
        r_ready = client.get("/ready")
        assert r_ready.status_code == 503
        assert "embedding model" in r_ready.json()["detail"].lower()
    finally:
        embedding_factory._provider = orig_provider


def test_liveness_ok_and_readiness_fails_when_db_down(test_env, monkeypatch):
    client = test_env["client"]
    monkeypatch.setattr(routes, "check_db_health", lambda: (False, "database unavailable"))

    # Pure liveness MUST stay 200 OK even when DB is down
    r_health = client.get("/health")
    assert r_health.status_code == 200
    assert r_health.json()["status"] == "ok"

    # Readiness MUST return 503 without leaking connection details
    r_ready = client.get("/ready")
    assert r_ready.status_code == 503
    assert "database unavailable" in r_ready.json()["detail"].lower()
    assert "postgres" not in r_ready.json()["detail"].lower()


def test_rate_limiter_fails_closed_on_db_error(test_env):
    import pytest
    from fastapi import HTTPException

    class BrokenDB:
        bind = None

        def execute(self, *args, **kwargs):
            raise RuntimeError("db connection lost")

        def commit(self):
            pass

        def rollback(self):
            pass

    limiter = PersistentRateLimiter(requests_per_minute=10, daily_request_quota=10, daily_llm_quota=10)
    with pytest.raises(HTTPException) as exc_info:
        limiter.check_request(BrokenDB(), "key-1")
    assert exc_info.value.status_code == 503

    with pytest.raises(HTTPException) as exc_info_llm:
        limiter.check_and_consume_llm_quota(BrokenDB(), "key-1")
    assert exc_info_llm.value.status_code == 503


def test_full_dataset_connected_component_split_prevents_bridge_leakage():
    """TASK C: Even if bridge edge (B-C) is omitted from a later sample, full-dataset split keeps A-B & C-D together."""
    from evaluation.evaluate import full_dataset_connected_component_split, sample_after_split

    full_pairs = [
        ("Question A", "Question B", 1),
        ("Question B", "Question C", 1),  # Bridge edge connecting A-B and C-D
        ("Question C", "Question D", 1),
        ("Question X", "Question Y", 0),
        ("Question M", "Question N", 0),
        ("Question P", "Question Q", 0),
    ]
    val_full, test_full, meta = full_dataset_connected_component_split(full_pairs, val_ratio=0.4, seed=42)
    assert meta["full_dataset_valid_pairs"] == 6
    assert meta["full_dataset_connected_components"] == 4
    assert meta["transitive_component_overlap"] == 0
    assert meta["direct_question_overlap"] == 0
    assert meta["dropped_pair_count"] == 0
    assert len(val_full) + len(test_full) == len(full_pairs)

    chain_nodes = {"question a", "question b", "question c", "question d"}
    val_nodes = {p["q1"].lower() for p in val_full} | {p["q2"].lower() for p in val_full}
    test_nodes = {p["q1"].lower() for p in test_full} | {p["q2"].lower() for p in test_full}
    assert (chain_nodes <= val_nodes and chain_nodes.isdisjoint(test_nodes)) or (
        chain_nodes <= test_nodes and chain_nodes.isdisjoint(val_nodes)
    )

    # Sampling after split keeps zero component overlap
    s_val, s_test = sample_after_split(val_full, test_full, sample_size=4, val_ratio=0.4, seed=42)
    assert len({p["component_id"] for p in s_val} & {p["component_id"] for p in s_test}) == 0


def test_full_dataset_split_is_deterministic_for_fixed_seed():
    from evaluation.evaluate import full_dataset_connected_component_split

    pairs = [
        ("q1 a", "q1 b", 1),
        ("q2 a", "q2 b", 0),
        ("q3 a", "q3 b", 1),
        ("q4 a", "q4 b", 0),
        ("q5 a", "q5 b", 1),
    ]
    v1, t1, m1 = full_dataset_connected_component_split(pairs, val_ratio=0.4, seed=123)
    v2, t2, m2 = full_dataset_connected_component_split(pairs, val_ratio=0.4, seed=123)
    assert [p["q1"] for p in v1] == [p["q1"] for p in v2]
    assert [p["q1"] for p in t1] == [p["q1"] for p in t2]
    assert m1 == m2


def test_safety_guard_latency_counts_only_actual_invocations():
    from evaluation.evaluate import evaluate_safety_guards, score_predictions

    pairs = [
        {"q1": "What is python?", "q2": "What is python?"},  # >= 0.8 -> invoked
        {"q1": "Cat", "q2": "Spacecraft"},  # < 0.8 -> NOT invoked
        {"q1": "Ice cream", "q2": "Quantum physics"},  # < 0.8 -> NOT invoked
    ]
    sims = [0.95, 0.20, 0.15]
    preds, lats, blocked = evaluate_safety_guards(pairs, sims, threshold=0.80)
    assert len(lats) == 1  # Strictly 1 invocation, NOT 3
    assert blocked == 0
    assert preds == [True, False, False]

    metrics = score_predictions(preds, [1, 0, 0], None, lats)
    assert metrics["safety_guard_invocations"] == 1
    assert metrics["latency_breakdown_ms"]["avg_safety_guard_ms"] is not None

    # Zero invocations -> avg & p95 MUST be null (None)
    _, zero_lats, _ = evaluate_safety_guards(pairs, [0.1, 0.2, 0.3], threshold=0.80)
    assert zero_lats == []
    zero_metrics = score_predictions([False, False, False], [1, 0, 0], None, zero_lats)
    assert zero_metrics["safety_guard_invocations"] == 0
    assert zero_metrics["latency_breakdown_ms"]["avg_safety_guard_ms"] is None
    assert zero_metrics["latency_breakdown_ms"]["p95_safety_guard_ms"] is None


def test_undefined_metrics_return_none_when_zero_hits():
    import pytest
    from evaluation.evaluate import score_predictions, wilson_ci_95

    assert wilson_ci_95(0, 0) is None
    m = score_predictions([False, False], [1, 0], None, None)
    assert m["precision"] is None
    assert m["precision_ci95"] is None
    assert m["false_cache_hit_rate_pct"] is None
    assert m["false_cache_hit_rate_ci95"] is None

    with pytest.raises(AssertionError):
        score_predictions([True], [1, 0], None, None)


def test_metric_failure_is_logged_without_breaking_response(test_env, monkeypatch, caplog):
    client = test_env["client"]
    headers = test_env["user_headers"]

    # Force SQLAlchemy commit inside _record_metric to raise
    orig_add = None

    class BrokenSession:
        def add(self, obj):
            raise RuntimeError("simulated metric write failure")

        def rollback(self):
            pass

    with caplog.at_level("ERROR"):
        routes._record_metric(
            db=BrokenSession(),
            api_key_id="k1",
            source="exact_cache",
            similarity_score=1.0,
            latency_ms=1.2,
            tokens_saved=10,
            llm_model="mock-llm-v1",
        )
    assert any("Failed to record request metric" in rec.message for rec in caplog.records)


def test_rate_limit_persists_across_restart(test_env):
    """AUD-01: Replacing the RateLimiter instance (simulating restart) must NOT reset quotas."""
    client = test_env["client"]
    headers = test_env["user_headers"]

    routes.rate_limiter = PersistentRateLimiter(requests_per_minute=2, daily_request_quota=10, daily_llm_quota=10)
    assert client.post("/query", json={"prompt": "persist q1"}, headers=headers).status_code == 200
    assert client.post("/query", json={"prompt": "persist q2"}, headers=headers).status_code == 200

    # Simulate process restart by instantiating a brand new RateLimiter object
    routes.rate_limiter = PersistentRateLimiter(requests_per_minute=2, daily_request_quota=10, daily_llm_quota=10)
    r3 = client.post("/query", json={"prompt": "persist q3"}, headers=headers)
    assert r3.status_code == 429


def test_concurrent_quota_enforcement(test_env):
    """AUD-01: Simultaneous requests must not exceed RPM/daily quota via race condition."""
    sf = test_env["session_factory"]
    limiter = PersistentRateLimiter(requests_per_minute=3, daily_request_quota=3, daily_llm_quota=3)
    key_id = "concurrent-test-key"

    def attempt(_):
        with sf() as db:
            try:
                limiter.check_request(db, key_id)
                return 200
            except Exception as exc:
                return getattr(exc, "status_code", 500)

    with ThreadPoolExecutor(max_workers=6) as pool:
        statuses = list(pool.map(attempt, range(8)))

    assert statuses.count(200) <= 3
    assert statuses.count(429) >= 1
