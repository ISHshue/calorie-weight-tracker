"""Unit tests for the SciPy HiGHS Linear Programming meal optimizer."""

import pytest

from app.services.meal_planner import load_food_catalog, optimize_meal_plan_lp


@pytest.mark.parametrize("diet_type", ["balanced", "vegetarian", "lacto_ovo_vegetarian", "meat"])
@pytest.mark.parametrize("goal", ["lose_fat", "maintain", "gain_weight"])
def test_lp_meal_plan_feasible_and_respects_diet_tags(diet_type, goal):
    res = optimize_meal_plan_lp(target_calories=2000.0, diet_type=diet_type, goal=goal)
    assert res["status"] == "optimal"
    assert len(res["items"]) >= 3
    assert res["totals"]["calorie_error_pct"] <= 5.0

    # Verify every returned item actually belongs to the requested diet_type
    catalog_by_name = {f["name"]: f for f in load_food_catalog()}
    for item in res["items"]:
        assert diet_type in catalog_by_name[item["name"]]["diet_tags"]


def test_lp_outperforms_or_matches_greedy_on_calorie_and_protein():
    res = optimize_meal_plan_lp(target_calories=2200.0, diet_type="balanced", goal="lose_fat")
    assert res["totals"]["calorie_error_pct"] <= 3.0
    assert res["totals"]["protein_met"] is True
    assert res["totals"]["mean_macro_error_pct"] < res["greedy_baseline"]["mean_macro_error_pct"]
    assert res["solve_time_ms"] < 500.0


def test_lp_energy_dense_item_regression_1500kcal_gain():
    """Low-calorie plans with small olive-oil servings must remain tight without silent calorie drop."""
    res = optimize_meal_plan_lp(target_calories=1500.0, diet_type="balanced", goal="gain_weight")
    assert res["totals"]["calorie_error_pct"] <= 1.0
    assert res["totals"]["mean_macro_error_pct"] <= 5.0


@pytest.mark.parametrize("diet_type", ["balanced", "vegetarian", "lacto_ovo_vegetarian", "meat"])
def test_lp_tight_max_items_preserves_food_group_diversity(diet_type):
    res = optimize_meal_plan_lp(target_calories=1600.0, diet_type=diet_type, goal="lose_fat", max_items=4)
    assert len(res["items"]) == 4
    categories = {item["category"] for item in res["items"]}
    assert categories == {"Vegetables", "Whole Grains", "Protein", "Fruits"}
    assert res["totals"]["calorie_error_pct"] <= 2.0


def test_lp_exclude_foods_and_meal_slots():
    res = optimize_meal_plan_lp(
        target_calories=2000.0,
        diet_type="balanced",
        goal="lose_fat",
        exclude_foods=["Chicken", "Almonds", "Tofu"],
    )
    assert res["status"] == "optimal"
    for item in res["items"]:
        lower_name = item["name"].lower()
        assert "chicken" not in lower_name
        assert "almond" not in lower_name
        assert "tofu" not in lower_name
        assert item["meal_slot"] in {"Breakfast", "Lunch", "Dinner", "Snack"}
        assert item["name_zh"]

    with pytest.raises(ValueError):
        optimize_meal_plan_lp(
            target_calories=2000.0,
            diet_type="balanced",
            exclude_foods=["Whole Grains", "Protein", "Dairy", "Vegetables", "Fruits", "Oils"],
        )
