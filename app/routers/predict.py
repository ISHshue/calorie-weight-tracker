"""Prediction endpoints: multi-model weight projection and persisted history."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.domain.entities import UserProfile
from app.repositories.tracker_repos import BodyLogRepository, PredictionRepository
from app.schemas import PredictionRecordOut, PredictRequest, PredictResponse
from app.services.prediction import default_prediction_engine

router = APIRouter(prefix="/api/v1", tags=["Prediction"])


@router.post("/predict", response_model=PredictResponse)
def predict_weight(payload: PredictRequest, db: Session = Depends(get_db)):
    """Compute Static Linear, Dynamic Daily, and Calibrated Dynamic weight trajectories."""
    log_repo = BodyLogRepository(db)
    prediction_repo = PredictionRepository(db)

    profile = UserProfile(
        height_cm=payload.height_cm,
        weight_kg=payload.weight_kg,
        age=payload.age,
        gender=payload.gender,
        activity_level=payload.activity_level,
        diet_type=payload.diet_type,
        goal=payload.goal,
    )
    result = default_prediction_engine.predict(
        profile=profile,
        daily_calories=payload.daily_calories,
        after_days=payload.after_days,
        historical_logs=log_repo.list_history_points(),
        use_calibration=payload.use_calibration,
    )
    prediction_repo.save_prediction(
        profile=profile,
        daily_calories=payload.daily_calories,
        after_days=payload.after_days,
        result=result,
    )
    return result


@router.get("/predictions", response_model=list[PredictionRecordOut])
def list_predictions(limit: int = 20, db: Session = Depends(get_db)):
    """Return recent persisted prediction survey records."""
    return PredictionRepository(db).list_recent(limit=limit)


@router.delete("/predictions/{record_id}", status_code=204)
def delete_prediction(record_id: int, db: Session = Depends(get_db)):
    """Delete a persisted prediction record by ID."""
    if not PredictionRepository(db).delete_by_id(record_id):
        raise HTTPException(status_code=404, detail="Prediction record not found")
