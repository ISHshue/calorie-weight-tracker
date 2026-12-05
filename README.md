# The Impact of Daily Diet and Exercise on Weight

畢業專題：以 Flask 開發的網頁應用程式，用於分析日常飲食與運動習慣對體重的影響，提供 BMR / TDEE 計算、體重變化預測、六大類食物建議份數視覺化，以及串接 USDA FoodData Central API 的食物熱量查詢功能。

## 主要功能

- **身體數據計算與體重預測（`/predict`）**：輸入身高、體重、年齡、性別、活動量、飲食習慣、每日攝取熱量與天數，計算 BMR、TDEE、BMI 與預測體重，並提供健康建議。
- **六大類食物份數圖表**：透過 Chart.js 視覺化呈現每日建議飲食分配（全穀雜糧、豆魚蛋肉、乳品、蔬菜、水果、油脂與堅果種子）。
- **USDA 食物熱量查詢（`/search_food`）**：串接 [USDA FoodData Central API](https://fdc.nal.usda.gov/) 查詢食物每 100g 熱量，並記錄查詢歷史。
- **查詢與身體數據歷史表格**：即時記錄與檢視食物查詢歷史及身體數據預測紀錄。

## 專案結構

```text
calorie-weight-tracker/
├── app.py                  # Flask 後端主程式
├── templates/
│   └── index.html          # 前端介面與 Chart.js 圖表
├── docs/
│   ├── 專題海報.pdf         # 專題海報
│   └── 專題簡報.pdf         # 專題簡報
├── requirements.txt        # Python 套件相依清單
├── .env.example            # 環境變數設定範例
└── .gitignore
```

## 快速開始

### 1. 安裝相依套件

請先確認已安裝 Python 3，接著安裝所需套件：

```bash
pip install -r requirements.txt
```

### 2. 設定 USDA API Key

複製 `.env.example` 為 `.env`，並填入您的 [USDA FoodData Central API Key](https://fdc.nal.usda.gov/api-key-signup.html)：

```bash
cp .env.example .env
```

編輯 `.env`：

```env
USDA_API_KEY=your_actual_api_key_here
```

（亦可直接透過系統環境變數設定 `export USDA_API_KEY=your_actual_api_key_here`。）

### 3. 啟動應用程式

```bash
python3 app.py
```

啟動後於瀏覽器開啟：`http://127.0.0.1:5000/`

## 參考資料

1. 衛生福利部國民健康署（HPA）— [每日飲食建議量](https://www.hpa.gov.tw/Pages/Detail.aspx?nodeid=544&pid=728)
2. Lopes et al. (2016), *European Journal of Clinical Nutrition* — [Misreport of energy intake assessed with food records and 24-h recalls compared with total energy expenditure estimated with DLW](https://www.nature.com/articles/ejcn201685)
3. Anjos, Wahrlich, & Vasconcellos, *Public Health Nutrition* — BMR in a Brazilian adult probability sample
4. 美國農業部（USDA）— [FoodData Central API](https://fdc.nal.usda.gov/food-search?type=Foundation)
