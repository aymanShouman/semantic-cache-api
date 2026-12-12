# Free Public Cloud Deployment Guide (Neon Free + Render Free)

This guide deploys `semantic-cache-api` using **free-tier services only** (zero credit card / zero paid upgrades).

## Step 1 — Rotate Compromised Credentials (Mandatory)

1. Revoke the old Groq API key from `Untitled76.ipynb` in the [Groq Console](https://console.groq.com/keys) and generate a **new** one.
2. Revoke the old ngrok auth token in the ngrok dashboard.

## Step 2 — Create Neon Free PostgreSQL + pgvector

1. Sign up/in at [neon.tech](https://neon.tech) and create a **Free** project (e.g., `semantic-cache`).
2. In the Neon **SQL Editor**, run:
   ```sql
   CREATE EXTENSION IF NOT EXISTS vector;
   ```
3. Copy your pooled or direct PostgreSQL connection string (`postgresql://...?sslmode=require`).
   - Do **NOT** commit this URL to Git.

## Step 3 — Push Production Code to GitHub

1. Create a new Git repository containing **only** `semantic-cache-api/` (do NOT commit the original `Untitled76.ipynb` with hardcoded keys, and do NOT commit `.env`).
2. Verify `.gitignore` excludes `.env`.

## Step 4 — Deploy on Render Free Web Service

1. Sign up/in at [render.com](https://render.com).
2. Click **New → Blueprint** (uses `render.yaml`) or **New → Web Service** (Docker runtime, **Free** plan).
3. Ensure Plan = **Free** (`$0/month`). Do **NOT** add a Persistent Disk or Render PostgreSQL.
4. Set required **Environment Variables** in Render Dashboard:
   - `DATABASE_URL`: your Neon Free PostgreSQL URL (`postgresql+psycopg://...&sslmode=require`)
   - `GROQ_API_KEY`: your **newly rotated** Groq API key
   - `ADMIN_API_KEY`: auto-generated or strong random string (≥ 16 chars)
   - `API_KEY_PEPPER`: auto-generated or strong random string
   - `CORS_ORIGINS`: JSON array with your Render HTTPS URL (e.g., `["https://<your-service>.onrender.com"]`)
5. Trigger deploy. The container runs `alembic upgrade head` automatically before starting `uvicorn` with 1 worker.

## Step 5 — Provision a User API Key

Once the service is live, call the protected admin endpoint (replace `<URL>` and `<ADMIN_API_KEY>`):

```bash
curl -X POST "https://<URL>/admin/keys" \
  -H "Content-Type: application/json" \
  -H "X-Admin-Key: <ADMIN_API_KEY>" \
  -d '{"name": "public-demo-user", "rpm_limit": 10, "daily_llm_quota": 20}'
```

Save the returned `api_key` (shown **once**).

## Step 6 — Post-Deployment Verification Checklist

```bash
# 1. Public health check
curl "https://<URL>/health"

# 2. Missing key must return 401
curl -i -X POST "https://<URL>/query" -H "Content-Type: application/json" -d '{"prompt":"test"}'

# 3. First query -> source: "cloud_llm" (Cache Miss)
curl -X POST "https://<URL>/query" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <USER_API_KEY>" \
  -d '{"prompt":"What is semantic caching for LLMs?"}'

# 4. Exact repeat -> source: "exact_cache" (Cache Hit)
curl -X POST "https://<URL>/query" \
  -H "Content-Type: application/json" \
  -H "X-API-Key: <USER_API_KEY>" \
  -d '{"prompt":"What is semantic caching for LLMs?"}'

# 5. Restart the Render service, then repeat step 4 -> MUST still return "exact_cache" (Neon persistence)

# 6. Check metrics
curl "https://<URL>/admin/stats" -H "X-Admin-Key: <ADMIN_API_KEY>"
```
