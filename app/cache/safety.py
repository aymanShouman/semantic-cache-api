"""Cache safety guards to prevent false-positive semantic cache reuse.

Cosine similarity alone fails on:
- Negations ("is X safe?" vs "is X not safe?")
- Numbers/years/formulas ("2024" vs "2025", "23^24" vs "19^24")
- Location/proper-noun differences ("share market in India" vs "share market in Egypt")
- Question intent words ("who" vs "when" vs "why" vs "how much")
"""

import re
from dataclasses import dataclass

_NEGATION_WORDS = frozenset(
    {
        "not",
        "no",
        "never",
        "none",
        "neither",
        "nor",
        "without",
        "don't",
        "dont",
        "doesn't",
        "doesnt",
        "didn't",
        "didnt",
        "can't",
        "cant",
        "cannot",
        "won't",
        "wont",
        "isn't",
        "isnt",
        "aren't",
        "arent",
        "wasn't",
        "wasnt",
        "weren't",
        "werent",
        "shouldn't",
        "shouldnt",
        "wouldn't",
        "wouldnt",
        "couldn't",
        "couldnt",
        "لا",
        "ليس",
        "غير",
        "بدون",
        "لن",
        "لم",
        "مش",
    }
)

_INTENT_WORDS = frozenset(
    {
        "who",
        "when",
        "where",
        "why",
        "how",
        "what",
        "which",
        "compare",
        "vs",
        "versus",
        "difference",
    }
)

_TOKEN_RE = re.compile(r"[\w'\-]+", re.UNICODE)
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?")
# Extract capitalized words not at sentence start (simple entity heuristic)
_PROPER_NOUN_RE = re.compile(r"(?<=\s)[A-Z][a-z]{2,}")

# High-value country/region/entity terms that frequently appear lowercase in Quora queries
_GEO_ENTITIES = frozenset(
    {
        "india",
        "indian",
        "usa",
        "america",
        "american",
        "uk",
        "britain",
        "china",
        "chinese",
        "egypt",
        "egyptian",
        "canada",
        "australia",
        "germany",
        "france",
        "japan",
        "russia",
        "pakistan",
        "brazil",
        "europe",
        "asia",
        "africa",
    }
)


_CURRENCY_TOKENS = frozenset(
    {
        "usd",
        "eur",
        "gbp",
        "egp",
        "sar",
        "aed",
        "inr",
        "jpy",
        "cad",
        "aud",
        "dollar",
        "dollars",
        "euro",
        "euros",
        "pound",
        "pounds",
    }
)
_CURRENCY_SYMBOL_RE = re.compile(r"[$€£¥₹]")

_TIME_SENSITIVE_TERMS = frozenset(
    {
        "today",
        "tonight",
        "yesterday",
        "tomorrow",
        "currently",
        "latest",
        "breaking",
        "live",
    }
)
_TIME_SENSITIVE_PHRASES = (
    "right now",
    "current price",
    "stock price",
    "weather in",
    "exchange rate",
    "latest news",
    "this week",
    "this month",
)


@dataclass(frozen=True)
class SafetyCheckResult:
    safe: bool
    reason: str = "ok"


def is_time_sensitive_query(text: str) -> bool:
    low = text.strip().lower()
    if any(phrase in low for phrase in _TIME_SENSITIVE_PHRASES):
        return True
    tokens = _extract_tokens(text)
    return bool(tokens & _TIME_SENSITIVE_TERMS)


def _extract_currencies(text: str) -> set[str]:
    found = set(_CURRENCY_SYMBOL_RE.findall(text))
    found |= _extract_tokens(text) & _CURRENCY_TOKENS
    return found


def _extract_tokens(text: str) -> set[str]:
    return {t.lower() for t in _TOKEN_RE.findall(text)}


def _extract_numbers(text: str) -> set[str]:
    return set(_NUMBER_RE.findall(text))


def _extract_entities(text: str) -> set[str]:
    tokens = _extract_tokens(text)
    entities = {t for t in tokens if t in _GEO_ENTITIES}
    for match in _PROPER_NOUN_RE.findall(text):
        low = match.lower()
        if low not in _INTENT_WORDS and low not in _NEGATION_WORDS:
            entities.add(low)
    return entities


def check_semantic_match_safety(
    incoming_query: str,
    cached_query: str,
    similarity_score: float,
    high_confidence_threshold: float = 0.92,
) -> SafetyCheckResult:
    """Return whether reusing cached_query's answer for incoming_query is safe."""
    # 0. Time-sensitive queries should bypass semantic reuse to avoid stale facts
    if is_time_sensitive_query(incoming_query) or is_time_sensitive_query(cached_query):
        return SafetyCheckResult(False, "time_sensitive_query")

    in_norm = incoming_query.strip().lower()
    ca_norm = cached_query.strip().lower()
    if in_norm == ca_norm:
        return SafetyCheckResult(True, "exact_normalized")

    in_tokens = _extract_tokens(incoming_query)
    ca_tokens = _extract_tokens(cached_query)

    # 1. Negation polarity mismatch — always block even at high similarity
    in_neg = bool(in_tokens & _NEGATION_WORDS)
    ca_neg = bool(ca_tokens & _NEGATION_WORDS)
    if in_neg != ca_neg:
        return SafetyCheckResult(False, "negation_mismatch")

    # 2. Numeric / year / math value mismatch — always block
    in_nums = _extract_numbers(incoming_query)
    ca_nums = _extract_numbers(cached_query)
    if in_nums != ca_nums:
        return SafetyCheckResult(False, "number_mismatch")

    # 3. Currency mismatch — always block
    in_curr = _extract_currencies(incoming_query)
    ca_curr = _extract_currencies(cached_query)
    if in_curr != ca_curr:
        return SafetyCheckResult(False, "currency_mismatch")

    # 4. Geographic / proper-noun entity mismatch
    # e.g. "invest in share market in india" vs "invest in share market"
    in_entities = _extract_entities(incoming_query)
    ca_entities = _extract_entities(cached_query)
    if in_entities != ca_entities:
        return SafetyCheckResult(False, "entity_mismatch")

    # 5. Question intent mismatch (skip only if near-identical embedding >= high_confidence_threshold)
    if similarity_score < high_confidence_threshold:
        in_intent = in_tokens & _INTENT_WORDS
        ca_intent = ca_tokens & _INTENT_WORDS
        # Only flag if both clearly specify a different single primary wh-word
        if in_intent and ca_intent and in_intent.isdisjoint(ca_intent):
            return SafetyCheckResult(False, "intent_mismatch")

    return SafetyCheckResult(True, "ok")
