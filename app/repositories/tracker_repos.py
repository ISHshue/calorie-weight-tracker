"""Concrete repositories for body logs, prediction history, food history, and L2 cache."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from sqlalchemy import desc

from app.domain.entities import HistoricalLogPoint, UserProfile
from app.models import BodyLog, FoodCacheEntry, FoodSearchRecord, PredictionRecord
from app.repositories.base import SQLAlchemyRepository


class BodyLogRepository(SQLAlchemyRepository[BodyLog]):
    """Persistence gateway for daily body weight and calorie logs."""

    model_cls = BodyLog

    def list_ordered(self) -> list[BodyLog]:
        return self._db.query(BodyLog).order_by(BodyLog.log_date.asc()).all()

    def list_history_points(self) -> list[HistoricalLogPoint]:
        return [
            HistoricalLogPoint(
                log_date=row.log_date,
                weight_kg=row.weight_kg,
                daily_calories=row.daily_calories,
            )
            for row in self.list_ordered()
        ]

    def get_by_date(self, log_date: date) -> BodyLog | None:
        return self._db.query(BodyLog).filter(BodyLog.log_date == log_date).first()

    def upsert(
        self,
        *,
        log_date: date,
        weight_kg: float,
        daily_calories: float,
        note: str = "",
    ) -> BodyLog:
        existing = self.get_by_date(log_date)
        if existing is not None:
            existing.weight_kg = weight_kg
            existing.daily_calories = daily_calories
            existing.note = note
            self._db.commit()
            self._db.refresh(existing)
            return existing

        entry = BodyLog(
            log_date=log_date,
            weight_kg=weight_kg,
            daily_calories=daily_calories,
            note=note,
        )
        return self.add(entry, commit=True)

    def clear_all(self) -> int:
        deleted = self._db.query(BodyLog).delete()
        self._db.commit()
        return deleted

    def replace_all(self, entries: list[BodyLog]) -> list[BodyLog]:
        self._db.query(BodyLog).delete()
        for entry in entries:
            self._db.add(entry)
        self._db.commit()
        for entry in entries:
            self._db.refresh(entry)
        return entries


class PredictionRepository(SQLAlchemyRepository[PredictionRecord]):
    """Persistence gateway for historical weight prediction records."""

    model_cls = PredictionRecord

    def list_recent(self, limit: int = 20) -> list[PredictionRecord]:
        safe_limit = max(1, min(limit, 100))
        return (
            self._db.query(PredictionRecord)
            .order_by(desc(PredictionRecord.id))
            .limit(safe_limit)
            .all()
        )

    def save_prediction(
        self,
        *,
        profile: UserProfile,
        daily_calories: float,
        after_days: int,
        result: dict[str, Any],
    ) -> PredictionRecord:
        record = PredictionRecord(
            height_cm=profile.height_cm,
            weight_kg=profile.weight_kg,
            age=profile.age,
            gender=profile.gender,
            activity_level=profile.activity_level,
            diet_type=profile.diet_type,
            goal=profile.goal,
            daily_calories=daily_calories,
            after_days=after_days,
            bmi=result["bmi"],
            bmr=result["bmr"],
            tdee=result["tdee"],
            static_predicted_weight=result["static_predicted_weight"],
            dynamic_predicted_weight=result["dynamic_predicted_weight"],
            calibrated_predicted_weight=result["calibrated_predicted_weight"],
            estimated_bias_kcal=float(result["calibration"]["estimated_bias_kcal"]),
        )
        return self.add(record, commit=True)


class FoodHistoryRepository(SQLAlchemyRepository[FoodSearchRecord]):
    """Persistence gateway for user-saved food nutrition lookups."""

    model_cls = FoodSearchRecord

    def list_recent(self, limit: int = 30) -> list[FoodSearchRecord]:
        safe_limit = max(1, min(limit, 100))
        return (
            self._db.query(FoodSearchRecord)
            .order_by(desc(FoodSearchRecord.id))
            .limit(safe_limit)
            .all()
        )

    def create_entry(
        self,
        *,
        keyword: str,
        food_name: str,
        calories_kcal: float,
        unit: str = "100g",
        source: str = "local",
    ) -> FoodSearchRecord:
        row = FoodSearchRecord(
            keyword=keyword,
            food_name=food_name,
            calories_kcal=calories_kcal,
            unit=unit,
            source=source,
        )
        return self.add(row, commit=True)


class FoodCacheRepository(SQLAlchemyRepository[FoodCacheEntry]):
    """Persistence gateway for L2 SQLite nutrition cache entries."""

    model_cls = FoodCacheEntry

    def upsert(
        self,
        *,
        query_key: str,
        payload_json: str,
        source: str,
        cached_at: datetime,
    ) -> FoodCacheEntry:
        existing = self.get_by_id(query_key)
        if existing is not None:
            existing.payload_json = payload_json
            existing.source = source
            existing.cached_at = cached_at
            self._db.commit()
            return existing

        entry = FoodCacheEntry(
            query_key=query_key,
            payload_json=payload_json,
            source=source,
            cached_at=cached_at,
        )
        self._db.add(entry)
        self._db.commit()
        return entry
