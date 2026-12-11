"""Domain value objects and entities encapsulating core nutrition & metabolic rules."""

from app.domain.entities import (
    ACTIVITY_MULTIPLIERS,
    ADAPTIVE_THERMOGENESIS_KCAL_PER_KG,
    GOAL_CALORIE_ADJUSTMENT,
    KCAL_PER_KG,
    CalibrationResult,
    FoodCatalogItem,
    HistoricalLogPoint,
    MacroNutrients,
    SimulationTrajectory,
    UserProfile,
)

__all__ = [
    "ACTIVITY_MULTIPLIERS",
    "ADAPTIVE_THERMOGENESIS_KCAL_PER_KG",
    "GOAL_CALORIE_ADJUSTMENT",
    "KCAL_PER_KG",
    "CalibrationResult",
    "FoodCatalogItem",
    "HistoricalLogPoint",
    "MacroNutrients",
    "SimulationTrajectory",
    "UserProfile",
]
