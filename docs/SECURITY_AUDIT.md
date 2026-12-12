# Security Audit Report

## 1. Critical Findings in Original Research Prototype (`Untitled76.ipynb`)

> **Action Required by Owner:** Treat all credentials found in the original notebook as **compromised**. Do NOT commit them or reuse them.

1. **Hardcoded `GROQ_API_KEY`** in notebook cells (Colab prototype).
   - **Remediation:** Revoke and rotate in the [Groq Console](https://console.groq.com/keys). Pass the new key strictly via Render Secret / `.env`.
2. **Hardcoded `NGROK_AUTH_TOKEN`** in notebook cell.
   - **Remediation:** Revoke/reset in the ngrok dashboard. `pyngrok` has been completely removed from production code.
3. **Unauthenticated public endpoint** (`POST /query` exposed via ngrok with no auth or rate limits).
   - **Remediation:** Replaced with peppered HMAC-SHA256 hashed API keys (`X-API-Key`), dedicated admin key (`X-Admin-Key`), per-key RPM rate limiting, daily total request quotas, and daily LLM-miss quotas.

## 2. Controls Implemented in Production Backend (`semantic-cache-api`)

| Control | Implementation |
|---|---|
| Zero hardcoded secrets | All keys loaded via Pydantic `BaseSettings` from environment variables |
| API key storage | Peppered HMAC-SHA256 hashes only (`api_keys.key_hash`); plaintext returned once on creation |
| Timing-safe comparison | `hmac.compare_digest` for key & admin verification |
| Admin separation | `/admin/*` endpoints require `X-Admin-Key` (disabled with 503 if unconfigured) |
| Rate limiting & quotas | Sliding-window RPM limit + daily request quota + daily Cloud LLM call quota per key |
| Input & payload limits | Strict Pydantic validation + `MAX_PROMPT_CHARS` + `Content-Length` body size limit (`413`) |
| CORS restrictions | Explicit origin allowlist (`CORS_ORIGINS`), credentials disabled |
| Security headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy` |
| Log secret redaction | JSON formatter strips `gsk_*`, DB passwords, `Bearer` tokens, and `X-API-Key` values |
| Safe error handling | Upstream LLM errors return sanitized 429/502/504; unhandled exceptions return generic 500 |
| Container hardening | Runs as non-root user (`appuser`, UID 1000) |

## 3. Remaining Security / Free-Tier Considerations

- Rate limiter state is in-process (appropriate for Render Free single worker). On restart or cold start, minute/day counters reset.
- Before pushing to a public GitHub repository, **do NOT include `CloudProject/Untitled76.ipynb`** unless exposed credentials are scrubbed from a copy first.
