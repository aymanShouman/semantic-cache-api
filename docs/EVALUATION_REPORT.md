# Evaluation Report (Corrected Methodology)

## Status: `FUNCTIONAL_SMOKE_TEST_ONLY`

> **Important:** Offline semantic evaluation with real `ONNX all-MiniLM-L6-v2` embeddings has **not** been executed yet because `tokenizers`/`huggingface_hub` are not installed in the host Python 3.14 environment and Docker Desktop daemon is currently stopped. Mock-provider results below validate the **evaluation pipeline and safety-guard logic only** — they do **not** represent real semantic accuracy.

## Pipeline Validation Run (Corrected Question-Disjoint Split)

- **Dataset:** `CloudProject/Dataset/questions.csv` (read-only, SHA256 verified)
- **Seed:** `42`
- **Sample size:** `600` (`val_size=241`, `test_size=359`, `dropped_cross_split_pairs=0`)
- **Question overlap between val and test:** **`0`** (zero question-level leakage)
- **Tuned threshold on val:** `0.65` (`val_best_f1=0.4713`)
- **Safety guard blocks on test:** `51`

| Strategy | Hits | False Hits | False Hit Rate (95% CI) | Precision (95% CI) | Recall | F1 | Live LLM Latency |
|---|---:|---:|---|---|---|---|---|
| 1. No Cache Baseline | 0 | 0 | 0.0% | 0.0 | 0.0 | 0.0 | `null` (not measured) |
| 2. Exact Match Cache | 0 | 0 | 0.0% | 0.0 | 0.0 | 0.0 | `null` |
| 3. Original Semantic (`0.80`, cosine only) | 65 | 25 | `38.46%` (`27.6–50.62%`) | `0.6154` (`0.4938–0.724`) | `0.3077` | `0.4103` | `null` |
| 4. Improved Semantic (`0.65` + safety guards) | 66 | 18 | `27.27%` (`18.0–39.04%`) | `0.7273` (`0.6096–0.82`) | `0.3692` | `0.4898` | `null` |

## Required Next Step for Publishable Results
Start Docker Desktop and run inside the container:
```bash
docker compose run --rm api python evaluation/memory_benchmark.py --provider onnx
docker compose run --rm api python evaluation/evaluate.py --provider onnx --sample-size 2000
```
