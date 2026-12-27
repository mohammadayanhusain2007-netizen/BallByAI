import uuid
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
import jwt
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models import RevokedToken, User
from app.schemas import SignupRequest, LoginRequest
from app.config import settings
from app.services.auth import (
    SESSION_COOKIE_NAME,
    bearer,
    clear_session_cookie,
    create_token,
    get_current_user,
    hash_password,
    set_session_cookie,
    verify_password,
)
from app.services.rate_limit import client_key, enforce_rate_limit

router = APIRouter(prefix="/api/auth", tags=["auth"])


def user_payload(user: User) -> dict[str, str]:
    return {"id": user.id, "name": user.name, "email": user.email, "role": user.role}


@router.post("/signup")
async def signup(
    payload: SignupRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(client_key(request, "signup"), limit=10, window_seconds=3600)
    existing = (await db.execute(select(User).where(User.email == payload.email))).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
    user = User(id=str(uuid.uuid4()), email=payload.email, name=payload.name,
                password_hash=hash_password(payload.password), role="fan")
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An account with this email already exists")
    await db.refresh(user)
    set_session_cookie(response, create_token(user.id, user.token_version))
    return {"user": user_payload(user)}


@router.post("/login")
async def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(client_key(request, "login"), limit=15, window_seconds=300)
    user = (await db.execute(select(User).where(User.email == payload.email))).scalar_one_or_none()
    if user is None or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled. Contact an administrator.")
    set_session_cookie(response, create_token(user.id, user.token_version))
    return {"user": user_payload(user)}


@router.get("/me")
async def current_session(user: User = Depends(get_current_user)):
    return {"user": user_payload(user)}


@router.post("/logout")
async def logout(
    request: Request,
    response: Response,
    user: User = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: AsyncSession = Depends(get_db),
):
    token = credentials.credentials if credentials else request.cookies.get(SESSION_COOKIE_NAME)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required")
    payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    token_id = payload.get("jti")
    expires_at = datetime.fromtimestamp(payload["exp"], tz=timezone.utc)
    await db.execute(delete(RevokedToken).where(RevokedToken.expires_at < datetime.now(timezone.utc)))
    db.add(RevokedToken(jti=token_id, user_id=user.id, expires_at=expires_at))
    await db.commit()
    clear_session_cookie(response)
    return {"status": "signed_out", "revoked": True}
