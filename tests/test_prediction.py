"""Unit tests for BMR/TDEE, BMI boundaries, dynamic daily simulation, and residual calibration."""

from datetime import date, timedelta
import random

import pytest

from app.services.prediction import (
    HistoricalLogPoint,
    calculate_bmi,
    calculate_bmr,
    calculate_tdee,
    classify_bmi,
    estimate_metabolic_bias,
    predict_dynamic_daily,
    predict_static_linear,
    run_weight_prediction,
)


def test_bmr_and_tdee_formulas():
    bmr_male = calculate_bmr(weight_kg=75, height_cm=175, age=22, gender="male")
    bmr_female = calculate_bmr(weight_kg=60, height_cm=165, age=22, gender="female")
    assert bmr_male == pytest.approx(9.99 * 75 + 6.25 * 175 - 4.92 * 22 + 5.0)
    assert bmr_female == pytest.approx(9.99 * 60 + 6.25 * 165 - 4.92 * 22 - 161.0)
    assert calculate_tdee(bmr_male, "moderate") == pytest.approx(bmr_male * 1.55)


@pytest.mark.parametrize(
    ("bmi_val", "expected_cat"),
    [
        (17.2, "underweight"),
        (18.5, "normal"),
        (24.95, "normal"),  # boundary check for [24.9, 25.0)
        (25.0, "overweight"),
        (29.95, "overweight"),
        (30.0, "obese"),
    ],
)
def test_bmi_classification_no_boundary_gaps(bmi_val, expected_cat):
    category, _ = classify_bmi(bmi_val)
    assert category == expected_cat


def test_static_linear_is_strictly_linear_in_days():
    """Static linear baseline should scale linearly with forecast horizon."""
    tdee = 2400.0
    intake = 1900.0  # -500 kcal/day deficit
    traj = predict_static_linear(weight_kg=80.0, tdee_initial=tdee, daily_calories=intake, after_days=30)
    assert len(traj) == 31
    assert traj[0] == pytest.approx(80.0)
    expected_30d = 80.0 - (500.0 * 30.0) / 7700.0
    assert traj[30] == pytest.approx(expected_30d)


def test_dynamic_model_exhibits_metabolic_adaptation():
    """Over 120 days in a deficit, dynamic TDEE drops so weight loss slows compared to static linear."""
    bmr = calculate_bmr(85.0, 175.0, 25, "male")
    tdee = calculate_tdee(bmr, "moderate")
    static_traj = predict_static_linear(85.0, tdee, 1800.0, 120)
    dyn_traj, dyn_tdees = predict_dynamic_daily(85.0, 175.0, 25, "male", "moderate", 1800.0, 120)

    # Dynamic TDEE decreases as weight decreases
    assert dyn_tdees[-1] < dyn_tdees[0]
    # Therefore dynamic model predicts less extreme loss than static linear
    assert dyn_traj[-1] > static_traj[-1]
    assert dyn_traj[-1] < 85.0


def test_residual_calibration_recovers_hidden_bias_under_noise():
    """Given 21 days of noisy logs with +300 kcal/day hidden under-reporting, calibration recovers positive bias."""
    rng = random.Random(123)
    true_bias = 300.0
    true_w, _ = predict_dynamic_daily(
        weight_kg=78.0,
        height_cm=174.0,
        age=23,
        gender="male",
        activity_level="moderate",
        daily_calories=1900.0,
        after_days=20,
        calorie_bias_kcal=true_bias,
    )
    start = date(2026, 1, 1)
    logs = [
        HistoricalLogPoint(
            log_date=start + timedelta(days=i),
            weight_kg=true_w[i] + rng.gauss(0.0, 0.20),
            daily_calories=1900.0,
        )
        for i in range(21)
    ]

    cal = estimate_metabolic_bias(logs, height_cm=174.0, age=23, gender="male", activity_level="moderate")
    assert cal["applied"] is True
    # Shrinkage pulls estimate gently toward 0, so expect roughly 120..320 kcal/day
    assert 120.0 <= float(cal["estimated_bias_kcal"]) <= 350.0


def test_calibration_requires_minimum_logs():
    logs = [
        HistoricalLogPoint(date(2026, 1, 1), 75.0, 2000.0),
        HistoricalLogPoint(date(2026, 1, 2), 74.9, 2000.0),
    ]
    res = run_weight_prediction(
        height_cm=172.0,
        weight_kg=75.0,
        age=22,
        gender="male",
        activity_level="moderate",
        goal="lose_fat",
        daily_calories=1900.0,
        after_days=30,
        historical_logs=logs,
    )
    assert res["calibration"]["applied"] is False
    assert res["calibrated_predicted_weight"] is None
    assert calculate_bmi(75.0, 172.0) == pytest.approx(res["bmi"], abs=0.02)
