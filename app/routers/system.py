"""System health and runtime telemetry endpoints (cache stats, DB counts)."""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import BodyLog, FoodCacheEntry, FoodSearchRecord, PredictionRecord
from app.services.cache import food_cache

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
    }


@router.get("/metrics")
def get_metrics(db: Session = Depends(get_db)):
    """Return L1/L2 cache telemetry and persisted table row counts."""
    return {
        "cache": food_cache.stats(),
        "database": {
            "body_logs_count": db.query(BodyLog).count(),
            "predictions_count": db.query(PredictionRecord).count(),
            "food_history_count": db.query(FoodSearchRecord).count(),
            "l2_cache_entries_count": db.query(FoodCacheEntry).count(),
        },
    }
