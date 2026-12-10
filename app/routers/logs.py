"""Body weight & calorie log CRUD + demo dataset seeder for calibration testing."""

from datetime import date, timedelta
import random

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import BodyLog
from app.schemas import BodyLogCreate, BodyLogOut, CalibrationSummary, DemoSeedRequest
from app.services.prediction import (
    HistoricalLogPoint,
    estimate_metabolic_bias,
    predict_dynamic_daily,
)

router = APIRouter(prefix="/api/v1/logs", tags=["Body Logs & Calibration"])


@router.get("", response_model=list[BodyLogOut])
def list_body_logs(db: Session = Depends(get_db)):
    """List all logged weight/calorie entries ordered by date ascending."""
    return db.query(BodyLog).order_by(BodyLog.log_date.asc()).all()


@router.post("", response_model=BodyLogOut, status_code=201)
def upsert_body_log(payload: BodyLogCreate, db: Session = Depends(get_db)):
    """Create or update a daily weight & calorie intake log entry."""
    existing = db.query(BodyLog).filter(BodyLog.log_date == payload.log_date).first()
    if existing is not None:
        existing.weight_kg = payload.weight_kg
        existing.daily_calories = payload.daily_calories
        existing.note = payload.note
        db.commit()
        db.refresh(existing)
        return existing

    entry = BodyLog(
        log_date=payload.log_date,
        weight_kg=payload.weight_kg,
        daily_calories=payload.daily_calories,
        note=payload.note,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


@router.delete("/{log_id}", status_code=204)
def delete_body_log(log_id: int, db: Session = Depends(get_db)):
    """Delete a single body log entry by ID."""
    entry = db.get(BodyLog, log_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Body log not found")
    db.delete(entry)
    db.commit()


@router.delete("", status_code=204)
def clear_body_logs(db: Session = Depends(get_db)):
    """Clear all body log entries."""
    db.query(BodyLog).delete()
    db.commit()


@router.post("/seed-demo", response_model=list[BodyLogOut])
def seed_demo_logs(payload: DemoSeedRequest, db: Session = Depends(get_db)):
    """Seed realistic multi-day synthetic logs with noise + hidden intake bias for demo."""
    db.query(BodyLog).delete()

    rng = random.Random(42)
    true_weights, _ = predict_dynamic_daily(
        weight_kg=payload.start_weight_kg,
        height_cm=payload.height_cm,
        age=payload.age,
        gender=payload.gender,
        activity_level=payload.activity_level,
        daily_calories=payload.reported_daily_calories,
        after_days=payload.days - 1,
        calorie_bias_kcal=payload.hidden_bias_kcal,
    )

    today = date.today()
    start_day = today - timedelta(days=payload.days - 1)
    created: list[BodyLog] = []
    for i in range(payload.days):
        # Add realistic +-0.25 kg water-weight scale fluctuation
        noisy_weight = round(true_weights[i] + rng.gauss(0.0, 0.22), 2)
        entry = BodyLog(
            log_date=start_day + timedelta(days=i),
            weight_kg=noisy_weight,
            daily_calories=payload.reported_daily_calories,
            note="Demo synthetic log (simulated under-reporting)",
        )
        db.add(entry)
        created.append(entry)

    db.commit()
    for row in created:
        db.refresh(row)
    return created


@router.get("/calibration", response_model=CalibrationSummary)
def get_calibration_status(
    height_cm: float = Query(172.0, gt=50, le=260),
    age: int = Query(22, ge=10, le=120),
    gender: str = Query("male", pattern="^(male|female)$"),
    activity_level: str = Query(
        "moderate", pattern="^(sedentary|light|moderate|active|very_active)$"
    ),
    db: Session = Depends(get_db),
):
    """Inspect current personalized calibration bias estimated from persisted body logs."""
    db_logs = db.query(BodyLog).order_by(BodyLog.log_date.asc()).all()
    points = [
        HistoricalLogPoint(
            log_date=row.log_date,
            weight_kg=row.weight_kg,
            daily_calories=row.daily_calories,
        )
        for row in db_logs
    ]
    return estimate_metabolic_bias(
        logs=points,
        height_cm=height_cm,
        age=age,
        gender=gender,
        activity_level=activity_level,
    )
