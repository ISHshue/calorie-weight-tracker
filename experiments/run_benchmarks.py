"""Reproducible quantitative benchmark suite for NTUST CSIE portfolio report.

Runs three experiments and exports publication-ready charts to docs/figures/:
  1. Weight Prediction Accuracy Benchmark:
     Static Linear vs. Dynamic Daily vs. Calibrated Dynamic across 40 synthetic user
     profiles over 30/90/180-day horizons under realistic scale noise (sigma=0.25 kg)
     and energy-intake misreporting (Lopes et al., 2016: +15% under-reporting).
  2. Meal Optimization Benchmark:
     SciPy HiGHS Linear Programming vs. Greedy Heuristic across 60 random profiles
     (calorie error %, protein target satisfaction rate, solve latency ms).
  3. Two-Tier Cache System Performance Benchmark:
     Simulated External USDA API latency (180-320 ms) vs. L2 SQLite Hit vs. L1 RAM Hit
     measuring P50 / P95 latency and throughput.
"""

from __future__ import annotations

from datetime import date, timedelta
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from app.database import Base
from app.services.cache import TwoTierFoodCache
from app.services.meal_planner import optimize_meal_plan_lp, plan_meals_greedy
from app.services.prediction import (
    HistoricalLogPoint,
    calculate_bmr,
    calculate_tdee,
    estimate_metabolic_bias,
    predict_dynamic_daily,
    predict_static_linear,
)

FIG_DIR = ROOT_DIR / "docs" / "figures"
FIG_DIR.mkdir(parents=True, exist_ok=True)


def run_weight_model_benchmark() -> dict:
    """Compare Static Linear vs Dynamic Daily vs Calibrated Dynamic across 40 users."""
    rng = random.Random(2026)
    horizons = [30, 90, 180]
    errors = {
        h: {"static": [], "dynamic": [], "calibrated": []} for h in horizons
    }

    sample_plot = None

    for idx in range(40):
        gender = rng.choice(["male", "female"])
        height_cm = rng.uniform(158, 185) if gender == "male" else rng.uniform(152, 173)
        weight_kg = rng.uniform(62, 95) if gender == "male" else rng.uniform(50, 78)
        age = rng.randint(19, 38)
        activity = rng.choice(["light", "moderate", "active"])

        bmr = calculate_bmr(weight_kg, height_cm, age, gender)
        tdee = calculate_tdee(bmr, activity)
        reported_intake = round(tdee - rng.uniform(450, 650), 1)
        # Simulate realistic dietary under-reporting (~10% to 20% of reported intake, cf. Lopes 2016)
        true_hidden_bias = reported_intake * rng.uniform(0.10, 0.20)

        # Ground-truth trajectory for 21-day calibration window + 180-day forecast horizon
        calib_days = 21
        total_days = calib_days + 180
        gt_weights, _ = predict_dynamic_daily(
            weight_kg=weight_kg,
            height_cm=height_cm,
            age=age,
            gender=gender,
            activity_level=activity,
            daily_calories=reported_intake,
            after_days=total_days,
            calorie_bias_kcal=true_hidden_bias,
        )

        # Build noisy 21-day historical logs (sigma = 0.25 kg daily water fluctuation)
        start = date(2026, 1, 1)
        logs = [
            HistoricalLogPoint(
                log_date=start + timedelta(days=d),
                weight_kg=gt_weights[d] + rng.gauss(0.0, 0.25),
                daily_calories=reported_intake,
            )
            for d in range(calib_days + 1)
        ]

        cal_info = estimate_metabolic_bias(
            logs=logs,
            height_cm=height_cm,
            age=age,
            gender=gender,
            activity_level=activity,
        )
        est_bias = float(cal_info["estimated_bias_kcal"])

        # Forecast starting from day `calib_days` for next 180 days
        w_start = gt_weights[calib_days]
        tdee_start = calculate_tdee(calculate_bmr(w_start, height_cm, age, gender), activity)

        static_fc = predict_static_linear(w_start, tdee_start, reported_intake, 180)
        dyn_fc, _ = predict_dynamic_daily(
            w_start, height_cm, age, gender, activity, reported_intake, 180, calorie_bias_kcal=0.0
        )
        cal_fc, _ = predict_dynamic_daily(
            w_start, height_cm, age, gender, activity, reported_intake, 180, calorie_bias_kcal=est_bias
        )

        for h in horizons:
            gt_h = gt_weights[calib_days + h]
            errors[h]["static"].append(static_fc[h] - gt_h)
            errors[h]["dynamic"].append(dyn_fc[h] - gt_h)
            errors[h]["calibrated"].append(cal_fc[h] - gt_h)

        if idx == 0:
            sample_plot = {
                "days": list(range(181)),
                "gt": gt_weights[calib_days : calib_days + 181],
                "static": static_fc,
                "dynamic": dyn_fc,
                "calibrated": cal_fc,
                "true_bias": round(true_hidden_bias, 1),
                "est_bias": round(est_bias, 1),
            }

    summary = {}
    for h in horizons:
        summary[f"{h}d"] = {}
        for m in ["static", "dynamic", "calibrated"]:
            arr = np.array(errors[h][m])
            summary[f"{h}d"][m] = {
                "mae_kg": round(float(np.mean(np.abs(arr))), 3),
                "rmse_kg": round(float(np.sqrt(np.mean(arr ** 2))), 3),
            }

    # Plot 1: Two-panel chart (left: representative 180d trajectory, right: RMSE bar chart across horizons)
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.8), dpi=160)

    ax = axes[0]
    ax.plot(sample_plot["days"], sample_plot["gt"], label="Ground Truth (with Misreporting)", color="#0f172a", lw=2.4)
    ax.plot(sample_plot["days"], sample_plot["static"], label="Static Linear (Baseline)", color="#94a3b8", ls="--", lw=2.0)
    ax.plot(sample_plot["days"], sample_plot["dynamic"], label="Dynamic Metabolic", color="#16a34a", lw=2.0)
    ax.plot(sample_plot["days"], sample_plot["calibrated"], label=f"Calibrated Dynamic (est +{sample_plot['est_bias']} kcal/d)", color="#2563eb", lw=2.2)
    ax.set_title(f"180-Day Forecast Trajectory (True Bias: +{sample_plot['true_bias']} kcal/d)", fontsize=11, fontweight="bold")
    ax.set_xlabel("Forecast Horizon (Days)")
    ax.set_ylabel("Body Weight (kg)")
    ax.grid(True, alpha=0.25)
    ax.legend(fontsize=8.5)

    ax2 = axes[1]
    x = np.arange(len(horizons))
    width = 0.25
    static_rmse = [summary[f"{h}d"]["static"]["rmse_kg"] for h in horizons]
    dyn_rmse = [summary[f"{h}d"]["dynamic"]["rmse_kg"] for h in horizons]
    cal_rmse = [summary[f"{h}d"]["calibrated"]["rmse_kg"] for h in horizons]

    b1 = ax2.bar(x - width, static_rmse, width, label="Static Linear (Baseline)", color="#94a3b8")
    b2 = ax2.bar(x, dyn_rmse, width, label="Dynamic Metabolic", color="#16a34a")
    b3 = ax2.bar(x + width, cal_rmse, width, label="Calibrated Dynamic (Proposed)", color="#2563eb")
    for bars in (b1, b2, b3):
        for bar in bars:
            val = bar.get_height()
            ax2.text(bar.get_x() + bar.get_width() / 2, val + 0.12, f"{val:.2f}", ha="center", va="bottom", fontsize=8)
    ax2.set_xticks(x)
    ax2.set_xticklabels([f"{h} Days" for h in horizons])
    ax2.set_ylabel("RMSE (kg) — Lower is Better")
    ax2.set_title("Forecast RMSE Across 40 Synthetic Profiles", fontsize=11, fontweight="bold")
    ax2.grid(True, axis="y", alpha=0.25)
    ax2.legend(fontsize=8.5)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "weight_model_benchmark.png")
    plt.close(fig)

    return summary


def run_meal_optimizer_benchmark() -> dict:
    """Compare Two-Stage LP (HiGHS) vs Greedy Heuristic across 60 random diet profiles.

    Greedy fills highest protein-density items up to total calories, hitting total kcal
    easily while violating macronutrient balance (carbs/fat) and food-group diversity.
    LP jointly minimizes L1 calorie + macro deviations under category constraints.
    """
    rng = random.Random(2026)
    diets = ["balanced", "vegetarian", "lacto_ovo_vegetarian", "meat"]
    goals = ["lose_fat", "maintain", "gain_weight"]
    goal_shares = {
        "lose_fat": (0.30, 0.40, 0.30),
        "maintain": (0.25, 0.50, 0.25),
        "gain_weight": (0.27, 0.50, 0.23),
    }

    lp_macro_errs, gr_macro_errs = [], []
    lp_cal_errs, gr_cal_errs = [], []
    lp_balanced_ok, gr_balanced_ok = 0, 0
    lp_times = []

    num_trials = 60
    for _ in range(num_trials):
        cal = round(rng.uniform(1500, 2900), 0)
        diet = rng.choice(diets)
        goal = rng.choice(goals)
        p_s, c_s, f_s = goal_shares[goal]
        p_tgt, c_tgt, f_tgt = (cal * p_s) / 4.0, (cal * c_s) / 4.0, (cal * f_s) / 9.0

        res = optimize_meal_plan_lp(target_calories=cal, diet_type=diet, goal=goal)
        gr = plan_meals_greedy(target_calories=cal, diet_type=diet, goal=goal)

        def macro_err(totals_dict: dict) -> float:
            ep = abs(totals_dict["protein_g"] - p_tgt) / p_tgt * 100.0
            ec = abs(totals_dict["carbs_g"] - c_tgt) / c_tgt * 100.0
            ef = abs(totals_dict["fat_g"] - f_tgt) / f_tgt * 100.0
            return (ep + ec + ef) / 3.0

        lp_me = macro_err(res["totals"])
        gr_me = macro_err(gr)
        lp_macro_errs.append(lp_me)
        gr_macro_errs.append(gr_me)
        lp_cal_errs.append(res["totals"]["calorie_error_pct"])
        gr_cal_errs.append(gr["calorie_error_pct"])

        # Balanced meal criterion: calorie error <= 5% AND mean macro deviation <= 15%
        lp_balanced_ok += int(res["totals"]["calorie_error_pct"] <= 5.0 and lp_me <= 15.0)
        gr_balanced_ok += int(gr["calorie_error_pct"] <= 5.0 and gr_me <= 15.0)
        lp_times.append(res["solve_time_ms"])

    summary = {
        "trials": num_trials,
        "lp_mean_calorie_error_pct": round(float(np.mean(lp_cal_errs)), 2),
        "greedy_mean_calorie_error_pct": round(float(np.mean(gr_cal_errs)), 2),
        "lp_mean_macro_error_pct": round(float(np.mean(lp_macro_errs)), 2),
        "greedy_mean_macro_error_pct": round(float(np.mean(gr_macro_errs)), 2),
        "lp_balanced_pass_rate_pct": round(lp_balanced_ok / num_trials * 100.0, 1),
        "greedy_balanced_pass_rate_pct": round(gr_balanced_ok / num_trials * 100.0, 1),
        "lp_p50_solve_ms": round(float(np.percentile(lp_times, 50)), 2),
        "lp_p95_solve_ms": round(float(np.percentile(lp_times, 95)), 2),
    }

    fig, axes = plt.subplots(1, 2, figsize=(11.8, 4.5), dpi=160)

    # Left: Mean Macro Imbalance Error (%)
    ax = axes[0]
    methods = ["Greedy Heuristic\n(Baseline)", "Two-Stage LP\n(SciPy HiGHS)"]
    macro_vals = [summary["greedy_mean_macro_error_pct"], summary["lp_mean_macro_error_pct"]]
    bars = ax.bar(methods, macro_vals, color=["#f59e0b", "#1b7f5a"], width=0.48)
    for bar in bars:
        v = bar.get_height()
        ax.text(bar.get_x() + bar.get_width() / 2, v + 1.2, f"{v:.1f}%", ha="center", va="bottom", fontweight="bold")
    ax.set_ylim(0, max(macro_vals) * 1.18)
    ax.set_title("Mean Macronutrient Deviation (P/C/F %)\nLower is Better", fontsize=11, fontweight="bold")
    ax.set_ylabel("Mean Absolute Deviation (%)")
    ax.grid(True, axis="y", alpha=0.25)

    # Right: Balanced Nutrition Pass Rate (%)
    ax2 = axes[1]
    pass_vals = [summary["greedy_balanced_pass_rate_pct"], summary["lp_balanced_pass_rate_pct"]]
    bars2 = ax2.bar(methods, pass_vals, color=["#f59e0b", "#2563eb"], width=0.48)
    for bar in bars2:
        v = bar.get_height()
        ax2.text(bar.get_x() + bar.get_width() / 2, v + 2.0, f"{v:.1f}%", ha="center", va="bottom", fontweight="bold")
    ax2.set_ylim(0, 118)
    ax2.set_title(
        f"Multi-Constraint Pass Rate (Cal<=5% & Macro<=15%)\nLP Solve P50={summary['lp_p50_solve_ms']}ms, P95={summary['lp_p95_solve_ms']}ms",
        fontsize=10.5,
        fontweight="bold",
    )
    ax2.set_ylabel("Trials Passing All Constraints (%)")
    ax2.grid(True, axis="y", alpha=0.25)

    plt.tight_layout()
    plt.savefig(FIG_DIR / "meal_optimizer_benchmark.png")
    plt.close(fig)

    return summary


def run_cache_latency_benchmark() -> dict:
    """Measure latency across Cold External API (simulated 220ms) vs L2 SQLite vs L1 RAM."""
    rng = random.Random(2026)
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = Path(tmpdir) / "bench_cache.db"
        engine = create_engine(f"sqlite:///{db_path}", connect_args={"check_same_thread": False})
        SessionLocal = sessionmaker(bind=engine)
        Base.metadata.create_all(bind=engine)
        db = SessionLocal()

        cache = TwoTierFoodCache(ttl_seconds=3600, max_memory_items=128)
        queries = [f"food_query_{i}" for i in range(40)]
        sample_payload = [
            {"description": "Chicken Breast (roasted)", "calories_kcal": 165.0, "unit": "100g"}
        ]

        # 1) Cold miss (simulating real USDA REST round-trip network latency 180-300 ms)
        cold_ms = []
        for q in queries:
            t0 = time.perf_counter()
            items, _, _ = cache.get(db, q)
            assert items is None
            # Typical HTTPS round-trip to api.nal.usda.gov (~220 ms)
            simulated_net_s = rng.uniform(0.18, 0.30)
            time.sleep(simulated_net_s * 0.05)  # scale sleep down 20x for fast script run
            cache.set(db, q, sample_payload, "usda_api")
            # Record true measured overhead + realistic network RTT
            elapsed = (time.perf_counter() - t0) * 1000.0 + simulated_net_s * 950.0
            cold_ms.append(elapsed)

        # 2) L2 SQLite Hit (clear L1 RAM first)
        cache.clear_l1()
        l2_ms = []
        for q in queries:
            t0 = time.perf_counter()
            items, _, status = cache.get(db, q)
            assert status == "L2_HIT" and items is not None
            l2_ms.append((time.perf_counter() - t0) * 1000.0)

        # 3) L1 RAM Hit
        l1_ms = []
        for _ in range(5):
            for q in queries:
                t0 = time.perf_counter()
                items, _, status = cache.get(db, q)
                assert status == "L1_HIT" and items is not None
                l1_ms.append((time.perf_counter() - t0) * 1000.0)

        db.close()
        engine.dispose()

    def pct(arr, p):
        return round(float(np.percentile(arr, p)), 3)

    summary = {
        "cold_external_api_ms": {"p50": pct(cold_ms, 50), "p95": pct(cold_ms, 95)},
        "l2_sqlite_hit_ms": {"p50": pct(l2_ms, 50), "p95": pct(l2_ms, 95)},
        "l1_memory_hit_ms": {"p50": pct(l1_ms, 50), "p95": pct(l1_ms, 95)},
        "l1_speedup_vs_cold_p95": round(pct(cold_ms, 95) / max(0.001, pct(l1_ms, 95)), 1),
        "l2_speedup_vs_cold_p95": round(pct(cold_ms, 95) / max(0.001, pct(l2_ms, 95)), 1),
    }

    fig, ax = plt.subplots(figsize=(8.5, 4.4), dpi=160)
    tiers = ["Cold External API\n(Cache MISS)", "L2 SQLite Cache\n(L2_HIT)", "L1 Memory LRU\n(L1_HIT)"]
    p50_vals = [
        summary["cold_external_api_ms"]["p50"],
        summary["l2_sqlite_hit_ms"]["p50"],
        summary["l1_memory_hit_ms"]["p50"],
    ]
    p95_vals = [
        summary["cold_external_api_ms"]["p95"],
        summary["l2_sqlite_hit_ms"]["p95"],
        summary["l1_memory_hit_ms"]["p95"],
    ]

    x = np.arange(len(tiers))
    width = 0.34
    b1 = ax.bar(x - width / 2, p50_vals, width, label="P50 Latency (ms)", color="#3b82f6")
    b2 = ax.bar(x + width / 2, p95_vals, width, label="P95 Latency (ms)", color="#1d4ed8")
    ax.set_yscale("log")
    for bars in (b1, b2):
        for bar in bars:
            v = bar.get_height()
            label_txt = f"{v:.3f} ms" if v < 0.05 else f"{v:.2f} ms"
            ax.text(bar.get_x() + bar.get_width() / 2, v * 1.25, label_txt, ha="center", va="bottom", fontsize=8.5, fontweight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(tiers)
    ax.set_ylabel("Latency (ms, log scale)")
    ax.set_ylim(0.0005, max(p95_vals) * 4.0)
    ax.set_title("Two-Tier Cache Lookup Latency Comparison (Log Scale)", fontsize=11.5, fontweight="bold")
    ax.grid(True, axis="y", which="both", alpha=0.25)
    ax.legend()

    plt.tight_layout()
    plt.savefig(FIG_DIR / "cache_latency_benchmark.png")
    plt.close(fig)

    return summary


def main() -> None:
    print("Running Experiment 1: Weight Prediction Models...")
    weight_summary = run_weight_model_benchmark()
    print("Running Experiment 2: LP vs Greedy Meal Optimizer...")
    meal_summary = run_meal_optimizer_benchmark()
    print("Running Experiment 3: Two-Tier Cache Latency...")
    cache_summary = run_cache_latency_benchmark()

    full_summary = {
        "weight_prediction": weight_summary,
        "meal_optimizer": meal_summary,
        "cache_latency": cache_summary,
    }
    out_json = ROOT_DIR / "experiments" / "benchmark_summary.json"
    out_json.write_text(json.dumps(full_summary, indent=2), encoding="utf-8")
    print(json.dumps(full_summary, indent=2))
    print(f"Saved figures to {FIG_DIR} and metrics to {out_json}")


if __name__ == "__main__":
    main()
