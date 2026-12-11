"""OOP Meal Optimization engine: FoodCatalog + Strategy pattern (Two-Stage HiGHS LP & Greedy).

Formulation (Diet Optimization Problem with L1 Goal Programming):
    Decision variables:
        x_i >= 0         : servings (in 100g units) of food i, bounded by [0, max_servings_i]
        s_k^+, s_k^- >= 0: nonnegative deviation (slack/surplus) variables for
                           total calories, protein, carbohydrates, and fat

    Objective:
        Minimize weighted L1 deviation from target calories & macro goals, plus a tiny
        regularization on serving sizes:
            min  w_cal*(s_cal^+ + s_cal^-)
               + w_pro*(7.0*s_pro^- + 1.0*s_pro^+)   # penalize protein shortfall more strongly
               + w_carb*(s_carb^+ + s_carb^-)
               + w_fat*(s_fat^+ + s_fat^-)
               + eps * sum(x_i)

    Constraints:
        - Dietary filter (balanced / vegetarian / lacto_ovo_vegetarian / meat) + exclusions
        - Per-food serving upper bounds for realistic meal diversity
        - Category minimum servings (Vegetables, Whole Grains, Protein, Fruits) with feasibility guards
        - Exact L1 balance equalities for calories, protein, carbs, and fat
"""

from __future__ import annotations

from abc import ABC, abstractmethod
import json
from pathlib import Path
import time
from typing import Any, Sequence

import numpy as np
from scipy.optimize import linprog

from app.domain.entities import FoodCatalogItem, MacroNutrients

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "usda_foods.json"

# Macro calorie shares by goal: (protein_share, carb_share, fat_share)
GOAL_MACRO_SHARES: dict[str, tuple[float, float, float]] = {
    "lose_fat": (0.30, 0.40, 0.30),
    "maintain": (0.25, 0.50, 0.25),
    "gain_weight": (0.27, 0.50, 0.23),
}

REQUIRED_CATEGORY_MINIMUMS: dict[str, float] = {
    "Vegetables": 2.0,
    "Whole Grains": 1.2,
    "Protein": 1.2,
    "Fruits": 0.8,
}

_BREAKFAST_PREFERRED = {
    "Oatmeal (cooked)",
    "Whole Wheat Bread",
    "Egg (boiled)",
    "Greek Yogurt (nonfat)",
    "Low-Fat Milk (1%)",
    "Unsweetened Soy Milk",
    "Banana (raw)",
    "Blueberries (raw)",
}

_SNACK_PREFERRED = {
    "Apple (raw)",
    "Guava (raw)",
    "Almonds (raw)",
    "Cherry Tomatoes",
}


class FoodCatalog:
    """In-memory cached repository of curated USDA `FoodCatalogItem` entities."""

    def __init__(self, data_path: Path = DATA_PATH) -> None:
        self._data_path = data_path
        self._items: tuple[FoodCatalogItem, ...] | None = None

    def _load(self) -> tuple[FoodCatalogItem, ...]:
        if self._items is None:
            with self._data_path.open("r", encoding="utf-8") as f:
                raw_items = json.load(f)
            self._items = tuple(FoodCatalogItem.from_dict(raw) for raw in raw_items)
        return self._items

    def reload(self) -> None:
        self._items = None
        self._load()

    @property
    def items(self) -> tuple[FoodCatalogItem, ...]:
        return self._load()

    def __len__(self) -> int:
        return len(self._load())

    def as_dicts(self) -> list[dict[str, Any]]:
        return [item.to_dict() for item in self._load()]

    def filter_by_diet(
        self,
        diet_type: str,
        exclude_foods: Sequence[str] = (),
    ) -> list[FoodCatalogItem]:
        all_items = self._load()
        filtered = [item for item in all_items if item.supports_diet(diet_type)]
        if not filtered:
            filtered = list(all_items)

        clean_exclusions = [e.strip().lower() for e in exclude_foods if e and e.strip()]
        if clean_exclusions:
            filtered = [f for f in filtered if not f.matches_exclusion(clean_exclusions)]
            if len(filtered) < 3:
                raise ValueError(
                    "Too few foods remain after applying exclusions; please remove some excluded items."
                )
        return filtered

    def search(self, query: str, limit: int = 10) -> list[FoodCatalogItem]:
        scored: list[tuple[int, str, FoodCatalogItem]] = []
        for item in self._load():
            score = item.match_score(query)
            if score is not None:
                scored.append((score, item.name, item))
        scored.sort(key=lambda tup: (tup[0], tup[1]))
        return [item for _, _, item in scored[:limit]]


class BaseMealOptimizer(ABC):
    """Abstract Strategy interface for daily meal plan optimization algorithms."""

    @property
    @abstractmethod
    def solver_name(self) -> str:
        """Human-readable name of the optimization strategy."""

    @staticmethod
    def macro_targets(
        target_calories: float,
        goal: str,
        min_protein_g: float | None = None,
    ) -> MacroNutrients:
        p_share, c_share, f_share = GOAL_MACRO_SHARES.get(goal, (0.25, 0.50, 0.25))
        protein_g = max(min_protein_g or 0.0, (target_calories * p_share) / 4.0)
        carbs_g = (target_calories * c_share) / 4.0
        fat_g = (target_calories * f_share) / 9.0
        return MacroNutrients(protein_g=protein_g, carbs_g=carbs_g, fat_g=fat_g)

    @staticmethod
    def summarize_plan(
        foods: Sequence[FoodCatalogItem],
        servings: np.ndarray,
        target_calories: float,
        targets: MacroNutrients,
    ) -> dict[str, Any]:
        total_cal = float(sum(f.calories_kcal * x for f, x in zip(foods, servings)))
        total_macros = MacroNutrients()
        for food, x in zip(foods, servings):
            if x > 0:
                total_macros = total_macros + (food.macros * float(x))

        err_pct = abs(total_cal - target_calories) / max(1.0, target_calories) * 100.0
        ep = abs(total_macros.protein_g - targets.protein_g) / max(1.0, targets.protein_g) * 100.0
        ec = abs(total_macros.carbs_g - targets.carbs_g) / max(1.0, targets.carbs_g) * 100.0
        ef = abs(total_macros.fat_g - targets.fat_g) / max(1.0, targets.fat_g) * 100.0
        mean_macro_err = (ep + ec + ef) / 3.0

        return {
            "calories_kcal": round(total_cal, 1),
            "protein_g": round(total_macros.protein_g, 1),
            "carbs_g": round(total_macros.carbs_g, 1),
            "fat_g": round(total_macros.fat_g, 1),
            "calorie_error_pct": round(err_pct, 2),
            "protein_target_g": round(targets.protein_g, 1),
            "carbs_target_g": round(targets.carbs_g, 1),
            "fat_target_g": round(targets.fat_g, 1),
            "mean_macro_error_pct": round(mean_macro_err, 2),
            "protein_met": total_macros.protein_g >= targets.protein_g * 0.95,
        }

    @abstractmethod
    def solve(
        self,
        foods: Sequence[FoodCatalogItem],
        *,
        target_calories: float,
        targets: MacroNutrients,
        max_items: int = 8,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """Return (plan_items, totals_summary) for the supplied candidate foods."""


class GreedyMealOptimizer(BaseMealOptimizer):
    """Baseline heuristic sorting foods by protein-per-calorie density."""

    @property
    def solver_name(self) -> str:
        return "Protein-Density Greedy Heuristic"

    def solve(
        self,
        foods: Sequence[FoodCatalogItem],
        *,
        target_calories: float,
        targets: MacroNutrients,
        max_items: int = 8,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        ranked = sorted(foods, key=lambda f: f.protein_density, reverse=True)
        servings = np.zeros(len(ranked), dtype=float)
        remaining_cal = target_calories
        items: list[dict[str, Any]] = []

        for i, food in enumerate(ranked):
            if remaining_cal <= 40.0:
                break
            max_s = min(food.max_servings, remaining_cal / max(1.0, food.calories_kcal))
            take = round(max_s, 2)
            if take >= 0.25:
                servings[i] = take
                remaining_cal -= take * food.calories_kcal
                items.append(food.portion_summary(take))

        totals = self.summarize_plan(ranked, servings, target_calories, targets)
        return items, totals


class TwoStageLPMealOptimizer(BaseMealOptimizer):
    """SciPy HiGHS Two-Stage L1 Goal-Programming LP Meal Optimizer.

    Stage 1 solves over all diet-compatible foods.
    Stage 2 retains energy-dense contributions (>= 5g or >= 20 kcal), preserves
    required food-group coverage when trimming to `max_items`, and re-solves LP
    on the exact selected subset whenever any nonzero item is pruned.
    """

    @property
    def solver_name(self) -> str:
        return "SciPy HiGHS Two-Stage LP"

    @staticmethod
    def _solve_lp_subset(
        foods: Sequence[FoodCatalogItem],
        target_calories: float,
        targets: MacroNutrients,
        relax_upper_bounds: bool = False,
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
        c[idx_pro_p] = 1.0 / max(1.0, targets.protein_g) * 100.0
        c[idx_pro_m] = 7.0 / max(1.0, targets.protein_g) * 100.0
        c[idx_carb_p] = 1.5 / max(1.0, targets.carbs_g) * 100.0
        c[idx_carb_m] = 1.5 / max(1.0, targets.carbs_g) * 100.0
        c[idx_fat_p] = 2.0 / max(1.0, targets.fat_g) * 100.0
        c[idx_fat_m] = 2.0 / max(1.0, targets.fat_g) * 100.0

        A_eq = np.zeros((4, num_vars), dtype=float)
        b_eq = np.array(
            [target_calories, targets.protein_g, targets.carbs_g, targets.fat_g],
            dtype=float,
        )
        for i, food in enumerate(foods):
            A_eq[0, i] = food.calories_kcal
            A_eq[1, i] = food.macros.protein_g
            A_eq[2, i] = food.macros.carbs_g
            A_eq[3, i] = food.macros.fat_g

        A_eq[0, idx_cal_p] = -1.0
        A_eq[0, idx_cal_m] = 1.0
        A_eq[1, idx_pro_p] = -1.0
        A_eq[1, idx_pro_m] = 1.0
        A_eq[2, idx_carb_p] = -1.0
        A_eq[2, idx_carb_m] = 1.0
        A_eq[3, idx_fat_p] = -1.0
        A_eq[3, idx_fat_m] = 1.0

        scale_factor = max(1.0, target_calories / 2000.0)
        food_upper_bounds = [round(food.max_servings * scale_factor, 2) for food in foods]

        if relax_upper_bounds:
            subset_cap = sum(ub * food.calories_kcal for ub, food in zip(food_upper_bounds, foods))
            if 0 < subset_cap < target_calories * 1.25:
                boost = min(2.5, (target_calories * 1.25) / subset_cap)
                food_upper_bounds = [round(ub * boost, 2) for ub in food_upper_bounds]

        A_ub_rows = []
        b_ub_vals = []
        for cat_name, min_servings in REQUIRED_CATEGORY_MINIMUMS.items():
            indices = [i for i, f in enumerate(foods) if f.category == cat_name]
            if indices:
                max_cat_cap = sum(food_upper_bounds[idx] for idx in indices)
                effective_min = min(min_servings, round(max_cat_cap * 0.95, 2))
                if effective_min <= 0:
                    continue
                row = np.zeros(num_vars, dtype=float)
                for idx in indices:
                    row[idx] = -1.0
                A_ub_rows.append(row)
                b_ub_vals.append(-effective_min)

        A_ub = np.vstack(A_ub_rows) if A_ub_rows else None
        b_ub = np.array(b_ub_vals, dtype=float) if b_ub_vals else None

        bounds = [(0.0, ub) for ub in food_upper_bounds] + [(0.0, None)] * 8

        res = linprog(c, A_ub=A_ub, b_ub=b_ub, A_eq=A_eq, b_eq=b_eq, bounds=bounds, method="highs")
        if not res.success:
            raise RuntimeError(f"LP solver failed: {res.message}")
        return res.x[:n]

    @staticmethod
    def _select_stage2_indices(
        foods: Sequence[FoodCatalogItem],
        active_sorted: list[int],
        max_items: int,
        target_calories: float,
    ) -> list[int]:
        """Keep top calorie contributor per required category and ensure calorie-capacity feasibility."""
        selected: list[int] = []
        selected_set: set[int] = set()
        protected_set: set[int] = set()

        for cat_name in REQUIRED_CATEGORY_MINIMUMS:
            if len(selected) >= max_items:
                break
            for idx in active_sorted:
                if idx not in selected_set and foods[idx].category == cat_name:
                    selected.append(idx)
                    selected_set.add(idx)
                    protected_set.add(idx)
                    break

        for idx in active_sorted:
            if len(selected) >= max_items:
                break
            if idx not in selected_set:
                selected.append(idx)
                selected_set.add(idx)

        # Ensure the selected subset has enough combined max calorie capacity to hit target_calories
        scale_factor = max(1.0, target_calories / 2000.0)
        max_cap = lambda i: round(foods[i].max_servings * scale_factor, 2) * foods[i].calories_kcal
        total_cap = sum(max_cap(i) for i in selected)

        if total_cap < target_calories * 1.15:
            # Candidate pool: remaining active items first, then other diet-compatible foods by max capacity
            remaining = [i for i in active_sorted if i not in selected_set]
            other = sorted(
                (i for i in range(len(foods)) if i not in selected_set and i not in remaining),
                key=max_cap,
                reverse=True,
            )
            candidates = sorted(remaining, key=max_cap, reverse=True) + other
            for cand in candidates:
                if total_cap >= target_calories * 1.15:
                    break
                replaceable = [i for i in selected if i not in protected_set]
                if not replaceable:
                    break
                weakest = min(replaceable, key=max_cap)
                if max_cap(cand) <= max_cap(weakest):
                    continue
                pos = selected.index(weakest)
                selected[pos] = cand
                selected_set.remove(weakest)
                selected_set.add(cand)
                total_cap = sum(max_cap(i) for i in selected)

        return selected

    @staticmethod
    def _assign_meal_slots(items: list[dict[str, Any]]) -> None:
        slot_counts = {"Breakfast": 0, "Lunch": 0, "Dinner": 0, "Snack": 0}
        main_toggle = 0
        for item in items:
            name = item["name"]
            cat = item["category"]
            if name in _BREAKFAST_PREFERRED and slot_counts["Breakfast"] < 3:
                slot = "Breakfast"
            elif name in _SNACK_PREFERRED or (cat == "Fruits" and slot_counts["Snack"] < 2):
                slot = "Snack"
            elif cat == "Dairy":
                slot = "Breakfast" if slot_counts["Breakfast"] <= slot_counts["Snack"] else "Snack"
            else:
                slot = "Lunch" if main_toggle % 2 == 0 else "Dinner"
                main_toggle += 1
            item["meal_slot"] = slot
            slot_counts[slot] += 1

    def solve(
        self,
        foods: Sequence[FoodCatalogItem],
        *,
        target_calories: float,
        targets: MacroNutrients,
        max_items: int = 8,
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        x_stage1 = self._solve_lp_subset(foods, target_calories, targets)

        nonzero = [i for i in range(len(foods)) if x_stage1[i] > 1e-4]
        active = [
            i
            for i in nonzero
            if x_stage1[i] >= 0.05 or (x_stage1[i] * foods[i].calories_kcal) >= 20.0
        ]
        if not active:
            active = nonzero
        active.sort(key=lambda i: x_stage1[i] * foods[i].calories_kcal, reverse=True)

        pruned_any = len(active) < len(nonzero)
        if len(active) > max_items:
            chosen_indices = self._select_stage2_indices(foods, active, max_items, target_calories)
            selected_foods = [foods[i] for i in chosen_indices]
            x_final = self._solve_lp_subset(
                selected_foods, target_calories, targets, relax_upper_bounds=True
            )
        elif pruned_any:
            selected_foods = [foods[i] for i in active]
            x_final = self._solve_lp_subset(
                selected_foods, target_calories, targets, relax_upper_bounds=True
            )
        else:
            selected_foods = [foods[i] for i in active]
            x_final = np.array([x_stage1[i] for i in active], dtype=float)

        cleaned_x = np.zeros(len(selected_foods), dtype=float)
        items: list[dict[str, Any]] = []
        for i, food in enumerate(selected_foods):
            serv = round(float(x_final[i]), 2)
            kcal = food.calories_kcal * serv
            if serv < 0.05 and kcal < 20.0:
                continue
            cleaned_x[i] = serv
            items.append(food.portion_summary(serv))

        self._assign_meal_slots(items)
        totals = self.summarize_plan(selected_foods, cleaned_x, target_calories, targets)
        return items, totals


class MealPlanningService:
    """Facade pairing a primary LP optimizer with a baseline heuristic for live benchmarking."""

    def __init__(
        self,
        catalog: FoodCatalog | None = None,
        primary_optimizer: BaseMealOptimizer | None = None,
        baseline_optimizer: BaseMealOptimizer | None = None,
    ) -> None:
        self._catalog = catalog or default_food_catalog
        self._primary = primary_optimizer or TwoStageLPMealOptimizer()
        self._baseline = baseline_optimizer or GreedyMealOptimizer()

    def generate_plan(
        self,
        *,
        target_calories: float,
        diet_type: str = "balanced",
        goal: str = "lose_fat",
        min_protein_g: float | None = None,
        max_items: int = 8,
        exclude_foods: Sequence[str] = (),
    ) -> dict[str, Any]:
        t0 = time.perf_counter()
        foods = self._catalog.filter_by_diet(diet_type, exclude_foods=exclude_foods)
        targets = self._primary.macro_targets(target_calories, goal, min_protein_g)

        items, totals = self._primary.solve(
            foods,
            target_calories=target_calories,
            targets=targets,
            max_items=max_items,
        )
        solve_ms = (time.perf_counter() - t0) * 1000.0

        _, greedy_totals = self._baseline.solve(
            foods,
            target_calories=target_calories,
            targets=targets,
            max_items=max_items,
        )

        return {
            "status": "optimal",
            "solver": self._primary.solver_name,
            "solve_time_ms": round(solve_ms, 2),
            "target_calories": round(target_calories, 1),
            "diet_type": diet_type,
            "goal": goal,
            "macro_targets": targets.rounded_dict(),
            "items": items,
            "totals": totals,
            "greedy_baseline": greedy_totals,
        }


# Default service singletons
default_food_catalog = FoodCatalog()
default_meal_planner_service = MealPlanningService(catalog=default_food_catalog)


# ---------------------------------------------------------------------------
# Backwards-compatible functional wrappers delegating to the OOP services
# ---------------------------------------------------------------------------

def load_food_catalog() -> list[dict[str, Any]]:
    return default_food_catalog.as_dicts()


def filter_foods_by_diet(
    foods: list[dict[str, Any]],
    diet_type: str,
    exclude_foods: Sequence[str] = (),
) -> list[dict[str, Any]]:
    entities = [FoodCatalogItem.from_dict(f) for f in foods]
    filtered = [f for f in entities if f.supports_diet(diet_type)]
    if not filtered:
        filtered = entities
    clean_exclusions = [e.strip().lower() for e in exclude_foods if e and e.strip()]
    if clean_exclusions:
        filtered = [f for f in filtered if not f.matches_exclusion(clean_exclusions)]
    return [f.to_dict() for f in filtered]


def plan_meals_greedy(
    target_calories: float,
    diet_type: str = "balanced",
    goal: str = "lose_fat",
    min_protein_g: float | None = None,
    exclude_foods: Sequence[str] = (),
) -> dict[str, Any]:
    foods = default_food_catalog.filter_by_diet(diet_type, exclude_foods=exclude_foods)
    optimizer = GreedyMealOptimizer()
    targets = optimizer.macro_targets(target_calories, goal, min_protein_g)
    _, totals = optimizer.solve(foods, target_calories=target_calories, targets=targets)
    return totals


def optimize_meal_plan_lp(
    target_calories: float,
    diet_type: str = "balanced",
    goal: str = "lose_fat",
    min_protein_g: float | None = None,
    max_items: int = 8,
    exclude_foods: Sequence[str] = (),
) -> dict[str, Any]:
    return default_meal_planner_service.generate_plan(
        target_calories=target_calories,
        diet_type=diet_type,
        goal=goal,
        min_protein_g=min_protein_g,
        max_items=max_items,
        exclude_foods=exclude_foods,
    )
