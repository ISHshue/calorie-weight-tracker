"""Linear Programming (LP) meal optimizer using SciPy HiGHS + Greedy baseline.

Formulation (Diet Optimization Problem with L1 Goal Programming):
    Decision variables:
        x_i >= 0         : servings (in 100g units) of food i, bounded by [0, max_servings_i]
        s_k^+, s_k^- >= 0: nonnegative deviation (slack/surplus) variables for
                           total calories, protein, carbohydrates, and fat

    Objective:
        Minimize weighted L1 deviation from target calories & macro goals, plus a tiny
        quadratic-proxy / diversity regularization on serving sizes:
            min  w_cal*(s_cal^+ + s_cal^-)
               + w_pro*(2.0*s_pro^- + 0.4*s_pro^+)   # penalize protein shortfall more strongly
               + w_carb*(s_carb^+ + s_carb^-)
               + w_fat*(s_fat^+ + s_fat^-)
               + eps * sum(x_i)

    Constraints:
        - Dietary filter (balanced / vegetarian / lacto_ovo_vegetarian / meat)
        - Per-food serving upper bounds for realistic meal diversity
        - Category minimum servings (Vegetables >= 2.0, Whole Grains >= 1.5, Protein >= 1.2, Fruits >= 0.8)
        - Exact L1 balance equalities for calories, protein, carbs, and fat
"""

from __future__ import annotations

import json
from pathlib import Path
import time
from typing import Any

import numpy as np
from scipy.optimize import linprog

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "usda_foods.json"

# Macro calorie shares by goal: (protein_share, carb_share, fat_share)
GOAL_MACRO_SHARES: dict[str, tuple[float, float, float]] = {
    "lose_fat": (0.30, 0.40, 0.30),
    "maintain": (0.25, 0.50, 0.25),
    "gain_weight": (0.27, 0.50, 0.23),
}


def load_food_catalog() -> list[dict[str, Any]]:
    with DATA_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def filter_foods_by_diet(foods: list[dict[str, Any]], diet_type: str) -> list[dict[str, Any]]:
    filtered = [food for food in foods if diet_type in food.get("diet_tags", [])]
    return filtered if filtered else foods


def _macro_targets(
    target_calories: float, goal: str, min_protein_g: float | None = None
) -> tuple[float, float, float]:
    p_share, c_share, f_share = GOAL_MACRO_SHARES.get(goal, (0.25, 0.50, 0.25))
    protein_g = max(min_protein_g or 0.0, (target_calories * p_share) / 4.0)
    carbs_g = (target_calories * c_share) / 4.0
    fat_g = (target_calories * f_share) / 9.0
    return protein_g, carbs_g, fat_g


def _summarize_plan(
    foods: list[dict[str, Any]],
    servings: np.ndarray,
    target_calories: float,
    protein_target_g: float,
) -> dict[str, Any]:
    total_cal = float(sum(f["calories_kcal"] * x for f, x in zip(foods, servings)))
    total_pro = float(sum(f["protein_g"] * x for f, x in zip(foods, servings)))
    total_carb = float(sum(f["carbs_g"] * x for f, x in zip(foods, servings)))
    total_fat = float(sum(f["fat_g"] * x for f, x in zip(foods, servings)))
    err_pct = abs(total_cal - target_calories) / max(1.0, target_calories) * 100.0
    return {
        "calories_kcal": round(total_cal, 1),
        "protein_g": round(total_pro, 1),
        "carbs_g": round(total_carb, 1),
        "fat_g": round(total_fat, 1),
        "calorie_error_pct": round(err_pct, 2),
        "protein_target_g": round(protein_target_g, 1),
        "protein_met": total_pro >= protein_target_g * 0.95,
    }


def plan_meals_greedy(
    target_calories: float,
    diet_type: str = "balanced",
    goal: str = "lose_fat",
    min_protein_g: float | None = None,
) -> dict[str, Any]:
    """Simple greedy heuristic baseline for benchmark comparison against LP.

    Sorts foods by protein-per-calorie density and greedily fills servings up to
    the calorie target without global macro optimization.
    """
    catalog = filter_foods_by_diet(load_food_catalog(), diet_type)
    protein_target_g, _, _ = _macro_targets(target_calories, goal, min_protein_g)

    # Sort descending by protein per 100 kcal
    ranked = sorted(
        catalog,
        key=lambda f: f["protein_g"] / max(1.0, f["calories_kcal"]),
        reverse=True,
    )

    servings = np.zeros(len(ranked), dtype=float)
    remaining_cal = target_calories
    for i, food in enumerate(ranked):
        if remaining_cal <= 40.0:
            break
        max_s = min(food["max_servings"], remaining_cal / max(1.0, food["calories_kcal"]))
        take = round(max_s, 2)
        if take >= 0.25:
            servings[i] = take
            remaining_cal -= take * food["calories_kcal"]

    return _summarize_plan(ranked, servings, target_calories, protein_target_g)


def _solve_lp_subset(
    foods: list[dict[str, Any]],
    target_calories: float,
    protein_target: float,
    carbs_target: float,
    fat_target: float,
) -> np.ndarray:
    n = len(foods)
    num_vars = n + 8
    idx_cal_p, idx_cal_m = n, n + 1
    idx_pro_p, idx_pro_m = n + 2, n + 3
    idx_carb_p, idx_carb_m = n + 4, n + 5
    idx_fat_p, idx_fat_m = n + 6, n + 7

    c = np.zeros(num_vars, dtype=float)
    c[:n] = 0.02
    c[idx_cal_p] = 15.0 / max(1.0, target_calories) * 100.0
    c[idx_cal_m] = 15.0 / max(1.0, target_calories) * 100.0
    c[idx_pro_p] = 1.0 / max(1.0, protein_target) * 100.0
    c[idx_pro_m] = 7.0 / max(1.0, protein_target) * 100.0
    c[idx_carb_p] = 1.5 / max(1.0, carbs_target) * 100.0
    c[idx_carb_m] = 1.5 / max(1.0, carbs_target) * 100.0
    c[idx_fat_p] = 2.0 / max(1.0, fat_target) * 100.0
    c[idx_fat_m] = 2.0 / max(1.0, fat_target) * 100.0

    A_eq = np.zeros((4, num_vars), dtype=float)
    b_eq = np.array([target_calories, protein_target, carbs_target, fat_target], dtype=float)
    for i, food in enumerate(foods):
        A_eq[0, i] = food["calories_kcal"]
        A_eq[1, i] = food["protein_g"]
        A_eq[2, i] = food["carbs_g"]
        A_eq[3, i] = food["fat_g"]

    A_eq[0, idx_cal_p] = -1.0
    A_eq[0, idx_cal_m] = 1.0
    A_eq[1, idx_pro_p] = -1.0
    A_eq[1, idx_pro_m] = 1.0
    A_eq[2, idx_carb_p] = -1.0
    A_eq[2, idx_carb_m] = 1.0
    A_eq[3, idx_fat_p] = -1.0
    A_eq[3, idx_fat_m] = 1.0

    category_minimums = {
        "Vegetables": 2.0,
        "Whole Grains": 1.2,
        "Protein": 1.2,
        "Fruits": 0.8,
    }
    A_ub_rows = []
    b_ub_vals = []
    for cat_name, min_servings in category_minimums.items():
        indices = [i for i, f in enumerate(foods) if f["category"] == cat_name]
        if indices:
            row = np.zeros(num_vars, dtype=float)
            for idx in indices:
                row[idx] = -1.0
            A_ub_rows.append(row)
            b_ub_vals.append(-min_servings)

    A_ub = np.vstack(A_ub_rows) if A_ub_rows else None
    b_ub = np.array(b_ub_vals, dtype=float) if b_ub_vals else None

    scale_factor = max(1.0, target_calories / 2000.0)
    bounds = [
        (0.0, round(food["max_servings"] * scale_factor, 2)) for food in foods
    ] + [(0.0, None)] * 8

    res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
    if not res.success:
        raise RuntimeError(f"LP solver failed: {res.message}")
    return res.x[:n]


def optimize_meal_plan_lp(
    target_calories: float,
    diet_type: str = "balanced",
    goal: str = "lose_fat",
    min_protein_g: float | None = None,
    max_items: int = 8,
) -> dict[str, Any]:
    """Solve the daily meal planning problem via Two-Stage Linear Programming (HiGHS).

    Stage 1: Solve LP across all diet-compatible foods.
    Stage 2: If active foods exceed max_items, keep the top max_items contributors and
             re-solve LP over that exact subset so calorie & macro targets remain tight.
    """
    t0 = time.perf_counter()
    catalog = filter_foods_by_diet(load_food_catalog(), diet_type)
    protein_target, carbs_target, fat_target = _macro_targets(
        target_calories, goal, min_protein_g
    )

    x_stage1 = _solve_lp_subset(catalog, target_calories, protein_target, carbs_target, fat_target)
    active = [i for i in range(len(catalog)) if x_stage1[i] >= 0.15]
    active.sort(key=lambda i: x_stage1[i] * catalog[i]["calories_kcal"], reverse=True)

    if len(active) > max_items:
        selected_foods = [catalog[i] for i in active[:max_items]]
        x_final = _solve_lp_subset(
            selected_foods, target_calories, protein_target, carbs_target, fat_target
        )
    else:
        selected_foods = [catalog[i] for i in active]
        x_final = np.array([x_stage1[i] for i in active], dtype=float)

    solve_ms = (time.perf_counter() - t0) * 1000.0

    cleaned_x = np.zeros(len(selected_foods), dtype=float)
    items = []
    for i, f in enumerate(selected_foods):
        serv = round(float(x_final[i]), 2)
        if serv < 0.05:
            continue
        cleaned_x[i] = serv
        items.append(
            {
                "name": f["name"],
                "category": f["category"],
                "servings_100g": serv,
                "grams": round(serv * 100.0, 0),
                "calories_kcal": round(f["calories_kcal"] * serv, 1),
                "protein_g": round(f["protein_g"] * serv, 1),
                "carbs_g": round(f["carbs_g"] * serv, 1),
                "fat_g": round(f["fat_g"] * serv, 1),
            }
        )

    totals = _summarize_plan(selected_foods, cleaned_x, target_calories, protein_target)
    greedy = plan_meals_greedy(target_calories, diet_type, goal, min_protein_g)

    return {
        "status": "optimal",
        "solver": "SciPy HiGHS Two-Stage LP",
        "solve_time_ms": round(solve_ms, 2),
        "target_calories": round(target_calories, 1),
        "diet_type": diet_type,
        "goal": goal,
        "items": items,
        "totals": totals,
        "greedy_baseline": greedy,
    }
