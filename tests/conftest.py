"""Shared pytest fixtures using isolated SQLite DB, mock embeddings, and mock LLM."""

import os

import pytest
from fastapi.testclient import TestClient

os.environ["APP_ENV"] = "test"
os.environ["ADMIN_API_KEY"] = "test_admin_key_super_secret_123456"
os.environ["API_KEY_PEPPER"] = "test_pepper_secret_123456"
os.environ["EMBEDDING_PROVIDER"] = "mock"
os.environ["EMBEDDING_LOAD_ON_STARTUP"] = "false"
os.environ["LLM_PROVIDER"] = "mock"
os.environ["GROQ_MODEL"] = "mock-llm-v1"
os.environ["RATE_LIMIT_PER_MINUTE"] = "100"
os.environ["DAILY_REQUEST_QUOTA"] = "500"
os.environ["DAILY_LLM_CALL_QUOTA"] = "100"

from app.api import routes
from app.config import get_settings
from app.db.base import Base
from app.db.models import ApiKey
from app.db.session import configure_database, get_engine, get_session_factory
from app.embeddings.factory import set_embedding_provider
from app.embeddings.mock_provider import MockEmbeddingProvider
from app.llm.factory import set_llm_provider
from app.llm.mock_provider import MockLLMProvider
from app.main import create_app
from app.security.auth import hash_api_key

TEST_USER_KEY = "sc_test_valid_user_api_key_0001"
TEST_ADMIN_KEY = "test_admin_key_super_secret_123456"


@pytest.fixture()
def test_env(tmp_path):
    db_file = tmp_path / "test_cache.sqlite"
    db_url = f"sqlite:///{db_file}"
    get_settings.cache_clear()
    settings = get_settings()
    settings.database_url = db_url
    configure_database(db_url)
    Base.metadata.drop_all(bind=get_engine())
    Base.metadata.create_all(bind=get_engine())

    mock_emb = MockEmbeddingProvider(dim=384, model_version="mock-v1")
    mock_llm = MockLLMProvider(model="mock-llm-v1")
    set_embedding_provider(mock_emb)
    set_llm_provider(mock_llm)
    routes.configure_runtime(settings)
    routes.rate_limiter.reset()

    session_factory = get_session_factory()
    with session_factory() as db:
        db.add(
            ApiKey(
                name="pytest-user",
                key_prefix=TEST_USER_KEY[:10],
                key_hash=hash_api_key(TEST_USER_KEY, settings.api_key_pepper),
                is_active=True,
            )
        )
        db.commit()

    app = create_app()
    with TestClient(app) as client:
        yield {
            "client": client,
            "llm": mock_llm,
            "emb": mock_emb,
            "user_headers": {"X-API-Key": TEST_USER_KEY},
            "admin_headers": {"X-Admin-Key": TEST_ADMIN_KEY},
            "session_factory": session_factory,
            "settings": settings,
        }
