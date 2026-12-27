from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Match, Innings, Ball, Prediction, User
from app.schemas import PredictionRequest
from app.services.auth import get_current_user
from app.services.scoring import next_prediction_over

router = APIRouter(tags=["predictions"])


@router.post("/api/matches/{match_id}/predictions")
async def create_prediction(match_id: str, payload: PredictionRequest,
                            db: AsyncSession = Depends(get_db),
                            user: User = Depends(get_current_user)):
    if payload.bucket not in {"0-5", "6-10", "11+"}:
        raise HTTPException(status_code=422, detail="Invalid bucket")
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    if match.status != "live":
        raise HTTPException(status_code=409, detail="Predictions are only available for live matches.")
    innings = (await db.execute(select(Innings).where(
        Innings.match_id == match_id, Innings.number == payload.innings
    ))).scalar_one_or_none()
    if innings is None:
        raise HTTPException(status_code=404, detail="Innings not found")
    if innings.complete:
        raise HTTPException(status_code=409, detail="Predictions are locked")
    latest_innings = await db.scalar(
        select(Innings.number)
        .where(Innings.match_id == match_id)
        .order_by(Innings.number.desc())
        .limit(1)
    )
    if innings.number != latest_innings:
        raise HTTPException(status_code=409, detail="Predictions are only available for the current innings.")
    next_over = next_prediction_over(innings.legal_balls)
    if payload.over != next_over:
        raise HTTPException(status_code=409, detail=f"Predictions can only be submitted for over {next_over}")
    prediction = Prediction(match_id=match_id, user_id=user.id, innings=payload.innings,
                            over=payload.over, bucket=payload.bucket)
    db.add(prediction)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Only one prediction is allowed for this innings and over")
    return {"status": "accepted", "innings": payload.innings, "over": payload.over, "bucket": payload.bucket}


@router.get("/api/matches/{match_id}/predictions")
async def prediction_history(
    match_id: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    rows = (await db.execute(
        select(Prediction).where(
            Prediction.match_id == match_id,
            Prediction.user_id == user.id,
        ).order_by(Prediction.innings, Prediction.over)
    )).scalars().all()
    return {"predictions": [{
        "id": row.id,
        "innings": row.innings,
        "over": row.over,
        "bucket": row.bucket,
        "points": row.points,
        "locked": row.points is not None,
    } for row in rows]}


@router.get("/api/matches/{match_id}/leaderboard")
async def leaderboard(match_id: str, db: AsyncSession = Depends(get_db)):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    predictions = (await db.execute(select(Prediction).where(Prediction.match_id == match_id))).scalars().all()
    totals: dict[str, int] = {}
    names: dict[str, str] = {}
    for prediction in predictions:
        totals[prediction.user_id] = totals.get(prediction.user_id, 0) + (prediction.points or 0)
    if totals:
        users = (await db.execute(select(User).where(User.id.in_(totals.keys())))).scalars().all()
        names = {u.id: u.name for u in users}
    rows = [{"userId": uid, "name": names.get(uid, "Fan"), "points": points} for uid, points in totals.items()]
    return {"leaderboard": sorted(rows, key=lambda row: (-row["points"], row["name"]))}
