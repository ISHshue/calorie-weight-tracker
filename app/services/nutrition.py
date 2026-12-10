"""USDA FoodData Central search service with two-tier caching and local fallback."""

from __future__ import annotations

import time
from typing import Any

import requests
from sqlalchemy.orm import Session

from app.config import settings
from app.services.cache import food_cache
from app.services.meal_planner import load_food_catalog


def _extract_nutrient(nutrients: list[dict[str, Any]], nutrient_id: int) -> float | None:
    for nutrient in nutrients:
        if nutrient.get("nutrientId") == nutrient_id:
            val = nutrient.get("value")
            return round(float(val), 2) if val is not None else None
    return None


def _search_local_catalog(query_food: str) -> list[dict[str, Any]]:
    q = query_food.strip().lower()
    catalog = load_food_catalog()
    matches = []
    for item in catalog:
        haystack = f"{item['name']} {item['category']}".lower()
        if q in haystack:
            matches.append(
                {
                    "description": item["name"],
                    "calories_kcal": round(float(item["calories_kcal"]), 2),
                    "protein_g": round(float(item["protein_g"]), 2),
                    "carbs_g": round(float(item["carbs_g"]), 2),
                    "fat_g": round(float(item["fat_g"]), 2),
                    "unit": "100g",
                }
            )
    return matches[:10]


def _query_usda_api(query_food: str) -> list[dict[str, Any]] | None:
    api_key = settings.USDA_API_KEY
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
            settings.USDA_API_URL,
            params=params,
            timeout=settings.USDA_TIMEOUT_SECONDS,
        )
        resp.raise_for_status()
        data = resp.json()
    except requests.RequestException:
        return None

    items: list[dict[str, Any]] = []
    for food in data.get("foods", []):
        nutrients = food.get("foodNutrients", [])
        calories = _extract_nutrient(nutrients, 1008)  # Energy (kcal)
        if calories is None:
            continue
        items.append(
            {
                "description": food.get("description", ""),
                "calories_kcal": calories,
                "protein_g": _extract_nutrient(nutrients, 1003),
                "carbs_g": _extract_nutrient(nutrients, 1005),
                "fat_g": _extract_nutrient(nutrients, 1004),
                "unit": "100g",
            }
        )
    return items


def search_food_with_cache(db: Session, query_food: str) -> dict[str, Any]:
    """Search food nutrition via L1/L2 cache -> USDA API -> local USDA fallback."""
    t0 = time.perf_counter()
    clean_query = query_food.strip()

    cached_items, cached_source, cache_status = food_cache.get(db, clean_query)
    if cached_items is not None and cached_source is not None:
        return {
            "query": clean_query,
            "items": cached_items,
            "source": cached_source,
            "cache_status": cache_status,
            "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
        }

    # Cache MISS: try live USDA API first, then fallback to curated local USDA dataset
    usda_items = _query_usda_api(clean_query)
    if usda_items:
        source = "usda_api"
        items = usda_items
    else:
        source = "local_usda_catalog"
        items = _search_local_catalog(clean_query)

    if items:
        food_cache.set(db, clean_query, items, source)

    return {
        "query": clean_query,
        "items": items,
        "source": source,
        "cache_status": "MISS",
        "latency_ms": round((time.perf_counter() - t0) * 1000.0, 2),
    }
