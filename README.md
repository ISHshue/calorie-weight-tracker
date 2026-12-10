# Calorie & Weight Tracker

個人化飲食熱量追蹤、體重變化模擬與菜單最佳化系統。

本專案延伸自大學畢業專題（*The Impact of Daily Diet and Exercise on Weight*）。原始版本以單檔 Flask 與靜態熱量公式實作，重構後改採分層式 **FastAPI + SQLAlchemy** 後端架構，並針對長期體重預測失真、飲食熱量記錄低報、排餐缺乏多目標約束以及外部 API 查詢延遲等問題，實作對應的演算法與系統層優化。

---

## 主要功能與改進

- **後端架構與資料持久化**：使用 FastAPI、Pydantic v2 與 SQLAlchemy 2.0（SQLite）分離路由、驗證與資料存取層，提供 OpenAPI 互動文件（`/docs`）、請求處理時間標頭（`X-Process-Time-Ms`）與即時統計端點（`/api/v1/metrics`）。
- **逐日動態代謝模擬與個人化殘差校正**：修正靜態 `7700 kcal/kg` 線性公式忽略代謝適應的問題，改以逐日更新 BMR/TDEE 進行模擬；並根據使用者歷史體重與熱量日誌，估算個人隱藏熱量偏差（如飲食紀錄低報或個體代謝差異）。
- **兩階段線性規劃（Two-Stage LP）自動排餐**：透過 SciPy HiGHS 求解 L1 目標規劃，在熱量、三大營養素（蛋白質／碳水／脂肪）、飲食禁忌（均衡／全素／奶蛋素／高肉）與食物類別最低份數等限制下，自動產生每日菜單並與 Greedy 基準比較。
- **雙層 TTL 快取（L1 RAM LRU + L2 SQLite）**：針對 USDA FoodData Central 營養查詢實作執行緒安全（`RLock`）的兩層快取，支援 L2 命中自動回填 L1，並在無 API Key 或外部服務不可用時自動切換至本地 USDA 食材庫。
- **自動化測試與容器化**：包含 32 項 `pytest` 單元與整合測試、GitHub Actions CI 工作流程、Dockerfile 與可重現的基準測試腳本。

---

## 系統架構

```mermaid
flowchart LR
    UI["Web Dashboard (Chart.js)"] -->|REST JSON| API["FastAPI (Pydantic v2 + Timing Middleware)"]
    Docs["OpenAPI /docs"] --> API

    subgraph Routers ["API Routers (/api/v1)"]
        R1["/predict, /predictions"]
        R2["/logs, /logs/calibration"]
        R3["/meal-plan"]
        R4["/foods/search, /foods/history"]
        R5["/health, /metrics"]
    end

    API --> Routers

    subgraph Services ["Domain Services"]
        S1["Prediction Service<br/>Static / Dynamic / Calibrated"]
        S2["Meal Planner<br/>Two-Stage LP (HiGHS)"]
        S3["Two-Tier Cache<br/>L1 RAM LRU + L2 SQLite"]
    end

    R1 --> S1
    R2 --> S1
    R3 --> S2
    R4 --> S3

    S1 --> DB[("SQLite (SQLAlchemy ORM)")]
    S3 --> DB
    S3 -->|Cache MISS| USDA["USDA FoodData Central API<br/>(Fallback: Local Catalog)"]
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

- **Stage 1（L1 目標規劃）**：對符合飲食偏好的食材設定非負份數變數 $x_i \in [0, u_i]$，並為熱量、蛋白質、碳水與脂肪各引入鬆弛／超額變數 $s_k^+, s_k^- \ge 0$ 將絕對誤差線性化，搭配蔬菜、全穀、蛋白質與水果的最低份數限制，由 SciPy HiGHS 求解。
- **Stage 2（品項精簡重解）**：若第一階段選出的品項數超過上限 `max_items`，選取熱量貢獻前 $K$ 項食材後重新求解一次 LP，確保精簡後的菜單仍能貼近熱量與營養素目標。

### 3. 執行緒安全雙層快取（`app/services/cache.py`）

- **L1 快取**：行程內 `OrderedDict` 實作 $O(1)$ LRU 淘汰與 monotonic TTL，並以 `threading.RLock` 保護併發讀寫。
- **L2 快取**：持久化於 SQLite `food_cache_entries` 資料表，L2 命中時自動回填至 L1，過期項目則於讀取時清除。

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
| **三大營養素平均偏差（P/C/F）** | 57.48% | **2.85%** |
| **多約束通過率（熱量誤差 ≤ 5% 且營養素偏差 ≤ 15%）** | 11.7% | **96.7%** |
| **求解延遲（P50 / P95）** | < 1 ms | **4.97 ms / 5.43 ms** |

![Meal Optimizer Benchmark](docs/figures/meal_optimizer_benchmark.png)

### 實驗三：雙層快取查詢延遲比較

| 查詢層級 | P50 延遲 (ms) | P95 延遲 (ms) | 相較冷查詢加速比 (P95) |
| :--- | :---: | :---: | :---: |
| **外部 API 冷查詢（MISS，模擬 180–300 ms RTT）** | 261.81 | 308.59 | 1.0x |
| **L2 SQLite 快取命中（`L2_HIT`）** | 0.41 | 0.83 | **372x** |
| **L1 記憶體快取命中（`L1_HIT`）** | 0.002 | 0.002 | **> 100,000x** |

![Cache Latency Benchmark](docs/figures/cache_latency_benchmark.png)

---

## API 端點一覽

啟動服務後可於 `/docs` 直接檢視並測試所有端點：

| Method | Path | 說明 |
| :--- | :--- | :--- |
| `POST` | `/api/v1/predict` | 計算 BMI/BMR/TDEE 與三種體重預測曲線並存入紀錄 |
| `GET` | `/api/v1/predictions` | 取得歷史預測紀錄 |
| `GET` / `POST` / `DELETE` | `/api/v1/logs` | 查詢、新增／更新或清除每日體重與熱量日誌 |
| `POST` | `/api/v1/logs/seed-demo` | 建立 14 天模擬日誌以測試殘差校正流程 |
| `GET` | `/api/v1/logs/calibration` | 檢視目前估算之個人熱量偏差與縮減權重 |
| `POST` | `/api/v1/meal-plan` | 以 Two-Stage LP 求解最佳每日菜單並附 Greedy 對照 |
| `POST` | `/api/v1/foods/search` | 查詢食物營養素（經由 L1/L2 快取與 USDA / 本地資料源） |
| `GET` / `POST` | `/api/v1/foods/history` | 讀寫已儲存的食物查詢紀錄 |
| `GET` | `/api/v1/health` | 服務健康檢查 |
| `GET` | `/api/v1/metrics` | 快取命中率、淘汰次數與資料表筆數統計 |

---

## 快速開始

### 本機執行（Python 3.12+）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 選用：若需連線至即時 USDA API，可複製 .env.example 並填入 USDA_API_KEY
# 未設定時系統會自動使用內建本地 USDA 食材庫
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

### 執行測試與基準實驗

```bash
# 執行全部 32 項單元與整合測試
pytest -v

# 重現實驗數據與圖表
python experiments/run_benchmarks.py
```

---

## 專案結構

```text
calorie-weight-tracker/
├── app/
│   ├── main.py                  # FastAPI 進入點與耗時 Middleware
│   ├── config.py                # 環境變數設定
│   ├── database.py              # SQLAlchemy 引擎與 Session 依賴注入
│   ├── models.py                # ORM 資料表定義
│   ├── schemas.py               # Pydantic v2 輸入輸出驗證結構
│   ├── data/usda_foods.json     # 內建 USDA 營養資料表
│   ├── routers/                 # /api/v1 路由模組
│   └── services/                # 預測模型、LP 排餐、雙層快取與營養查詢服務
├── templates/index.html         # 前端儀表板頁面
├── static/                      # app.js 與 styles.css
├── experiments/                 # 基準實驗腳本與輸出 JSON
├── tests/                       # pytest 單元與整合測試
├── docs/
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
