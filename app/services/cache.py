"""Two-tier TTL cache (L1 in-memory LRU + L2 SQLite persistent cache) with telemetry."""

from collections import OrderedDict
from datetime import datetime, timedelta, timezone
import json
import threading
import time
from typing import Any

from sqlalchemy.orm import Session

from app.config import settings
from app.models import FoodCacheEntry


class TwoTierFoodCache:
    """Thread-safe L1 (RAM LRU + TTL) and L2 (SQLite) cache for food queries."""

    def __init__(
        self,
        ttl_seconds: int | None = None,
        max_memory_items: int | None = None,
    ) -> None:
        self.ttl_seconds = ttl_seconds or settings.CACHE_TTL_SECONDS
        self.max_memory_items = max_memory_items or settings.CACHE_MAX_MEMORY_ITEMS
        self._lock = threading.RLock()
        self._l1: OrderedDict[str, tuple[float, str, list[dict[str, Any]]]] = OrderedDict()
        self._stats = {
            "l1_hits": 0,
            "l2_hits": 0,
            "misses": 0,
            "evictions": 0,
        }

    @staticmethod
    def normalize_key(query: str) -> str:
        return " ".join(query.strip().lower().split())

    def get(
        self, db: Session, query: str
    ) -> tuple[list[dict[str, Any]] | None, str | None, str]:
        """Return (items, source, cache_status) where cache_status in {L1_HIT, L2_HIT, MISS}."""
        key = self.normalize_key(query)
        now = time.monotonic()

        # --- Tier 1: In-memory LRU + TTL ---
        with self._lock:
            entry = self._l1.get(key)
            if entry is not None:
                expires_at, source, items = entry
                if now < expires_at:
                    self._l1.move_to_end(key)
                    self._stats["l1_hits"] += 1
                    return items, source, "L1_HIT"
                # Expired in L1
                del self._l1[key]

        # --- Tier 2: SQLite persistent cache ---
        row = db.get(FoodCacheEntry, key)
        if row is not None:
            cached_at = row.cached_at
            if cached_at.tzinfo is None:
                cached_at = cached_at.replace(tzinfo=timezone.utc)
            cutoff = datetime.now(timezone.utc) - timedelta(seconds=self.ttl_seconds)
            if cached_at >= cutoff:
                items = json.loads(row.payload_json)
                source = row.source
                self._put_l1(key, items, source)
                with self._lock:
                    self._stats["l2_hits"] += 1
                return items, source, "L2_HIT"
            # Expired in L2: clean up stale row
            db.delete(row)
            db.commit()

        with self._lock:
            self._stats["misses"] += 1
        return None, None, "MISS"

    def set(
        self, db: Session, query: str, items: list[dict[str, Any]], source: str
    ) -> None:
        """Write through to both L1 memory and L2 SQLite."""
        key = self.normalize_key(query)
        self._put_l1(key, items, source)

        payload_json = json.dumps(items, ensure_ascii=False)
        existing = db.get(FoodCacheEntry, key)
        now_utc = datetime.now(timezone.utc)
        if existing is not None:
            existing.payload_json = payload_json
            existing.source = source
            existing.cached_at = now_utc
        else:
            db.add(
                FoodCacheEntry(
                    query_key=key,
                    payload_json=payload_json,
                    source=source,
                    cached_at=now_utc,
                )
            )
        db.commit()

    def _put_l1(self, key: str, items: list[dict[str, Any]], source: str) -> None:
        expires_at = time.monotonic() + self.ttl_seconds
        with self._lock:
            self._l1[key] = (expires_at, source, items)
            self._l1.move_to_end(key)
            while len(self._l1) > self.max_memory_items:
                self._l1.popitem(last=False)
                self._stats["evictions"] += 1

    def clear_l1(self) -> None:
        with self._lock:
            self._l1.clear()

    def reset_stats(self) -> None:
        with self._lock:
            self._l1.clear()
            for k in self._stats:
                self._stats[k] = 0

    def stats(self) -> dict[str, Any]:
        with self._lock:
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
                "l1_size": len(self._l1),
                "l1_capacity": self.max_memory_items,
                "ttl_seconds": self.ttl_seconds,
                "total_lookups": total,
                "hit_rate_pct": round(hit_rate * 100.0, 2),
            }


food_cache = TwoTierFoodCache()
