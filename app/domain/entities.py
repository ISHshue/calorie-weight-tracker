"""Immutable domain entities and value objects with encapsulated physiological & nutrition logic."""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from typing import Any

KCAL_PER_KG = 7700.0
# Modest adaptive thermogenesis coefficient (kcal/day per kg weight delta).
# Combined with Mifflin-St Jeor BMR slope (~15.5 kcal/kg at moderate activity),
# total expenditure adaptation is ~23.5 kcal/kg, closely aligned with Hall et al. (2011).
ADAPTIVE_THERMOGENESIS_KCAL_PER_KG = 8.0

ACTIVITY_MULTIPLIERS: dict[str, float] = {
    "sedentary": 1.2,
    "light": 1.375,
    "moderate": 1.55,
    "active": 1.725,
    "very_active": 1.9,
}

GOAL_CALORIE_ADJUSTMENT: dict[str, float] = {
    "lose_fat": -400.0,
    "maintain": 0.0,
    "gain_weight": 300.0,
}


@dataclass(frozen=True)
class HistoricalLogPoint:
    """Single historical daily observation of body weight and reported intake."""

    log_date: date
    weight_kg: float
    daily_calories: float


def classify_bmi_value(bmi: float) -> tuple[str, str]:
    """Continuous WHO BMI classification without boundary gaps."""
    if bmi < 18.5:
        return (
            "underweight",
            "Your BMI is in the underweight range. Consider a modest calorie surplus with resistance training.",
        )
    if bmi < 25.0:
        return (
            "normal",
            "Your BMI is in the healthy range. Maintain balanced nutrition and regular physical activity.",
        )
    if bmi < 30.0:
        return (
            "overweight",
            "Your BMI is in the overweight range. Consider a moderate daily deficit (300-500 kcal) with aerobic and strength exercise.",
        )
    return (
        "obese",
        "Your BMI is in the obese range. Consider a sustainable calorie deficit and consulting a healthcare professional.",
    )


@dataclass(frozen=True)
class UserProfile:
    """Immutable value object encapsulating user biometrics and energy expenditure rules."""

    height_cm: float
    weight_kg: float
    age: int
    gender: str = "male"
    activity_level: str = "moderate"
    diet_type: str = "balanced"
    goal: str = "lose_fat"

    def __post_init__(self) -> None:
        if not (50.0 < self.height_cm <= 260.0):
            raise ValueError(f"height_cm must be in (50, 260], got {self.height_cm}")
        if not (20.0 < self.weight_kg <= 350.0):
            raise ValueError(f"weight_kg must be in (20, 350], got {self.weight_kg}")
        if not (10 <= self.age <= 120):
            raise ValueError(f"age must be in [10, 120], got {self.age}")
        if self.gender not in {"male", "female"}:
            raise ValueError(f"Unsupported gender: {self.gender}")
        if self.activity_level not in ACTIVITY_MULTIPLIERS:
            raise ValueError(f"Unsupported activity_level: {self.activity_level}")

    @property
    def activity_multiplier(self) -> float:
        return ACTIVITY_MULTIPLIERS[self.activity_level]

    @property
    def bmi(self) -> float:
        height_m = self.height_cm / 100.0
        return self.weight_kg / (height_m ** 2)

    @property
    def bmi_classification(self) -> tuple[str, str]:
        """Continuous WHO BMI classification without boundary gaps."""
        return classify_bmi_value(self.bmi)

    @property
    def bmi_category(self) -> str:
        return self.bmi_classification[0]

    @property
    def bmi_suggestion(self) -> str:
        return self.bmi_classification[1]

    @property
    def bmr(self) -> float:
        """Mifflin-St Jeor basal metabolic rate (kcal/day)."""
        offset = 5.0 if self.gender == "male" else -161.0
        return (9.99 * self.weight_kg) + (6.25 * self.height_cm) - (4.92 * self.age) + offset

    @property
    def tdee(self) -> float:
        """Total Daily Energy Expenditure (kcal/day)."""
        return self.bmr * self.activity_multiplier

    @property
    def target_calories(self) -> float:
        """Goal-adjusted daily calorie target with a safe minimum floor."""
        return max(1200.0, self.tdee + GOAL_CALORIE_ADJUSTMENT.get(self.goal, 0.0))

    def with_weight(self, new_weight_kg: float) -> UserProfile:
        """Return a copy of the profile updated with a new body weight."""
        return replace(self, weight_kg=float(new_weight_kg))

    def food_group_servings(self, target_calories: float | None = None) -> dict[str, float]:
        """Six-food-group daily serving estimates referenced to Taiwan HPA guidelines."""
        cal = self.target_calories if target_calories is None else target_calories
        return {
            "Whole Grains": round(cal * 0.30 / 70.0, 1),
            "Beans, Fish, Eggs, Meat": round(cal * 0.20 / 75.0, 1),
            "Dairy": round(cal * 0.15 / 150.0, 1),
            "Vegetables": round(cal * 0.20 / 100.0, 1),
            "Fruits": round(cal * 0.10 / 100.0, 1),
            "Oils and Nuts": round(cal * 0.05 / 45.0, 1),
        }


@dataclass(frozen=True)
class MacroNutrients:
    """Immutable macronutrient vector supporting vector addition and scalar scaling."""

    protein_g: float = 0.0
    carbs_g: float = 0.0
    fat_g: float = 0.0

    def __add__(self, other: MacroNutrients) -> MacroNutrients:
        if not isinstance(other, MacroNutrients):
            return NotImplemented
        return MacroNutrients(
            protein_g=self.protein_g + other.protein_g,
            carbs_g=self.carbs_g + other.carbs_g,
            fat_g=self.fat_g + other.fat_g,
        )

    def __mul__(self, factor: float) -> MacroNutrients:
        if not isinstance(factor, (int, float)):
            return NotImplemented
        return MacroNutrients(
            protein_g=self.protein_g * factor,
            carbs_g=self.carbs_g * factor,
            fat_g=self.fat_g * factor,
        )

    def __rmul__(self, factor: float) -> MacroNutrients:
        return self.__mul__(factor)

    @property
    def estimated_calories(self) -> float:
        return (self.protein_g * 4.0) + (self.carbs_g * 4.0) + (self.fat_g * 9.0)

    @property
    def calorie_shares_pct(self) -> dict[str, float]:
        total = self.estimated_calories
        if total <= 0:
            return {"protein_pct": 0.0, "carbs_pct": 0.0, "fat_pct": 0.0}
        return {
            "protein_pct": round((self.protein_g * 4.0 / total) * 100.0, 1),
            "carbs_pct": round((self.carbs_g * 4.0 / total) * 100.0, 1),
            "fat_pct": round((self.fat_g * 9.0 / total) * 100.0, 1),
        }

    def rounded_dict(self) -> dict[str, float]:
        return {
            "protein_g": round(self.protein_g, 1),
            "carbs_g": round(self.carbs_g, 1),
            "fat_g": round(self.fat_g, 1),
        }


@dataclass(frozen=True)
class FoodCatalogItem:
    """Domain entity representing one 100g reference entry in the curated USDA catalog."""

    name: str
    category: str
    calories_kcal: float
    macros: MacroNutrients
    max_servings: float
    diet_tags: tuple[str, ...]
    name_zh: str | None = None
    aliases: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> FoodCatalogItem:
        return cls(
            name=str(raw["name"]),
            category=str(raw["category"]),
            calories_kcal=float(raw["calories_kcal"]),
            macros=MacroNutrients(
                protein_g=float(raw["protein_g"]),
                carbs_g=float(raw["carbs_g"]),
                fat_g=float(raw["fat_g"]),
            ),
            max_servings=float(raw["max_servings"]),
            diet_tags=tuple(raw.get("diet_tags", ())),
            name_zh=str(raw["name_zh"]) if raw.get("name_zh") else None,
            aliases=tuple(str(a) for a in raw.get("aliases", ())),
        )

    @property
    def protein_density(self) -> float:
        """Protein grams per calorie (used by greedy heuristic ranking)."""
        return self.macros.protein_g / max(1.0, self.calories_kcal)

    def supports_diet(self, diet_type: str) -> bool:
        return diet_type in self.diet_tags

    def _search_haystack(self) -> str:
        parts = [self.name.lower(), self.category.lower()]
        if self.name_zh:
            parts.append(self.name_zh.lower())
        parts.extend(a.lower() for a in self.aliases)
        return " ".join(parts)

    def matches_exclusion(self, terms: tuple[str, ...] | list[str]) -> bool:
        if not terms:
            return False
        haystack = self._search_haystack()
        return any(term in haystack for term in terms)

    def match_score(self, query: str) -> int | None:
        """Return relevance score (0=exact, 1=prefix, 2=substring/alias, 3=category) or None."""
        q = " ".join(query.strip().lower().split())
        if not q:
            return None
        tokens = q.split()
        haystack = self._search_haystack()
        if not all(tok in haystack for tok in tokens):
            return None

        name_en = self.name.lower()
        name_zh = (self.name_zh or "").lower()
        aliases_lower = [a.lower() for a in self.aliases]

        if q == name_en or (name_zh and q == name_zh) or q in aliases_lower:
            return 0
        if name_en.startswith(q) or (name_zh and name_zh.startswith(q)):
            return 1
        if q in name_en or (name_zh and q in name_zh) or any(q in a for a in aliases_lower):
            return 2
        return 3

    def matches_query(self, query: str) -> bool:
        return self.match_score(query) is not None

    def portion_summary(self, servings_100g: float, meal_slot: str = "Lunch") -> dict[str, Any]:
        scaled = self.macros * servings_100g
        return {
            "name": self.name,
            "name_zh": self.name_zh,
            "category": self.category,
            "meal_slot": meal_slot,
            "servings_100g": servings_100g,
            "grams": round(servings_100g * 100.0, 0),
            "calories_kcal": round(self.calories_kcal * servings_100g, 1),
            "protein_g": round(scaled.protein_g, 1),
            "carbs_g": round(scaled.carbs_g, 1),
            "fat_g": round(scaled.fat_g, 1),
        }

    def to_search_result(self) -> dict[str, Any]:
        return {
            "description": self.name,
            "name_zh": self.name_zh,
            "category": self.category,
            "calories_kcal": round(self.calories_kcal, 2),
            "protein_g": round(self.macros.protein_g, 2),
            "carbs_g": round(self.macros.carbs_g, 2),
            "fat_g": round(self.macros.fat_g, 2),
            "unit": "100g",
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "name_zh": self.name_zh,
            "aliases": list(self.aliases),
            "category": self.category,
            "calories_kcal": self.calories_kcal,
            "protein_g": self.macros.protein_g,
            "carbs_g": self.macros.carbs_g,
            "fat_g": self.macros.fat_g,
            "max_servings": self.max_servings,
            "diet_tags": list(self.diet_tags),
        }


@dataclass(frozen=True)
class CalibrationResult:
    """Outcome of personalized residual calorie bias estimation."""

    applied: bool
    num_logs: int
    num_intervals: int
    estimated_bias_kcal: float
    raw_mean_bias_kcal: float
    shrinkage_weight: float
    interpretation: str

    def to_dict(self) -> dict[str, float | int | bool | str]:
        return {
            "applied": self.applied,
            "num_logs": self.num_logs,
            "num_intervals": self.num_intervals,
            "estimated_bias_kcal": self.estimated_bias_kcal,
            "raw_mean_bias_kcal": self.raw_mean_bias_kcal,
            "shrinkage_weight": self.shrinkage_weight,
            "interpretation": self.interpretation,
        }


@dataclass(frozen=True)
class SimulationTrajectory:
    """Output series of a weight prediction strategy over a forecast horizon."""

    model_name: str
    weights_kg: tuple[float, ...]
    tdees_kcal: tuple[float, ...]

    @property
    def initial_weight_kg(self) -> float:
        return self.weights_kg[0]

    @property
    def final_weight_kg(self) -> float:
        return self.weights_kg[-1]

    @property
    def horizon_days(self) -> int:
        return max(0, len(self.weights_kg) - 1)

    @property
    def total_delta_kg(self) -> float:
        return self.final_weight_kg - self.initial_weight_kg

    @property
    def weekly_rate_kg(self) -> float:
        if self.horizon_days <= 0:
            return 0.0
        return (self.total_delta_kg / self.horizon_days) * 7.0
