from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import ChatMessage, Match, User
from app.schemas import ChatRequest
from app.services.auth import get_current_user
from app.ai.provider import moderate_text
from app.websocket.manager import manager
from sqlalchemy import select

from app.services.rate_limit import enforce_rate_limit

router = APIRouter(tags=["chat"])


@router.post("/api/matches/{match_id}/chat")
async def post_chat(match_id: str, payload: ChatRequest, db: AsyncSession = Depends(get_db),
                    user: User = Depends(get_current_user)):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    await enforce_rate_limit(f"rate-limit:chat:{user.id}", limit=5, window_seconds=10)
    if not moderate_text(payload.text):
        raise HTTPException(status_code=422, detail="Message blocked by moderation")
    message = ChatMessage(match_id=match_id, user_id=user.id, text=payload.text)
    db.add(message)
    await db.commit()
    await db.refresh(message)
    response = {"id": message.id, "name": user.name, "text": message.text, "timestamp": message.timestamp.isoformat()}
    await manager.broadcast_ball(match_id, {"type": "chat", "message": response})
    return response


@router.get("/api/matches/{match_id}/chat")
async def get_chat(match_id: str, db: AsyncSession = Depends(get_db)):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        raise HTTPException(status_code=404, detail="Match not found")
    rows = (await db.execute(
        select(ChatMessage, User.name)
        .join(User, ChatMessage.user_id == User.id)
        .where(ChatMessage.match_id == match_id)
        .order_by(ChatMessage.timestamp.desc(), ChatMessage.id.desc())
        .limit(50)
    )).all()
    return {"messages": [{"id": message.id, "name": name, "text": message.text, "timestamp": message.timestamp.isoformat()} for message, name in reversed(rows)]}
