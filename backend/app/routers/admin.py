from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import AdminAuditLog, Ball, ChatMessage, Match, Prediction, User
from app.schemas import RoleUpdate, UserStatusUpdate
from app.services.auth import require_admin
from app.simulator.demo import demo_simulator

router = APIRouter(prefix="/api/admin", tags=["admin"])
legacy_router = APIRouter(prefix="/api/matches", tags=["admin"])


async def audit(db: AsyncSession, actor: User, action: str, entity_type: str, entity_id: str, detail: str = ""):
    db.add(AdminAuditLog(
        actor_id=actor.id,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        detail=detail,
    ))


@router.get("/overview")
async def overview(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    users = await db.scalar(select(func.count()).select_from(User))
    matches = await db.scalar(select(func.count()).select_from(Match))
    messages = await db.scalar(select(func.count()).select_from(ChatMessage))
    predictions = await db.scalar(select(func.count()).select_from(Prediction))
    deliveries = await db.scalar(select(func.count()).select_from(Ball))
    return {
        "users": users or 0,
        "matches": matches or 0,
        "chatMessages": messages or 0,
        "predictions": predictions or 0,
        "deliveries": deliveries or 0,
    }


@router.get("/users")
async def users(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    rows = (await db.execute(select(User).order_by(User.created_at.desc()))).scalars().all()
    return {"users": [{
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "isActive": user.is_active,
        "createdAt": user.created_at.isoformat(),
    } for user in rows]}


@router.patch("/users/{user_id}/role")
async def update_user_role(
    user_id: str,
    payload: RoleUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id and payload.role != "admin":
        raise HTTPException(status_code=409, detail="Administrators cannot remove their own admin role.")
    previous_role = user.role
    if previous_role == "admin" and payload.role != "admin" and user.is_active:
        admin_ids = (await db.execute(
            select(User.id).where(User.role == "admin", User.is_active.is_(True)).with_for_update()
        )).scalars().all()
        if len(admin_ids) <= 1:
            raise HTTPException(status_code=409, detail="The last administrator cannot be demoted.")
    user.role = payload.role
    await audit(db, admin, "user.role.updated", "user", user.id, f"{previous_role}->{payload.role}")
    await db.commit()
    return {"id": user.id, "role": user.role}


@router.patch("/users/{user_id}/status")
async def update_user_status(
    user_id: str,
    payload: UserStatusUpdate,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    user = await db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == admin.id and not payload.is_active:
        raise HTTPException(status_code=409, detail="Administrators cannot deactivate their own account.")
    if user.is_active == payload.is_active:
        return {"id": user.id, "isActive": user.is_active}
    if user.role == "admin" and user.is_active and not payload.is_active:
        active_admin_ids = (await db.execute(
            select(User.id).where(User.role == "admin", User.is_active.is_(True)).with_for_update()
        )).scalars().all()
        if len(active_admin_ids) <= 1:
            raise HTTPException(status_code=409, detail="The last active administrator cannot be deactivated.")
    user.is_active = payload.is_active
    if not payload.is_active:
        user.token_version += 1
    action = "user.activated" if payload.is_active else "user.deactivated"
    await audit(db, admin, action, "user", user.id)
    await db.commit()
    return {"id": user.id, "isActive": user.is_active}


@router.get("/matches")
async def matches(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    rows = (await db.execute(select(Match).order_by(Match.created_at.desc()))).scalars().all()
    return {"matches": [{
        "id": match.id,
        "title": match.title,
        "status": match.status,
        "format": match.format,
        "isDemo": match.id == "demo",
    } for match in rows]}


@router.get("/chat")
async def chat_messages(
    match_id: str | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    statement = select(ChatMessage, User.name).join(User, ChatMessage.user_id == User.id)
    if match_id:
        statement = statement.where(ChatMessage.match_id == match_id)
    rows = (await db.execute(statement.order_by(ChatMessage.timestamp.desc()).limit(200))).all()
    return {"messages": [{
        "id": message.id,
        "matchId": message.match_id,
        "userId": message.user_id,
        "name": name,
        "text": message.text,
        "timestamp": message.timestamp.isoformat(),
    } for message, name in rows]}


@router.delete("/chat/{message_id}")
async def remove_chat_message(
    message_id: int,
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    message = await db.get(ChatMessage, message_id)
    if message is None:
        raise HTTPException(status_code=404, detail="Chat message not found")
    await audit(db, admin, "chat.message.removed", "chat_message", str(message.id))
    await db.delete(message)
    await db.commit()
    return {"status": "removed"}


@router.get("/predictions")
async def predictions(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    rows = (await db.execute(select(Prediction).order_by(Prediction.created_at.desc()).limit(500))).scalars().all()
    return {"predictions": [{
        "id": row.id,
        "matchId": row.match_id,
        "userId": row.user_id,
        "innings": row.innings,
        "over": row.over,
        "bucket": row.bucket,
        "points": row.points,
        "createdAt": row.created_at.isoformat(),
    } for row in rows]}


@router.get("/audit-logs")
async def audit_logs(
    db: AsyncSession = Depends(get_db),
    admin: User = Depends(require_admin),
):
    rows = (await db.execute(select(AdminAuditLog).order_by(AdminAuditLog.created_at.desc()).limit(500))).scalars().all()
    return {"auditLogs": [{
        "id": row.id,
        "actorId": row.actor_id,
        "action": row.action,
        "entityType": row.entity_type,
        "entityId": row.entity_id,
        "detail": row.detail,
        "createdAt": row.created_at.isoformat(),
    } for row in rows]}


@router.post("/matches/{match_id}/simulate")
@legacy_router.post("/{match_id}/simulate")
async def simulate(match_id: str, admin: User = Depends(require_admin)):
    if match_id != "demo":
        raise HTTPException(status_code=404, detail="Match not found")
    await demo_simulator.generate_ball()
    return {"status": "generated", "isDemo": True}
