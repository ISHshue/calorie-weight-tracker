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
    assert res["solve_time_ms"] < 500.0
