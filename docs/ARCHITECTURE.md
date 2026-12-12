# Architecture Documentation

## Overview

```text
Client (HTTPS + X-API-Key)
        │
        ▼
Render Free Web Service (FastAPI, Docker, 512 MB RAM, 1 worker)
  ├── Security Middleware (body size limit, CORS, security headers)
  ├── Auth (peppered SHA-256 X-API-Key / X-Admin-Key)
  ├── Rate Limiter (RPM + daily request quota + daily LLM quota)
  ├── Embedding Engine (ONNX Runtime quantized all-MiniLM-L6-v2, 384-dim, no PyTorch)
  ├── Semantic Cache Engine
  │     ├── 1. Exact Match (normalized SHA-256)
  │     ├── 2. Vector Cosine Similarity (pgvector HNSW `<=>`)
  │     ├── 3. Safety Guards (negation, numbers, entities, intent)
  │     └── 4. Versioning (llm_model + embedding_model_version + namespace) + TTL + LRU
  └── LLM Provider Abstraction (Groq Cloud API, configurable model)
        │
        ▼
Neon Free PostgreSQL + pgvector (1 GB storage, persistent across Render restarts)
```

## Database Schema (Alembic `0001_initial_schema`)

- **`cache_entries`**: persistent text, normalized hash, `vector(384)` embedding with HNSW `vector_cosine_ops` index, model/embedding versions, namespace, validity flag, token counts, hit count, timestamps, TTL `expires_at`.
- **`api_keys`**: user key name, prefix, peppered SHA-256 `key_hash`, active flag, optional per-key rate/quota overrides.
- **`request_metrics`**: source (`exact_cache`, `semantic_cache`, `llm`, `error`), similarity score, latency (ms), tokens saved, safety bypass flag.

## Free-Tier Constraints (Verified December 2026)

| Service | Free Limits | Impact |
|---|---|---|
| **Render Free Web Service** | 512 MB RAM, 0.1 CPU, 750 hrs/mo, sleeps after 15 min inactivity (~1 min cold start), ephemeral disk | Single uvicorn worker, ONNX Runtime (no PyTorch), `/tmp/hf_cache` |
| **Neon Free PostgreSQL** | 1 GB storage/project, 100 CU-hrs/mo, scales to zero after 5 min | Persistent storage (unlike Render Free Postgres which expires in 30 days) |
| **Groq Free Tier** | ~30 RPM, 1,000 RPD, 8,000 TPM, 200,000 TPD (varies by model) | Protected by per-key daily LLM quota + semantic cache |
