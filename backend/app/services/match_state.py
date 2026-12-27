from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Match, Innings, Ball


async def get_match_state(db: AsyncSession, match_id: str):
    match = (await db.execute(select(Match).where(Match.id == match_id))).scalar_one_or_none()
    if match is None:
        return None
    innings = (await db.execute(
        select(Innings).where(Innings.match_id == match_id).order_by(Innings.number.desc())
    )).scalars().first()
    recent = (await db.execute(
        select(Ball).where(
            Ball.match_id == match_id,
            Ball.innings == (innings.number if innings else 1),
        ).order_by(Ball.seq.desc()).limit(12)
    )).scalars().all()
    recent = list(reversed(recent))
    latest_seq = (await db.execute(
        select(func.max(Ball.seq)).where(Ball.match_id == match_id)
    )).scalar() or 0
    if innings is None:
        return {"match": {"id": match.id, "title": match.title, "teamA": match.team_a, "teamB": match.team_b, "status": match.status, "isDemo": match.id == "demo", "source": "synthetic demo simulator" if match.id == "demo" else "stored match data"},
                "innings": None, "recent": [], "commentary": None, "latestSeq": latest_seq}
    return {
        "match": {"id": match.id, "title": match.title, "teamA": match.team_a, "teamB": match.team_b, "status": match.status, "format": match.format, "isDemo": match.id == "demo", "source": "synthetic demo simulator" if match.id == "demo" else "stored match data"},
        "innings": {
            "number": innings.number,
            "battingTeam": innings.batting_team,
            "bowlingTeam": innings.bowling_team,
            "runs": innings.runs,
            "wickets": innings.wickets,
            "overs": innings.legal_balls // 6 + (innings.legal_balls % 6) / 10,
            "legalBalls": innings.legal_balls,
            "runRate": round(innings.runs * 6 / innings.legal_balls, 2) if innings.legal_balls else 0,
            "extras": innings.extras,
            "target": innings.target,
            "requiredRunRate": round((innings.target - innings.runs) * 6 / max(120 - innings.legal_balls, 1), 2) if innings.target and not innings.complete else None,
        },
        "recent": [{
            "seq": b.seq, "over": b.over, "ball": b.ball, "runs": b.runs,
            "extras": b.extras, "isWide": b.is_wide, "isNoball": b.is_noball,
            "isWicket": b.is_wicket, "text": b.text, "commentary": b.commentary,
            "batsman": b.batsman, "bowler": b.bowler,
        } for b in recent],
        "commentary": recent[-1].commentary if recent else None,
        "latestSeq": latest_seq,
    }
