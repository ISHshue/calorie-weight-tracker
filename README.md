# Calorie & Weight Tracker

個人化飲食熱量追蹤、體重變化模擬與菜單最佳化系統。

本專案延伸自大學畢業專題（*The Impact of Daily Diet and Exercise on Weight*）。經過分層式 **FastAPI + SQLAlchemy 2.0** 重構與 **OOP 物件導向架構升級（v2.1）**，針對長期體重預測失真、飲食熱量記錄低報、排餐缺乏多目標約束以及外部 API 查詢延遲等問題，以清晰的領域物件、設計模式與系統層優化加以解決。

---

## 主要功能與改進

- **全端分層與 OOP 物件導向架構（v2.1）**：
  - 後端採用 **Domain Value Objects**（`UserProfile`、`MacroNutrients`、`FoodCatalogItem`）、**Strategy Pattern**（體重預測模型／排餐最佳化器）、**Composition**（雙層快取 `InMemoryLRUCache` + `SQLiteFoodCache` 並保留 L2→L1 剩餘 TTL）、**Chain of Responsibility**（營養資料源備援鏈）、**Facade**（`WeightPredictionEngine`、`MealPlanningService`）與 **Generic Repository Pattern**（`SQLAlchemyRepository[ModelT]`）。
  - 前端提供繁體中文／英文即時切換、本地封裝 Chart.js（零 CDN 依賴）、情境範本、實測 vs. 未校正殘差視覺化圖表、LP vs. Greedy 基準對照卡、早／午／晚／點心分餐檢視與 L1 快取即時清除實驗台。
- **逐日動態代謝模擬與個人化殘差校正**：以 `StaticLinearModel`、`DynamicMetabolicModel` 與 `CalibratedDynamicModel` 多型實作三種體重預測曲線，搭配 `ResidualBiasCalibrator`（Empirical-Bayes 縮減權重）估算個人隱藏熱量偏差，提供安全赤字警示、校正建議熱量與 `/api/v1/logs/analysis` 觀察值對照分析。
- **兩階段線性規劃（Two-Stage LP）自動排餐**：透過 SciPy HiGHS 求解 L1 目標規劃，修正高熱量密度食材剪枝並加入 Stage 2 食物類別覆蓋與容量保護，支援飲食禁忌、**中英文食材排除（`exclude_foods`）** 與 **早／午／晚／點心（`meal_slot`）** 分配，多約束通過率達 **100.0%**（平均熱量誤差 **0.06%**）。
- **雙語營養查詢與執行緒安全雙層 TTL 快取（L1 RAM LRU + L2 SQLite）**：支援中英文與別名關鍵字搜尋（如 `chicken`、`雞胸肉`、`地瓜`、`鮭魚`）及相關度排序，支援即時清除 L1 觀察 `MISS → L2_HIT → L1_HIT` 加速效果與防禦性複製。
- **自動化測試、效能基準與容器化**：包含 **53 項 `pytest` 單元、OOP 與整合測試**、SQLite WAL 模式、請求耗時遙測、GitHub Actions CI、Dockerfile 與功能展示短影音（[`docs/demo_short.mp4`](docs/demo_short.mp4)）。

---

## OOP 物件導向架構設計

```mermaid
classDiagram
    class UserProfile {
        +float height_cm
        +float weight_kg
        +int age
        +bmi() float
        +bmr() float
        +tdee() float
        +target_calories() float
        +with_weight(w) UserProfile
    }

    class MacroNutrients {
        +float protein_g
        +float carbs_g
        +float fat_g
        +__add__(other) MacroNutrients
        +__mul__(factor) MacroNutrients
        +estimated_calories() float
    }

    class WeightPredictionModel {
        <<abstract>>
        +name() str
        +simulate(profile, kcal, days, bias) SimulationTrajectory
    }
    class StaticLinearModel
    class DynamicMetabolicModel {
        +step_day(...) tuple
    }
    class CalibratedDynamicModel
    WeightPredictionModel <|-- StaticLinearModel
    WeightPredictionModel <|-- DynamicMetabolicModel
    DynamicMetabolicModel <|-- CalibratedDynamicModel

    class ResidualBiasCalibrator {
        +estimate(profile, logs) CalibrationResult
        +analyze_logs(profile, logs) dict
    }
    class WeightPredictionEngine {
        +predict(profile, ...) dict
    }
    WeightPredictionEngine o-- WeightPredictionModel
    WeightPredictionEngine o-- ResidualBiasCalibrator
    ResidualBiasCalibrator --> DynamicMetabolicModel

    class BaseMealOptimizer {
        <<abstract>>
        +solver_name() str
        +macro_targets(...) MacroNutrients
        +summarize_plan(...) dict
        +solve(foods, ...) tuple
    }
    class TwoStageLPMealOptimizer
    class GreedyMealOptimizer
    BaseMealOptimizer <|-- TwoStageLPMealOptimizer
    BaseMealOptimizer <|-- GreedyMealOptimizer

    class MealPlanningService {
        +generate_plan(...) dict
    }
    class FoodCatalog {
        +filter_by_diet(diet, exclude) list
        +search(query) list
    }
    MealPlanningService o-- BaseMealOptimizer
    MealPlanningService o-- FoodCatalog

    class CacheBackend {
        <<abstract>>
        +get(key) CacheLookupValue
        +set(key, items, source)
        +clear()
    }
    class InMemoryLRUCache
    class SQLiteFoodCache
    class TwoTierFoodCache
    CacheBackend <|-- InMemoryLRUCache
    CacheBackend <|-- SQLiteFoodCache
    TwoTierFoodCache o-- InMemoryLRUCache
    TwoTierFoodCache o-- SQLiteFoodCache

    class NutritionProvider {
        <<abstract>>
        +source_name() str
        +search(query) list
    }
    class UsdaApiNutritionProvider
    class LocalCatalogNutritionProvider
    class NutritionSearchService
    NutritionProvider <|-- UsdaApiNutritionProvider
    NutritionProvider <|-- LocalCatalogNutritionProvider
    NutritionSearchService o-- TwoTierFoodCache
    NutritionSearchService o-- NutritionProvider

    class SQLAlchemyRepository~ModelT~ {
        <<abstract>>
        +get_by_id(id)
        +add(entity)
        +delete_by_id(id)
        +count() int
    }
    class BodyLogRepository
    class PredictionRepository
    class FoodHistoryRepository
    class FoodCacheRepository
    SQLAlchemyRepository <|-- BodyLogRepository
    SQLAlchemyRepository <|-- PredictionRepository
    SQLAlchemyRepository <|-- FoodHistoryRepository
    SQLAlchemyRepository <|-- FoodCacheRepository
```

### OOP 核心原則對照表

| OOP 原則 / 設計模式 | 專案實作位置 | 解決的工程問題 |
| :--- | :--- | :--- |
| **封裝與不可變值物件（Encapsulation）** | `UserProfile`、`MacroNutrients`、`FoodCatalogItem`（`app/domain/entities.py`） | 建構時強制檢查生理數值不變量，支援 `+`／`*` 營養素向量運算與不可變更新 `with_weight()` |
| **抽象與多型（Strategy Pattern）** | `WeightPredictionModel`、`BaseMealOptimizer`、`CacheBackend`、`NutritionProvider` | 統一模擬、排餐、快取層與資料源介面，可自由替換演算法與注入測試替身 |
| **繼承與重用（Inheritance / Template Method）** | `CalibratedDynamicModel(DynamicMetabolicModel)`、`SQLAlchemyRepository[ModelT]`、`BasePanelController` | 消除動態代謝迴圈、CRUD 與前端 DOM 操作重複程式碼 |
| **組合優於繼承（Composition）** | `TwoTierFoodCache`（組合 L1 + L2）、`WeightPredictionEngine`、`MealPlanningService` | 鬆耦合組裝多層快取與多模型對照 |
| **責任鏈（Chain of Responsibility）** | `NutritionSearchService`（`UsdaApiNutritionProvider` → `LocalCatalogNutritionProvider`） | 外部 API 未設定或逾時時無縫降級至本地雙語 USDA 食材庫 |
| **倉儲模式（Repository Pattern）** | `app/repositories/tracker_repos.py` | 將 SQLAlchemy 查詢完全抽離路由層，維持路由薄型化 |

---

## 系統架構

```mermaid
flowchart LR
    UI["Web Dashboard (OOP ES6 + Chart.js / Canvas Fallback)"] -->|REST JSON| API["FastAPI (Pydantic v2 + Timing & Telemetry Middleware)"]
    Docs["OpenAPI /docs"] --> API

    subgraph Routers ["Thin API Routers (/api/v1)"]
        R1["/predict, /predictions"]
        R2["/logs, /logs/calibration, /logs/analysis"]
        R3["/meal-plan"]
        R4["/foods/search, /foods/history, /foods/cache/clear-l1"]
        R5["/health, /metrics"]
    end

    API --> Routers

    subgraph Services ["OOP Domain Services"]
        S1["WeightPredictionEngine<br/>Static / Dynamic / Calibrated"]
        S2["MealPlanningService<br/>Two-Stage LP (HiGHS) vs Greedy"]
        S3["NutritionSearchService<br/>L1 RAM LRU + L2 SQLite + Provider Chain"]
    end

    R1 --> S1
    R2 --> S1
    R3 --> S2
    R4 --> S3

    S1 --> Repos["Repository Layer (SQLAlchemy 2.0)"]
    S3 --> Repos
    Repos --> DB[("SQLite (WAL Mode)")]
    S3 -->|Cache MISS| USDA["USDA FoodData Central API<br/>(Fallback: Bilingual Local Catalog)"]
```

---

## 核心方法說明

### 1. 逐日動態代謝模擬與殘差校正（`app/services/prediction.py`）

- **動態能量平衡更新**：體重變化會同步影響 BMR 與能量消耗，因此每日依前一日體重 $W_{t-1}$ 重新計算基礎代謝與活動消耗，並加入代謝適應係數 $\beta = 8.0\ \text{kcal/kg}$（合併 BMR 斜率合計約 $23.5\ \text{kcal/kg}$，接近 Hall et al., 2011 的估算值）：
  $$\text{TDEE}_t = \text{BMR}(W_{t-1}) \cdot m_{\text{activity}} + \beta \cdot (W_{t-1} - W_0)$$
  $$W_t = W_{t-1} + \frac{E_{\text{intake}} + \hat{b} - \text{TDEE}_t}{7700}$$
- **個人化殘差校正**：參考 Lopes et al. (2016) 指出日常飲食記錄普遍存在低報現象，系統比對使用者過去多日的實際體重變化與理論模擬變化（頭尾各取兩日平均以降低單日水分波動雜訊），反推每日隱藏熱量偏差 $b_{\text{raw}}$，並套用縮減權重避免短天數過擬合：
  $$\hat{b} = \frac{\Delta T}{\Delta T + k_0} \cdot b_{\text{raw}}, \quad k_0 = 10$$

### 2. 兩階段線性規劃排餐（`app/services/meal_planner.py`）

- **Stage 1（L1 目標規劃）**：對符合飲食偏好與排除條件的食材設定非負份數變數 $x_i \in [0, u_i]$，並為熱量、蛋白質、碳水與脂肪各引入鬆弛／超額變數 $s_k^+, s_k^- \ge 0$ 將絕對誤差線性化，搭配蔬菜、全穀、蛋白質與水果的最低份數限制，由 SciPy HiGHS 求解。
- **Stage 2（品項精簡與容量保護重解）**：若第一階段選出的品項數超過上限 `max_items`，優先保留各必要食物類別的主要熱量來源並驗證子集合總熱量容量充足，再針對該精簡子集重解 LP，並自動分配早／午／晚／點心餐次。

### 3. 執行緒安全雙層快取（`app/services/cache.py`）

- **L1 快取（`InMemoryLRUCache`）**：行程內 `OrderedDict` 實作 $O(1)$ LRU 淘汰與 monotonic TTL，並以 `threading.RLock` 保護併發讀寫。
- **L2 快取（`SQLiteFoodCache`）**：持久化於 SQLite `food_cache_entries` 資料表（WAL 模式），L2 命中時自動回填至 L1，過期項目於讀取時清除。

---

## 實驗結果與效能基準

以下實驗可透過 `python experiments/run_benchmarks.py` 完整重現，原始數據輸出於 [`experiments/benchmark_summary.json`](experiments/benchmark_summary.json)。

### 實驗一：體重預測模型誤差比較（40 組模擬案例，含 10–20% 飲食低報與日常體重雜訊）

| 預測天數 | Static Linear RMSE (kg) | Dynamic Daily RMSE (kg) | Calibrated Dynamic RMSE (kg) | 相較靜態基準降幅 |
| :--- | :---: | :---: | :---: | :---: |
| **30 天** | 1.139 | 1.055 | **0.462** | **-59.4%** |
| **90 天** | 3.626 | 2.894 | **1.267** | **-65.1%** |
| **180 天** | 7.809 | 5.087 | **2.229** | **-71.5%** |

![Weight Model Benchmark](docs/figures/weight_model_benchmark.png)

### 實驗二：Two-Stage LP 與 Greedy 排餐比較（60 組隨機飲食與目標組合）

| 指標 | Greedy 基準 | Two-Stage LP (HiGHS) |
| :--- | :---: | :---: |
| **平均熱量誤差** | 0.09% | **0.06%** |
| **三大營養素平均偏差（P/C/F）** | 57.48% | **3.28%** |
| **多約束通過率（熱量誤差 ≤ 5% 且營養素偏差 ≤ 15%）** | 11.7% | **100.0%** |
| **求解延遲（P50 / P95）** | < 1 ms | **5.55 ms / 5.87 ms** |

![Meal Optimizer Benchmark](docs/figures/meal_optimizer_benchmark.png)

### 實驗三：雙層快取查詢延遲比較

| 查詢層級 | P50 延遲 (ms) | P95 延遲 (ms) | 相較冷查詢加速比 (P95) |
| :--- | :---: | :---: | :---: |
| **外部 API 冷查詢（MISS，模擬 180–300 ms RTT）** | 265.55 | 306.16 | 1.0x |
| **L2 SQLite 快取命中（`L2_HIT`）** | 0.46 | 0.59 | **519x** |
| **L1 記憶體快取命中（`L1_HIT`）** | 0.006 | 0.007 | **> 43,000x** |

![Cache Latency Benchmark](docs/figures/cache_latency_benchmark.png)

---

## API 端點一覽

啟動服務後可於 `/docs` 直接檢視並測試所有端點：

| Method | Path | 說明 |
| :--- | :--- | :--- |
| `POST` | `/api/v1/predict` | 計算 BMI/BMR/TDEE、三種體重預測曲線、每週減重速率與安全警示並存入紀錄 |
| `GET` / `DELETE` | `/api/v1/predictions`, `/api/v1/predictions/{id}` | 查詢或刪除歷史預測紀錄 |
| `GET` / `POST` / `DELETE` | `/api/v1/logs`, `/api/v1/logs/{id}` | 查詢、新增／更新或刪除每日體重與熱量日誌 |
| `POST` | `/api/v1/logs/seed-demo` | 建立 14 天模擬日誌以測試殘差校正流程 |
| `GET` | `/api/v1/logs/calibration` | 檢視目前估算之個人熱量偏差與縮減權重 |
| `GET` | `/api/v1/logs/analysis` | 取得觀測體重與未校正理論曲線之逐日殘差分析 |
| `POST` | `/api/v1/meal-plan` | 以 Two-Stage LP 求解最佳每日菜單（支援排除食材與餐次分配）並附 Greedy 對照 |
| `POST` | `/api/v1/foods/search` | 中英文查詢食物營養素（經由 L1/L2 快取與 USDA / 本地資料源） |
| `POST` | `/api/v1/foods/cache/clear-l1` | 清除 L1 記憶體快取以驗證 L2 SQLite 命中與自動回填 |
| `GET` / `POST` / `DELETE` | `/api/v1/foods/history`, `/api/v1/foods/history/{id}` | 讀寫與刪除已儲存的食物查詢紀錄 |
| `GET` | `/api/v1/health` | 服務健康檢查（含食材庫筆數與 API 設定狀態） |
| `GET` | `/api/v1/metrics` | 快取命中率、API 平均延遲與資料表筆數即時遙測 |

---

## 快速開始

### 本機執行（Python 3.12+）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 選用：若需連線至即時 USDA API，可複製 .env.example 並填入 USDA_API_KEY
# 未設定時系統會自動使用內建本地雙語 USDA 食材庫
cp .env.example .env

uvicorn app.main:app --reload
```

啟動後開啟：
- 網頁介面：`http://127.0.0.1:8000/`
- Swagger API 文件：`http://127.0.0.1:8000/docs`

### 使用 Docker 執行

```bash
docker build -t calorie-weight-tracker .
docker run -p 8000:8000 calorie-weight-tracker
```

### 執行測試、基準實驗與短影音生成

```bash
# 執行全部 53 項單元、OOP 與整合測試
pytest -v

# 重現實驗數據與圖表
python experiments/run_benchmarks.py

# 重新產出 9:16 功能展示短影音（1080x1920 MP4）
python scripts/generate_demo_video.py
```

---

## 專案結構

```text
calorie-weight-tracker/
├── app/
│   ├── main.py                  # FastAPI 進入點、RequestTelemetry 與耗時 Middleware
│   ├── config.py                # 環境變數設定 (v2.1.0)
│   ├── database.py              # SQLAlchemy 引擎（SQLite WAL）與 Session 依賴注入
│   ├── models.py                # ORM 資料表定義
│   ├── schemas.py               # Pydantic v2 輸入輸出驗證結構
│   ├── domain/                  # OOP 不可變值物件與領域實體 (UserProfile, MacroNutrients, FoodCatalogItem)
│   ├── repositories/            # 泛型 SQLAlchemyRepository 與各表資料存取層
│   ├── data/usda_foods.json     # 內建雙語 USDA 營養資料表（含中文名稱與別名）
│   ├── routers/                 # /api/v1 薄型路由模組
│   └── services/                # OOP 預測引擎、LP 排餐策略、雙層快取與營養查詢服務
├── templates/index.html         # 繁中／英文雙語前端儀表板
├── static/                      # app.js、styles.css 與本地封裝 Chart.js (vendor/)
├── experiments/                 # 基準實驗腳本與輸出 JSON
├── scripts/                     # 9:16 功能展示短影音自動化生成腳本
├── tests/                       # 53 項 pytest 單元、OOP 與整合測試
├── docs/
│   ├── demo_short.mp4           # 9:16 功能介紹短影音 (1080x1920, 38s)
│   ├── figures/                 # 實驗對比圖表
│   ├── 專題海報.pdf
│   └── 專題簡報.pdf
├── .github/workflows/ci.yml     # GitHub Actions CI 設定
├── Dockerfile
├── pyproject.toml
└── requirements.txt
```

---

## 參考資料

1. 衛生福利部國民健康署（HPA）[每日飲食指南](https://www.hpa.gov.tw/Pages/Detail.aspx?nodeid=544&pid=728)
2. Lopes, T. S. et al. (2016). Misreport of energy intake assessed with food records and 24-h recalls compared with total energy expenditure estimated with DLW. *European Journal of Clinical Nutrition*. [Link](https://www.nature.com/articles/ejcn201685)
3. Hall, K. D. et al. (2011). Quantification of the effect of energy imbalance on bodyweight. *The Lancet*, 378(9793), 826-837.
4. USDA [FoodData Central API](https://fdc.nal.usda.gov/)
