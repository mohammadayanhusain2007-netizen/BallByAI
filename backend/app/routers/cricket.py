from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request

from app.config import settings
from app.cricket.provider import CricketProviderError, CricketProviderRateLimitError, normalize_match, provider
from app.services.cricket_sync import cricket_sync
from app.services.rate_limit import client_key, enforce_rate_limit

router = APIRouter(prefix="/api/cricket", tags=["cricket-data"])


def provider_error(exc: CricketProviderError) -> HTTPException:
    headers = (
        {"Retry-After": str(exc.retry_after)}
        if isinstance(exc, CricketProviderRateLimitError)
        else None
    )
    return HTTPException(status_code=exc.status_code, detail=str(exc), headers=headers)


@router.get("/provider")
async def cricket_provider_status():
    return {
        "provider": settings.cricket_data_provider,
        "configured": bool(settings.cricket_data_api_key),
        "source": "official Cricket Data API",
        "demoDataIsSeparate": True,
    }


@router.get("/matches")
async def current_cricket_matches(request: Request, status: str | None = None):
    await enforce_rate_limit(client_key(request, "cricket-data"), limit=60, window_seconds=60)
    try:
        snapshot = await cricket_sync.refresh()
    except CricketProviderError as exc:
        if not cricket_sync.matches or not cricket_sync.updated_at:
            raise provider_error(exc) from exc
        snapshot = {
            **cricket_sync.snapshot(),
            "stale": True,
            "providerError": str(exc),
        }
    matches = snapshot["matches"]
    if status in {"live", "upcoming", "completed"}:
        matches = [item for item in matches if item["status"] == status]
    return {**snapshot, "matches": matches}


@router.get("/matches/{match_id}")
async def cricket_match_details(match_id: str, request: Request):
    await enforce_rate_limit(client_key(request, "cricket-data"), limit=60, window_seconds=60)
    try:
        data = await provider.match_info(match_id)
    except CricketProviderError as exc:
        raise provider_error(exc) from exc
    if str(data.get("id", match_id)) != match_id:
        raise HTTPException(status_code=502, detail="Cricket data provider returned a different match.")
    return normalize_match(data) | {
        "providerData": data,
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
    }


@router.get("/matches/{match_id}/scorecard")
async def cricket_match_scorecard(match_id: str, request: Request):
    await enforce_rate_limit(client_key(request, "cricket-data"), limit=60, window_seconds=60)
    try:
        data = await provider.scorecard(match_id)
    except CricketProviderError as exc:
        if "not found" not in str(exc).lower():
            raise provider_error(exc) from exc
        try:
            data = await provider.match_info(match_id)
        except CricketProviderError as detail_exc:
            raise provider_error(detail_exc) from detail_exc
        return {
            "match": normalize_match(data),
            "scorecard": [],
            "score": data.get("score", []),
            "source": "Cricket Data API",
            "fetchedAt": datetime.now(timezone.utc).isoformat(),
            "available": False,
            "detail": "Detailed scorecard is unavailable for this match on the configured provider response.",
            "ballByBallAvailable": bool(data.get("balls") or data.get("ballByBall")),
        }
    if str(data.get("id", match_id)) != match_id:
        raise HTTPException(status_code=502, detail="Cricket data provider returned a different match.")
    return {
        "match": normalize_match(data),
        "scorecard": data.get("scorecard", []),
        "score": data.get("score", []),
        "source": "Cricket Data API",
        "fetchedAt": datetime.now(timezone.utc).isoformat(),
        "available": True,
        "ballByBallAvailable": bool(data.get("balls") or data.get("ballByBall")),
    }


@router.get("/players/{player_id}")
async def cricket_player_details(player_id: str, request: Request):
    await enforce_rate_limit(client_key(request, "cricket-data"), limit=60, window_seconds=60)
    try:
        return {"player": await provider.player_info(player_id), "source": "Cricket Data API"}
    except CricketProviderError as exc:
        raise provider_error(exc) from exc


@router.get("/matches/{match_id}/balls")
async def cricket_match_balls(match_id: str, request: Request):
    await enforce_rate_limit(client_key(request, "cricket-data"), limit=60, window_seconds=60)
    try:
        data = await provider.scorecard(match_id)
    except CricketProviderError as exc:
        if "not found" not in str(exc).lower():
            raise provider_error(exc) from exc
        try:
            data = await provider.match_info(match_id)
        except CricketProviderError as detail_exc:
            raise provider_error(detail_exc) from detail_exc
    if str(data.get("id", match_id)) != match_id:
        raise HTTPException(status_code=502, detail="Cricket data provider returned a different match.")
    balls = data.get("balls") or data.get("ballByBall")
    if not isinstance(balls, list):
        return {
            "matchId": match_id,
            "deliveries": [],
            "available": False,
            "source": "Cricket Data API",
            "detail": "Ball-by-ball deliveries are not present in the provider response.",
        }
    return {"matchId": match_id, "deliveries": balls, "available": True, "source": "Cricket Data API"}
