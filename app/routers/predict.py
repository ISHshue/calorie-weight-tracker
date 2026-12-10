"""Prediction endpoints: multi-model weight projection and persisted history."""

from fastapi import APIRouter, Depends
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import BodyLog, PredictionRecord
from app.schemas import PredictionRecordOut, PredictRequest, PredictResponse
from app.services.prediction import HistoricalLogPoint, run_weight_prediction

router = APIRouter(prefix="/api/v1", tags=["Prediction"])


@router.post("/predict", response_model=PredictResponse)
def predict_weight(payload: PredictRequest, db: Session = Depends(get_db)):
    """Compute Static Linear, Dynamic Daily, and Calibrated Dynamic weight trajectories."""
    db_logs = db.query(BodyLog).order_by(BodyLog.log_date.asc()).all()
    history_points = [
        HistoricalLogPoint(
            log_date=row.log_date,
            weight_kg=row.weight_kg,
            daily_calories=row.daily_calories,
        )
        for row in db_logs
    ]

    result = run_weight_prediction(
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        age=payload.age,
        gender=payload.gender,
        activity_level=payload.activity_level,
        goal=payload.goal,
        daily_calories=payload.daily_calories,
        after_days=payload.after_days,
        historical_logs=history_points,
        use_calibration=payload.use_calibration,
    )

    record = PredictionRecord(
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        age=payload.age,
        gender=payload.gender,
        activity_level=payload.activity_level,
        diet_type=payload.diet_type,
        goal=payload.goal,
        daily_calories=payload.daily_calories,
        after_days=payload.after_days,
        bmi=result["bmi"],
        bmr=result["bmr"],
        tdee=result["tdee"],
        static_predicted_weight=result["static_predicted_weight"],
        dynamic_predicted_weight=result["dynamic_predicted_weight"],
        calibrated_predicted_weight=result["calibrated_predicted_weight"],
        estimated_bias_kcal=float(result["calibration"]["estimated_bias_kcal"]),
    )
    db.add(record)
    db.commit()

    return result


@router.get("/predictions", response_model=list[PredictionRecordOut])
def list_predictions(limit: int = 20, db: Session = Depends(get_db)):
    """Return recent persisted prediction survey records."""
    safe_limit = max(1, min(limit, 100))
    return (
        db.query(PredictionRecord)
        .order_by(desc(PredictionRecord.id))
        .limit(safe_limit)
        .all()
    )
