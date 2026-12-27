import json
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.config import settings
from app.models import Match, Innings, Ball
from app.schemas import AnalysisRequest, AskRequest
from app.ai.provider import AIProviderError, generate_ai, get_ai_provider
from app.cricket.provider import CricketProviderError, normalize_match, provider as cricket_provider
from app.services.scorecard import build_scorecard
from app.services.rate_limit import client_key, enforce_rate_limit

router = APIRouter(tags=["ask"])


async def match_context(match_id: str, db: AsyncSession):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is not None:
        return match, await build_scorecard(db, match)
    if not settings.cricket_data_api_key:
        raise HTTPException(status_code=404, detail="Match not found")
    try:
        data = await cricket_provider.scorecard(match_id)
    except CricketProviderError as exc:
        if "not found" not in str(exc).lower():
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        try:
            data = await cricket_provider.match_info(match_id)
        except CricketProviderError as detail_exc:
            raise HTTPException(status_code=detail_exc.status_code, detail=str(detail_exc)) from detail_exc
    context = {
        "match": normalize_match(data),
        "innings": data.get("scorecard", []),
        "scores": data.get("score", []),
        "detailedScorecardAvailable": isinstance(data.get("scorecard"), list) and bool(data.get("scorecard")),
        "source": "Cricket Data API",
    }
    return None, context


@router.get("/api/ai/provider")
async def ai_provider_status():
    return {
        "provider": settings.ai_provider,
        "enabled": settings.ai_enabled,
        "configured": bool(settings.gemini_api_key) if settings.ai_provider.lower() == "gemini" else False,
        "model": settings.ai_model,
    }


@router.post("/api/matches/{match_id}/ask")
async def ask_match(match_id: str, payload: AskRequest, request: Request, db: AsyncSession = Depends(get_db)):
    await enforce_rate_limit(client_key(request, "ai"), limit=20, window_seconds=60)
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    try:
        ai_provider = get_ai_provider()
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if ai_provider is not None:
        match, scorecard = await match_context(match_id, db)
        try:
            answer = await generate_ai(
                f"Answer this cricket question: {payload.question}\n"
                f"Use only these actual match data. Source: {scorecard['source']}.\n"
                f"Data: {json.dumps(scorecard, separators=(',', ':'))}"
            )
        except AIProviderError as exc:
            raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
        context_source = scorecard["source"]
        return {
            "answer": answer,
            "mode": "ai",
            "source": "Google Gemini",
            "contextSource": context_source,
        }
    if match is None:
        raise HTTPException(status_code=503, detail="Provider match questions require enabled Gemini AI.")
    source = "synthetic demo match data" if match.id == "demo" else "stored delivery data"
    question = payload.question.lower()
    innings = (await db.execute(select(Innings).where(Innings.match_id == match_id).order_by(Innings.number.desc()))).scalars().first()
    if innings is None:
        return {"answer": "I don't have enough match data to answer that question.", "mode": "rule_based", "source": source}
    if "top scorer" in question:
        rows = (await db.execute(select(Ball.batsman, func.sum(Ball.batsman_runs).label("runs")).where(
            Ball.match_id == match_id, Ball.innings == innings.number
        ).group_by(Ball.batsman).order_by(func.sum(Ball.batsman_runs).desc()))).all()
        if rows:
            return {"answer": f"{rows[0].batsman} is the top scorer with {rows[0].runs} runs.", "mode": "rule_based", "source": source}
    if "current batsman" in question or "how many runs" in question:
        ball = (await db.execute(select(Ball).where(Ball.match_id == match_id).order_by(Ball.seq.desc()).limit(1))).scalar_one_or_none()
        if ball:
            runs = (await db.execute(select(func.sum(Ball.batsman_runs)).where(
                Ball.match_id == match_id, Ball.innings == innings.number, Ball.batsman == ball.batsman
            ))).scalar() or 0
            return {"answer": f"{ball.batsman} has scored {runs} runs.", "mode": "rule_based", "source": source}
    if "wicket" in question:
        return {"answer": f"{innings.wickets} wickets have fallen.", "mode": "rule_based", "source": source}
    if "run rate" in question:
        rate = round(innings.runs * 6 / innings.legal_balls, 2) if innings.legal_balls else 0
        return {"answer": f"The current run rate is {rate:.2f}.", "mode": "rule_based", "source": source}
    if "overs" in question or "over" in question:
        overs = innings.legal_balls // 6 + (innings.legal_balls % 6) / 10
        return {"answer": f"{overs:.1f} overs have been completed.", "mode": "rule_based", "source": source}
    if "previous over" in question or "happened" in question:
        completed_overs = innings.legal_balls // 6
        if completed_overs == 0:
            return {"answer": "I don't have enough match data to answer that question.", "mode": "rule_based", "source": source}
        over = completed_overs - 1
        balls = (await db.execute(select(Ball).where(
            Ball.match_id == match_id, Ball.innings == innings.number, Ball.over == over
        ).order_by(Ball.seq))).scalars().all()
        if balls:
            summary = ", ".join(b.text for b in balls)
            return {"answer": f"The previous over: {summary}.", "mode": "rule_based", "source": source}
    return {"answer": "I don't have enough match data to answer that question.", "mode": "rule_based", "source": source}


@router.post("/api/matches/{match_id}/analysis")
async def match_analysis(
    match_id: str,
    payload: AnalysisRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
):
    await enforce_rate_limit(client_key(request, "ai"), limit=20, window_seconds=60)
    try:
        ai_provider = get_ai_provider()
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if ai_provider is None:
        raise HTTPException(
            status_code=503,
            detail="AI is disabled. Configure AI_PROVIDER=gemini, AI_ENABLED=true, and GEMINI_API_KEY.",
        )
    _, scorecard = await match_context(match_id, db)
    kind = payload.kind
    prompt = (
        f"Create a {kind.replace('_', ' ')} for the cricket match using only this scorecard. "
        f"Clearly avoid claims not supported by the data. Source: {scorecard['source']}.\n"
        f"{json.dumps(scorecard, separators=(',', ':'))}"
    )
    try:
        text = await generate_ai(prompt)
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {
        "text": text,
        "mode": "ai",
        "source": "Google Gemini",
        "contextSource": scorecard["source"],
        "kind": kind,
    }


@router.post("/api/matches/{match_id}/prediction-insight")
async def prediction_insight(match_id: str, request: Request, db: AsyncSession = Depends(get_db)):
    await enforce_rate_limit(client_key(request, "ai"), limit=20, window_seconds=60)
    try:
        ai_provider = get_ai_provider()
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    if ai_provider is None:
        raise HTTPException(
            status_code=503,
            detail="AI is disabled. Configure AI_PROVIDER=gemini, AI_ENABLED=true, and GEMINI_API_KEY.",
        )
    _, scorecard = await match_context(match_id, db)
    prompt = (
        "Give a concise, uncertainty-aware cricket match outlook using only this scorecard. "
        "Explain relevant current run rate, wickets, overs, and known player figures. "
        "Do not give an exact future score or assert an outcome as fact. "
        "If the supplied data is incomplete or synthetic, state that clearly. "
        f"Source: {scorecard['source']}. "
        f"Data: {json.dumps(scorecard, separators=(',', ':'))}"
    )
    try:
        text = await generate_ai(prompt)
    except AIProviderError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    return {
        "text": text,
        "mode": "ai",
        "source": "Google Gemini",
        "contextSource": scorecard["source"],
        "kind": "prediction_insight",
        "notAnOutcomeGuarantee": True,
    }
