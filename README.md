# Semantic Caching LLM API (Production v2.0)

Public-demo-ready FastAPI service with persistent semantic caching (**PostgreSQL + pgvector**), lightweight **ONNX Runtime** embeddings (`all-MiniLM-L6-v2`, 384-dim, no PyTorch), **Groq Cloud LLM** integration, API key authentication, rate limiting, and safety guards against false cache hits.

> Original research artifacts (`CloudProject/Untitled76.ipynb` and `CloudProject/Dataset/questions.csv`) are preserved untouched in a separate folder.

## Quick Start (Local Docker)

```bash
cp .env.example .env
# Edit .env with your rotated GROQ_API_KEY and strong ADMIN_API_KEY / API_KEY_PEPPER
docker compose up --build
```

Create a user API key:
```bash
docker compose exec api python -m app.cli create-key --name demo-user
```

## Run Automated Tests

```bash
python -m pytest -v
```

## Key Documentation

- [Architecture](docs/ARCHITECTURE.md)
- [Deployment Guide (Neon Free + Render Free)](docs/DEPLOYMENT_GUIDE.md)
- [Security Audit](docs/SECURITY_AUDIT.md)
- [Original Artifact Preservation Report](docs/PRESERVATION_REPORT.md)

## Known Free-Tier Limitations

This service targets **Render Free** (512 MB RAM, sleeps after 15 min inactivity, ~1 min cold start) + **Neon Free** (1 GB PostgreSQL storage, pgvector enabled) + **Groq Free**. It is suitable as a **Public Demo**, not a 24/7 SLA production service.
