"""Unit tests for L1/L2 two-tier TTL cache."""

import time

from app.services.cache import TwoTierFoodCache


def test_l1_hit_l2_promotion_and_ttl_expiry(db_session):
    cache = TwoTierFoodCache(ttl_seconds=60, max_memory_items=4)

    items, source, status = cache.get(db_session, "Chicken Breast")
    assert items is None
    assert status == "MISS"

    payload = [{"description": "Chicken Breast", "calories_kcal": 165.0, "unit": "100g"}]
    cache.set(db_session, "Chicken Breast", payload, "local_usda_catalog")

    # 1) Should hit L1 RAM (case-insensitive & whitespace-normalized)
    items, source, status = cache.get(db_session, "  chicken   breast ")
    assert status == "L1_HIT"
    assert source == "local_usda_catalog"
    assert items == payload

    # 2) Clear L1 RAM -> should hit L2 SQLite and promote back to L1
    cache.clear_l1()
    items, source, status = cache.get(db_session, "chicken breast")
    assert status == "L2_HIT"
    assert items == payload

    # 3) Next read hits L1 again
    _, _, status = cache.get(db_session, "chicken breast")
    assert status == "L1_HIT"

    stats = cache.stats()
    assert stats["l1_hits"] == 2
    assert stats["l2_hits"] == 1
    assert stats["misses"] == 1
    assert stats["hit_rate_pct"] == 75.0


def test_l1_lru_eviction(db_session):
    cache = TwoTierFoodCache(ttl_seconds=60, max_memory_items=2)
    cache.set(db_session, "a", [{"description": "A", "calories_kcal": 10}], "local")
    cache.set(db_session, "b", [{"description": "B", "calories_kcal": 20}], "local")
    # Touch "a" so "b" becomes least recently used
    _, _, st = cache.get(db_session, "a")
    assert st == "L1_HIT"
    # Insert "c" -> evicts "b" from L1 (still in L2!)
    cache.set(db_session, "c", [{"description": "C", "calories_kcal": 30}], "local")
    assert cache.stats()["evictions"] == 1
    _, _, st_b = cache.get(db_session, "b")
    assert st_b == "L2_HIT"


def test_ttl_expiration(db_session):
    cache = TwoTierFoodCache(ttl_seconds=1, max_memory_items=8)
    cache.set(db_session, "apple", [{"description": "Apple", "calories_kcal": 52}], "local")
    time.sleep(1.1)
    items, _, status = cache.get(db_session, "apple")
    assert items is None
    assert status == "MISS"


def test_l2_promotion_preserves_remaining_ttl(db_session):
    """Promoting an entry from L2 to L1 must inherit remaining TTL rather than resetting a full TTL."""
    cache = TwoTierFoodCache(ttl_seconds=1, max_memory_items=8)
    cache.set(db_session, "salmon", [{"description": "Salmon", "calories_kcal": 206}], "local")
    time.sleep(0.6)
    cache.clear_l1()

    items, _, status = cache.get(db_session, "salmon")
    assert status == "L2_HIT"
    assert items is not None

    # After another 0.55s (total > 1.15s since original write), L1 must expire rather than living another full 1s
    time.sleep(0.55)
    expired_items, _, expired_status = cache.get(db_session, "salmon")
    assert expired_items is None
    assert expired_status == "MISS"


def test_l1_returns_defensive_copies(db_session):
    cache = TwoTierFoodCache(ttl_seconds=60, max_memory_items=8)
    cache.set(db_session, "tofu", [{"description": "Firm Tofu", "calories_kcal": 144}], "local")
    items1, _, st1 = cache.get(db_session, "tofu")
    assert st1 == "L1_HIT"
    items1[0]["calories_kcal"] = 99999

    items2, _, st2 = cache.get(db_session, "tofu")
    assert st2 == "L1_HIT"
    assert items2[0]["calories_kcal"] == 144
