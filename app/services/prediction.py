"""OOP energy balance modeling: polymorphic prediction strategies, residual calibration, and facade engine."""

from __future__ import annotations

from abc import ABC, abstractmethod
from datetime import date, timedelta
import random
from typing import Any, Sequence

from app.domain.entities import (
    ACTIVITY_MULTIPLIERS,
    ADAPTIVE_THERMOGENESIS_KCAL_PER_KG,
    GOAL_CALORIE_ADJUSTMENT,
    KCAL_PER_KG,
    CalibrationResult,
    HistoricalLogPoint,
    SimulationTrajectory,
    UserProfile,
)
from app.models import BodyLog


class WeightPredictionModel(ABC):
    """Abstract Strategy interface for body-weight projection models."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable identifier of the prediction model."""

    @abstractmethod
    def simulate(
        self,
        profile: UserProfile,
        daily_calories: float,
        after_days: int,
        calorie_bias_kcal: float = 0.0,
    ) -> SimulationTrajectory:
        """Simulate body weight trajectory over `after_days` starting from `profile.weight_kg`."""


class StaticLinearModel(WeightPredictionModel):
    """Baseline Strategy: fixed-TDEE linear weight projection (7700 kcal/kg)."""

    def __init__(self, kcal_per_kg: float = KCAL_PER_KG) -> None:
        self._kcal_per_kg = kcal_per_kg

    @property
    def name(self) -> str:
        return "static_linear"

    def simulate(
        self,
        profile: UserProfile,
        daily_calories: float,
        after_days: int,
        calorie_bias_kcal: float = 0.0,
    ) -> SimulationTrajectory:
        tdee_initial = profile.tdee
        daily_delta_kg = ((daily_calories + calorie_bias_kcal) - tdee_initial) / self._kcal_per_kg
        weights = tuple(profile.weight_kg + daily_delta_kg * day for day in range(after_days + 1))
        tdees = tuple(tdee_initial for _ in range(after_days + 1))
        return SimulationTrajectory(model_name=self.name, weights_kg=weights, tdees_kcal=tdees)


class DynamicMetabolicModel(WeightPredictionModel):
    """Day-by-day dynamic energy balance model with adaptive thermogenesis (Hall et al., 2011)."""

    def __init__(
        self,
        kcal_per_kg: float = KCAL_PER_KG,
        adaptive_beta: float = ADAPTIVE_THERMOGENESIS_KCAL_PER_KG,
        min_tdee_kcal: float = 800.0,
        min_weight_kg: float = 25.0,
    ) -> None:
        self._kcal_per_kg = kcal_per_kg
        self._adaptive_beta = adaptive_beta
        self._min_tdee_kcal = min_tdee_kcal
        self._min_weight_kg = min_weight_kg

    @property
    def name(self) -> str:
        return "dynamic_metabolic"

    def step_day(
        self,
        *,
        current_weight_kg: float,
        initial_weight_kg: float,
        profile: UserProfile,
        daily_calories: float,
        calorie_bias_kcal: float = 0.0,
    ) -> tuple[float, float]:
        """Advance body weight by one day and return (next_weight_kg, adaptive_tdee_kcal)."""
        current_profile = profile.with_weight(current_weight_kg)
        base_tdee_t = current_profile.tdee
        adaptive_tdee_t = max(
            self._min_tdee_kcal,
            base_tdee_t + self._adaptive_beta * (current_weight_kg - initial_weight_kg),
        )
        net_kcal = (daily_calories + calorie_bias_kcal) - adaptive_tdee_t
        next_weight = max(self._min_weight_kg, current_weight_kg + net_kcal / self._kcal_per_kg)
        return next_weight, adaptive_tdee_t

    def simulate(
        self,
        profile: UserProfile,
        daily_calories: float,
        after_days: int,
        calorie_bias_kcal: float = 0.0,
    ) -> SimulationTrajectory:
        w = float(profile.weight_kg)
        w0 = w
        weights = [w]
        tdees = [profile.tdee]

        for _ in range(after_days):
            w, adaptive_tdee_t = self.step_day(
                current_weight_kg=w,
                initial_weight_kg=w0,
                profile=profile,
                daily_calories=daily_calories,
                calorie_bias_kcal=calorie_bias_kcal,
            )
            weights.append(w)
            tdees.append(adaptive_tdee_t)

        return SimulationTrajectory(
            model_name=self.name,
            weights_kg=tuple(weights),
            tdees_kcal=tuple(tdees),
        )


class CalibratedDynamicModel(DynamicMetabolicModel):
    """Specialized dynamic metabolic model parameterized with a personalized calorie bias."""

    def __init__(
        self,
        bias_kcal: float = 0.0,
        kcal_per_kg: float = KCAL_PER_KG,
        adaptive_beta: float = ADAPTIVE_THERMOGENESIS_KCAL_PER_KG,
    ) -> None:
        super().__init__(kcal_per_kg=kcal_per_kg, adaptive_beta=adaptive_beta)
        self._bias_kcal = float(bias_kcal)

    @property
    def name(self) -> str:
        return "calibrated_dynamic"

    @property
    def bias_kcal(self) -> float:
        return self._bias_kcal

    def simulate(
        self,
        profile: UserProfile,
        daily_calories: float,
        after_days: int,
        calorie_bias_kcal: float = 0.0,
    ) -> SimulationTrajectory:
        total_bias = self._bias_kcal + calorie_bias_kcal
        base_traj = super().simulate(
            profile=profile,
            daily_calories=daily_calories,
            after_days=after_days,
            calorie_bias_kcal=total_bias,
        )
        return SimulationTrajectory(
            model_name=self.name,
            weights_kg=base_traj.weights_kg,
            tdees_kcal=base_traj.tdees_kcal,
        )


class ResidualBiasCalibrator:
    """Empirical-Bayes residual calibrator estimating hidden intake/metabolic offset from logs."""

    def __init__(
        self,
        metabolic_model: DynamicMetabolicModel | None = None,
        shrinkage_k: float = 10.0,
        max_abs_bias: float = 800.0,
        kcal_per_kg: float = KCAL_PER_KG,
    ) -> None:
        self._model = metabolic_model or DynamicMetabolicModel(kcal_per_kg=kcal_per_kg)
        self._shrinkage_k = shrinkage_k
        self._max_abs_bias = max_abs_bias
        self._kcal_per_kg = kcal_per_kg

    def estimate(
        self,
        profile: UserProfile,
        logs: Sequence[HistoricalLogPoint],
    ) -> CalibrationResult:
        """Estimate hidden daily calorie bias (kcal/day) with endpoint smoothing & L2 shrinkage."""
        sorted_logs = sorted(logs, key=lambda x: x.log_date)
        num_logs = len(sorted_logs)
        if num_logs < 3:
            return CalibrationResult(
                applied=False,
                num_logs=num_logs,
                num_intervals=max(0, num_logs - 1),
                estimated_bias_kcal=0.0,
                raw_mean_bias_kcal=0.0,
                shrinkage_weight=0.0,
                interpretation=(
                    "At least 3 historical body logs are required to calibrate personal "
                    "metabolic/intake bias."
                ),
            )

        total_days = (sorted_logs[-1].log_date - sorted_logs[0].log_date).days
        if total_days <= 0:
            return CalibrationResult(
                applied=False,
                num_logs=num_logs,
                num_intervals=0,
                estimated_bias_kcal=0.0,
                raw_mean_bias_kcal=0.0,
                shrinkage_weight=0.0,
                interpretation="Historical logs must span multiple distinct dates.",
            )

        # Averaging first/last 2 readings reduces single-day water-weight variance by ~50%.
        start_w = (
            0.5 * (sorted_logs[0].weight_kg + sorted_logs[1].weight_kg)
            if num_logs >= 4
            else sorted_logs[0].weight_kg
        )
        end_w = (
            0.5 * (sorted_logs[-1].weight_kg + sorted_logs[-2].weight_kg)
            if num_logs >= 4
            else sorted_logs[-1].weight_kg
        )
        effective_span = (
            (sorted_logs[-1].log_date - sorted_logs[0].log_date).days
            - (
                0.5 * (sorted_logs[1].log_date - sorted_logs[0].log_date).days
                + 0.5 * (sorted_logs[-1].log_date - sorted_logs[-2].log_date).days
            )
            if num_logs >= 4
            else float(total_days)
        )
        effective_span = max(1.0, effective_span)

        # Replay uncalibrated dynamic physics using the shared DynamicMetabolicModel.step_day
        w_sim = start_w
        w0 = start_w
        intervals = 0
        total_sim_days = 0
        base_profile = profile.with_weight(start_w)
        for i in range(1, num_logs):
            dt = (sorted_logs[i].log_date - sorted_logs[i - 1].log_date).days
            if dt <= 0:
                continue
            intervals += 1
            intake = sorted_logs[i - 1].daily_calories
            for _ in range(dt):
                w_sim, _ = self._model.step_day(
                    current_weight_kg=w_sim,
                    initial_weight_kg=w0,
                    profile=base_profile,
                    daily_calories=intake,
                    calorie_bias_kcal=0.0,
                )
                total_sim_days += 1

        sim_delta_per_day = (w_sim - start_w) / max(1, total_sim_days)
        obs_delta_per_day = (end_w - start_w) / effective_span

        raw_bias = (obs_delta_per_day - sim_delta_per_day) * self._kcal_per_kg
        raw_bias = max(-self._max_abs_bias, min(self._max_abs_bias, raw_bias))

        shrinkage_weight = effective_span / (effective_span + self._shrinkage_k)
        shrunk_bias = raw_bias * shrinkage_weight

        return CalibrationResult(
            applied=True,
            num_logs=num_logs,
            num_intervals=intervals,
            estimated_bias_kcal=round(shrunk_bias, 1),
            raw_mean_bias_kcal=round(raw_bias, 1),
            shrinkage_weight=round(shrinkage_weight, 3),
            interpretation=self._interpret_bias(shrunk_bias),
        )

    @staticmethod
    def _interpret_bias(shrunk_bias: float) -> str:
        if abs(shrunk_bias) < 35.0:
            return "Observed weight trend closely matches theoretical TDEE (minimal bias detected)."
        if shrunk_bias > 0:
            return (
                f"Actual weight trend is higher than predicted by ~{round(shrunk_bias)} kcal/day "
                "(consistent with dietary intake under-reporting or lower personal TDEE)."
            )
        return (
            f"Actual weight trend is lower than predicted by ~{round(abs(shrunk_bias))} kcal/day "
            "(consistent with higher personal energy expenditure or conservative intake logging)."
        )

    def analyze_logs(
        self,
        *,
        profile: UserProfile,
        logs: Sequence[HistoricalLogPoint],
    ) -> dict[str, Any]:
        """Compare logged weights day-by-day against the uncalibrated dynamic simulation."""
        calibration = self.estimate(profile=profile, logs=logs)
        sorted_logs = sorted(logs, key=lambda x: x.log_date)
        if not sorted_logs:
            return {"calibration": calibration.to_dict(), "points": []}

        w_sim = float(sorted_logs[0].weight_kg)
        w0 = w_sim
        base_profile = profile.with_weight(w0)
        points: list[dict[str, Any]] = [
            {
                "log_date": sorted_logs[0].log_date,
                "observed_weight_kg": round(sorted_logs[0].weight_kg, 2),
                "simulated_weight_kg": round(w_sim, 2),
                "daily_calories": round(sorted_logs[0].daily_calories, 1),
                "residual_kg": 0.0,
            }
        ]
        for i in range(1, len(sorted_logs)):
            dt = (sorted_logs[i].log_date - sorted_logs[i - 1].log_date).days
            intake = sorted_logs[i - 1].daily_calories
            for _ in range(max(0, dt)):
                w_sim, _ = self._model.step_day(
                    current_weight_kg=w_sim,
                    initial_weight_kg=w0,
                    profile=base_profile,
                    daily_calories=intake,
                    calorie_bias_kcal=0.0,
                )
            obs = sorted_logs[i].weight_kg
            points.append(
                {
                    "log_date": sorted_logs[i].log_date,
                    "observed_weight_kg": round(obs, 2),
                    "simulated_weight_kg": round(w_sim, 2),
                    "daily_calories": round(sorted_logs[i].daily_calories, 1),
                    "residual_kg": round(obs - w_sim, 2),
                }
            )
        return {"calibration": calibration.to_dict(), "points": points}


class DemoLogGenerator:
    """Generates realistic synthetic body logs with scale noise and hidden calorie bias."""

    def __init__(
        self,
        metabolic_model: DynamicMetabolicModel | None = None,
        noise_std_kg: float = 0.22,
        seed: int = 42,
    ) -> None:
        self._model = metabolic_model or DynamicMetabolicModel()
        self._noise_std_kg = noise_std_kg
        self._seed = seed

    def generate(
        self,
        *,
        profile: UserProfile,
        reported_daily_calories: float,
        hidden_bias_kcal: float,
        days: int,
        end_date: date | None = None,
    ) -> list[BodyLog]:
        rng = random.Random(self._seed)
        calibrated = CalibratedDynamicModel(bias_kcal=hidden_bias_kcal)
        trajectory = calibrated.simulate(
            profile=profile,
            daily_calories=reported_daily_calories,
            after_days=days - 1,
        )

        today = end_date or date.today()
        start_day = today - timedelta(days=days - 1)
        entries: list[BodyLog] = []
        for i in range(days):
            noisy_weight = round(
                max(25.0, trajectory.weights_kg[i] + rng.gauss(0.0, self._noise_std_kg)), 2
            )
            entries.append(
                BodyLog(
                    log_date=start_day + timedelta(days=i),
                    weight_kg=noisy_weight,
                    daily_calories=reported_daily_calories,
                    note="Demo synthetic log (simulated under-reporting)",
                )
            )
        return entries


class WeightPredictionEngine:
    """Facade orchestrating static, dynamic, and calibrated models polymorphically."""

    def __init__(
        self,
        static_model: WeightPredictionModel | None = None,
        dynamic_model: DynamicMetabolicModel | None = None,
        calibrator: ResidualBiasCalibrator | None = None,
    ) -> None:
        self._static_model = static_model or StaticLinearModel()
        self._dynamic_model = dynamic_model or DynamicMetabolicModel()
        self._calibrator = calibrator or ResidualBiasCalibrator(metabolic_model=self._dynamic_model)

    @staticmethod
    def _evaluate_safety_warning(daily_calories: float, bmr: float, tdee: float) -> str | None:
        balance = daily_calories - tdee
        if daily_calories < bmr * 0.85:
            return (
                f"Planned intake ({round(daily_calories)} kcal) is significantly below your BMR "
                f"({round(bmr)} kcal), which may increase lean mass loss and fatigue."
            )
        if balance < -1000.0:
            return (
                f"Daily calorie deficit ({round(abs(balance))} kcal/day) exceeds 1,000 kcal/day; "
                "consider a milder 300-600 kcal/day deficit for sustainability."
            )
        if balance > 1000.0:
            return (
                f"Daily calorie surplus ({round(balance)} kcal/day) exceeds 1,000 kcal/day; "
                "consider a moderate 200-500 kcal/day surplus to minimize excess fat gain."
            )
        return None

    def predict(
        self,
        *,
        profile: UserProfile,
        daily_calories: float,
        after_days: int,
        historical_logs: Sequence[HistoricalLogPoint] = (),
        use_calibration: bool = True,
    ) -> dict[str, Any]:
        """Run Static Linear, Dynamic Metabolic, and Calibrated Dynamic models together."""
        static_traj = self._static_model.simulate(profile, daily_calories, after_days)
        dynamic_traj = self._dynamic_model.simulate(profile, daily_calories, after_days)

        calibration = (
            self._calibrator.estimate(profile=profile, logs=historical_logs)
            if use_calibration
            else CalibrationResult(
                applied=False,
                num_logs=len(historical_logs),
                num_intervals=max(0, len(historical_logs) - 1),
                estimated_bias_kcal=0.0,
                raw_mean_bias_kcal=0.0,
                shrinkage_weight=0.0,
                interpretation="Personal calibration disabled for this request.",
            )
        )

        calibrated_traj: SimulationTrajectory | None = None
        calibrated_target_calories: float | None = None
        if calibration.applied:
            calibrated_model = CalibratedDynamicModel(bias_kcal=calibration.estimated_bias_kcal)
            calibrated_traj = calibrated_model.simulate(profile, daily_calories, after_days)
            calibrated_target_calories = round(
                max(1200.0, profile.target_calories - calibration.estimated_bias_kcal), 1
            )

        active_traj = calibrated_traj if calibrated_traj is not None else dynamic_traj
        daily_balance = daily_calories - profile.tdee
        safety_warning = self._evaluate_safety_warning(daily_calories, profile.bmr, profile.tdee)

        trajectory = [
            {
                "day": day,
                "static_weight_kg": round(static_traj.weights_kg[day], 2),
                "dynamic_weight_kg": round(dynamic_traj.weights_kg[day], 2),
                "calibrated_weight_kg": (
                    round(calibrated_traj.weights_kg[day], 2)
                    if calibrated_traj is not None
                    else None
                ),
                "dynamic_tdee_kcal": round(dynamic_traj.tdees_kcal[day], 1),
            }
            for day in range(after_days + 1)
        ]

        return {
            "bmi": round(profile.bmi, 2),
            "bmi_category": profile.bmi_category,
            "bmr": round(profile.bmr, 1),
            "tdee": round(profile.tdee, 1),
            "target_calories": round(profile.target_calories, 1),
            "calibrated_target_calories": calibrated_target_calories,
            "daily_energy_balance_kcal": round(daily_balance, 1),
            "static_predicted_weight": round(static_traj.final_weight_kg, 2),
            "dynamic_predicted_weight": round(dynamic_traj.final_weight_kg, 2),
            "calibrated_predicted_weight": (
                round(calibrated_traj.final_weight_kg, 2) if calibrated_traj is not None else None
            ),
            "weight_delta_dynamic": round(dynamic_traj.total_delta_kg, 2),
            "weekly_rate_dynamic_kg": round(dynamic_traj.weekly_rate_kg, 3),
            "weekly_rate_kg": round(active_traj.weekly_rate_kg, 2),
            "safety_warning": safety_warning,
            "suggestion": profile.bmi_suggestion,
            "food_group_servings": profile.food_group_servings(),
            "calibration": calibration.to_dict(),
            "trajectory": trajectory,
        }


# Default service singletons
default_prediction_engine = WeightPredictionEngine()
default_calibrator = ResidualBiasCalibrator()
default_demo_generator = DemoLogGenerator()


# ---------------------------------------------------------------------------
# Backwards-compatible functional wrappers delegating to the OOP domain/engine
# ---------------------------------------------------------------------------

def calculate_bmr(weight_kg: float, height_cm: float, age: int, gender: str) -> float:
    """Mifflin-St Jeor basal metabolic rate (kcal/day)."""
    return UserProfile(height_cm=height_cm, weight_kg=weight_kg, age=age, gender=gender).bmr


def calculate_tdee(bmr: float, activity_level: str) -> float:
    """Total Daily Energy Expenditure (kcal/day)."""
    return bmr * ACTIVITY_MULTIPLIERS[activity_level]


def calculate_bmi(weight_kg: float, height_cm: float) -> float:
    return UserProfile(height_cm=height_cm, weight_kg=weight_kg, age=25).bmi


def classify_bmi(bmi: float) -> tuple[str, str]:
    """Continuous WHO BMI classification without boundary gaps."""
    from app.domain.entities import classify_bmi_value

    return classify_bmi_value(bmi)


def compute_food_group_servings(target_calories: float) -> dict[str, float]:
    """Six-food-group daily serving estimates referenced to Taiwan HPA guidelines."""
    return UserProfile(height_cm=170.0, weight_kg=65.0, age=25).food_group_servings(target_calories)


def predict_static_linear(
    weight_kg: float,
    tdee_initial: float,
    daily_calories: float,
    after_days: int,
) -> list[float]:
    """Baseline model: fixed TDEE linear weight projection (day 0..after_days)."""
    daily_delta_kg = (daily_calories - tdee_initial) / KCAL_PER_KG
    return [weight_kg + daily_delta_kg * day for day in range(after_days + 1)]


def predict_dynamic_daily(
    weight_kg: float,
    height_cm: float,
    age: int,
    gender: str,
    activity_level: str,
    daily_calories: float,
    after_days: int,
    calorie_bias_kcal: float = 0.0,
) -> tuple[list[float], list[float]]:
    """Day-by-day dynamic energy balance simulation delegating to `DynamicMetabolicModel`."""
    profile = UserProfile(
        height_cm=height_cm,
        weight_kg=weight_kg,
        age=age,
        gender=gender,
        activity_level=activity_level,
    )
    traj = DynamicMetabolicModel().simulate(
        profile=profile,
        daily_calories=daily_calories,
        after_days=after_days,
        calorie_bias_kcal=calorie_bias_kcal,
    )
    return list(traj.weights_kg), list(traj.tdees_kcal)


def estimate_metabolic_bias(
    logs: Sequence[HistoricalLogPoint],
    height_cm: float,
    age: int,
    gender: str,
    activity_level: str,
    shrinkage_k: float = 10.0,
    max_abs_bias: float = 800.0,
) -> dict[str, float | int | bool | str]:
    """Estimate hidden daily calorie bias delegating to `ResidualBiasCalibrator`."""
    ref_weight = logs[0].weight_kg if logs else 70.0
    profile = UserProfile(
        height_cm=height_cm,
        weight_kg=ref_weight,
        age=age,
        gender=gender,
        activity_level=activity_level,
    )
    calibrator = ResidualBiasCalibrator(shrinkage_k=shrinkage_k, max_abs_bias=max_abs_bias)
    return calibrator.estimate(profile=profile, logs=logs).to_dict()


def run_weight_prediction(
    *,
    height_cm: float,
    weight_kg: float,
    age: int,
    gender: str,
    activity_level: str,
    goal: str,
    daily_calories: float,
    after_days: int,
    historical_logs: Sequence[HistoricalLogPoint] = (),
    use_calibration: bool = True,
) -> dict[str, Any]:
    """Run Static, Dynamic, and Calibrated models delegating to `WeightPredictionEngine`."""
    profile = UserProfile(
        height_cm=height_cm,
        weight_kg=weight_kg,
        age=age,
        gender=gender,
        activity_level=activity_level,
        goal=goal,
    )
    return default_prediction_engine.predict(
        profile=profile,
        daily_calories=daily_calories,
        after_days=after_days,
        historical_logs=historical_logs,
        use_calibration=use_calibration,
    )
