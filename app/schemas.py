"""Pydantic v2 schemas with strict input validation."""

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

GenderType = Literal["male", "female"]
ActivityLevelType = Literal["sedentary", "light", "moderate", "active", "very_active"]
DietType = Literal["balanced", "vegetarian", "lacto_ovo_vegetarian", "meat"]
GoalType = Literal["lose_fat", "maintain", "gain_weight"]


class PredictRequest(BaseModel):
    height_cm: float = Field(..., gt=50, le=260, description="Height in centimeters")
    weight_kg: float = Field(..., gt=20, le=350, description="Current weight in kilograms")
    age: int = Field(..., ge=10, le=120, description="Age in years")
    gender: GenderType = "male"
    activity_level: ActivityLevelType = "moderate"
    diet_type: DietType = "balanced"
    goal: GoalType = "lose_fat"
    daily_calories: float = Field(..., ge=500, le=10000, description="Planned daily intake (kcal)")
    after_days: int = Field(..., ge=1, le=365, description="Prediction horizon in days")
    use_calibration: bool = Field(
        default=True,
        description="Apply personalized residual calibration if historical body logs exist",
    )


class DailyPoint(BaseModel):
    day: int
    static_weight_kg: float
    dynamic_weight_kg: float
    calibrated_weight_kg: float | None = None
    dynamic_tdee_kcal: float


class CalibrationSummary(BaseModel):
    applied: bool
    num_logs: int
    num_intervals: int
    estimated_bias_kcal: float
    raw_mean_bias_kcal: float
    shrinkage_weight: float
    interpretation: str


class PredictResponse(BaseModel):
    bmi: float
    bmi_category: str
    bmr: float
    tdee: float
    target_calories: float
    calibrated_target_calories: float | None = None
    daily_energy_balance_kcal: float = 0.0
    static_predicted_weight: float
    dynamic_predicted_weight: float
    calibrated_predicted_weight: float | None
    weight_delta_dynamic: float
    weekly_rate_dynamic_kg: float = 0.0
    weekly_rate_kg: float = 0.0
    safety_warning: str | None = None
    suggestion: str
    food_group_servings: dict[str, float]
    calibration: CalibrationSummary
    trajectory: list[DailyPoint]


class PredictionRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    height_cm: float
    weight_kg: float
    age: int
    gender: str
    activity_level: str
    diet_type: str
    goal: str
    daily_calories: float
    after_days: int
    bmi: float
    bmr: float
    tdee: float
    static_predicted_weight: float
    dynamic_predicted_weight: float
    calibrated_predicted_weight: float | None
    estimated_bias_kcal: float
    created_at: datetime


class BodyLogCreate(BaseModel):
    log_date: date
    weight_kg: float = Field(..., gt=20, le=350)
    daily_calories: float = Field(..., ge=500, le=10000)
    note: str = Field(default="", max_length=200)


class BodyLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    log_date: date
    weight_kg: float
    daily_calories: float
    note: str
    created_at: datetime


class LogAnalysisPoint(BaseModel):
    log_date: date
    observed_weight_kg: float
    simulated_weight_kg: float
    daily_calories: float
    residual_kg: float


class LogAnalysisResponse(BaseModel):
    calibration: CalibrationSummary
    points: list[LogAnalysisPoint]


class DemoSeedRequest(BaseModel):
    height_cm: float = Field(default=172.0, gt=50, le=260)
    start_weight_kg: float = Field(default=75.0, gt=20, le=350)
    age: int = Field(default=22, ge=10, le=120)
    gender: GenderType = "male"
    activity_level: ActivityLevelType = "moderate"
    reported_daily_calories: float = Field(default=1900.0, ge=800, le=6000)
    hidden_bias_kcal: float = Field(
        default=280.0,
        ge=-800,
        le=800,
        description="Simulated true misreporting/metabolic offset (kcal/day)",
    )
    days: int = Field(default=14, ge=5, le=60)


class FoodSearchRequest(BaseModel):
    food_name: str = Field(..., min_length=1, max_length=120)


class FoodItem(BaseModel):
    description: str
    name_zh: str | None = None
    category: str | None = None
    calories_kcal: float
    protein_g: float | None = None
    carbs_g: float | None = None
    fat_g: float | None = None
    unit: str = "100g"


class FoodSearchResponse(BaseModel):
    query: str
    items: list[FoodItem]
    source: str
    cache_status: Literal["L1_HIT", "L2_HIT", "MISS"]
    latency_ms: float


class FoodHistoryCreate(BaseModel):
    keyword: str = Field(..., min_length=1, max_length=120)
    food_name: str = Field(..., min_length=1, max_length=255)
    calories_kcal: float = Field(..., ge=0)
    unit: str = Field(default="100g", max_length=32)
    source: str = Field(default="local", max_length=32)


class FoodHistoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    keyword: str
    food_name: str
    calories_kcal: float
    unit: str
    source: str
    created_at: datetime


class MealPlanRequest(BaseModel):
    target_calories: float = Field(..., ge=1000, le=4500)
    diet_type: DietType = "balanced"
    goal: GoalType = "lose_fat"
    min_protein_g: float | None = Field(default=None, ge=20, le=300)
    max_items: int = Field(default=8, ge=4, le=15)
    exclude_foods: list[str] = Field(default_factory=list, max_length=20)


class MealPlanItem(BaseModel):
    name: str
    name_zh: str | None = None
    category: str
    meal_slot: str = "Lunch"
    servings_100g: float
    grams: float
    calories_kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float


class MacroSummary(BaseModel):
    calories_kcal: float
    protein_g: float
    carbs_g: float
    fat_g: float
    calorie_error_pct: float
    protein_target_g: float
    carbs_target_g: float | None = None
    fat_target_g: float | None = None
    mean_macro_error_pct: float | None = None
    protein_met: bool


class MacroTargets(BaseModel):
    protein_g: float
    carbs_g: float
    fat_g: float


class MealPlanResponse(BaseModel):
    status: str
    solver: str
    solve_time_ms: float
    target_calories: float
    diet_type: str
    goal: str
    macro_targets: MacroTargets | None = None
    items: list[MealPlanItem]
    totals: MacroSummary
    greedy_baseline: MacroSummary
