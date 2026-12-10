"""Application configuration loaded from environment variables."""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings:
    APP_TITLE: str = "Calorie & Weight Tracker API"
    APP_VERSION: str = "2.0.0"
    USDA_API_KEY: str = os.environ.get("USDA_API_KEY", "")
    USDA_API_URL: str = "https://api.nal.usda.gov/fdc/v1/foods/search"
    USDA_TIMEOUT_SECONDS: float = float(os.environ.get("USDA_TIMEOUT_SECONDS", "5.0"))
    DATABASE_URL: str = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'tracker.db'}"
    )
    CACHE_TTL_SECONDS: int = int(os.environ.get("CACHE_TTL_SECONDS", "3600"))
    CACHE_MAX_MEMORY_ITEMS: int = int(os.environ.get("CACHE_MAX_MEMORY_ITEMS", "256"))


settings = Settings()
