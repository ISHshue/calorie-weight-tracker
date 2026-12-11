"""OOP Two-Tier TTL Cache composed of pluggable CacheBackend tiers (L1 RAM LRU + L2 SQLite)."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import threading
import time
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings
from app.repositories.tracker_repos import FoodCacheRepository


def _clone_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [dict(item) for item in items]


@dataclass(frozen=True)
class CacheLookupValue:
    """Immutable value returned from a cache tier."""

    items: list[dict[str, Any]]
    source: str
    remaining_ttl_seconds: float | None = None


class CacheBackend(ABC):
    """Abstract interface for a single cache storage tier."""

    @abstractmethod
    def get(self, key: str, *, db: Session | None = None) -> CacheLookupValue | None:
        """Retrieve a non-expired cached entry or return None on miss."""

    @abstractmethod
    def set(
        self,
        key: str,
        items: list[dict[str, Any]],
        source: str,
        *,
        db: Session | None = None,
        ttl_seconds: float | None = None,
    ) -> None:
        """Store an entry in this cache tier."""

    @abstractmethod
    def clear(self, *, db: Session | None = None) -> None:
        """Clear entries from this cache tier."""


class InMemoryLRUCache(CacheBackend):
    """Thread-safe L1 in-memory O(1) LRU + monotonic TTL cache backend."""

    def __init__(self, ttl_seconds: int, max_items: int) -> None:
        self._ttl_seconds = ttl_seconds
        self._max_items = max_items
        self._lock = threading.RLock()
        self._store: OrderedDict[str, tuple[float, CacheLookupValue]] = OrderedDict()
        self._evictions = 0

    @property
    def size(self) -> int:
        with self._lock:
            return len(self._store)

    @property
    def capacity(self) -> int:
        return self._max_items

    @property
    def evictions(self) -> int:
        with self._lock:
            return self._evictions

    def get(self, key: str, *, db: Session | None = None) -> CacheLookupValue | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now < expires_at:
                self._store.move_to_end(key)
                return CacheLookupValue(
                    items=_clone_items(value.items),
                    source=value.source,
                    remaining_ttl_seconds=max(0.0, expires_at - now),
                )
            del self._store[key]
            return None

    def set(
        self,
        key: str,
        items: list[dict[str, Any]],
        source: str,
        *,
        db: Session | None = None,
        ttl_seconds: float | None = None,
    ) -> None:
        effective_ttl = self._ttl_seconds if ttl_seconds is None else max(0.0, ttl_seconds)
        expires_at = time.monotonic() + effective_ttl
        value = CacheLookupValue(items=_clone_items(items), source=source)
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_items:
                self._store.popitem(last=False)
                self._evictions += 1

    def clear(self, *, db: Session | None = None) -> None:
        with self._lock:
            self._store.clear()

    def reset_evictions(self) -> None:
        with self._lock:
            self._evictions = 0


class SQLiteFoodCache(CacheBackend):
    """L2 persistent SQLite TTL cache backed by `FoodCacheRepository`."""

    def __init__(self, ttl_seconds: int) -> None:
        self._ttl_seconds = ttl_seconds

    def get(self, key: str, *, db: Session | None = None) -> CacheLookupValue | None:
        if db is None:
            return None
        repo = FoodCacheRepository(db)
        row = repo.get_by_id(key)
        if row is None:
            return None

        cached_at = row.cached_at
        if cached_at.tzinfo is None:
            cached_at = cached_at.replace(tzinfo=timezone.utc)
        elapsed_seconds = (datetime.now(timezone.utc) - cached_at).total_seconds()
        remaining_ttl = self._ttl_seconds - elapsed_seconds
        if remaining_ttl > 0:
            return CacheLookupValue(
                items=json.loads(row.payload_json),
                source=row.source,
                remaining_ttl_seconds=remaining_ttl,
            )

        repo.delete(row, commit=True)
        return None

    def set(
        self,
        key: str,
        items: list[dict[str, Any]],
        source: str,
        *,
        db: Session | None = None,
        ttl_seconds: float | None = None,
    ) -> None:
        if db is None:
            return
        repo = FoodCacheRepository(db)
        repo.upsert(
            query_key=key,
            payload_json=json.dumps(_clone_items(items), ensure_ascii=False),
            source=source,
            cached_at=datetime.now(timezone.utc),
        )

    def clear(self, *, db: Session | None = None) -> None:
        if db is None:
            return
        from app.models import FoodCacheEntry

        db.query(FoodCacheEntry).delete()
        db.commit()


class TwoTierFoodCache:
    """Composite L1 (RAM LRU + TTL) and L2 (SQLite) cache with write-back promotion & telemetry."""

    def __init__(
        self,
        ttl_seconds: int | None = None,
        max_memory_items: int | None = None,
        l1_backend: InMemoryLRUCache | None = None,
        l2_backend: CacheBackend | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds or settings.CACHE_TTL_SECONDS
        self.max_memory_items = max_memory_items or settings.CACHE_MAX_MEMORY_ITEMS
        self._l1 = l1_backend or InMemoryLRUCache(
            ttl_seconds=self.ttl_seconds,
            max_items=self.max_memory_items,
        )
        self._l2 = l2_backend or SQLiteFoodCache(ttl_seconds=self.ttl_seconds)
        self._stats_lock = threading.RLock()
        self._stats = {
            "l1_hits": 0,
            "l2_hits": 0,
            "misses": 0,
        }

    @staticmethod
    def normalize_key(query: str) -> str:
        return " ".join(query.strip().lower().split())

    def get(
        self, db: Session, query: str
    ) -> tuple[list[dict[str, Any]] | None, str | None, str]:
        """Return (items, source, cache_status) where cache_status in {L1_HIT, L2_HIT, MISS}."""
        key = self.normalize_key(query)

        # Tier 1: In-memory LRU + TTL
        l1_val = self._l1.get(key)
        if l1_val is not None:
            with self._stats_lock:
                self._stats["l1_hits"] += 1
            return _clone_items(l1_val.items), l1_val.source, "L1_HIT"

        # Tier 2: SQLite persistent cache with remaining-TTL-preserving L1 promotion
        l2_val = self._l2.get(key, db=db)
        if l2_val is not None:
            self._l1.set(
                key,
                l2_val.items,
                l2_val.source,
                ttl_seconds=l2_val.remaining_ttl_seconds,
            )
            with self._stats_lock:
                self._stats["l2_hits"] += 1
            return _clone_items(l2_val.items), l2_val.source, "L2_HIT"

        with self._stats_lock:
            self._stats["misses"] += 1
        return None, None, "MISS"

    def set(
        self, db: Session, query: str, items: list[dict[str, Any]], source: str
    ) -> None:
        """Write through to both L1 memory and L2 persistent cache."""
        key = self.normalize_key(query)
        safe_items = _clone_items(items)
        self._l1.set(key, safe_items, source)
        self._l2.set(key, safe_items, source, db=db)

    def clear_l1(self) -> None:
        self._l1.clear()

    def reset_stats(self) -> None:
        self._l1.clear()
        self._l1.reset_evictions()
        with self._stats_lock:
            for k in self._stats:
                self._stats[k] = 0

    def stats(self) -> dict[str, Any]:
        with self._stats_lock:
            total = (
                self._stats["l1_hits"]
                + self._stats["l2_hits"]
                + self._stats["misses"]
            )
            hit_rate = (
                (self._stats["l1_hits"] + self._stats["l2_hits"]) / total
                if total > 0
                else 0.0
            )
            return {
                **self._stats,
                "evictions": self._l1.evictions,
                "l1_size": self._l1.size,
                "l1_capacity": self.max_memory_items,
                "ttl_seconds": self.ttl_seconds,
                "total_lookups": total,
                "hit_rate_pct": round(hit_rate * 100.0, 2),
            }


food_cache = TwoTierFoodCache()
