"""Unit and integration tests validating the OOP domain, strategy, repository, and provider layers."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import pytest

from app.domain.entities import (
    FoodCatalogItem,
    HistoricalLogPoint,
    MacroNutrients,
    UserProfile,
)
from app.repositories.tracker_repos import (
    BodyLogRepository,
    FoodHistoryRepository,
    PredictionRepository,
)
from app.services.cache import InMemoryLRUCache, SQLiteFoodCache, TwoTierFoodCache
from app.services.meal_planner import (
    BaseMealOptimizer,
    FoodCatalog,
    GreedyMealOptimizer,
    MealPlanningService,
    TwoStageLPMealOptimizer,
)
from app.services.nutrition import (
    LocalCatalogNutritionProvider,
    NutritionProvider,
    NutritionSearchService,
)
from app.services.prediction import (
    CalibratedDynamicModel,
    DynamicMetabolicModel,
    ResidualBiasCalibrator,
    StaticLinearModel,
    WeightPredictionEngine,
    WeightPredictionModel,
)


def test_user_profile_encapsulation_and_invariants():
    profile = UserProfile(
        height_cm=175.0,
        weight_kg=75.0,
        age=24,
        gender="male",
        activity_level="moderate",
        goal="lose_fat",
    )
    assert profile.bmi == pytest.approx(75.0 / (1.75 ** 2))
    assert profile.bmi_category == "normal"
    assert profile.tdee == pytest.approx(profile.bmr * 1.55)
    assert profile.target_calories == pytest.approx(profile.tdee - 400.0)

    heavier = profile.with_weight(82.0)
    assert profile.weight_kg == 75.0  # immutable value object
    assert heavier.weight_kg == 82.0
    assert heavier.bmr > profile.bmr

    with pytest.raises(ValueError):
        UserProfile(height_cm=30.0, weight_kg=70.0, age=25)
    with pytest.raises(ValueError):
        UserProfile(height_cm=170.0, weight_kg=70.0, age=25, gender="other")
    with pytest.raises(ValueError):
        UserProfile(height_cm=170.0, weight_kg=70.0, age=25, activity_level="unknown")


def test_macro_nutrients_operator_overloading():
    chicken = MacroNutrients(protein_g=31.0, carbs_g=0.0, fat_g=3.6)
    rice = MacroNutrients(protein_g=2.7, carbs_g=25.6, fat_g=1.0)
    meal = (2.0 * chicken) + (rice * 1.5)

    assert meal.protein_g == pytest.approx(66.05)
    assert meal.carbs_g == pytest.approx(38.4)
    assert meal.fat_g == pytest.approx(8.7)
    assert meal.estimated_calories == pytest.approx(66.05 * 4 + 38.4 * 4 + 8.7 * 9)
    shares = meal.calorie_shares_pct
    assert sum(shares.values()) == pytest.approx(100.0, abs=0.2)


def test_polymorphic_weight_prediction_models():
    profile = UserProfile(height_cm=174.0, weight_kg=80.0, age=25, gender="male", activity_level="moderate")
    models: list[WeightPredictionModel] = [
        StaticLinearModel(),
        DynamicMetabolicModel(),
        CalibratedDynamicModel(bias_kcal=250.0),
    ]

    trajectories = {m.name: m.simulate(profile, daily_calories=1850.0, after_days=90) for m in models}
    assert trajectories["static_linear"].horizon_days == 90
    assert trajectories["dynamic_metabolic"].final_weight_kg > trajectories["static_linear"].final_weight_kg
    assert trajectories["calibrated_dynamic"].final_weight_kg > trajectories["dynamic_metabolic"].final_weight_kg
    assert trajectories["dynamic_metabolic"].weekly_rate_kg < 0.0


def test_food_catalog_bilingual_search_and_exclusions():
    catalog = FoodCatalog()
    assert len(catalog) >= 25
    assert catalog.items is catalog.items  # cached tuple (no repeated disk I/O)

    zh_hits = catalog.search("雞胸肉")
    assert zh_hits and zh_hits[0].name == "Chicken Breast (roasted)"

    alias_hits = catalog.search("地瓜")
    assert alias_hits and alias_hits[0].name == "Sweet Potato (baked)"

    filtered = catalog.filter_by_diet("balanced", exclude_foods=["salmon", "豆腐"])
    names = {item.name for item in filtered}
    assert "Atlantic Salmon (baked)" not in names
    assert "Firm Tofu" not in names


def test_meal_optimizer_polymorphism_and_exclusions():
    catalog = FoodCatalog()
    foods = catalog.filter_by_diet("balanced", exclude_foods=["Chicken Breast"])
    targets = BaseMealOptimizer.macro_targets(2000.0, "lose_fat")

    lp_opt = TwoStageLPMealOptimizer()
    greedy_opt = GreedyMealOptimizer()
    optimizers: list[BaseMealOptimizer] = [lp_opt, greedy_opt]
    results = {}
    for opt in optimizers:
        items, totals = opt.solve(foods, target_calories=2000.0, targets=targets, max_items=8)
        results[opt.solver_name] = (items, totals)
        assert all("Chicken" not in item["name"] for item in items)

    lp_items, lp_totals = results[lp_opt.solver_name]
    _, greedy_totals = results[greedy_opt.solver_name]
    assert lp_totals["mean_macro_error_pct"] < greedy_totals["mean_macro_error_pct"]
    assert all(item["meal_slot"] in {"Breakfast", "Lunch", "Dinner", "Snack"} for item in lp_items)

    service = MealPlanningService(catalog=catalog)
    plan = service.generate_plan(target_calories=2000.0, diet_type="balanced", goal="lose_fat")
    assert plan["macro_targets"]["protein_g"] == pytest.approx(150.0)


def test_cache_backend_composition(db_session):
    l1 = InMemoryLRUCache(ttl_seconds=60, max_items=2)
    l2 = SQLiteFoodCache(ttl_seconds=60)
    composite = TwoTierFoodCache(ttl_seconds=60, max_memory_items=2, l1_backend=l1, l2_backend=l2)

    payload = [{"description": "Oatmeal (cooked)", "calories_kcal": 71.0, "unit": "100g"}]
    composite.set(db_session, "oatmeal", payload, "local_usda_catalog")
    assert l1.size == 1

    items, _, st1 = composite.get(db_session, "oatmeal")
    assert st1 == "L1_HIT" and items == payload

    composite.clear_l1()
    assert l1.size == 0
    items2, _, st2 = composite.get(db_session, "oatmeal")
    assert st2 == "L2_HIT" and items2 == payload
    assert l1.size == 1  # promoted back to L1


def test_nutrition_provider_chain_fallback(db_session):
    class FailingPrimaryProvider(NutritionProvider):
        @property
        def source_name(self) -> str:
            return "mock_remote"

        def search(self, query_food: str) -> list[dict[str, Any]] | None:
            return None

    cache = TwoTierFoodCache(ttl_seconds=60, max_memory_items=8)
    service = NutritionSearchService(
        cache=cache,
        providers=[FailingPrimaryProvider(), LocalCatalogNutritionProvider()],
    )

    first = service.search(db_session, "鮭魚")
    assert first["cache_status"] == "MISS"
    assert first["source"] == "local_usda_catalog"
    assert first["items"][0]["description"] == "Atlantic Salmon (baked)"

    second = service.search(db_session, "鮭魚")
    assert second["cache_status"] == "L1_HIT"


def test_repositories_and_extended_endpoints(client, db_session):
    log_repo = BodyLogRepository(db_session)
    start = date(2026, 2, 1)
    for d in range(5):
        log_repo.upsert(
            log_date=start + timedelta(days=d),
            weight_kg=75.0 - d * 0.05,
            daily_calories=1900.0,
            note=f"Day {d}",
        )
    assert log_repo.count() == 5

    # Log analysis endpoint returns observed vs simulated points
    analysis_resp = client.get("/api/v1/logs/analysis?height_cm=172&age=22&gender=male&activity_level=moderate")
    assert analysis_resp.status_code == 200
    analysis = analysis_resp.json()
    assert analysis["calibration"]["applied"] is True
    assert len(analysis["points"]) == 5

    # Prediction + delete endpoint via PredictionRepository
    pred_resp = client.post(
        "/api/v1/predict",
        json={
            "height_cm": 172,
            "weight_kg": 75,
            "age": 22,
            "gender": "male",
            "activity_level": "moderate",
            "daily_calories": 1900,
            "after_days": 30,
        },
    )
    assert pred_resp.status_code == 200
    pred_id = PredictionRepository(db_session).list_recent(1)[0].id
    assert client.delete(f"/api/v1/predictions/{pred_id}").status_code == 204
    assert client.delete(f"/api/v1/predictions/{pred_id}").status_code == 404

    # Bilingual search + L1 flush -> L2_HIT + history delete
    s1 = client.post("/api/v1/foods/search", json={"food_name": "雞胸肉"})
    assert s1.status_code == 200 and s1.json()["cache_status"] == "MISS"
    assert client.post("/api/v1/foods/cache/clear-l1").status_code == 200
    s2 = client.post("/api/v1/foods/search", json={"food_name": "雞胸肉"})
    assert s2.status_code == 200 and s2.json()["cache_status"] == "L2_HIT"

    h_row = FoodHistoryRepository(db_session).create_entry(
        keyword="雞胸肉",
        food_name="Chicken Breast (roasted)",
        calories_kcal=165.0,
        source="local_usda_catalog",
    )
    assert client.delete(f"/api/v1/foods/history/{h_row.id}").status_code == 204

    # Meal plan exclusion endpoint
    mp_resp = client.post(
        "/api/v1/meal-plan",
        json={
            "target_calories": 2000,
            "diet_type": "balanced",
            "goal": "lose_fat",
            "exclude_foods": ["鮭魚", "Chicken"],
        },
    )
    assert mp_resp.status_code == 200
    mp_data = mp_resp.json()
    assert all("Salmon" not in i["name"] and "Chicken" not in i["name"] for i in mp_data["items"])
    assert mp_data["totals"]["calorie_error_pct"] <= 5.0
