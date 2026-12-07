"""SQLAlchemy ORM models for persistence and L2 API cache."""

from datetime import date, datetime, timezone

from sqlalchemy import Date, DateTime, Float, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class BodyLog(Base):
    """Daily user weight and calorie intake record for personalized calibration."""

    __tablename__ = "body_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    log_date: Mapped[date] = mapped_column(Date, unique=True, index=True, nullable=False)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    daily_calories: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[str] = mapped_column(String(200), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class PredictionRecord(Base):
    """Persisted history of body data survey and model predictions."""

    __tablename__ = "prediction_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    height_cm: Mapped[float] = mapped_column(Float, nullable=False)
    weight_kg: Mapped[float] = mapped_column(Float, nullable=False)
    age: Mapped[int] = mapped_column(Integer, nullable=False)
    gender: Mapped[str] = mapped_column(String(16), nullable=False)
    activity_level: Mapped[str] = mapped_column(String(32), nullable=False)
    diet_type: Mapped[str] = mapped_column(String(32), nullable=False)
    goal: Mapped[str] = mapped_column(String(32), nullable=False)
    daily_calories: Mapped[float] = mapped_column(Float, nullable=False)
    after_days: Mapped[int] = mapped_column(Integer, nullable=False)
    bmi: Mapped[float] = mapped_column(Float, nullable=False)
    bmr: Mapped[float] = mapped_column(Float, nullable=False)
    tdee: Mapped[float] = mapped_column(Float, nullable=False)
    static_predicted_weight: Mapped[float] = mapped_column(Float, nullable=False)
    dynamic_predicted_weight: Mapped[float] = mapped_column(Float, nullable=False)
    calibrated_predicted_weight: Mapped[float | None] = mapped_column(Float, nullable=True)
    estimated_bias_kcal: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class FoodSearchRecord(Base):
    """Persisted history of user food searches and selections."""

    __tablename__ = "food_search_records"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    keyword: Mapped[str] = mapped_column(String(120), nullable=False)
    food_name: Mapped[str] = mapped_column(String(255), nullable=False)
    calories_kcal: Mapped[float] = mapped_column(Float, nullable=False)
    unit: Mapped[str] = mapped_column(String(32), default="100g", nullable=False)
    source: Mapped[str] = mapped_column(String(32), default="local", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)


class FoodCacheEntry(Base):
    """L2 persistent cache for USDA FoodData Central queries."""

    __tablename__ = "food_cache_entries"

    query_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    payload_json: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    cached_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)
