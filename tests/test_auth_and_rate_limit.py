"""Tests for API key auth, admin protection, key revocation, rate limits, and quotas."""

from app.api import routes


def test_missing_and_invalid_api_key_rejected(test_env):
    client = test_env["client"]

    r_missing = client.post("/query", json={"prompt": "hello"})
    assert r_missing.status_code == 401

    r_bad = client.post("/query", json={"prompt": "hello"}, headers={"X-API-Key": "sc_totally_fake_key_99999"})
    assert r_bad.status_code == 401


def test_admin_endpoints_protected(test_env):
    client = test_env["client"]

    assert client.get("/admin/stats").status_code == 403
    assert client.get("/admin/stats", headers={"X-Admin-Key": "wrong_key"}).status_code == 403
    assert client.get("/admin/stats", headers=test_env["admin_headers"]).status_code == 200


def test_create_use_and_revoke_api_key(test_env):
    client = test_env["client"]
    admin_h = test_env["admin_headers"]

    r_create = client.post("/admin/keys", json={"name": "demo-user"}, headers=admin_h)
    assert r_create.status_code == 201
    created = r_create.json()
    new_key = created["api_key"]
    key_id = created["id"]

    # New key works
    r_ok = client.post("/query", json={"prompt": "what is kubernetes?"}, headers={"X-API-Key": new_key})
    assert r_ok.status_code == 200

    # Revoke key
    r_rev = client.delete(f"/admin/keys/{key_id}", headers=admin_h)
    assert r_rev.status_code == 200

    # Revoked key is rejected
    r_blocked = client.post("/query", json={"prompt": "what is kubernetes?"}, headers={"X-API-Key": new_key})
    assert r_blocked.status_code == 401


def test_rate_limit_enforced(test_env):
    client = test_env["client"]
    headers = test_env["user_headers"]

    # Tight RPM for test
    routes.rate_limiter.rpm = 2
    routes.rate_limiter.reset()

    assert client.post("/query", json={"prompt": "q1"}, headers=headers).status_code == 200
    assert client.post("/query", json={"prompt": "q2"}, headers=headers).status_code == 200
    r3 = client.post("/query", json={"prompt": "q3"}, headers=headers)
    assert r3.status_code == 429
    assert "Retry-After" in r3.headers


def test_daily_llm_quota_blocks_misses_only(test_env):
    client = test_env["client"]
    headers = test_env["user_headers"]

    routes.rate_limiter.rpm = 100
    routes.rate_limiter.daily_llm_quota = 1
    routes.rate_limiter.reset()

    # First miss succeeds and populates cache
    r1 = client.post("/query", json={"prompt": "first cached question"}, headers=headers)
    assert r1.status_code == 200
    assert r1.json()["source"] == "cloud_llm"

    # Repeated question still served from cache even after LLM quota exhausted!
    r2 = client.post("/query", json={"prompt": "first cached question"}, headers=headers)
    assert r2.status_code == 200
    assert r2.json()["source"] == "exact_cache"

    # Brand new miss is blocked by daily LLM quota
    r3 = client.post("/query", json={"prompt": "brand new uncached question"}, headers=headers)
    assert r3.status_code == 429
