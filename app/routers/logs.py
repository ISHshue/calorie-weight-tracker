"""Body weight & calorie log CRUD + demo dataset seeder for calibration testing."""

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.domain.entities import UserProfile
from app.repositories.tracker_repos import BodyLogRepository
from app.schemas import (
    BodyLogCreate,
    BodyLogOut,
    CalibrationSummary,
    DemoSeedRequest,
    LogAnalysisResponse,
)
from app.services.prediction import default_calibrator, default_demo_generator

router = APIRouter(prefix="/api/v1/logs", tags=["Body Logs & Calibration"])


@router.get("", response_model=list[BodyLogOut])
def list_body_logs(db: Session = Depends(get_db)):
    """List all logged weight/calorie entries ordered by date ascending."""
    return BodyLogRepository(db).list_ordered()


@router.post("", response_model=BodyLogOut, status_code=201)
def upsert_body_log(payload: BodyLogCreate, db: Session = Depends(get_db)):
    """Create or update a daily weight & calorie intake log entry."""
    return BodyLogRepository(db).upsert(
        log_date=payload.log_date,
        weight_kg=payload.weight_kg,
        daily_calories=payload.daily_calories,
        note=payload.note,
    )


@router.delete("/{log_id}", status_code=204)
def delete_body_log(log_id: int, db: Session = Depends(get_db)):
    """Delete a single body log entry by ID."""
    if not BodyLogRepository(db).delete_by_id(log_id):
        raise HTTPException(status_code=404, detail="Body log not found")


@router.delete("", status_code=204)
def clear_body_logs(db: Session = Depends(get_db)):
    """Clear all body log entries."""
    BodyLogRepository(db).clear_all()


@router.post("/seed-demo", response_model=list[BodyLogOut])
def seed_demo_logs(payload: DemoSeedRequest, db: Session = Depends(get_db)):
    """Seed realistic multi-day synthetic logs with noise + hidden intake bias for demo."""
    profile = UserProfile(
        height_cm=payload.height_cm,
        weight_kg=payload.start_weight_kg,
        age=payload.age,
        gender=payload.gender,
        activity_level=payload.activity_level,
    )
    entries = default_demo_generator.generate(
        profile=profile,
        reported_daily_calories=payload.reported_daily_calories,
        hidden_bias_kcal=payload.hidden_bias_kcal,
        days=payload.days,
    )
    return BodyLogRepository(db).replace_all(entries)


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
    points = BodyLogRepository(db).list_history_points()
    ref_weight = points[0].weight_kg if points else 70.0
    profile = UserProfile(
        height_cm=height_cm,
        weight_kg=ref_weight,
        age=age,
        gender=gender,
        activity_level=activity_level,
    )
    return default_calibrator.estimate(profile=profile, logs=points).to_dict()


@router.get("/analysis", response_model=LogAnalysisResponse)
def get_log_analysis(
    height_cm: float = Query(172.0, gt=50, le=260),
    age: int = Query(22, ge=10, le=120),
    gender: str = Query("male", pattern="^(male|female)$"),
    activity_level: str = Query(
        "moderate", pattern="^(sedentary|light|moderate|active|very_active)$"
    ),
    db: Session = Depends(get_db),
):
    """Return observed body logs alongside theoretical uncalibrated weight trajectory."""
    points = BodyLogRepository(db).list_history_points()
    ref_weight = points[0].weight_kg if points else 70.0
    profile = UserProfile(
        height_cm=height_cm,
        weight_kg=ref_weight,
        age=age,
        gender=gender,
        activity_level=activity_level,
    )
    return default_calibrator.analyze_logs(profile=profile, logs=points)
