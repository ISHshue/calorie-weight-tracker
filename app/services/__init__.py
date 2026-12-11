"""Domain services package exporting OOP engines, optimizers, cache tiers, and providers."""

from app.services.cache import (
    CacheBackend,
    CacheLookupValue,
    InMemoryLRUCache,
    SQLiteFoodCache,
    TwoTierFoodCache,
    food_cache,
)
from app.services.meal_planner import (
    BaseMealOptimizer,
    FoodCatalog,
    GreedyMealOptimizer,
    MealPlanningService,
    TwoStageLPMealOptimizer,
    default_food_catalog,
    default_meal_planner_service,
)
from app.services.nutrition import (
    LocalCatalogNutritionProvider,
    NutritionProvider,
    NutritionSearchService,
    UsdaApiNutritionProvider,
    default_nutrition_service,
)
from app.services.prediction import (
    CalibratedDynamicModel,
    DemoLogGenerator,
    DynamicMetabolicModel,
    ResidualBiasCalibrator,
    StaticLinearModel,
    WeightPredictionEngine,
    WeightPredictionModel,
    default_calibrator,
    default_demo_generator,
    default_prediction_engine,
)

__all__ = [
    "BaseMealOptimizer",
    "CacheBackend",
    "CacheLookupValue",
    "CalibratedDynamicModel",
    "DemoLogGenerator",
    "DynamicMetabolicModel",
    "FoodCatalog",
    "GreedyMealOptimizer",
    "InMemoryLRUCache",
    "LocalCatalogNutritionProvider",
    "MealPlanningService",
    "NutritionProvider",
    "NutritionSearchService",
    "ResidualBiasCalibrator",
    "SQLiteFoodCache",
    "StaticLinearModel",
    "TwoStageLPMealOptimizer",
    "TwoTierFoodCache",
    "UsdaApiNutritionProvider",
    "WeightPredictionEngine",
    "WeightPredictionModel",
    "default_calibrator",
    "default_demo_generator",
    "default_food_catalog",
    "default_meal_planner_service",
    "default_nutrition_service",
    "default_prediction_engine",
    "food_cache",
]
