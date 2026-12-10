// Safe DOM utilities & interactive dashboard logic (zero innerHTML XSS, clean Chart.js lifecycle)

let trajectoryChart = null;
let foodGroupChart = null;
let lastFoodSearchItems = [];
let lastFoodSearchMeta = { query: "", source: "local" };

function setBanner(elId, message, variant = "ok") {
  const el = document.getElementById(elId);
  if (!el) return;
  el.textContent = message;
  el.className = "banner" + (variant === "warn" ? " warn" : variant === "error" ? " error" : "");
  el.style.display = message ? "block" : "none";
}

function makeCell(text) {
  const td = document.createElement("td");
  td.textContent = String(text ?? "");
  return td;
}

function clearElement(el) {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

// --- Tabs ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
    btn.classList.add("active");
    document.getElementById(btn.dataset.target).classList.add("active");
  });
});

// --- 1. Multi-model Weight Prediction ---
async function submitPrediction(event) {
  event.preventDefault();
  const payload = {
    height_cm: parseFloat(document.getElementById("height_cm").value),
    weight_kg: parseFloat(document.getElementById("weight_kg").value),
    age: parseInt(document.getElementById("age").value, 10),
    gender: document.getElementById("gender").value,
    activity_level: document.getElementById("activity_level").value,
    diet_type: document.getElementById("diet_type").value,
    goal: document.getElementById("goal").value,
    daily_calories: parseFloat(document.getElementById("daily_calories").value),
    after_days: parseInt(document.getElementById("after_days").value, 10),
    use_calibration: document.getElementById("use_calibration").checked,
  };

  try {
    const resp = await fetch("/api/v1/predict", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await resp.json();
    if (!resp.ok) {
      setBanner("predictBanner", `Validation Error: ${JSON.stringify(data.detail)}`, "error");
      return;
    }

    renderPredictionResult(data);
    await loadPredictionHistory();
    await loadSystemMetrics();
  } catch (err) {
    setBanner("predictBanner", `Request failed: ${err.message}`, "error");
  }
}

function renderPredictionResult(data) {
  document.getElementById("kpiBmi").textContent = `${data.bmi}`;
  document.getElementById("kpiBmiCat").textContent = data.bmi_category.toUpperCase();
  document.getElementById("kpiBmr").textContent = `${data.bmr} kcal`;
  document.getElementById("kpiTdee").textContent = `${data.tdee} kcal`;
  document.getElementById("kpiDynamic").textContent = `${data.dynamic_predicted_weight} kg`;
  document.getElementById("kpiStaticSub").textContent = `Static baseline: ${data.static_predicted_weight} kg`;

  const cal = data.calibration;
  if (cal.applied) {
    document.getElementById("kpiCalibrated").textContent = `${data.calibrated_predicted_weight} kg`;
    document.getElementById("kpiBiasSub").textContent = `Bias: ${cal.estimated_bias_kcal >= 0 ? "+" : ""}${cal.estimated_bias_kcal} kcal/d`;
  } else {
    document.getElementById("kpiCalibrated").textContent = "N/A";
    document.getElementById("kpiBiasSub").textContent = `${cal.num_logs} logs (need >=3)`;
  }

  setBanner("predictBanner", `${data.suggestion} | Calibration: ${cal.interpretation}`, "ok");

  // Trajectory comparison chart (destroy previous instance to avoid Chart.js canvas reuse bug!)
  const labels = data.trajectory.map((pt) => `Day ${pt.day}`);
  const datasets = [
    {
      label: "Static Linear (Baseline)",
      data: data.trajectory.map((pt) => pt.static_weight_kg),
      borderColor: "#94a3b8",
      borderDash: [6, 4],
      tension: 0.1,
      pointRadius: 0,
      borderWidth: 2,
    },
    {
      label: "Dynamic Metabolic Simulation",
      data: data.trajectory.map((pt) => pt.dynamic_weight_kg),
      borderColor: "#1b7f5a",
      backgroundColor: "rgba(27, 127, 90, 0.08)",
      tension: 0.25,
      pointRadius: 0,
      borderWidth: 2.5,
    },
  ];
  if (data.calibration.applied) {
    datasets.push({
      label: "Calibrated Dynamic (Personalized)",
      data: data.trajectory.map((pt) => pt.calibrated_weight_kg),
      borderColor: "#2563eb",
      tension: 0.25,
      pointRadius: 0,
      borderWidth: 2.5,
    });
  }

  const trajCtx = document.getElementById("trajectoryChart").getContext("2d");
  if (trajectoryChart) trajectoryChart.destroy();
  trajectoryChart = new Chart(trajCtx, {
    type: "line",
    data: { labels, datasets },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      scales: {
        y: { title: { display: true, text: "Weight (kg)" } },
      },
    },
  });

  // Food group servings bar chart
  const fgCtx = document.getElementById("foodGroupChart").getContext("2d");
  if (foodGroupChart) foodGroupChart.destroy();
  foodGroupChart = new Chart(fgCtx, {
    type: "bar",
    data: {
      labels: Object.keys(data.food_group_servings),
      datasets: [
        {
          label: `Recommended Daily Servings (${data.target_calories} kcal target)`,
          data: Object.values(data.food_group_servings),
          backgroundColor: [
            "rgba(245, 158, 11, 0.55)",
            "rgba(239, 68, 68, 0.55)",
            "rgba(59, 130, 246, 0.55)",
            "rgba(34, 197, 94, 0.55)",
            "rgba(168, 85, 247, 0.55)",
            "rgba(20, 184, 166, 0.55)",
          ],
          borderWidth: 1,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      scales: { y: { beginAtZero: true } },
    },
  });

  // Sync LP meal planner target calories for convenience
  document.getElementById("lp_target_calories").value = Math.round(data.target_calories);
  document.getElementById("lp_diet_type").value = document.getElementById("diet_type").value;
  document.getElementById("lp_goal").value = document.getElementById("goal").value;
}

async function loadPredictionHistory() {
  const resp = await fetch("/api/v1/predictions?limit=15");
  if (!resp.ok) return;
  const rows = await resp.json();
  const tbody = document.getElementById("predictionHistoryBody");
  clearElement(tbody);
  rows.forEach((r, idx) => {
    const tr = document.createElement("tr");
    tr.appendChild(makeCell(idx + 1));
    tr.appendChild(makeCell(`${r.height_cm} / ${r.weight_kg}`));
    tr.appendChild(makeCell(`${r.daily_calories} kcal (${r.after_days}d)`));
    tr.appendChild(makeCell(`${r.bmr} / ${r.tdee}`));
    tr.appendChild(makeCell(`${r.static_predicted_weight} kg`));
    tr.appendChild(makeCell(`${r.dynamic_predicted_weight} kg`));
    tr.appendChild(makeCell(r.calibrated_predicted_weight != null ? `${r.calibrated_predicted_weight} kg` : "—"));
    tbody.appendChild(tr);
  });
}

// --- 2. Historical Body Logs & Calibration ---
async function loadBodyLogs() {
  const resp = await fetch("/api/v1/logs");
  if (!resp.ok) return;
  const logs = await resp.json();
  const tbody = document.getElementById("bodyLogsBody");
  clearElement(tbody);
  logs.forEach((entry) => {
    const tr = document.createElement("tr");
    tr.appendChild(makeCell(entry.log_date));
    tr.appendChild(makeCell(`${entry.weight_kg} kg`));
    tr.appendChild(makeCell(`${entry.daily_calories} kcal`));
    tr.appendChild(makeCell(entry.note || "—"));
    const tdAct = document.createElement("td");
    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-outline";
    delBtn.style.padding = "4px 10px";
    delBtn.textContent = "Delete";
    delBtn.addEventListener("click", async () => {
      await fetch(`/api/v1/logs/${entry.id}`, { method: "DELETE" });
      await loadBodyLogs();
      await refreshCalibrationStatus();
    });
    tdAct.appendChild(delBtn);
    tr.appendChild(tdAct);
    tbody.appendChild(tr);
  });
  await refreshCalibrationStatus();
}

async function refreshCalibrationStatus() {
  const params = new URLSearchParams({
    height_cm: document.getElementById("height_cm").value || "172",
    age: document.getElementById("age").value || "22",
    gender: document.getElementById("gender").value || "male",
    activity_level: document.getElementById("activity_level").value || "moderate",
  });
  const resp = await fetch(`/api/v1/logs/calibration?${params.toString()}`);
  if (!resp.ok) return;
  const cal = await resp.json();
  setBanner(
    "calibrationBanner",
    cal.applied
      ? `Calibration Active (${cal.num_logs} logs, shrinkage w=${cal.shrinkage_weight}): Estimated Bias = ${cal.estimated_bias_kcal >= 0 ? "+" : ""}${cal.estimated_bias_kcal} kcal/day (raw: ${cal.raw_mean_bias_kcal} kcal/day). ${cal.interpretation}`
      : cal.interpretation,
    cal.applied ? "ok" : "warn"
  );
}

async function submitBodyLog(event) {
  event.preventDefault();
  const payload = {
    log_date: document.getElementById("log_date").value,
    weight_kg: parseFloat(document.getElementById("log_weight").value),
    daily_calories: parseFloat(document.getElementById("log_calories").value),
    note: document.getElementById("log_note").value.trim(),
  };
  const resp = await fetch("/api/v1/logs", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (resp.ok) {
    await loadBodyLogs();
    await loadSystemMetrics();
  }
}

async function seedDemoLogs() {
  const payload = {
    height_cm: parseFloat(document.getElementById("height_cm").value) || 172,
    start_weight_kg: parseFloat(document.getElementById("weight_kg").value) || 75,
    age: parseInt(document.getElementById("age").value, 10) || 22,
    gender: document.getElementById("gender").value || "male",
    activity_level: document.getElementById("activity_level").value || "moderate",
    reported_daily_calories: parseFloat(document.getElementById("daily_calories").value) || 1900,
    hidden_bias_kcal: 280.0,
    days: 14,
  };
  const resp = await fetch("/api/v1/logs/seed-demo", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (resp.ok) {
    await loadBodyLogs();
    await loadSystemMetrics();
  }
}

async function clearBodyLogs() {
  await fetch("/api/v1/logs", { method: "DELETE" });
  await loadBodyLogs();
  await loadSystemMetrics();
}

// --- 3. LP Meal Optimization ---
async function submitMealPlan(event) {
  event.preventDefault();
  const minProRaw = document.getElementById("lp_min_protein").value;
  const payload = {
    target_calories: parseFloat(document.getElementById("lp_target_calories").value),
    diet_type: document.getElementById("lp_diet_type").value,
    goal: document.getElementById("lp_goal").value,
    min_protein_g: minProRaw ? parseFloat(minProRaw) : null,
    max_items: parseInt(document.getElementById("lp_max_items").value, 10),
  };

  const resp = await fetch("/api/v1/meal-plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  const data = await resp.json();
  if (!resp.ok) {
    setBanner("lpBanner", `Error: ${JSON.stringify(data.detail)}`, "error");
    return;
  }

  setBanner(
    "lpBanner",
    `${data.solver} solved in ${data.solve_time_ms} ms | LP Calorie Error: ${data.totals.calorie_error_pct}% (Protein ${data.totals.protein_g}g / target ${data.totals.protein_target_g}g) vs. Greedy Baseline Error: ${data.greedy_baseline.calorie_error_pct}% (Protein ${data.greedy_baseline.protein_g}g)`,
    "ok"
  );

  const tbody = document.getElementById("lpItemsBody");
  clearElement(tbody);
  data.items.forEach((item) => {
    const tr = document.createElement("tr");
    tr.appendChild(makeCell(item.name));
    tr.appendChild(makeCell(item.category));
    tr.appendChild(makeCell(`${item.grams} g (${item.servings_100g}x)`));
    tr.appendChild(makeCell(`${item.calories_kcal} kcal`));
    tr.appendChild(makeCell(`${item.protein_g} g`));
    tr.appendChild(makeCell(`${item.carbs_g} g`));
    tr.appendChild(makeCell(`${item.fat_g} g`));
    tbody.appendChild(tr);
  });

  document.getElementById("lpTotalsSummary").textContent =
    `Total: ${data.totals.calories_kcal} kcal | Protein: ${data.totals.protein_g}g | Carbs: ${data.totals.carbs_g}g | Fat: ${data.totals.fat_g}g`;
}

// --- 4. USDA Food Search + Two-Tier Cache ---
async function searchFood(event) {
  event.preventDefault();
  const query = document.getElementById("foodQuery").value.trim();
  if (!query) return;

  const resp = await fetch("/api/v1/foods/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ food_name: query }),
  });
  const data = await resp.json();
  const select = document.getElementById("foodSelect");
  clearElement(select);

  if (!resp.ok) {
    setBanner("foodBanner", data.detail || "No results found.", "warn");
    document.getElementById("foodSelectWrap").style.display = "none";
    return;
  }

  lastFoodSearchItems = data.items;
  lastFoodSearchMeta = { query: data.query, source: data.source };

  const badge = document.getElementById("cacheStatusBadge");
  badge.textContent = `${data.cache_status} · ${data.latency_ms} ms · ${data.source}`;
  badge.className =
    "badge " +
    (data.cache_status === "L1_HIT"
      ? "badge-hit"
      : data.cache_status === "L2_HIT"
      ? "badge-l2"
      : "badge-miss");

  setBanner("foodBanner", `Found ${data.items.length} matching item(s). Select one to save to history.`, "ok");

  data.items.forEach((item, idx) => {
    const opt = document.createElement("option");
    opt.value = String(idx);
    opt.textContent = `${item.description} (${item.calories_kcal} kcal / ${item.unit})`;
    select.appendChild(opt);
  });
  document.getElementById("foodSelectWrap").style.display = "flex";
  await loadSystemMetrics();
}

async function saveSelectedFood() {
  const idx = parseInt(document.getElementById("foodSelect").value, 10);
  const item = lastFoodSearchItems[idx];
  if (!item) return;

  const resp = await fetch("/api/v1/foods/history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      keyword: lastFoodSearchMeta.query,
      food_name: item.description,
      calories_kcal: item.calories_kcal,
      unit: item.unit,
      source: lastFoodSearchMeta.source,
    }),
  });
  if (resp.ok) {
    await loadFoodHistory();
    await loadSystemMetrics();
  }
}

async function loadFoodHistory() {
  const resp = await fetch("/api/v1/foods/history");
  if (!resp.ok) return;
  const rows = await resp.json();
  const tbody = document.getElementById("foodHistoryBody");
  clearElement(tbody);
  rows.forEach((r, idx) => {
    const tr = document.createElement("tr");
    tr.appendChild(makeCell(idx + 1));
    tr.appendChild(makeCell(r.keyword));
    tr.appendChild(makeCell(r.food_name));
    tr.appendChild(makeCell(`${r.calories_kcal} kcal / ${r.unit}`));
    tr.appendChild(makeCell(r.source));
    tbody.appendChild(tr);
  });
}

async function loadSystemMetrics() {
  const resp = await fetch("/api/v1/metrics");
  if (!resp.ok) return;
  const data = await resp.json();
  const c = data.cache;
  document.getElementById("metricsSummary").textContent =
    `Cache Hit Rate: ${c.hit_rate_pct}% (L1: ${c.l1_hits}, L2: ${c.l2_hits}, Miss: ${c.misses}) · DB Logs: ${data.database.body_logs_count} · Predictions: ${data.database.predictions_count}`;
}

// --- Init ---
document.getElementById("predictForm").addEventListener("submit", submitPrediction);
document.getElementById("bodyLogForm").addEventListener("submit", submitBodyLog);
document.getElementById("seedDemoBtn").addEventListener("click", seedDemoLogs);
document.getElementById("clearLogsBtn").addEventListener("click", clearBodyLogs);
document.getElementById("mealPlanForm").addEventListener("submit", submitMealPlan);
document.getElementById("foodSearchForm").addEventListener("submit", searchFood);
document.getElementById("saveFoodBtn").addEventListener("click", saveSelectedFood);

document.getElementById("log_date").value = new Date().toISOString().slice(0, 10);

loadPredictionHistory();
loadBodyLogs();
loadFoodHistory();
loadSystemMetrics();
