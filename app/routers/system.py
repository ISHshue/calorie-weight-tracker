"""System health and runtime telemetry endpoints (cache stats, DB counts)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.repositories.tracker_repos import (
    BodyLogRepository,
    FoodCacheRepository,
    FoodHistoryRepository,
    PredictionRepository,
)
from app.services.cache import food_cache
from app.services.meal_planner import default_food_catalog

router = APIRouter(prefix="/api/v1", tags=["System & Telemetry"])


@router.get("/health")
def health_check():
    return {
        "status": "ok",
        "service": settings.APP_TITLE,
        "version": settings.APP_VERSION,
        "usda_api_configured": bool(
            settings.USDA_API_KEY and settings.USDA_API_KEY != "YOUR_FDC_API_KEY"
        ),
        "catalog_size": len(default_food_catalog),
    }


@router.get("/metrics")
def get_metrics(db: Session = Depends(get_db)):
    """Return L1/L2 cache telemetry, request latency stats, and persisted table row counts."""
    from app.main import request_telemetry

    return {
        "cache": food_cache.stats(),
        "requests": request_telemetry.snapshot(),
        "database": {
            "body_logs_count": BodyLogRepository(db).count(),
            "predictions_count": PredictionRepository(db).count(),
            "food_history_count": FoodHistoryRepository(db).count(),
            "l2_cache_entries_count": FoodCacheRepository(db).count(),
        },
    }
