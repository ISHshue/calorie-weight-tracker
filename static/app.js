// Dashboard UI logic, i18n, interactive Chart.js views, and REST API bindings

let currentLang = "zh";
let trajectoryChart = null;
let foodGroupChart = null;
let logAnalysisChart = null;
let macroCompareChart = null;
let lastPredictData = null;
let lastFoodSearchItems = [];
let lastFoodSearchMeta = { query: "", source: "local" };
const excludedFoods = new Set();

const I18N = {
  zh: {
    subtitle: "動態代謝體重模擬 · 個人化殘差校正 · Two-Stage LP 智慧排餐 · L1/L2 雙層快取",
    tab_predict: "01 體重預測模擬",
    tab_logs: "02 日誌與殘差校正",
    tab_lp: "03 LP 智慧排餐",
    tab_food: "04 營養查詢與快取",
    predict_form_title: "身體數據與預測參數",
    predict_form_sub: "輸入基本資料與每日目標攝取，比較三種代謝模型曲線。",
    presets_label: "情境範本",
    preset_cut: "減脂控卡",
    preset_maintain: "體重維持",
    preset_bulk: "增肌盈餘",
    lbl_height: "身高 (cm)",
    lbl_weight: "體重 (kg)",
    lbl_age: "年齡",
    lbl_gender: "性別",
    opt_male: "男性",
    opt_female: "女性",
    lbl_activity: "活動程度",
    opt_act_sedentary: "久坐少動 (1.2x)",
    opt_act_light: "輕度活動 — 每週 1–3 天 (1.375x)",
    opt_act_moderate: "中度活動 — 每週 3–5 天 (1.55x)",
    opt_act_active: "高度活動 — 每週 6–7 天 (1.725x)",
    opt_act_very: "極高活動量 (1.9x)",
    lbl_diet: "飲食偏好",
    opt_diet_balanced: "均衡飲食",
    opt_diet_veg: "全素食",
    opt_diet_ovo: "奶蛋素",
    opt_diet_meat: "高肉／葷食",
    lbl_goal: "體重目標",
    opt_goal_lose: "減脂 (-400 kcal)",
    opt_goal_maintain: "維持體重",
    opt_goal_gain: "增重增肌 (+300 kcal)",
    lbl_intake: "計畫攝取 (kcal/日)",
    lbl_days: "模擬天數 (天)",
    lbl_use_cal: "自動套用歷史日誌之個人化殘差校正",
    btn_run_predict: "執行多模型體重預測",
    btn_apply_target: "套用建議熱量",
    btn_jump_lp: "以此熱量排餐 →",
    predict_result_title: "多模型預測結果與代謝分析",
    predict_meta_default: "靜態線性基準 vs. 逐日動態代謝 vs. 個人化殘差校正",
    kpi_tdee: "每日總消耗 TDEE",
    kpi_dynamic: "動態代謝預測",
    kpi_calibrated: "個人化校正預測",
    chart_traj_title: "體重變化趨勢曲線（靜態 vs. 動態代謝 vs. 殘差校正）",
    chart_hpa_title: "衛福部六大類食物每日建議份數",
    predict_history_title: "預測歷史紀錄（SQLite 持久化）",
    th_hw: "身高 / 體重",
    th_plan: "攝取計畫",
    th_static: "靜態",
    th_dynamic: "動態",
    th_calibrated: "校正",
    th_action: "操作",
    logs_title: "歷史體重日誌與個人化殘差偏差校正",
    logs_sub: "透過每日實測體重與回報攝取，以頭尾平滑與經驗貝氏縮減（Empirical-Bayes Shrinkage）反推隱藏熱量偏差（如飲食低報或個體代謝差異）。",
    btn_cal_to_predict: "套用校正並重新預測 →",
    cal_logs_count: "有效日誌天數",
    cal_est_bias: "校正後偏差估計",
    cal_raw_bias: "原始平均殘差",
    cal_shrink: "縮減信賴權重 w",
    logs_chart_title: "實測體重 vs. 未校正理論曲線（偏差視覺化）",
    logs_chart_note: "實線高於虛線表示實際攝取高於回報值或個人 TDEE 偏低",
    lbl_date: "日期",
    lbl_obs_weight: "實測體重 (kg)",
    lbl_rep_cal: "回報熱量 (kcal)",
    lbl_note: "備註",
    btn_add_log: "新增 / 更新日誌",
    btn_seed_demo: "一鍵匯入 14 天模擬日誌 (+280 kcal 偏差)",
    btn_clear_logs: "清除全部日誌",
    logs_table_title: "已儲存體重日誌（SQLite）",
    th_date: "日期",
    th_obs_weight: "實測體重",
    th_sim_weight: "理論未校正",
    th_residual: "殘差",
    th_intake: "回報熱量",
    th_note: "備註",
    lp_title: "Two-Stage LP（SciPy HiGHS）最佳化每日菜單",
    lp_sub: "以 L1 目標線性規劃在熱量、三大營養素、飲食禁忌與四大食物類別最低份數限制下求得全域最佳解，並與 Greedy 基準即時對照。",
    lbl_lp_cal: "目標熱量 (kcal)",
    opt_lp_lose: "減脂 30P/40C/30F",
    opt_lp_maintain: "維持 25P/50C/25F",
    opt_lp_gain: "增肌 27P/50C/23F",
    lbl_min_pro: "最低蛋白質 (g，選填)",
    lbl_max_items: "品項上限",
    lbl_exclude: "排除過敏／忌口食材",
    btn_solve_lp: "求解最佳每日菜單 (Two-Stage LP)",
    cmp_cal_err: "熱量誤差",
    cmp_macro_err: "營養素平均偏差",
    cmp_protein: "蛋白質達成",
    cmp_greedy_title: "Greedy 啟發式基準",
    cmp_baseline: "基準對照",
    lp_slots_title: "建議三餐與點心分配",
    lp_macro_chart_title: "三大營養素：目標 vs. LP 實測 vs. Greedy",
    lp_table_title: "完整食材份量明細",
    th_slot: "餐次",
    th_food: "食材名稱",
    th_cat: "類別",
    th_portion: "建議份量",
    th_cal: "熱量",
    th_pro: "蛋白質",
    th_carb: "碳水",
    th_fat: "脂肪",
    food_title: "中英雙語營養查詢與 L1 / L2 雙層快取實驗台",
    food_sub: "支援中英文關鍵字搜尋。連續查詢相同詞彙可即時觀察 MISS → L1_HIT 延遲驟降；點擊「清除 L1 快取」後再次查詢即可驗證 L2_HIT SQLite 回填機制。",
    btn_search: "查詢營養",
    btn_flush_l1: "清除 L1（測 L2 命中）",
    quick_search_label: "熱門查詢",
    food_history_title: "已收藏食物查詢紀錄（SQLite）",
    th_kw: "關鍵字",
    th_source: "資料來源",
    ref_label: "參考文獻：",
  },
  en: {
    subtitle: "Dynamic Metabolic Simulation · Residual Bias Calibration · Two-Stage LP Optimizer · L1/L2 Cache",
    tab_predict: "01 Weight Forecast",
    tab_logs: "02 Logs & Calibration",
    tab_lp: "03 LP Meal Optimizer",
    tab_food: "04 Nutrition & Cache",
    predict_form_title: "Body Profile & Forecast Parameters",
    predict_form_sub: "Enter biometrics and planned intake to compare three metabolic trajectory models.",
    presets_label: "Presets",
    preset_cut: "Fat Loss",
    preset_maintain: "Maintain",
    preset_bulk: "Lean Bulk",
    lbl_height: "Height (cm)",
    lbl_weight: "Weight (kg)",
    lbl_age: "Age",
    lbl_gender: "Gender",
    opt_male: "Male",
    opt_female: "Female",
    lbl_activity: "Activity Level",
    opt_act_sedentary: "Sedentary (1.2x)",
    opt_act_light: "Light — 1–3 days/wk (1.375x)",
    opt_act_moderate: "Moderate — 3–5 days/wk (1.55x)",
    opt_act_active: "Active — 6–7 days/wk (1.725x)",
    opt_act_very: "Very Active (1.9x)",
    lbl_diet: "Diet Preference",
    opt_diet_balanced: "Balanced",
    opt_diet_veg: "Vegetarian",
    opt_diet_ovo: "Lacto-Ovo Veg",
    opt_diet_meat: "High-Meat / Omni",
    lbl_goal: "Goal",
    opt_goal_lose: "Lose Fat (-400 kcal)",
    opt_goal_maintain: "Maintain Weight",
    opt_goal_gain: "Gain Weight (+300 kcal)",
    lbl_intake: "Planned Intake (kcal/d)",
    lbl_days: "Horizon (days)",
    lbl_use_cal: "Apply personalized residual calibration from Body Logs",
    btn_run_predict: "Run Multi-Model Prediction",
    btn_apply_target: "Use Target kcal",
    btn_jump_lp: "Optimize Meals →",
    predict_result_title: "Prediction & Metabolic Model Comparison",
    predict_meta_default: "Static Linear Baseline vs. Dynamic Metabolic vs. Residual Calibrated",
    kpi_tdee: "Daily TDEE",
    kpi_dynamic: "Dynamic Forecast",
    kpi_calibrated: "Calibrated Forecast",
    chart_traj_title: "Weight Trajectory: Static vs. Dynamic vs. Calibrated",
    chart_hpa_title: "Recommended Daily Six Food Groups (HPA Guidelines)",
    predict_history_title: "Persisted Prediction History (SQLite)",
    th_hw: "H / W",
    th_plan: "Intake Plan",
    th_static: "Static",
    th_dynamic: "Dynamic",
    th_calibrated: "Calibrated",
    th_action: "Action",
    logs_title: "Historical Body Logs & Residual Bias Calibration",
    logs_sub: "Estimate hidden daily calorie offset from observed scale trends using endpoint smoothing and Empirical-Bayes shrinkage.",
    btn_cal_to_predict: "Apply & Re-Predict →",
    cal_logs_count: "Logged Days",
    cal_est_bias: "Calibrated Bias",
    cal_raw_bias: "Raw Mean Residual",
    cal_shrink: "Shrinkage Weight w",
    logs_chart_title: "Observed Weight vs. Uncalibrated Model Curve",
    logs_chart_note: "Observed above dashed curve suggests intake under-reporting or lower personal TDEE",
    lbl_date: "Date",
    lbl_obs_weight: "Observed Weight (kg)",
    lbl_rep_cal: "Reported Calories (kcal)",
    lbl_note: "Note",
    btn_add_log: "Add / Update Log",
    btn_seed_demo: "Seed 14-Day Demo Logs (+280 kcal bias)",
    btn_clear_logs: "Clear All Logs",
    logs_table_title: "Saved Body Logs (SQLite)",
    th_date: "Date",
    th_obs_weight: "Observed",
    th_sim_weight: "Uncalibrated",
    th_residual: "Residual",
    th_intake: "Reported kcal",
    th_note: "Note",
    lp_title: "Two-Stage LP (SciPy HiGHS) Daily Meal Optimizer",
    lp_sub: "Minimizes weighted L1 calorie & macro deviations under food-group diversity and diet constraints, benchmarked live against Greedy.",
    lbl_lp_cal: "Target Calories (kcal)",
    opt_lp_lose: "Lose Fat (30P / 40C / 30F)",
    opt_lp_maintain: "Maintain (25P / 50C / 25F)",
    opt_lp_gain: "Gain Weight (27P / 50C / 23F)",
    lbl_min_pro: "Min Protein (g, optional)",
    lbl_max_items: "Max Items",
    lbl_exclude: "Exclude Foods / Allergens",
    btn_solve_lp: "Solve Optimal Meal Plan (Two-Stage LP)",
    cmp_cal_err: "Calorie Error",
    cmp_macro_err: "Mean Macro Dev.",
    cmp_protein: "Protein Target",
    cmp_greedy_title: "Greedy Heuristic Baseline",
    cmp_baseline: "Baseline",
    lp_slots_title: "Suggested Daily Meal Schedule",
    lp_macro_chart_title: "Macros: Target vs. LP Actual vs. Greedy",
    lp_table_title: "Full Food Portions & Nutrition Breakdown",
    th_slot: "Meal",
    th_food: "Food Item",
    th_cat: "Category",
    th_portion: "Portion",
    th_cal: "Calories",
    th_pro: "Protein",
    th_carb: "Carbs",
    th_fat: "Fat",
    food_title: "Bilingual Nutrition Lookup & Two-Tier L1/L2 Cache Lab",
    food_sub: "Search in English or Traditional Chinese. Repeat a search to see MISS → L1_HIT speedup, then Flush L1 to observe L2_HIT SQLite backfill.",
    btn_search: "Search",
    btn_flush_l1: "Flush L1 (Test L2 Hit)",
    quick_search_label: "Quick Search",
    food_history_title: "Saved Food Search History (SQLite)",
    th_kw: "Keyword",
    th_source: "Source",
    ref_label: "References:",
  },
};

const SLOT_LABELS = {
  zh: { Breakfast: "早餐", Lunch: "午餐", Dinner: "晚餐", Snack: "點心" },
  en: { Breakfast: "Breakfast", Lunch: "Lunch", Dinner: "Dinner", Snack: "Snack" },
};

const CAT_LABELS_ZH = {
  "Whole Grains": "全穀雜糧",
  "Beans, Fish, Eggs, Meat": "豆魚蛋肉",
  Protein: "優質蛋白",
  Dairy: "乳品／豆漿",
  Vegetables: "蔬菜類",
  Fruits: "水果類",
  "Oils and Nuts": "油脂堅果",
};

const BMI_LABELS_ZH = {
  underweight: "體重過輕",
  normal: "健康體位",
  overweight: "體位過重",
  obese: "肥胖範圍",
};

function t(key) {
  return (I18N[currentLang] && I18N[currentLang][key]) || key;
}

function applyLanguage() {
  document.documentElement.lang = currentLang === "zh" ? "zh-Hant" : "en";
  document.querySelectorAll("[data-i18n]").forEach((el) => {
    const key = el.getAttribute("data-i18n");
    if (I18N[currentLang][key]) {
      el.textContent = I18N[currentLang][key];
    }
  });
  document.getElementById("langToggleBtn").textContent = currentLang === "zh" ? "Switch to EN" : "切換繁體中文";
  if (lastPredictData) {
    renderPredictionResult(lastPredictData);
  }
}

function showToast(message) {
  const container = document.getElementById("toastContainer");
  if (!container) return;
  const div = document.createElement("div");
  div.className = "toast";
  div.textContent = message;
  container.appendChild(div);
  setTimeout(() => div.remove(), 3200);
}

function setBanner(elId, message, variant = "ok") {
  const el = document.getElementById(elId);
  if (!el) return;
  el.textContent = message;
  el.className = "banner" + (variant === "warn" ? " warn" : variant === "error" ? " error" : "");
  el.style.display = message ? "block" : "none";
}

function makeCell(text, className = "") {
  const td = document.createElement("td");
  td.textContent = String(text ?? "");
  if (className) td.className = className;
  return td;
}

function clearElement(el) {
  while (el.firstChild) {
    el.removeChild(el.firstChild);
  }
}

function switchTab(targetId) {
  document.querySelectorAll(".tab-btn").forEach((b) => {
    const active = b.dataset.target === targetId;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", active ? "true" : "false");
  });
  document.querySelectorAll(".tab-panel").forEach((p) => {
    p.classList.toggle("active", p.id === targetId);
  });
}

// --- Tabs ---
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    switchTab(btn.dataset.target);
    if (btn.dataset.target === "tab-logs") {
      loadBodyLogs();
    }
  });
});

// --- Language Toggle ---
document.getElementById("langToggleBtn").addEventListener("click", () => {
  currentLang = currentLang === "zh" ? "en" : "zh";
  applyLanguage();
});

// --- Profile Presets ---
const PRESETS = {
  cut: { height_cm: 172, weight_kg: 76, age: 25, gender: "male", activity_level: "moderate", diet_type: "balanced", goal: "lose_fat", daily_calories: 1900, after_days: 90 },
  maintain: { height_cm: 164, weight_kg: 56, age: 27, gender: "female", activity_level: "light", diet_type: "lacto_ovo_vegetarian", goal: "maintain", daily_calories: 1850, after_days: 90 },
  bulk: { height_cm: 178, weight_kg: 68, age: 23, gender: "male", activity_level: "active", diet_type: "meat", goal: "gain_weight", daily_calories: 3050, after_days: 120 },
};

document.querySelectorAll("[data-preset]").forEach((btn) => {
  btn.addEventListener("click", () => {
    const p = PRESETS[btn.dataset.preset];
    if (!p) return;
    Object.entries(p).forEach(([id, val]) => {
      const el = document.getElementById(id);
      if (el) el.value = val;
    });
    runPrediction(false);
    showToast(currentLang === "zh" ? "已套用情境參數並更新預測" : "Preset applied & forecast updated");
  });
});

// --- 1. Multi-model Weight Prediction ---
async function runPrediction(silent = false) {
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

    lastPredictData = data;
    renderPredictionResult(data);
    await loadPredictionHistory();
    await loadSystemMetrics();
    if (!silent) {
      showToast(currentLang === "zh" ? "多模型預測完成" : "Multi-model forecast updated");
    }
  } catch (err) {
    setBanner("predictBanner", `Request failed: ${err.message}`, "error");
  }
}

function submitPrediction(event) {
  event.preventDefault();
  runPrediction(false);
}

function localizeBmiSuggestion(category, fallback) {
  if (currentLang !== "zh") return fallback;
  const map = {
    underweight: "目前 BMI 屬過輕範圍，建議適度增加熱量盈餘並搭配阻力訓練。",
    normal: "目前 BMI 屬健康體位，建議維持均衡飲食與規律運動習慣。",
    overweight: "目前 BMI 屬過重範圍，建議採取每日 300–500 kcal 溫和熱量赤字並結合有氧與重訓。",
    obese: "目前 BMI 屬肥胖範圍，建議循序建立可持續的熱量赤字並適時諮詢專業人員。",
  };
  return map[category] || fallback;
}

function localizeCalibrationText(cal) {
  if (currentLang !== "zh") return cal.interpretation;
  if (!cal.applied) {
    return cal.num_logs < 3
      ? `需累積至少 3 筆不同日期體重日誌方可啟動個人化校正（目前 ${cal.num_logs} 筆）。`
      : "目前未啟用個人化殘差校正。";
  }
  const b = cal.estimated_bias_kcal;
  if (Math.abs(b) < 35) return "實測體重趨勢與理論 TDEE 高度吻合（偏差極小）。";
  if (b > 0) return `實測體重趨勢高於理論預測約 +${Math.round(b)} kcal/日（可能存在飲食熱量低報或個人代謝略低）。`;
  return `實測體重趨勢低於理論預測約 ${Math.round(Math.abs(b))} kcal/日（個人實際消耗高於公式估算）。`;
}

function renderPredictionResult(data) {
  const isZh = currentLang === "zh";
  document.getElementById("kpiBmi").textContent = `${data.bmi}`;
  document.getElementById("kpiBmiCat").textContent = isZh
    ? `${BMI_LABELS_ZH[data.bmi_category] || data.bmi_category} (${data.bmi_category.toUpperCase()})`
    : data.bmi_category.toUpperCase();

  document.getElementById("kpiTdee").textContent = `${Math.round(data.tdee)} kcal`;
  const bal = data.daily_energy_balance_kcal ?? 0;
  const balSign = bal >= 0 ? "+" : "";
  document.getElementById("kpiBmr").textContent = `BMR ${Math.round(data.bmr)} · ${isZh ? "淨差" : "Bal"} ${balSign}${Math.round(bal)} kcal`;

  document.getElementById("kpiDynamic").textContent = `${data.dynamic_predicted_weight} kg`;
  const deltaSign = data.weight_delta_dynamic >= 0 ? "+" : "";
  document.getElementById("kpiStaticSub").textContent = isZh
    ? `靜態基準 ${data.static_predicted_weight} kg (${deltaSign}${data.weight_delta_dynamic} kg)`
    : `Static: ${data.static_predicted_weight} kg (${deltaSign}${data.weight_delta_dynamic} kg)`;

  const cal = data.calibration;
  if (cal.applied) {
    document.getElementById("kpiCalibrated").textContent = `${data.calibrated_predicted_weight} kg`;
    const bSign = cal.estimated_bias_kcal >= 0 ? "+" : "";
    const adjNote = data.calibrated_target_calories
      ? ` · ${isZh ? "校正建議" : "Adj."} ${Math.round(data.calibrated_target_calories)} kcal`
      : "";
    document.getElementById("kpiBiasSub").textContent = `${isZh ? "偏差" : "Bias"} ${bSign}${cal.estimated_bias_kcal} kcal/d${adjNote}`;
  } else {
    document.getElementById("kpiCalibrated").textContent = isZh ? "尚未啟用" : "N/A";
    document.getElementById("kpiBiasSub").textContent = isZh
      ? `目前 ${cal.num_logs} 筆日誌（需 ≥ 3 筆）`
      : `${cal.num_logs} logs (need >= 3)`;
  }

  const rate = data.weekly_rate_kg ?? data.weekly_rate_dynamic_kg ?? 0;
  const rateSign = rate >= 0 ? "+" : "";
  document.getElementById("weeklyRateBadge").textContent = isZh
    ? `預估速率 ${rateSign}${rate} kg / 週`
    : `Est. Rate ${rateSign}${rate} kg / wk`;

  setBanner("predictSafetyBanner", data.safety_warning || "", "warn");
  setBanner(
    "predictBanner",
    `${localizeBmiSuggestion(data.bmi_category, data.suggestion)}｜${localizeCalibrationText(cal)}`,
    "ok"
  );

  const startTdee = data.trajectory[0]?.dynamic_tdee_kcal ?? data.tdee;
  const endTdee = data.trajectory[data.trajectory.length - 1]?.dynamic_tdee_kcal ?? data.tdee;
  const tdeeDiff = Math.round(endTdee - startTdee);
  document.getElementById("tdeeAdaptNote").textContent = isZh
    ? `代謝適應 TDEE: ${Math.round(startTdee)} → ${Math.round(endTdee)} kcal (${tdeeDiff >= 0 ? "+" : ""}${tdeeDiff})`
    : `TDEE Adaptation: ${Math.round(startTdee)} → ${Math.round(endTdee)} kcal (${tdeeDiff >= 0 ? "+" : ""}${tdeeDiff})`;

  document.getElementById("targetCalNote").textContent = isZh
    ? `建議每日攝取目標：${Math.round(data.target_calories)} kcal`
    : `Target Intake: ${Math.round(data.target_calories)} kcal/day`;

  // Trajectory Chart
  const labels = data.trajectory.map((pt) => (isZh ? `第 ${pt.day} 天` : `Day ${pt.day}`));
  const tdees = data.trajectory.map((pt) => pt.dynamic_tdee_kcal);
  const datasets = [
    {
      label: isZh ? "靜態線性基準 (7700 kcal/kg)" : "Static Linear (Baseline)",
      data: data.trajectory.map((pt) => pt.static_weight_kg),
      borderColor: "#94a3b8",
      borderDash: [6, 5],
      tension: 0.1,
      pointRadius: 0,
      borderWidth: 2,
    },
    {
      label: isZh ? "逐日動態代謝模擬" : "Dynamic Metabolic Simulation",
      data: data.trajectory.map((pt) => pt.dynamic_weight_kg),
      borderColor: "#146347",
      backgroundColor: "rgba(20, 99, 71, 0.08)",
      fill: true,
      tension: 0.25,
      pointRadius: 0,
      borderWidth: 2.6,
    },
  ];
  if (cal.applied) {
    datasets.push({
      label: isZh ? "個人化殘差校正預測" : "Calibrated Dynamic (Personalized)",
      data: data.trajectory.map((pt) => pt.calibrated_weight_kg),
      borderColor: "#1d4ed8",
      backgroundColor: "rgba(29, 78, 216, 0.06)",
      tension: 0.25,
      pointRadius: 0,
      borderWidth: 2.8,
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
      plugins: {
        legend: {
          position: "top",
          labels: { usePointStyle: true, boxWidth: 8, padding: 14, font: { size: 12, weight: "600" } },
        },
        tooltip: {
          callbacks: {
            afterBody: (items) => {
              const idx = items[0]?.dataIndex ?? 0;
              return `Dynamic TDEE: ${tdees[idx]} kcal/day`;
            },
          },
        },
      },
      scales: {
        x: { grid: { display: false }, ticks: { maxTicksLimit: 9 } },
        y: {
          title: { display: true, text: isZh ? "體重 (kg)" : "Weight (kg)" },
          grid: { color: "rgba(19, 33, 28, 0.06)" },
        },
      },
    },
  });

  // Six food group servings horizontal bar chart
  const rawKeys = Object.keys(data.food_group_servings);
  const fgLabels = isZh ? rawKeys.map((k) => CAT_LABELS_ZH[k] || k) : rawKeys;
  const fgCtx = document.getElementById("foodGroupChart").getContext("2d");
  if (foodGroupChart) foodGroupChart.destroy();
  foodGroupChart = new Chart(fgCtx, {
    type: "bar",
    data: {
      labels: fgLabels,
      datasets: [
        {
          label: isZh ? `每日建議份數 (${Math.round(data.target_calories)} kcal)` : `Daily Servings (${Math.round(data.target_calories)} kcal)`,
          data: Object.values(data.food_group_servings),
          backgroundColor: [
            "rgba(217, 119, 6, 0.72)",
            "rgba(220, 38, 38, 0.68)",
            "rgba(29, 78, 216, 0.68)",
            "rgba(20, 99, 71, 0.76)",
            "rgba(13, 148, 136, 0.72)",
            "rgba(101, 163, 13, 0.72)",
          ],
          borderRadius: 6,
          barThickness: 20,
        },
      ],
    },
    options: {
      indexAxis: "y",
      responsive: true,
      maintainAspectRatio: false,
      plugins: { legend: { display: false } },
      scales: {
        x: { beginAtZero: true, grid: { color: "rgba(19, 33, 28, 0.06)" } },
        y: { grid: { display: false } },
      },
    },
  });

  // Sync LP planner target calories
  document.getElementById("lp_target_calories").value = Math.min(
    4500,
    Math.max(1000, Math.round(data.target_calories))
  );
  document.getElementById("lp_diet_type").value = document.getElementById("diet_type").value;
  document.getElementById("lp_goal").value = document.getElementById("goal").value;
}

async function loadPredictionHistory() {
  const resp = await fetch("/api/v1/predictions?limit=12");
  if (!resp.ok) return;
  const rows = await resp.json();
  document.getElementById("predictionCountLabel").textContent = `${rows.length} records`;
  const tbody = document.getElementById("predictionHistoryBody");
  clearElement(tbody);
  rows.forEach((r, idx) => {
    const tr = document.createElement("tr");
    tr.appendChild(makeCell(idx + 1, "mono"));
    tr.appendChild(makeCell(`${r.height_cm} / ${r.weight_kg}`, "mono"));
    tr.appendChild(makeCell(`${Math.round(r.daily_calories)} kcal (${r.after_days}d)`, "mono"));
    tr.appendChild(makeCell(`${Math.round(r.bmr)} / ${Math.round(r.tdee)}`, "mono"));
    tr.appendChild(makeCell(`${r.static_predicted_weight} kg`, "mono"));
    tr.appendChild(makeCell(`${r.dynamic_predicted_weight} kg`, "mono"));
    tr.appendChild(
      makeCell(r.calibrated_predicted_weight != null ? `${r.calibrated_predicted_weight} kg` : "—", "mono")
    );
    const tdAct = document.createElement("td");
    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-outline btn-xs";
    delBtn.textContent = currentLang === "zh" ? "刪除" : "Del";
    delBtn.addEventListener("click", async () => {
      await fetch(`/api/v1/predictions/${r.id}`, { method: "DELETE" });
      await loadPredictionHistory();
      await loadSystemMetrics();
    });
    tdAct.appendChild(delBtn);
    tr.appendChild(tdAct);
    tbody.appendChild(tr);
  });
}

// --- 2. Historical Body Logs & Residual Calibration ---
async function loadBodyLogs() {
  const params = new URLSearchParams({
    height_cm: document.getElementById("height_cm").value || "172",
    age: document.getElementById("age").value || "22",
    gender: document.getElementById("gender").value || "male",
    activity_level: document.getElementById("activity_level").value || "moderate",
  });
  const [logsResp, analysisResp] = await Promise.all([
    fetch("/api/v1/logs"),
    fetch(`/api/v1/logs/analysis?${params.toString()}`),
  ]);
  if (!logsResp.ok) return;
  const logs = await logsResp.json();
  const analysis = analysisResp.ok ? await analysisResp.json() : null;
  const analysisByDate = new Map();
  if (analysis && Array.isArray(analysis.points)) {
    analysis.points.forEach((pt) => analysisByDate.set(pt.log_date, pt));
  }

  const tbody = document.getElementById("bodyLogsBody");
  clearElement(tbody);
  logs.forEach((entry) => {
    const pt = analysisByDate.get(entry.log_date);
    const tr = document.createElement("tr");
    tr.appendChild(makeCell(entry.log_date, "mono"));
    tr.appendChild(makeCell(`${entry.weight_kg} kg`, "mono"));
    tr.appendChild(makeCell(pt ? `${pt.simulated_weight_kg} kg` : "—", "mono"));
    const resStr = pt ? `${pt.residual_kg >= 0 ? "+" : ""}${pt.residual_kg} kg` : "—";
    tr.appendChild(makeCell(resStr, "mono"));
    tr.appendChild(makeCell(`${Math.round(entry.daily_calories)} kcal`, "mono"));
    tr.appendChild(makeCell(entry.note || "—"));
    const tdAct = document.createElement("td");
    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-outline btn-xs";
    delBtn.textContent = currentLang === "zh" ? "刪除" : "Delete";
    delBtn.addEventListener("click", async () => {
      await fetch(`/api/v1/logs/${entry.id}`, { method: "DELETE" });
      await loadBodyLogs();
      await loadSystemMetrics();
    });
    tdAct.appendChild(delBtn);
    tr.appendChild(tdAct);
    tbody.appendChild(tr);
  });

  if (analysis) {
    renderCalibrationAnalysis(analysis);
  }
}

function renderCalibrationAnalysis(analysis) {
  const cal = analysis.calibration;
  const isZh = currentLang === "zh";
  document.getElementById("calNumLogs").textContent = `${cal.num_logs}`;
  const biasSign = cal.estimated_bias_kcal >= 0 ? "+" : "";
  const rawSign = cal.raw_mean_bias_kcal >= 0 ? "+" : "";
  document.getElementById("calEstBias").textContent = `${biasSign}${cal.estimated_bias_kcal} kcal/d`;
  document.getElementById("calRawBias").textContent = `${rawSign}${cal.raw_mean_bias_kcal} kcal/d`;
  document.getElementById("calShrink").textContent = `${cal.shrinkage_weight.toFixed(3)}`;

  setBanner(
    "calibrationBanner",
    cal.applied
      ? (isZh
          ? `個人化校正已啟用（${cal.num_logs} 天日誌，權重 w=${cal.shrinkage_weight}）：估計隱藏偏差 ${biasSign}${cal.estimated_bias_kcal} kcal/日（原始平均 ${rawSign}${cal.raw_mean_bias_kcal} kcal/日）。${localizeCalibrationText(cal)}`
          : `Calibration Active (${cal.num_logs} logs, w=${cal.shrinkage_weight}): Estimated Bias = ${biasSign}${cal.estimated_bias_kcal} kcal/day (raw: ${rawSign}${cal.raw_mean_bias_kcal}). ${cal.interpretation}`)
      : localizeCalibrationText(cal),
    cal.applied ? "ok" : "warn"
  );

  const wrap = document.getElementById("logAnalysisWrap");
  if (!analysis.points || analysis.points.length < 2) {
    wrap.style.display = "none";
    return;
  }
  wrap.style.display = "block";

  const ctx = document.getElementById("logAnalysisChart").getContext("2d");
  if (logAnalysisChart) logAnalysisChart.destroy();
  logAnalysisChart = new Chart(ctx, {
    type: "line",
    data: {
      labels: analysis.points.map((p) => p.log_date.slice(5)),
      datasets: [
        {
          label: isZh ? "實測體重 (Observed)" : "Observed Weight",
          data: analysis.points.map((p) => p.observed_weight_kg),
          borderColor: "#1d4ed8",
          backgroundColor: "rgba(29, 78, 216, 0.12)",
          pointRadius: 3.5,
          pointBackgroundColor: "#1d4ed8",
          tension: 0.2,
          borderWidth: 2.5,
        },
        {
          label: isZh ? "未校正理論模擬 (Uncalibrated)" : "Uncalibrated Theoretical",
          data: analysis.points.map((p) => p.simulated_weight_kg),
          borderColor: "#146347",
          borderDash: [5, 5],
          pointRadius: 0,
          tension: 0.2,
          borderWidth: 2.2,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      interaction: { mode: "index", intersect: false },
      plugins: {
        legend: { labels: { usePointStyle: true, boxWidth: 8 } },
      },
      scales: {
        x: { grid: { display: false } },
        y: {
          title: { display: true, text: "kg" },
          grid: { color: "rgba(19, 33, 28, 0.06)" },
        },
      },
    },
  });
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
    showToast(currentLang === "zh" ? "體重日誌已儲存" : "Body log saved");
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
    showToast(currentLang === "zh" ? "已匯入 14 天模擬日誌並計算個人化偏差" : "Seeded 14-day demo logs & calibrated bias");
  }
}

async function clearBodyLogs() {
  await fetch("/api/v1/logs", { method: "DELETE" });
  await loadBodyLogs();
  await loadSystemMetrics();
  showToast(currentLang === "zh" ? "已清除所有體重日誌" : "Cleared all body logs");
}

// --- 3. LP Meal Optimization ---
document.querySelectorAll("#excludeChips .toggle-chip").forEach((chip) => {
  chip.addEventListener("click", () => {
    const val = chip.dataset.exclude;
    if (excludedFoods.has(val)) {
      excludedFoods.delete(val);
      chip.classList.remove("selected");
    } else {
      excludedFoods.add(val);
      chip.classList.add("selected");
    }
  });
});

async function runMealPlan(silent = false) {
  const minProRaw = document.getElementById("lp_min_protein").value;
  const payload = {
    target_calories: parseFloat(document.getElementById("lp_target_calories").value),
    diet_type: document.getElementById("lp_diet_type").value,
    goal: document.getElementById("lp_goal").value,
    min_protein_g: minProRaw ? parseFloat(minProRaw) : null,
    max_items: parseInt(document.getElementById("lp_max_items").value, 10),
    exclude_foods: Array.from(excludedFoods),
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

  renderMealPlanResult(data);
  await loadSystemMetrics();
  if (!silent) {
    showToast(
      currentLang === "zh"
        ? `LP 菜單求解完成（${data.solve_time_ms} ms，熱量誤差 ${data.totals.calorie_error_pct}%）`
        : `LP solved in ${data.solve_time_ms} ms (${data.totals.calorie_error_pct}% cal error)`
    );
  }
}

function submitMealPlan(event) {
  event.preventDefault();
  runMealPlan(false);
}

function renderMealPlanResult(data) {
  const isZh = currentLang === "zh";
  const lp = data.totals;
  const gr = data.greedy_baseline;

  setBanner(
    "lpBanner",
    isZh
      ? `${data.solver} 於 ${data.solve_time_ms} ms 求解完成｜熱量誤差 ${lp.calorie_error_pct}%，三大營養素平均偏差僅 ${lp.mean_macro_error_pct ?? "—"}%（對照 Greedy 基準偏差 ${gr.mean_macro_error_pct ?? "—"}%）`
      : `${data.solver} solved in ${data.solve_time_ms} ms | Calorie Error: ${lp.calorie_error_pct}%, Mean Macro Deviation: ${lp.mean_macro_error_pct ?? "—"}% vs. Greedy ${gr.mean_macro_error_pct ?? "—"}%`,
    "ok"
  );

  // Compare cards
  document.getElementById("lpCompareGrid").style.display = "grid";
  document.getElementById("lpSolveTimeBadge").textContent = `${data.solve_time_ms} ms`;
  document.getElementById("lpCalErr").textContent = `${lp.calorie_error_pct}%`;
  document.getElementById("lpMacroErr").textContent = `${lp.mean_macro_error_pct ?? "—"}%`;
  document.getElementById("lpProVal").textContent = `${lp.protein_g}g ${lp.protein_met ? "✓" : ""}`;

  document.getElementById("grCalErr").textContent = `${gr.calorie_error_pct}%`;
  document.getElementById("grMacroErr").textContent = `${gr.mean_macro_error_pct ?? "—"}%`;
  document.getElementById("grProVal").textContent = `${gr.protein_g}g ${gr.protein_met ? "✓" : "✗"}`;

  // Meal slots view
  document.getElementById("lpVisualSplit").style.display = "grid";
  const slotsGrid = document.getElementById("mealSlotsGrid");
  clearElement(slotsGrid);
  const slotOrder = ["Breakfast", "Lunch", "Dinner", "Snack"];
  slotOrder.forEach((slotKey) => {
    const slotItems = data.items.filter((it) => (it.meal_slot || "Lunch") === slotKey);
    const box = document.createElement("div");
    box.className = "slot-box";
    const slotKcal = Math.round(slotItems.reduce((acc, it) => acc + it.calories_kcal, 0));

    const titleRow = document.createElement("div");
    titleRow.className = "slot-title";
    const nameSpan = document.createElement("span");
    nameSpan.textContent = SLOT_LABELS[currentLang][slotKey] || slotKey;
    const kcalSpan = document.createElement("span");
    kcalSpan.className = "mono";
    kcalSpan.textContent = `${slotKcal} kcal`;
    titleRow.appendChild(nameSpan);
    titleRow.appendChild(kcalSpan);
    box.appendChild(titleRow);

    if (!slotItems.length) {
      const empty = document.createElement("div");
      empty.className = "muted";
      empty.textContent = isZh ? "依個人彈性搭配" : "Flexible / light";
      box.appendChild(empty);
    } else {
      slotItems.forEach((item) => {
        const row = document.createElement("div");
        row.className = "slot-item";
        const label = document.createElement("span");
        label.textContent = isZh && item.name_zh ? item.name_zh : item.name;
        const amt = document.createElement("span");
        amt.className = "slot-item-sub";
        amt.textContent = `${item.grams}g · ${Math.round(item.calories_kcal)} kcal`;
        row.appendChild(label);
        row.appendChild(amt);
        box.appendChild(row);
      });
    }
    slotsGrid.appendChild(box);
  });

  // Macro grouped comparison chart
  const targets = data.macro_targets || {
    protein_g: lp.protein_target_g,
    carbs_g: lp.carbs_target_g || 0,
    fat_g: lp.fat_target_g || 0,
  };
  const mCtx = document.getElementById("macroCompareChart").getContext("2d");
  if (macroCompareChart) macroCompareChart.destroy();
  macroCompareChart = new Chart(mCtx, {
    type: "bar",
    data: {
      labels: isZh ? ["蛋白質 (g)", "碳水化合物 (g)", "脂肪 (g)"] : ["Protein (g)", "Carbs (g)", "Fat (g)"],
      datasets: [
        {
          label: isZh ? "營養目標" : "Target",
          data: [targets.protein_g, targets.carbs_g, targets.fat_g],
          backgroundColor: "rgba(148, 163, 184, 0.55)",
          borderRadius: 5,
        },
        {
          label: "Two-Stage LP",
          data: [lp.protein_g, lp.carbs_g, lp.fat_g],
          backgroundColor: "rgba(20, 99, 71, 0.85)",
          borderRadius: 5,
        },
        {
          label: "Greedy",
          data: [gr.protein_g, gr.carbs_g, gr.fat_g],
          backgroundColor: "rgba(217, 119, 6, 0.72)",
          borderRadius: 5,
        },
      ],
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { labels: { usePointStyle: true, boxWidth: 8 } },
      },
      scales: {
        x: { grid: { display: false } },
        y: { beginAtZero: true, grid: { color: "rgba(19, 33, 28, 0.06)" } },
      },
    },
  });

  // Full table
  document.getElementById("lpTableWrap").style.display = "block";
  const tbody = document.getElementById("lpItemsBody");
  clearElement(tbody);
  data.items.forEach((item) => {
    const tr = document.createElement("tr");
    const slotTd = document.createElement("td");
    const slotBadge = document.createElement("span");
    slotBadge.className = "badge badge-slot";
    slotBadge.textContent = SLOT_LABELS[currentLang][item.meal_slot] || item.meal_slot;
    slotTd.appendChild(slotBadge);
    tr.appendChild(slotTd);

    const foodLabel = isZh && item.name_zh ? `${item.name_zh} (${item.name})` : item.name;
    tr.appendChild(makeCell(foodLabel));
    tr.appendChild(makeCell(isZh ? (CAT_LABELS_ZH[item.category] || item.category) : item.category));
    tr.appendChild(makeCell(`${item.grams} g (${item.servings_100g}x)`, "mono"));
    tr.appendChild(makeCell(`${item.calories_kcal} kcal`, "mono"));
    tr.appendChild(makeCell(`${item.protein_g} g`, "mono"));
    tr.appendChild(makeCell(`${item.carbs_g} g`, "mono"));
    tr.appendChild(makeCell(`${item.fat_g} g`, "mono"));
    tbody.appendChild(tr);
  });

  document.getElementById("lpTotalsSummary").textContent = isZh
    ? `合計：${lp.calories_kcal} kcal（目標 ${data.target_calories} kcal）｜蛋白質 ${lp.protein_g}g / ${lp.protein_target_g}g｜碳水 ${lp.carbs_g}g｜脂肪 ${lp.fat_g}g`
    : `Total: ${lp.calories_kcal} kcal (Target ${data.target_calories}) | Protein ${lp.protein_g}g / ${lp.protein_target_g}g | Carbs ${lp.carbs_g}g | Fat ${lp.fat_g}g`;
}

// --- 4. Bilingual Food Search + Two-Tier Cache ---
async function executeFoodSearch(query) {
  const clean = query.trim();
  if (!clean) return;
  document.getElementById("foodQuery").value = clean;

  const resp = await fetch("/api/v1/foods/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ food_name: clean }),
  });
  const data = await resp.json();
  const grid = document.getElementById("foodResultsGrid");
  clearElement(grid);

  if (!resp.ok) {
    document.getElementById("cacheTelemetryBar").style.display = "none";
    setBanner("foodBanner", data.detail || "No results found.", "warn");
    return;
  }

  lastFoodSearchItems = data.items;
  lastFoodSearchMeta = { query: data.query, source: data.source };

  const strip = document.getElementById("cacheTelemetryBar");
  strip.style.display = "flex";
  const badge = document.getElementById("cacheStatusBadge");
  badge.textContent = data.cache_status;
  badge.className =
    "badge " +
    (data.cache_status === "L1_HIT"
      ? "badge-hit"
      : data.cache_status === "L2_HIT"
      ? "badge-l2"
      : "badge-miss");
  document.getElementById("cacheLatencyText").textContent = `${data.latency_ms} ms`;
  document.getElementById("cacheSourceText").textContent = `Source: ${data.source}`;

  const isZh = currentLang === "zh";
  setBanner(
    "foodBanner",
    isZh
      ? `找到 ${data.items.length} 筆「${data.query}」營養資料（${data.cache_status} · ${data.latency_ms} ms）。再次搜尋可驗證 L1 記憶體快取命中。`
      : `Found ${data.items.length} nutrition record(s) for "${data.query}" (${data.cache_status} · ${data.latency_ms} ms).`,
    "ok"
  );

  data.items.forEach((item) => {
    const card = document.createElement("div");
    card.className = "food-card";

    const head = document.createElement("div");
    const title = document.createElement("div");
    title.className = "food-card-title";
    title.textContent = isZh && item.name_zh ? item.name_zh : item.description;
    const sub = document.createElement("div");
    sub.className = "food-card-sub";
    sub.textContent = isZh && item.name_zh
      ? `${item.description} · ${CAT_LABELS_ZH[item.category] || item.category || item.unit}`
      : `${item.category || "USDA"} · per ${item.unit}`;
    head.appendChild(title);
    head.appendChild(sub);

    const macros = document.createElement("div");
    macros.className = "food-macros-row";
    const stats = [
      [isZh ? "熱量" : "Kcal", `${item.calories_kcal}`],
      [isZh ? "蛋白" : "Pro", item.protein_g != null ? `${item.protein_g}g` : "—"],
      [isZh ? "碳水" : "Carb", item.carbs_g != null ? `${item.carbs_g}g` : "—"],
      [isZh ? "脂肪" : "Fat", item.fat_g != null ? `${item.fat_g}g` : "—"],
    ];
    stats.forEach(([lbl, val]) => {
      const box = document.createElement("div");
      const s = document.createElement("span");
      s.textContent = lbl;
      const st = document.createElement("strong");
      st.textContent = val;
      box.appendChild(s);
      box.appendChild(st);
      macros.appendChild(box);
    });

    const saveBtn = document.createElement("button");
    saveBtn.type = "button";
    saveBtn.className = "btn btn-soft btn-xs";
    saveBtn.textContent = isZh ? "+ 收藏至查詢紀錄" : "+ Save to History";
    saveBtn.addEventListener("click", () => saveFoodItem(item));

    card.appendChild(head);
    card.appendChild(macros);
    card.appendChild(saveBtn);
    grid.appendChild(card);
  });

  await loadSystemMetrics();
}

function searchFood(event) {
  event.preventDefault();
  executeFoodSearch(document.getElementById("foodQuery").value);
}

async function flushL1Cache() {
  const resp = await fetch("/api/v1/foods/cache/clear-l1", { method: "POST" });
  if (resp.ok) {
    await loadSystemMetrics();
    showToast(
      currentLang === "zh"
        ? "已清除 L1 RAM 快取！再次查詢同關鍵字將觸發 L2_HIT SQLite 回填"
        : "L1 RAM flushed! Re-search the same keyword to verify L2_HIT backfill."
    );
  }
}

async function saveFoodItem(item) {
  const resp = await fetch("/api/v1/foods/history", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      keyword: lastFoodSearchMeta.query,
      food_name: item.name_zh ? `${item.name_zh} (${item.description})` : item.description,
      calories_kcal: item.calories_kcal,
      unit: item.unit,
      source: lastFoodSearchMeta.source,
    }),
  });
  if (resp.ok) {
    await loadFoodHistory();
    await loadSystemMetrics();
    showToast(currentLang === "zh" ? "已加入食物收藏紀錄" : "Saved to food history");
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
    tr.appendChild(makeCell(idx + 1, "mono"));
    tr.appendChild(makeCell(r.keyword));
    tr.appendChild(makeCell(r.food_name));
    tr.appendChild(makeCell(`${r.calories_kcal} kcal / ${r.unit}`, "mono"));
    tr.appendChild(makeCell(r.source, "mono"));
    const tdAct = document.createElement("td");
    const delBtn = document.createElement("button");
    delBtn.className = "btn btn-outline btn-xs";
    delBtn.textContent = currentLang === "zh" ? "刪除" : "Del";
    delBtn.addEventListener("click", async () => {
      await fetch(`/api/v1/foods/history/${r.id}`, { method: "DELETE" });
      await loadFoodHistory();
      await loadSystemMetrics();
    });
    tdAct.appendChild(delBtn);
    tr.appendChild(tdAct);
    tbody.appendChild(tr);
  });
}

async function loadSystemMetrics() {
  const resp = await fetch("/api/v1/metrics");
  if (!resp.ok) return;
  const data = await resp.json();
  const c = data.cache;
  const req = data.requests || { api_requests: 0, avg_latency_ms: 0 };
  document.getElementById("metricsSummary").textContent =
    `Cache ${c.hit_rate_pct}% (L1:${c.l1_hits} L2:${c.l2_hits} M:${c.misses}) · Avg ${req.avg_latency_ms}ms · Logs ${data.database.body_logs_count}`;
}

// --- Cross-tab action bindings ---
document.getElementById("applyTargetCalBtn").addEventListener("click", () => {
  if (!lastPredictData) return;
  const target = lastPredictData.calibrated_target_calories || lastPredictData.target_calories;
  document.getElementById("daily_calories").value = Math.round(target);
  runPrediction(false);
});

document.getElementById("jumpToMealPlanBtn").addEventListener("click", () => {
  switchTab("tab-lp");
  runMealPlan(false);
});

document.getElementById("applyCalAndPredictBtn").addEventListener("click", () => {
  document.getElementById("use_calibration").checked = true;
  switchTab("tab-predict");
  runPrediction(false);
});

document.querySelectorAll("#quickSearchChips .chip-btn").forEach((chip) => {
  chip.addEventListener("click", () => executeFoodSearch(chip.dataset.q));
});

// --- Event Listeners & Init ---
document.getElementById("predictForm").addEventListener("submit", submitPrediction);
document.getElementById("bodyLogForm").addEventListener("submit", submitBodyLog);
document.getElementById("seedDemoBtn").addEventListener("click", seedDemoLogs);
document.getElementById("clearLogsBtn").addEventListener("click", clearBodyLogs);
document.getElementById("mealPlanForm").addEventListener("submit", submitMealPlan);
document.getElementById("foodSearchForm").addEventListener("submit", searchFood);
document.getElementById("flushL1Btn").addEventListener("click", flushL1Cache);

document.getElementById("log_date").value = new Date().toISOString().slice(0, 10);

applyLanguage();
loadBodyLogs();
loadFoodHistory();
runPrediction(true);
