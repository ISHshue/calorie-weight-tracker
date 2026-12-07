# Calorie & Weight Analytics Engine (v2.0)

An upgraded full-stack & algorithmic extension of my undergraduate graduation project (*"The Impact of Daily Diet and Exercise on Weight"*).  
Re-architected from a single-file Flask form into a modular **FastAPI + SQLAlchemy** backend featuring **day-by-day dynamic metabolic simulation**, **personalized residual bias calibration**, a **Two-Stage Linear Programming (HiGHS) meal optimizer**, a **thread-safe L1/L2 TTL cache**, automated testing (`pytest`), Docker containerization, and reproducible quantitative benchmarks.

---

## Key Upgrades from v1 (Graduation Project) to v2

| Dimension | v1 (Original Graduation Project) | v2 (Refactored Engineering & Algorithm Upgrade) |
| :--- | :--- | :--- |
| **Backend Architecture** | Single-file Flask (`app.py`), no input validation | Layered **FastAPI + Pydantic v2 + SQLAlchemy 2.0** with OpenAPI `/docs` and timing middleware |
| **Weight Modeling** | Static `7700 kcal/kg` formula (had `Afterdays²` bug, ignored `TDEE`, BMI `[24.9, 25.0)` gap) | **3-Model Comparison**: Fixed Static Baseline vs. **Dynamic Daily Metabolic Simulation** vs. **Personalized Residual Calibration** (Empirical-Bayes shrinkage) |
| **Meal Recommendation** | Hardcoded 6-food-group ratio division | **Two-Stage L1 Linear Programming (SciPy HiGHS)** optimizing calories, P/C/F macros, food-group minimums & diet restrictions (`< 7 ms` P95) |
| **External API & Storage** | Uncached synchronous USDA calls; in-memory JS arrays lost on refresh | **Thread-safe L1 (RAM LRU+TTL) + L2 (SQLite) Cache** with telemetry & local fallback; full SQLite persistence |
| **Quality & Verification** | Manual testing only; Chart.js reuse & `innerHTML` XSS bugs | **32 `pytest` unit & integration tests**, GitHub Actions CI, `Dockerfile`, safe DOM rendering, reproducible benchmark suite |

---

## System Architecture

```mermaid
flowchart LR
    UI["Web Dashboard<br/>(Chart.js + Safe DOM)"] -->|REST JSON| API["FastAPI Gateway<br/>(Pydantic v2 + Timing Middleware)"]
    Swagger["OpenAPI Swagger (/docs)"] --> API

    subgraph Routers ["Layered API Routers (/api/v1)"]
        R1["/predict & /predictions"]
        R2["/logs & /calibration"]
        R3["/meal-plan"]
        R4["/foods/search & /history"]
        R5["/health & /metrics"]
    end

    API --> Routers

    subgraph Services ["Domain Services"]
        S1["Prediction Engine<br/>Static · Dynamic · Calibrated"]
        S2["Two-Stage LP Optimizer<br/>SciPy HiGHS vs Greedy"]
        S3["Two-Tier TTL Cache<br/>L1 RAM LRU + L2 SQLite"]
    end

    R1 --> S1
    R2 --> S1
    R3 --> S2
    R4 --> S3

    S1 --> DB[("SQLite / SQLAlchemy ORM")]
    S3 --> DB
    S3 -->|Cache MISS| USDA["USDA FoodData Central API<br/>(with Local Catalog Fallback)"]
```

---

## Core Algorithms & Formulations

### 1. Dynamic Daily Metabolic Simulation & Residual Calibration (`app/services/prediction.py`)

- **Dynamic Daily Update (Metabolic Adaptation)**: Rather than assuming fixed expenditure over months, daily TDEE updates with body mass plus an adaptive thermogenesis term ($\beta = 8.0\ \text{kcal/kg}$, yielding $\sim 23.5\ \text{kcal/kg}$ total adaptation aligned with Hall et al., 2011):
  $$\text{TDEE}_t = \text{BMR}(W_{t-1}) \cdot m_{\text{activity}} + \beta \cdot (W_{t-1} - W_0), \qquad W_t = W_{t-1} + \frac{E_{\text{intake}} + \hat{b} - \text{TDEE}_t}{7700}$$
- **Personalized Residual Calibration (Addressing Intake Misreporting — Lopes et al., 2016)**: Given multi-day historical body-weight logs $(t_i, W_i, E_i)$, we estimate the hidden daily energy offset $b_{\text{raw}}$ between observed and simulated weight trends using endpoint-averaged weights (reducing daily water-weight variance) and apply **Empirical-Bayes / L2 shrinkage** to avoid overfitting short histories:
  $$\hat{b} = \frac{\Delta T}{\Delta T + k_0} \cdot b_{\text{raw}} \qquad (k_0 = 10\text{ days})$$

### 2. Two-Stage Linear Programming Meal Optimizer (`app/services/meal_planner.py`)

- **Stage 1 (Global L1 Goal Programming)**: Solves for nonnegative food servings $x_i \in [0, u_i]$ and slack/surplus variables $s_k^+, s_k^- \ge 0$ minimizing weighted L1 deviation from target calories, protein, carbs, and fat subject to dietary tags and food-group minimums (Vegetables, Whole Grains, Protein, Fruits).
- **Stage 2 (Cardinality Refinement)**: Selects the top-$K$ (`max_items`) calorie contributors and re-solves the LP strictly over those $K$ items so the final concise menu preserves tight calorie and macronutrient accuracy.

### 3. Thread-Safe Two-Tier Cache (`app/services/cache.py`)

- **L1 Cache**: Process-local `OrderedDict` LRU cache with per-entry monotonic TTL and `threading.RLock` concurrency safety.
- **L2 Cache**: Persistent SQLite table (`food_cache_entries`) with UTC TTL validation; L2 hits automatically promote entries back into L1.
- **Telemetry**: Live hit/miss/eviction counters exposed via `GET /api/v1/metrics` and per-request `X-Process-Time-Ms` headers.

---

## Quantitative Benchmark Results

All results below are reproducible via `python experiments/run_benchmarks.py` (metrics saved in [`experiments/benchmark_summary.json`](experiments/benchmark_summary.json)).

### Experiment 1: Weight Forecast Accuracy (40 Synthetic Profiles, 10–20% Intake Misreporting + Scale Noise)

| Horizon | Static Linear RMSE (kg) | Dynamic Metabolic RMSE (kg) | Calibrated Dynamic RMSE (kg) | Error Reduction vs. Static |
| :--- | :---: | :---: | :---: | :---: |
| **30 Days** | 1.139 | 1.055 | **0.462** | **-59.4%** |
| **90 Days** | 3.626 | 2.894 | **1.267** | **-65.1%** |
| **180 Days** | 7.809 | 5.087 | **2.229** | **-71.5%** |

![Weight Model Benchmark](docs/figures/weight_model_benchmark.png)

### Experiment 2: Two-Stage LP vs. Greedy Heuristic Meal Planning (60 Random Profiles)

| Metric | Greedy Heuristic (Baseline) | Two-Stage LP (SciPy HiGHS) |
| :--- | :---: | :---: |
| **Mean Macronutrient Deviation (P/C/F %)** | 57.48% | **2.85%** |
| **Multi-Constraint Pass Rate (`Cal<=5%` & `Macro<=15%`)** | 11.7% | **96.7%** |
| **Solve Latency (P50 / P95)** | < 1 ms | **4.97 ms / 5.43 ms** |

![Meal Optimizer Benchmark](docs/figures/meal_optimizer_benchmark.png)

### Experiment 3: Two-Tier Cache Lookup Latency (P50 / P95)

| Lookup Tier | P50 Latency (ms) | P95 Latency (ms) | Speedup vs. Cold API (P95) |
| :--- | :---: | :---: | :---: |
| **Cold External API (MISS, 180–300 ms RTT)** | 261.81 ms | 308.59 ms | 1.0x |
| **L2 SQLite Cache (`L2_HIT`)** | 0.41 ms | 0.83 ms | **372x** |
| **L1 Memory LRU Cache (`L1_HIT`)** | 0.002 ms | 0.002 ms | **> 100,000x** |

![Cache Latency Benchmark](docs/figures/cache_latency_benchmark.png)

---

## Project Structure

```text
calorie-weight-tracker/
├── app/
│   ├── main.py                  # FastAPI entrypoint, timing middleware, static/templates
│   ├── config.py                # Environment-driven configuration
│   ├── database.py              # SQLAlchemy 2.0 engine & session dependency
│   ├── models.py                # ORM tables (BodyLog, PredictionRecord, FoodSearchRecord, FoodCacheEntry)
│   ├── schemas.py               # Strict Pydantic v2 request/response schemas
│   ├── data/usda_foods.json     # Curated USDA nutrition dataset (30 everyday foods)
│   ├── routers/                 # Versioned REST endpoints (/api/v1/*)
│   └── services/                # prediction.py, meal_planner.py, cache.py, nutrition.py
├── templates/index.html         # 4-tab interactive dashboard
├── static/                      # app.js (safe DOM, Chart.js lifecycle) & styles.css
├── experiments/                 # Reproducible benchmark script & JSON results
├── tests/                       # 32 pytest unit & integration tests
├── docs/                        # Original poster/slides, benchmark figures, technical study guide
├── .github/workflows/ci.yml     # GitHub Actions CI pipeline
├── Dockerfile
└── requirements.txt
```

---

## Quick Start

### Option A: Local Python Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: configure USDA API key (offline local USDA catalog works automatically without key)
cp .env.example .env

# Run FastAPI server
uvicorn app.main:app --reload
```

Open:
- Interactive Dashboard: `http://127.0.0.1:8000/`
- Swagger OpenAPI Docs: `http://127.0.0.1:8000/docs`

### Option B: Docker

```bash
docker build -t calorie-weight-tracker .
docker run -p 8000:8000 calorie-weight-tracker
```

### Run Tests & Reproduce Benchmarks

```bash
pytest -v
python experiments/run_benchmarks.py
```

---

## References

1. Taiwan Health Promotion Administration (HPA) — [Daily Dietary Guidelines](https://www.hpa.gov.tw/Pages/Detail.aspx?nodeid=544&pid=728)
2. Lopes et al. (2016), *European Journal of Clinical Nutrition* — [Misreport of energy intake assessed with food records and 24-h recalls compared with total energy expenditure estimated with DLW](https://www.nature.com/articles/ejcn201685)
3. Hall et al. (2011), *The Lancet* — Quantification of the effect of energy imbalance on bodyweight
4. USDA — [FoodData Central API](https://fdc.nal.usda.gov/)
