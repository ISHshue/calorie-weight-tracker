"""Linear Programming meal optimization endpoint."""

from fastapi import APIRouter, HTTPException

from app.schemas import MealPlanRequest, MealPlanResponse
from app.services.meal_planner import default_meal_planner_service

router = APIRouter(prefix="/api/v1", tags=["Meal Optimization (LP)"])


@router.post("/meal-plan", response_model=MealPlanResponse)
def generate_meal_plan(payload: MealPlanRequest):
    """Solve daily optimal meal plan via SciPy HiGHS Two-Stage Linear Programming."""
    try:
        return default_meal_planner_service.generate_plan(
            target_calories=payload.target_calories,
            diet_type=payload.diet_type,
            goal=payload.goal,
            min_protein_g=payload.min_protein_g,
            max_items=payload.max_items,
            exclude_foods=payload.exclude_foods,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
