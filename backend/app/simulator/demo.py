import asyncio
import logging
import random
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import SessionLocal
from app.models import Match, Innings, Ball, Prediction
from app.websocket.manager import manager
from app.ai.provider import fallback_commentary
from app.services.scoring import calculate_outcome, innings_is_complete, prediction_points

logger = logging.getLogger(__name__)


class DemoSimulator:
    def __init__(self):
        self.task = None
        self.running = False
        self.lock = asyncio.Lock()
        self._in_memory_legal_ball = 0

    async def ensure_match(self):
        async with SessionLocal() as db:
            match = (await db.execute(select(Match).where(Match.id == "demo"))).scalar_one_or_none()
            if match is None:
                db.add(Match(id="demo", title="India vs Australia", team_a="India", team_b="Australia", status="live", format="T20"))
                db.add(Innings(match_id="demo", number=1, batting_team="India", bowling_team="Australia"))
                await db.commit()
                return
            latest = (await db.execute(
                select(Innings).where(Innings.match_id == "demo").order_by(Innings.number.desc())
            )).scalars().first()
            if latest is not None and latest.number > 2 and match.status != "completed":
                match.status = "completed"
                await db.commit()

    async def start(self):
        await self.ensure_match()
        if self.running:
            return
        self.running = True
        self.task = asyncio.create_task(self.loop())

    async def stop(self):
        self.running = False
        if self.task:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass

    async def loop(self):
        while self.running:
            try:
                await self.generate_ball()
            except Exception:
                logger.exception("Demo simulator delivery failed")
            await asyncio.sleep(3)

    async def generate_ball(self):
        async with self.lock:
            async with SessionLocal() as db:
                innings = (await db.execute(
                    select(Innings).where(Innings.match_id == "demo").order_by(Innings.number.desc())
                )).scalars().first()
                if innings is None:
                    return
                if innings.number > 2:
                    match = await db.get(Match, "demo")
                    match.status = "completed"
                    await db.commit()
                    return
                if innings.complete:
                    return
                match = await db.get(Match, "demo")
                if match is None or match.status == "completed":
                    return
                outcome = random.choices(
                    ["dot", "1", "2", "3", "4", "6", "wicket", "wide", "noball"],
                    weights=[25, 24, 10, 3, 12, 5, 8, 9, 4],
                    k=1,
                )[0]
                is_wide = outcome == "wide"
                is_noball = outcome == "noball"
                is_wicket = outcome == "wicket"
                batsman_outcome = 0 if is_wide or is_noball or is_wicket else (
                    0 if outcome == "dot" else 1 if outcome == "1" else 2 if outcome == "2"
                    else 3 if outcome == "3" else 4 if outcome == "4" else 6
                )
                score = calculate_outcome(
                    runs=batsman_outcome,
                    is_wide=is_wide,
                    is_noball=is_noball,
                    is_wicket=is_wicket,
                )
                runs, extras, batsman_runs = score.runs, score.extras, score.batsman_runs
                seq_result = await db.execute(select(func.max(Ball.seq)).where(Ball.match_id == "demo"))
                seq = (seq_result.scalar() or 100) + 1
                completed_over = innings.legal_balls // 6
                ball_no = (innings.legal_balls % 6) + 1
                if not is_wide and not is_noball:
                    innings.legal_balls += 1
                innings.runs += runs
                innings.extras += extras
                if is_wicket:
                    innings.wickets += 1

                text = "Wide" if is_wide else "No-ball" if is_noball else "Wicket!" if is_wicket else f"{runs} run{'s' if runs != 1 else ''}"
                ball_dict = {"runs": runs, "is_wicket": is_wicket, "is_six": runs == 6, "is_four": runs == 4,
                             "is_wide": is_wide, "is_noball": is_noball}
                commentary = fallback_commentary(ball_dict)
                ball = Ball(
                    match_id="demo", innings=innings.number, seq=seq, over=completed_over,
                    ball=ball_no, runs=runs, extras=extras, is_wide=is_wide,
                    is_noball=is_noball, is_wicket=is_wicket, batsman_runs=batsman_runs,
                    boundary_type="four" if batsman_runs == 4 else "six" if batsman_runs == 6 else "none",
                    dismissal_kind="bowled" if is_wicket else None,
                    bowler_credited=True if is_wicket else None,
                    batsman="R. Sharma" if innings.number == 1 else "D. Warner",
                    bowler="P. Cummins" if innings.number == 1 else "J. Bumrah",
                    text=text, commentary=commentary,
                )
                db.add(ball)

                if (not is_wide and not is_noball) and innings.legal_balls % 6 == 0:
                    await self.score_predictions(db, innings.number, completed_over)

                if innings_is_complete(innings.legal_balls, innings.wickets, innings.runs, innings.target):
                    innings.complete = True
                    if innings.legal_balls % 6:
                        await self.score_predictions(db, innings.number, completed_over)
                    if innings.number == 1:
                        db.add(Innings(match_id="demo", number=2, batting_team="Australia",
                                       bowling_team="India", target=innings.runs + 1))
                    else:
                        match = (await db.execute(select(Match).where(Match.id == "demo"))).scalar_one()
                        match.status = "completed"
                await db.commit()
                await db.refresh(ball)
                await manager.broadcast_ball("demo", {"type": "ball", "seq": ball.seq, "data": manager.ball_payload(ball)})

    async def score_predictions(self, db: AsyncSession, innings_number: int, over: int):
        result = await db.execute(select(Ball).where(
            Ball.match_id == "demo", Ball.innings == innings_number, Ball.over == over
        ))
        balls = result.scalars().all()
        actual_runs = sum(b.runs for b in balls)
        pred_result = await db.execute(select(Prediction).where(
            Prediction.match_id == "demo",
            Prediction.innings == innings_number,
            Prediction.over == over + 1,
            Prediction.points.is_(None),
        ))
        for prediction in pred_result.scalars().all():
            prediction.points = prediction_points(prediction.bucket, actual_runs)


demo_simulator = DemoSimulator()
