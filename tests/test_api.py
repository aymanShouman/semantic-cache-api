"""Tests for public health endpoints and authenticated /query flow."""


def test_public_endpoints(test_env):
    client = test_env["client"]
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "docs" in r_root.json()

    r_health = client.get("/health")
    assert r_health.status_code == 200
    body = r_health.json()
    assert body["status"] == "ok"
    assert "database" not in body  # Pure liveness probe

    r_ready = client.get("/ready")
    assert r_ready.status_code == 200
    rbody = r_ready.json()
    assert rbody["status"] == "ready"
    assert rbody["database"] == "ok"
    assert rbody["embedding_loaded"] is True


def test_query_miss_then_exact_hit(test_env):
    client = test_env["client"]
    headers = test_env["user_headers"]
    llm = test_env["llm"]

    q = "What is the best way to learn Python programming?"
    r1 = client.post("/query", json={"prompt": q}, headers=headers)
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["source"] == "cloud_llm"
    assert llm.call_count == 1

    # Exact duplicate (even different case/whitespace) must hit cache
    r2 = client.post("/query", json={"prompt": "  what is the best way to learn python programming?  "}, headers=headers)
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["source"] == "exact_cache"
    assert d2["similarity_score"] == 1.0
    assert d2["answer"] == d1["answer"]
    assert llm.call_count == 1


def test_query_semantic_hit(test_env):
    client = test_env["client"]
    headers = test_env["user_headers"]
    llm = test_env["llm"]

    r1 = client.post(
        "/query",
        json={"prompt": "how can I improve my internet speed while using a vpn quickly"},
        headers=headers,
    )
    assert r1.status_code == 200
    assert r1.json()["source"] == "cloud_llm"
    assert llm.call_count == 1

    # Very similar phrasing with high token overlap
    r2 = client.post(
        "/query",
        json={"prompt": "how can I improve my internet speed while using a vpn"},
        headers=headers,
    )
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["source"] == "semantic_cache"
    assert d2["similarity_score"] >= 0.86
    assert llm.call_count == 1


def test_query_bypass_cache(test_env):
    client = test_env["client"]
    headers = test_env["user_headers"]
    llm = test_env["llm"]

    client.post("/query", json={"prompt": "explain docker containers"}, headers=headers)
    r2 = client.post(
        "/query",
        json={"prompt": "explain docker containers", "bypass_cache": True},
        headers=headers,
    )
    assert r2.status_code == 200
    assert r2.json()["source"] == "cloud_llm"
    assert llm.call_count == 2


def test_query_validation_empty_and_oversized(test_env):
    client = test_env["client"]
    headers = test_env["user_headers"]

    r_empty = client.post("/query", json={"prompt": "   "}, headers=headers)
    assert r_empty.status_code == 422

    r_big = client.post("/query", json={"prompt": "a" * 5000}, headers=headers)
    assert r_big.status_code == 422


def test_security_headers_present(test_env):
    r = test_env["client"].get("/health")
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("x-frame-options") == "DENY"
