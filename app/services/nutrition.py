"""OOP nutrition search service using Chain of Responsibility providers and two-tier caching."""

from __future__ import annotations

from abc import ABC, abstractmethod
import time
from typing import Any, Sequence

import requests
from sqlalchemy.orm import Session

from app.config import settings
from app.services.cache import TwoTierFoodCache, food_cache
from app.services.meal_planner import FoodCatalog, default_food_catalog


class NutritionProvider(ABC):
    """Abstract Strategy / Provider interface for nutrition database sources."""

    @property
    @abstractmethod
    def source_name(self) -> str:
        """Identifier recorded in search responses and cache entries."""

    @abstractmethod
    def search(self, query_food: str) -> list[dict[str, Any]] | None:
        """Return matching nutrition items or None/empty if unavailable."""


class UsdaApiNutritionProvider(NutritionProvider):
    """Live USDA FoodData Central REST API provider."""

    def __init__(
        self,
        api_key: str | None = None,
        api_url: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        self._api_key = api_key
        self._api_url = api_url or settings.USDA_API_URL
        self._timeout_seconds = timeout_seconds or settings.USDA_TIMEOUT_SECONDS

    @property
    def source_name(self) -> str:
        return "usda_api"

    @staticmethod
    def _extract_nutrient(nutrients: list[dict[str, Any]], nutrient_id: int) -> float | None:
        for nutrient in nutrients:
            if nutrient.get("nutrientId") == nutrient_id:
                val = nutrient.get("value")
                return round(float(val), 2) if val is not None else None
        return None

    def search(self, query_food: str) -> list[dict[str, Any]] | None:
        api_key = self._api_key if self._api_key is not None else settings.USDA_API_KEY
        if not api_key or api_key == "YOUR_FDC_API_KEY":
            return None

        params = {
            "api_key": api_key,
            "query": query_food,
            "pageSize": 10,
            "dataType": ["Survey (FNDDS)", "SR Legacy", "Foundation"],
        }
        try:
            resp = requests.get(
                self._api_url,
                params=params,
                timeout=self._timeout_seconds,
            )
            resp.raise_for_status()
            data = resp.json()
        except requests.RequestException:
            return None

        items: list[dict[str, Any]] = []
        for food in data.get("foods", []):
            nutrients = food.get("foodNutrients", [])
            calories = self._extract_nutrient(nutrients, 1008)  # Energy (kcal)
            if calories is None:
                continue
            items.append(
                {
                    "description": food.get("description", ""),
                    "calories_kcal": calories,
                    "protein_g": self._extract_nutrient(nutrients, 1003),
                    "carbs_g": self._extract_nutrient(nutrients, 1005),
                    "fat_g": self._extract_nutrient(nutrients, 1004),
                    "unit": "100g",
                }
            )
        return items


class LocalCatalogNutritionProvider(NutritionProvider):
    """Curated local USDA catalog provider backed by the cached `FoodCatalog`."""

    def __init__(self, catalog: FoodCatalog | None = None, limit: int = 10) -> None:
        self._catalog = catalog or default_food_catalog
        self._limit = limit

    @property
    def source_name(self) -> str:
        return "local_usda_catalog"

    def search(self, query_food: str) -> list[dict[str, Any]]:
        return [item.to_search_result() for item in self._catalog.search(query_food, limit=self._limit)]


class NutritionSearchService:
    """Orchestrates two-tier cache lookup followed by an ordered fallback chain of providers."""

    def __init__(
        self,
        cache: TwoTierFoodCache | None = None,
        providers: Sequence[NutritionProvider] | None = None,
    ) -> None:
        self._cache = cache or food_cache
        self._providers: tuple[NutritionProvider, ...] = tuple(
            providers
            if providers is not None
            else (
                UsdaApiNutritionProvider(),
                LocalCatalogNutritionProvider(),
            )
        )

    def search(self, db: Session, query_food: str) -> dict[str, Any]:
        """Search food nutrition via L1/L2 cache -> provider chain (USDA API -> local catalog)."""
        t0 = time.perf_counter()
        clean_query = query_food.strip()

        cached_items, cached_source, cache_status = self._cache.get(db, clean_query)
        if cached_items is not None and cached_source is not None:
            return {
                "query": clean_query,
                "items": cached_items,
                "source": cached_source,
                "cache_status": cache_status,
                "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            }

        source = self._providers[-1].source_name if self._providers else "unknown"
        items: list[dict[str, Any]] = []
        for provider in self._providers:
            result = provider.search(clean_query)
            if result:
                items = result
                source = provider.source_name
                break

        if items:
            self._cache.set(db, clean_query, items, source)

        return {
            "query": clean_query,
            "items": items,
            "source": source,
            "cache_status": "MISS",
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }


default_nutrition_service = NutritionSearchService()


def search_food_with_cache(db: Session, query_food: str) -> dict[str, Any]:
    """Backwards-compatible wrapper delegating to `NutritionSearchService`."""
    return default_nutrition_service.search(db, query_food)
