"""Food nutrition lookup (cached USDA + local catalog) and persisted food history."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import FoodSearchRecord
from app.schemas import (
    FoodHistoryCreate,
    FoodHistoryOut,
    FoodSearchRequest,
    FoodSearchResponse,
)
from app.services.nutrition import search_food_with_cache

router = APIRouter(prefix="/api/v1/foods", tags=["Food Nutrition & Cache"])


@router.post("/search", response_model=FoodSearchResponse)
def search_food(payload: FoodSearchRequest, db: Session = Depends(get_db)):
    """Search food calories/macros with L1 memory + L2 SQLite caching."""
    result = search_food_with_cache(db, payload.food_name)
    if not result["items"]:
        raise HTTPException(
            status_code=404,
            detail=f"No food nutrition records found for '{payload.food_name}'.",
        )
    return result


@router.get("/history", response_model=list[FoodHistoryOut])
def get_food_history(limit: int = 30, db: Session = Depends(get_db)):
    """List saved food selections."""
    safe_limit = max(1, min(limit, 100))
    return (
        db.query(FoodSearchRecord)
        .order_by(desc(FoodSearchRecord.id))
        .limit(safe_limit)
        .all()
    )


@router.post("/history", response_model=FoodHistoryOut, status_code=201)
def add_food_history(payload: FoodHistoryCreate, db: Session = Depends(get_db)):
    """Save a selected food item into persisted search history."""
    row = FoodSearchRecord(
        keyword=payload.keyword,
        food_name=payload.food_name,
        calories_kcal=payload.calories_kcal,
        unit=payload.unit,
        source=payload.source,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
