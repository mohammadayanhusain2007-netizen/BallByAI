from fastapi import APIRouter, Depends, HTTPException, WebSocket, WebSocketDisconnect, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import Match, Ball
from app.services.match_state import get_match_state
from app.services.scorecard import build_scorecard
from app.websocket.manager import manager

router = APIRouter(prefix="/api/matches", tags=["matches"])


@router.get("")
async def list_matches(db: AsyncSession = Depends(get_db)):
    matches = (await db.execute(select(Match).order_by(Match.created_at.desc()))).scalars().all()
    return [{
        "id": m.id,
        "title": m.title,
        "teamA": m.team_a,
        "teamB": m.team_b,
        "status": m.status,
        "format": m.format,
        "isDemo": m.id == "demo",
        "source": "synthetic demo simulator" if m.id == "demo" else "stored match data",
    } for m in matches]


@router.get("/{match_id}")
async def get_match(match_id: str, db: AsyncSession = Depends(get_db)):
    state = await get_match_state(db, match_id)
    if state is None:
        raise HTTPException(status_code=404, detail="Match not found")
    return state


@router.get("/{match_id}/scorecard")
async def match_scorecard(match_id: str, db: AsyncSession = Depends(get_db)):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    return await build_scorecard(db, match)


@router.get("/{match_id}/balls")
async def balls_since(match_id: str, since: int = Query(0, ge=0), db: AsyncSession = Depends(get_db)):
    exists = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if exists is None:
        raise HTTPException(status_code=404, detail="Match not found")
    balls = (await db.execute(
        select(Ball).where(Ball.match_id == match_id, Ball.seq > since).order_by(Ball.seq.asc())
    )).scalars().all()
    return {"balls": [{"type": "ball", "seq": b.seq, "data": manager.ball_payload(b)} for b in balls]}
