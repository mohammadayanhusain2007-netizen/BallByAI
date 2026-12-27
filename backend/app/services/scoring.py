from dataclasses import dataclass


@dataclass
class BallScore:
    runs: int
    extras: int
    batsman_runs: int
    is_wide: bool
    is_noball: bool
    is_wicket: bool


def calculate_outcome(runs: int = 0, is_wide: bool = False, is_noball: bool = False, is_wicket: bool = False) -> BallScore:
    if runs < 0:
        raise ValueError("Runs cannot be negative")
    if is_wide and is_noball:
        raise ValueError("A delivery cannot be both a wide and a no-ball")
    extras = 0
    batsman_runs = runs
    if is_wide:
        extras = 1 + max(runs - 0, 0)
        batsman_runs = 0
    elif is_noball:
        extras = 1
        batsman_runs = runs
    return BallScore(
        runs=extras + batsman_runs,
        extras=extras,
        batsman_runs=batsman_runs,
        is_wide=is_wide,
        is_noball=is_noball,
        is_wicket=is_wicket,
    )


def prediction_points(predicted_bucket: str, actual_runs: int) -> int:
    buckets = ("0-5", "6-10", "11+")
    if predicted_bucket not in buckets:
        raise ValueError("Invalid prediction bucket")
    actual_bucket = "0-5" if actual_runs <= 5 else "6-10" if actual_runs <= 10 else "11+"
    distance = abs(buckets.index(predicted_bucket) - buckets.index(actual_bucket))
    return 10 if distance == 0 else 3 if distance == 1 else 0


def next_prediction_over(legal_balls: int) -> int:
    if legal_balls < 0:
        raise ValueError("Legal balls cannot be negative")
    return (legal_balls + 5) // 6 + 1


def innings_is_complete(legal_balls: int, wickets: int, runs: int, target: int | None, max_overs: int = 20) -> bool:
    return legal_balls >= max_overs * 6 or wickets >= 10 or (target is not None and runs >= target)
