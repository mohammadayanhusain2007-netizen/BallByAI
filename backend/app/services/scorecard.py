from collections import defaultdict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Ball, Innings, Match


async def build_scorecard(db: AsyncSession, match: Match) -> dict:
    innings_rows = (await db.execute(
        select(Innings).where(Innings.match_id == match.id).order_by(Innings.number)
    )).scalars().all()
    balls = (await db.execute(
        select(Ball).where(Ball.match_id == match.id).order_by(Ball.seq)
    )).scalars().all()

    innings_cards = []
    for innings in innings_rows:
        deliveries = [ball for ball in balls if ball.innings == innings.number]
        batters: dict[str, dict] = defaultdict(lambda: {
            "name": "", "runs": 0, "balls": 0, "fours": 0, "sixes": 0, "out": False,
        })
        bowlers: dict[str, dict] = defaultdict(lambda: {
            "name": "", "legalBalls": 0, "maidens": 0, "runs": 0,
            "hasUnknownRuns": False, "dismissals": 0, "creditedWickets": 0,
            "hasUnknownDismissalCredit": False,
        })
        fall_of_wickets = []
        over_runs: dict[tuple[str, int, int], int] = defaultdict(int)
        over_legal_balls: dict[tuple[str, int], int] = defaultdict(int)
        partnerships = []
        partnership_runs = 0
        partnership_batters: set[str] = set()
        total_so_far = 0

        for ball in deliveries:
            batter = batters[ball.batsman]
            batter["name"] = ball.batsman
            batter["runs"] += ball.batsman_runs
            batter["balls"] += int(not ball.is_wide)
            batter["fours"] += int(ball.boundary_type == "four")
            batter["sixes"] += int(ball.boundary_type == "six")
            batter.setdefault("boundaryDataComplete", True)
            batter["boundaryDataComplete"] &= ball.boundary_type is not None
            bowler = bowlers[ball.bowler]
            bowler["name"] = ball.bowler
            if ball.extras and not ball.is_wide and not ball.is_noball:
                bowler["hasUnknownRuns"] = True
            else:
                bowler["runs"] += ball.runs
            bowler["legalBalls"] += int(not ball.is_wide and not ball.is_noball)
            bowler["dismissals"] += int(ball.is_wicket)
            if ball.is_wicket:
                if ball.bowler_credited is None:
                    bowler["hasUnknownDismissalCredit"] = True
                else:
                    bowler["creditedWickets"] += int(ball.bowler_credited)
            key = (ball.bowler, ball.over, ball.innings)
            over_runs[key] += ball.runs
            over_legal_balls[(ball.bowler, ball.over)] += int(not ball.is_wide and not ball.is_noball)
            partnership_runs += ball.runs
            partnership_batters.add(ball.batsman)
            total_so_far += ball.runs

            if ball.is_wicket:
                batter["out"] = True
                fall_of_wickets.append({
                    "wicket": len(fall_of_wickets) + 1,
                    "score": total_so_far,
                    "over": ball.over + (ball.ball / 10),
                    "batter": ball.batsman,
                })
                partnerships.append({
                    "wicket": len(partnerships) + 1,
                    "runs": partnership_runs,
                    "batters": sorted(partnership_batters),
                })
                partnership_runs = 0
                partnership_batters = set()

        for (bowler_name, over, _), runs in over_runs.items():
            if runs == 0 and over_legal_balls[(bowler_name, over)] >= 6:
                bowlers[bowler_name]["maidens"] += 1

        if partnership_batters or partnership_runs:
            partnerships.append({
                "wicket": len(partnerships) + 1,
                "runs": partnership_runs,
                "batters": sorted(partnership_batters),
                "current": not innings.complete,
            })

        total_runs = sum(ball.runs for ball in deliveries)
        total_extras = sum(ball.extras for ball in deliveries)
        legal_balls = sum(int(not ball.is_wide and not ball.is_noball) for ball in deliveries)
        innings_cards.append({
            "number": innings.number,
            "battingTeam": innings.batting_team,
            "bowlingTeam": innings.bowling_team,
            "total": total_runs,
            "wickets": sum(int(ball.is_wicket) for ball in deliveries),
            "overs": f"{legal_balls // 6}.{legal_balls % 6}",
            "runRate": round(total_runs * 6 / legal_balls, 2) if legal_balls else 0,
            "extras": total_extras,
            "extrasBreakdown": {
                "wides": sum(ball.extras for ball in deliveries if ball.is_wide),
                "noBalls": sum(ball.extras for ball in deliveries if ball.is_noball),
                "other": sum(ball.extras for ball in deliveries if not ball.is_wide and not ball.is_noball),
            },
            "target": innings.target,
            "complete": innings.complete,
            "batters": [{
                **row,
                "fours": row["fours"] if row["boundaryDataComplete"] else None,
                "sixes": row["sixes"] if row["boundaryDataComplete"] else None,
                "strikeRate": round(row["runs"] * 100 / row["balls"], 2) if row["balls"] else 0,
            } for row in batters.values()],
            "bowlers": [{
                **row,
                "runs": None if row["hasUnknownRuns"] else row["runs"],
                "wickets": None if row["hasUnknownDismissalCredit"] else row["creditedWickets"],
                "overs": f"{row['legalBalls'] // 6}.{row['legalBalls'] % 6}",
                "economy": (
                    round(row["runs"] * 6 / row["legalBalls"], 2)
                    if row["legalBalls"] and not row["hasUnknownRuns"] else None
                ),
            } for row in bowlers.values()],
            "fallOfWickets": fall_of_wickets,
            "partnerships": partnerships,
            "statisticsCaveat": (
                "Fours/sixes are shown only when explicit boundary metadata exists. "
                "Bowler wickets are shown only when dismissal-credit metadata exists. "
                "Byes and leg-byes cannot be distinguished by the stored delivery schema."
            ),
        })
    result = None
    if match.status == "completed" and len(innings_cards) >= 2:
        first, second = innings_cards[0], innings_cards[1]
        if first["total"] == second["total"]:
            result = "Match tied"
        elif second["total"] > first["total"]:
            result = f"{second['battingTeam']} won"
        else:
            result = f"{first['battingTeam']} won"
    return {
        "match": {
            "id": match.id,
            "title": match.title,
            "format": match.format,
            "status": match.status,
            "isDemo": match.id == "demo",
        },
        "innings": innings_cards,
        "result": result,
        "source": "synthetic demo simulator" if match.id == "demo" else "stored delivery data",
    }
