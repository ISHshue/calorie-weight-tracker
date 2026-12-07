"""End-to-end FastAPI integration tests covering endpoints, validation, persistence, and caching."""


def test_health_and_dashboard_render(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert "X-Process-Time-Ms" in resp.headers

    html = client.get("/")
    assert html.status_code == 200
    assert "Calorie & Weight Analytics Engine" in html.text


def test_predict_validation_rejects_invalid_inputs(client):
    bad_payload = {
        "height_cm": -170,
        "weight_kg": 0,
        "age": 22,
        "daily_calories": 2000,
        "after_days": 30,
    }
    resp = client.post("/api/v1/predict", json=bad_payload)
    assert resp.status_code == 422


def test_full_log_seed_calibration_and_prediction_flow(client):
    # 1) Seed 14 days of demo logs with +280 kcal/day hidden bias
    seed_resp = client.post(
        "/api/v1/logs/seed-demo",
        json={
            "height_cm": 172,
            "start_weight_kg": 75,
            "age": 22,
            "gender": "male",
            "activity_level": "moderate",
            "reported_daily_calories": 1900,
            "hidden_bias_kcal": 280,
            "days": 14,
        },
    )
    assert seed_resp.status_code == 200
    assert len(seed_resp.json()) == 14

    # 2) Run prediction -> calibration should be applied and persisted
    pred_resp = client.post(
        "/api/v1/predict",
        json={
            "height_cm": 172,
            "weight_kg": 75,
            "age": 22,
            "gender": "male",
            "activity_level": "moderate",
            "diet_type": "balanced",
            "goal": "lose_fat",
            "daily_calories": 1900,
            "after_days": 60,
            "use_calibration": True,
        },
    )
    assert pred_resp.status_code == 200
    data = pred_resp.json()
    assert data["calibration"]["applied"] is True
    assert data["calibrated_predicted_weight"] > data["dynamic_predicted_weight"]
    assert len(data["trajectory"]) == 61

    # 3) Persisted prediction history has 1 row
    hist = client.get("/api/v1/predictions").json()
    assert len(hist) == 1


def test_lp_meal_plan_endpoint(client):
    resp = client.post(
        "/api/v1/meal-plan",
        json={"target_calories": 1800, "diet_type": "vegetarian", "goal": "lose_fat"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "optimal"
    assert len(data["items"]) >= 3
    assert data["totals"]["calorie_error_pct"] <= 5.0


def test_food_search_cache_miss_then_hit_and_history(client):
    r1 = client.post("/api/v1/foods/search", json={"food_name": "chicken"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["cache_status"] == "MISS"
    assert len(d1["items"]) >= 1

    r2 = client.post("/api/v1/foods/search", json={"food_name": "chicken"})
    assert r2.status_code == 200
    d2 = r2.json()
    assert d2["cache_status"] == "L1_HIT"

    # Save first food item to history
    save_resp = client.post(
        "/api/v1/foods/history",
        json={
            "keyword": "chicken",
            "food_name": d1["items"][0]["description"],
            "calories_kcal": d1["items"][0]["calories_kcal"],
            "unit": "100g",
            "source": d1["source"],
        },
    )
    assert save_resp.status_code == 201
    history = client.get("/api/v1/foods/history").json()
    assert len(history) == 1

    metrics = client.get("/api/v1/metrics").json()
    assert metrics["cache"]["l1_hits"] >= 1
    assert metrics["database"]["food_history_count"] == 1
