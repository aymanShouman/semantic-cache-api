# Development Changelog

## v2.1.0 — Full Audit Fixes & Hardening (2026-12-12)

### Reliability & Persistence
- **AUD-01 (Critical):** Replaced in-memory `RateLimiter` with PostgreSQL-backed `PersistentRateLimiter` using atomic conditional upserts on new `usage_buckets` table ([rate_limit.py](file:///C:/Users/sayma/.gemini/antigravity/scratch/semantic-cache-api/app/security/rate_limit.py), [0002_usage_buckets.py](file:///C:/Users/sayma/.gemini/antigravity/scratch/semantic-cache-api/alembic/versions/0002_usage_buckets.py)). Counters survive restarts, Render Free spin-downs, and concurrent requests.
- **AUD-02 (Critical):** Separated Liveness (`/health`) from Readiness (`/ready`). `/ready` now requires **both** healthy PostgreSQL+`pgvector` **and** a loaded embedding provider (returns `503` otherwise). Updated `Dockerfile` `HEALTHCHECK` and `render.yaml` `healthCheckPath` to `/ready`.
- **AUD-03 (High):** `_record_metric()` now logs structured errors on database failure instead of silently swallowing exceptions.
- **AUD-09 (Low):** Replaced deprecated `HTTP_422_UNPROCESSABLE_ENTITY` with `HTTP_422_UNPROCESSABLE_CONTENT`.

### ONNX Compatibility
- **AUD-04 (High):** `OnnxEmbeddingProvider` now wraps download, `ort.InferenceSession` creation, and warmup inference inside candidate fallback logic (`onnx/model_quint8_avx2.onnx` → `onnx/model.onnx`), logging the exact loaded file via `loaded_onnx_file`.

### Semantic Safety
- **AUD-05 (High):** Added currency symbol/code mismatch guards (`$`, `€`, `£`, `¥`, `₹`, `USD`, `EUR`, `EGP`, etc.) and time-sensitive query bypass (`today`, `latest`, `current price`, `exchange rate`, etc.) in `app/cache/safety.py`. Added 6 new adversarial tests in `tests/test_cache_safety.py`.

### Evaluation & Deployment Safety
- **AUD-06 (High):** Replaced random row split with **question-disjoint split** (`question_overlap_between_val_and_test: 0`), added Wilson 95% confidence intervals, separated embedding / lookup / live LLM latency reporting, and explicitly labeled mock runs as `FUNCTIONAL_SMOKE_TEST_ONLY`.
- **AUD-07 (Medium):** Changed `render.yaml` to `autoDeploy: false` and `CORS_ORIGINS: sync: false` so no hostname is assumed before first human-approved deploy.

## Verification
- Automated tests: `python -m pytest -v` → **32 passed in 7.83s**.
- Original artifacts SHA256: verified intact via `docs/SHA256_MANIFEST.txt`.

## v2.2.0 — Pre-Docker Verification & Corrections (2026-12-12)

### Phase A — True Liveness vs Readiness
- `GET /health` ([routes.py](file:///C:/Users/sayma/.gemini/antigravity/scratch/semantic-cache-api/app/api/routes.py)) is now a **pure liveness probe**: returns `{"status": "ok", "version": "2.0.0"}` with zero dependency on PostgreSQL or the embedding model.
- `GET /ready` verifies **both** database connectivity (+`pgvector`) **and** loaded embedding provider, returning sanitized HTTP `503` otherwise.

### Phase B — Connected-Component Graph Split
- Replaced direct question-disjoint split in [evaluate.py](file:///C:/Users/sayma/.gemini/antigravity/scratch/semantic-cache-api/evaluation/evaluate.py) with deterministic **Union-Find Connected-Component split** (`connected_component_split`). Entire transitive chains (`A-B`, `B-C`, `C-D`) remain in one split, zero pairs are discarded, and `component_overlap == 0` / `question_overlap == 0` are asserted.

### Phase C — Accurate Latency Categorization
- Explicitly separated `batch_avg_embedding_per_query_ms`, `similarity_db_lookup_ms` (`null` offline), `avg_safety_guard_ms` / `p95_safety_guard_ms`, `full_request_e2e_ms` (`null` offline), and `live_llm_ms` (`null` when no live LLM calls occurred).

### Phase D — Persistent Rate Limiter Verification
- Added fail-closed regression test verifying `PersistentRateLimiter` raises HTTP `503` on database errors (never silently allows uncounted requests).
- Note: PostgreSQL-specific `ON CONFLICT ... RETURNING` execution awaits Docker Desktop startup.

## Verification
- `python -m pytest -v` → **35 passed in 7.38s**.
- Connected-component smoke test (`--provider mock`): `total_components=598`, `val_components=238`, `test_components=360`, `component_overlap=0`, `question_overlap=0`, `dropped_pairs=0`.
- Manifests: `docs/SHA256_PRE_EDIT_V2_2.txt`, `docs/SHA256_POST_EDIT_V2_2.txt`.

## v2.2.1 — Evaluation Integrity Correction (2026-12-12)
- Upgraded [evaluate.py](file:///C:/Users/sayma/.gemini/antigravity/scratch/semantic-cache-api/evaluation/evaluate.py) to compute **full-dataset connected components** (`IntUnionFind`) across all `404,349` valid Quora pairs before applying `--sample-size`.
- Fixed safety-guard latency tracking to time **only** actual `check_semantic_match_safety()` invocations (returns `null` when zero invocations occur).
- Added 3 regression tests (`test_full_dataset_connected_component_split_prevents_bridge_leakage`, `test_full_dataset_split_is_deterministic_for_fixed_seed`, `test_safety_guard_latency_counts_only_actual_invocations`).
- Verification: `python -m pytest -v` → **37 passed in 7.43s**; reproducibility check across 2 identical runs → **PASS**.
- Verdict: **`READY_FOR_DOCKER_VALIDATION`**.
