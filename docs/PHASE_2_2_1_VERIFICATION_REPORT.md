# Phase 2.2.1 Verification Report — Evaluation Integrity Correction

**Final Verdict:** **`READY_FOR_DOCKER_VALIDATION`** (NOT ready for public deployment yet — Docker/ONNX/PostgreSQL validation has not executed.)

## Summary of Fixes Verified

### Task A — Full-Dataset Connected Components (`IntUnionFind`)
- Connected components are now computed across **all `404,349` valid pairs** of `CloudProject/Dataset/questions.csv` **before** sampling.
- Entire components are assigned to validation or test; `--sample-size` is applied only after assignment.
- Full-dataset split statistics (seed=`42`):
  - **Valid pairs:** `404,349`
  - **Unique normalized questions:** `537,178`
  - **Connected components:** `200,334`
  - **Component size distribution (by pairs):** `1_pair: 156,138`, `2_to_5_pairs: 37,597`, `6_to_20_pairs: 5,562`, `gt_20_pairs: 1,037`
  - **Max component size:** **`17,275` pairs**
  - **Validation split:** `81,120` components / `161,739` pairs (actual ratio `0.4000`)
  - **Test split:** `119,214` components / `242,610` pairs (actual ratio `0.6000`)
  - **Direct question overlap:** `0`
  - **Transitive component overlap:** `0`
  - **Dropped pairs:** `0`

### Task B — Accurate Safety Guard Latency (Invocations Only)
- Latency is now recorded **only** when `check_semantic_match_safety()` is actually invoked (`similarity >= threshold`).
- On the 360-pair test sample (`--provider mock`, **`FUNCTIONAL_SMOKE_TEST_ONLY`**):
  - `safety_guard_invocations`: **`104`** (out of 360)
  - `avg_safety_guard_ms`: **`0.0262` ms** (previously underestimated at `0.0088` ms when diluted by non-invoked pairs)
  - `p95_safety_guard_ms`: **`0.0421` ms**
  - `similarity_db_lookup_ms`, `full_request_e2e_ms`, `live_llm_ms`: **`null`**
  - When `safety_guard_invocations == 0`, avg and p95 return **`null`**.

### Task C & D — Regression Tests & Reproducibility
- `python -m pytest -v` → **`37 passed, 56 warnings in 7.43s`**
- Added tests:
  - `test_full_dataset_connected_component_split_prevents_bridge_leakage` ✅
  - `test_full_dataset_split_is_deterministic_for_fixed_seed` ✅
  - `test_safety_guard_latency_counts_only_actual_invocations` ✅
- **Determinism check (two identical runs, seed=42):** `REPRODUCIBILITY CHECK: PASS` (identical split metadata, tuned threshold, TP, FP).

## Manifests & Preservation
- `docs/SHA256_PRE_EDIT_V2_2_1.txt` & `docs/SHA256_POST_EDIT_V2_2_1.txt`
- Original artifacts unchanged:
  - `CloudProject/Untitled76.ipynb`: `83D43FFC88CA041A33F549D816200ABF355E4740DDFB7941DA44ED8F8C3719D9` (`57,296` bytes)
  - `CloudProject/Dataset/questions.csv`: `6C821A0B8F6EEC15EBA08FFE24969C35DC414AD21372C845069D0E0D5CCD0F26` (`60,747,409` bytes)

## Remaining Limitations (Pending Docker Validation)
1. Real `ONNX all-MiniLM-L6-v2` semantic accuracy and 512 MB RAM usage have not been executed yet.
2. PostgreSQL `usage_buckets` atomic upsert and Alembic migrations (`0001`, `0002`) have not been executed against live PostgreSQL + `pgvector` yet.
3. Live Groq API integration and Render/Neon deployment have not been started.
