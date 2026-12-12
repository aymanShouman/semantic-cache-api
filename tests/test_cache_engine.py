"""Tests for persistent cache engine: TTL, eviction, invalidation, namespaces, model versions."""

from datetime import datetime, timedelta, timezone

from app.cache.engine import SemanticCacheEngine
from app.db.models import CacheEntry


def test_ttl_expiration_and_purge(test_env):
    engine = SemanticCacheEngine(similarity_threshold=0.86, ttl_seconds=1)
    emb = test_env["emb"]
    sf = test_env["session_factory"]

    vec = emb.embed("test ttl query")
    with sf() as db:
        entry = engine.store(db, "test ttl query", "ans", vec, "m1", "v1")
        assert entry is not None

        # Force expire entry in the past
        entry.expires_at = datetime.now(timezone.utc) - timedelta(seconds=10)
        db.commit()

        lookup = engine.lookup(db, "test ttl query", vec, "m1", "v1")
        assert not lookup.hit

        purged = engine.purge_expired(db)
        assert purged == 1


def test_lru_eviction_enforces_max_entries(test_env):
    engine = SemanticCacheEngine(similarity_threshold=0.86, max_entries=2)
    emb = test_env["emb"]
    sf = test_env["session_factory"]

    with sf() as db:
        engine.store(db, "alpha one", "a1", emb.embed("alpha one"), "m1", "v1")
        engine.store(db, "beta two", "b2", emb.embed("beta two"), "m1", "v1")
        # Access alpha one so beta two becomes LRU
        engine.lookup(db, "alpha one", emb.embed("alpha one"), "m1", "v1")
        engine.store(db, "gamma three", "g3", emb.embed("gamma three"), "m1", "v1")

        remaining = db.query(CacheEntry).all()
        assert len(remaining) == 2
        texts = {r.query_text for r in remaining}
        assert "alpha one" in texts
        assert "gamma three" in texts


def test_namespace_and_model_version_isolation(test_env):
    engine = SemanticCacheEngine(similarity_threshold=0.86)
    emb = test_env["emb"]
    sf = test_env["session_factory"]

    vec = emb.embed("shared question")
    with sf() as db:
        engine.store(db, "shared question", "ans-v1", vec, "model-a", "emb-v1", namespace="ns1")

        assert not engine.lookup(db, "shared question", vec, "model-b", "emb-v1", namespace="ns1").hit
        assert not engine.lookup(db, "shared question", vec, "model-a", "emb-v2", namespace="ns1").hit
        assert not engine.lookup(db, "shared question", vec, "model-a", "emb-v1", namespace="ns2").hit
        assert engine.lookup(db, "shared question", vec, "model-a", "emb-v1", namespace="ns1").hit


def test_invalidation_and_duplicate_prevention(test_env):
    engine = SemanticCacheEngine(similarity_threshold=0.86)
    emb = test_env["emb"]
    sf = test_env["session_factory"]

    vec = emb.embed("duplicate query")
    with sf() as db:
        e1 = engine.store(db, "duplicate query", "first", vec, "m1", "v1")
        e2 = engine.store(db, "DUPLICATE query", "updated", vec, "m1", "v1")
        assert e1 is not None and e2 is not None
        assert db.query(CacheEntry).count() == 1
        assert engine.lookup(db, "duplicate query", vec, "m1", "v1").entry.response_text == "updated"

        assert engine.invalidate_entry(db, e1.id)
        assert not engine.lookup(db, "duplicate query", vec, "m1", "v1").hit
