"""Linear Programming meal optimization endpoint."""

from fastapi import APIRouter

from app.schemas import MealPlanRequest, MealPlanResponse
from app.services.meal_planner import optimize_meal_plan_lp

router = APIRouter(prefix="/api/v1", tags=["Meal Optimization (LP)"])


@router.post("/meal-plan", response_model=MealPlanResponse)
def generate_meal_plan(payload: MealPlanRequest):
    """Solve daily optimal meal plan via SciPy HiGHS Linear Programming."""
    return optimize_meal_plan_lp(
        target_calories=payload.target_calories,
        diet_type=payload.diet_type,
        goal=payload.goal,
        min_protein_g=payload.min_protein_g,
        max_items=payload.max_items,
    )
