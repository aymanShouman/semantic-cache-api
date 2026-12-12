"""Tests for cache safety guards including adversarial false-positive scenarios."""

from app.cache.safety import check_semantic_match_safety


def test_negation_mismatch_blocked():
    res = check_semantic_match_safety(
        "Is fasting not healthy for beginners?",
        "Is fasting healthy for beginners?",
        similarity_score=0.95,
    )
    assert not res.safe
    assert res.reason == "negation_mismatch"


def test_number_mismatch_blocked():
    res = check_semantic_match_safety(
        "Find the remainder when 25^24 is divided by 24?",
        "Find the remainder when 23^24 is divided by 24?",
        similarity_score=0.97,
    )
    assert not res.safe
    assert res.reason == "number_mismatch"


def test_entity_mismatch_india_case_from_original_notebook():
    res = check_semantic_match_safety(
        "What is the step by step guide to invest in share market?",
        "What is the step by step guide to invest in share market in india?",
        similarity_score=0.9123,
    )
    assert not res.safe
    assert res.reason == "entity_mismatch"


def test_intent_mismatch_blocked():
    res = check_semantic_match_safety(
        "When was the Eiffel Tower built?",
        "Who built the Eiffel Tower?",
        similarity_score=0.88,
    )
    assert not res.safe
    assert res.reason == "intent_mismatch"


def test_different_countries_blocked():
    res = check_semantic_match_safety(
        "What is the visa policy for Egypt?",
        "What is the visa policy for Canada?",
        similarity_score=0.93,
    )
    assert not res.safe
    assert res.reason == "entity_mismatch"


def test_different_people_blocked():
    res = check_semantic_match_safety(
        "What books did Newton write?",
        "What books did Einstein write?",
        similarity_score=0.92,
    )
    assert not res.safe
    assert res.reason == "entity_mismatch"


def test_currency_mismatch_blocked():
    res = check_semantic_match_safety(
        "How much is 100 USD in local taxes?",
        "How much is 100 EUR in local taxes?",
        similarity_score=0.94,
    )
    assert not res.safe
    assert res.reason == "currency_mismatch"


def test_currency_symbol_mismatch_blocked():
    res = check_semantic_match_safety(
        "Is a $500 laptop worth buying?",
        "Is a €500 laptop worth buying?",
        similarity_score=0.96,
    )
    assert not res.safe
    assert res.reason == "currency_mismatch"


def test_date_mismatch_blocked():
    res = check_semantic_match_safety(
        "What are the best smartphones in 2025?",
        "What are the best smartphones in 2024?",
        similarity_score=0.97,
    )
    assert not res.safe
    assert res.reason == "number_mismatch"


def test_time_sensitive_query_bypassed():
    res = check_semantic_match_safety(
        "What is the current price of Bitcoin today?",
        "What is the current price of Bitcoin today?",
        similarity_score=1.0,
    )
    assert not res.safe
    assert res.reason == "time_sensitive_query"


def test_safe_paraphrase_allowed():
    res = check_semantic_match_safety(
        "How can I become a good geologist?",
        "How should I become a great geologist?",
        similarity_score=0.90,
    )
    assert res.safe
    assert res.reason == "ok"
