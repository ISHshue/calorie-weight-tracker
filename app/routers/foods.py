"""Food nutrition lookup (cached USDA + local catalog) and persisted food history."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.tracker_repos import FoodHistoryRepository
from app.schemas import (
    FoodHistoryCreate,
    FoodHistoryOut,
    FoodSearchRequest,
    FoodSearchResponse,
)
from app.services.cache import food_cache
from app.services.nutrition import default_nutrition_service

router = APIRouter(prefix="/api/v1/foods", tags=["Food Nutrition & Cache"])


@router.post("/search", response_model=FoodSearchResponse)
def search_food(payload: FoodSearchRequest, db: Session = Depends(get_db)):
    """Search food calories/macros with L1 memory + L2 SQLite caching."""
    result = default_nutrition_service.search(db, payload.food_name)
    if not result["items"]:
        raise HTTPException(
            status_code=404,
            detail=f"No food nutrition records found for '{payload.food_name}'.",
        )
    return result


@router.post("/cache/clear-l1")
def clear_l1_cache():
    """Flush in-memory L1 LRU cache while keeping L2 SQLite entries intact."""
    food_cache.clear_l1()
    return {"status": "cleared", "cache": food_cache.stats()}


@router.get("/history", response_model=list[FoodHistoryOut])
def get_food_history(limit: int = 30, db: Session = Depends(get_db)):
    """List saved food selections."""
    return FoodHistoryRepository(db).list_recent(limit=limit)


@router.post("/history", response_model=FoodHistoryOut, status_code=201)
def add_food_history(payload: FoodHistoryCreate, db: Session = Depends(get_db)):
    """Save a selected food item into persisted search history."""
    return FoodHistoryRepository(db).create_entry(
        keyword=payload.keyword,
        food_name=payload.food_name,
        calories_kcal=payload.calories_kcal,
        unit=payload.unit,
        source=payload.source,
    )


@router.delete("/history/{record_id}", status_code=204)
def delete_food_history(record_id: int, db: Session = Depends(get_db)):
    """Delete a saved food history entry by ID."""
    if not FoodHistoryRepository(db).delete_by_id(record_id):
        raise HTTPException(status_code=404, detail="Food history record not found")
