"""End-to-end FastAPI integration tests covering endpoints, validation, persistence, and caching."""


def test_health_and_dashboard_render(client):
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert "X-Process-Time-Ms" in resp.headers

    html = client.get("/")
    assert html.status_code == 200
    assert "Calorie &amp; Weight Tracker" in html.text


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
    assert metrics["requests"]["api_requests"] >= 1


def test_bilingual_search_and_l1_flush_triggers_l2_hit(client):
    r1 = client.post("/api/v1/foods/search", json={"food_name": "雞胸肉"})
    assert r1.status_code == 200
    d1 = r1.json()
    assert d1["cache_status"] == "MISS"
    assert d1["items"][0]["description"] == "Chicken Breast (roasted)"
    assert d1["items"][0]["name_zh"] == "烤雞胸肉"

    r2 = client.post("/api/v1/foods/search", json={"food_name": "雞胸肉"})
    assert r2.json()["cache_status"] == "L1_HIT"

    flush = client.post("/api/v1/foods/cache/clear-l1")
    assert flush.status_code == 200
    assert flush.json()["cache"]["l1_size"] == 0

    r3 = client.post("/api/v1/foods/search", json={"food_name": "雞胸肉"})
    assert r3.status_code == 200
    assert r3.json()["cache_status"] == "L2_HIT"


def test_log_analysis_and_delete_endpoints(client):
    client.post(
        "/api/v1/logs/seed-demo",
        json={"height_cm": 172, "start_weight_kg": 75, "age": 22, "days": 10},
    )
    analysis_resp = client.get("/api/v1/logs/analysis?height_cm=172&age=22&gender=male&activity_level=moderate")
    assert analysis_resp.status_code == 200
    analysis = analysis_resp.json()
    assert analysis["calibration"]["applied"] is True
    assert len(analysis["points"]) == 10

    # Create and delete prediction history item
    pred_resp = client.post(
        "/api/v1/predict",
        json={"height_cm": 172, "weight_kg": 75, "age": 22, "daily_calories": 1900, "after_days": 30},
    )
    assert pred_resp.status_code == 200
    hist = client.get("/api/v1/predictions").json()
    assert len(hist) == 1
    del_resp = client.delete(f"/api/v1/predictions/{hist[0]['id']}")
    assert del_resp.status_code == 204
    assert client.get("/api/v1/predictions").json() == []

    # Create and delete food history item
    fh = client.post(
        "/api/v1/foods/history",
        json={"keyword": "鮭魚", "food_name": "Atlantic Salmon (baked)", "calories_kcal": 206},
    ).json()
    assert client.delete(f"/api/v1/foods/history/{fh['id']}").status_code == 204


def test_meal_plan_exclude_foods_endpoint(client):
    resp = client.post(
        "/api/v1/meal-plan",
        json={
            "target_calories": 1900,
            "diet_type": "balanced",
            "goal": "lose_fat",
            "exclude_foods": ["Chicken", "Almonds"],
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert all("chicken" not in it["name"].lower() for it in data["items"])
    assert data["totals"]["mean_macro_error_pct"] <= 10.0

    bad = client.post(
        "/api/v1/meal-plan",
        json={
            "target_calories": 1900,
            "diet_type": "balanced",
            "exclude_foods": ["Whole Grains", "Protein", "Dairy", "Vegetables", "Fruits", "Oils"],
        },
    )
    assert bad.status_code == 422
