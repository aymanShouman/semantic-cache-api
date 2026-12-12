"""Tests for LLM provider error handling and secret redaction."""

from app.llm.factory import set_llm_provider
from app.llm.mock_provider import MockLLMProvider
from app.security.logging import redact_secrets


def test_llm_error_returns_safe_502(test_env):
    set_llm_provider(MockLLMProvider(model="mock-llm-v1", should_fail=True))
    r = test_env["client"].post(
        "/query",
        json={"prompt": "trigger upstream error"},
        headers=test_env["user_headers"],
    )
    assert r.status_code == 502
    assert "Simulated upstream LLM failure" in r.json()["detail"]

    stats = test_env["client"].get("/admin/stats", headers=test_env["admin_headers"]).json()
    assert stats["errors"] == 1


def test_secret_redaction():
    raw = (
        "Failed with key gsk_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890 and "
        "db postgresql+psycopg://admin:supersecret@host.neon.tech/db "
        "and header Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
    )
    cleaned = redact_secrets(raw)
    assert "gsk_" not in cleaned
    assert "supersecret" not in cleaned
    assert "eyJhbGci" not in cleaned
    assert cleaned.count("[REDACTED]") >= 3
