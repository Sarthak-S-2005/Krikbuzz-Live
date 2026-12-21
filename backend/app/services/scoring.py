from dataclasses import dataclass
from uuid import UUID

from app.schemas.cricket import BatterFigures, BowlerFigures, DeliveryInput, InningsScore


class CricketError(Exception):
    def __init__(self, message: str, *, code: str = "invalid_match_state", status: int = 409):
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class DeliveryOutcome:
    striker_id: UUID
    bowler_id: UUID
    dismissed_id: UUID | None
    over_number: int
    ball_number: int
    legal: bool
    free_hit: bool


def new_score(batting: list[UUID], bowling: list[UUID]) -> InningsScore:
    return InningsScore(
        striker_id=batting[0],
        non_striker_id=batting[1],
        bowler_id=bowling[0],
        batting={str(player): BatterFigures() for player in batting[:2]},
    )


def overs(legal_balls: int) -> str:
    completed, balls = divmod(legal_balls, 6)
    return f"{completed}.{balls}"


def rate(runs: int, balls: int) -> float:
    return round(runs * 6 / balls, 2) if balls else 0.0


def eligible_bowlers(score: InningsScore, lineup: list[UUID]) -> list[UUID]:
    if score.completed:
        return []
    if score.over_started:
        return [score.bowler_id]
    return [player for player in lineup if player != score.previous_bowler_id]


def validate_dismissal(score: InningsScore, delivery: DeliveryInput, target: int | None) -> UUID | None:
    if delivery.dismissal is None:
        return None
    dismissed = delivery.dismissed_id or score.striker_id
    if dismissed not in (score.striker_id, score.non_striker_id):
        raise CricketError("Only a batter at the crease can be dismissed.")
    if target and score.runs + delivery.bat_runs + delivery.extra_runs >= target:
        raise CricketError("The chase ends with the winning runs before this wicket can fall.")
    if delivery.dismissal == "run_out":
        if delivery.bat_runs >= 4 or delivery.extra_runs > (4 if delivery.extra_type == "wide" else 3):
            raise CricketError("A run-out can include up to three completed runs and any delivery penalty.")
        return dismissed

    if score.free_hit or delivery.extra_type == "no_ball":
        raise CricketError("Only a run-out is supported on a no-ball or free hit.")
    if dismissed != score.striker_id:
        raise CricketError("Only the striker can be dismissed this way.")
    if delivery.bat_runs or delivery.extra_type in {"bye", "leg_bye"} or delivery.extra_runs > 1:
        raise CricketError("This dismissal cannot include completed runs.")
    if delivery.extra_type == "wide" and delivery.dismissal not in {"stumped", "hit_wicket"}:
        raise CricketError("A wide only allows stumped, hit wicket or run-out.")
    return dismissed


def score_delivery(
    score: InningsScore, delivery: DeliveryInput, batting: list[UUID], bowling: list[UUID],
    overs_limit: int, target: int | None = None,
) -> DeliveryOutcome:
    if score.completed:
        raise CricketError("This innings is complete.")
    bowler = delivery.bowler_id or score.bowler_id
    if bowler not in eligible_bowlers(score, bowling):
        raise CricketError("Use an eligible bowler. A bowler cannot change mid-over or bowl consecutive overs.")
    extra = delivery.extra_type
    if target is not None:
        needed = target - score.runs
        penalty = int(extra in {"wide", "no_ball"})
        boundary = delivery.bat_runs in {4, 6} or (extra, delivery.extra_runs) in {
            ("wide", 5), ("bye", 4), ("leg_bye", 4),
        }
        total = delivery.bat_runs + delivery.extra_runs
        if total > needed and (needed == penalty or not boundary):
            raise CricketError("Only score the winning runs. Play ends once the target is reached.")
    dismissed = validate_dismissal(score, delivery, target)

    legal = extra not in {"wide", "no_ball"}
    over, ball = divmod(score.legal_balls, 6)
    outcome = DeliveryOutcome(score.striker_id, bowler, dismissed, over + 1, ball + 1, legal, score.free_hit)

    batter = score.batting[str(score.striker_id)]
    batter.runs += delivery.bat_runs
    batter.balls += int(extra != "wide")
    batter.fours += int(delivery.bat_runs == 4)
    batter.sixes += int(delivery.bat_runs == 6)

    figures = score.bowling.setdefault(str(bowler), BowlerFigures())
    figures.legal_balls += int(legal)
    figures.runs += delivery.bat_runs
    if extra:
        score.extras[extra] += delivery.extra_runs
    if extra == "wide":
        figures.wides += delivery.extra_runs
        figures.runs += delivery.extra_runs
    elif extra == "no_ball":
        figures.no_balls += 1
        figures.runs += 1

    score.runs += delivery.bat_runs + delivery.extra_runs
    score.legal_balls += int(legal)
    score.bowler_id = bowler
    score.over_started = True
    score.free_hit = extra == "no_ball" or (score.free_hit and not legal)

    running = delivery.bat_runs + delivery.extra_runs - int(extra in {"wide", "no_ball"})
    if (running + int(delivery.crossed)) % 2:
        score.striker_id, score.non_striker_id = score.non_striker_id, score.striker_id

    if dismissed is not None:
        score.wickets += 1
        score.batting[str(dismissed)].dismissal = delivery.dismissal
        figures.wickets += int(delivery.dismissal != "run_out")

    score.completed = (
        score.wickets == len(batting) - 1 or score.legal_balls == overs_limit * 6
        or (target is not None and score.runs >= target)
    )
    if dismissed is not None and not score.completed:
        replacement = batting[score.next_batter]
        score.next_batter += 1
        score.batting[str(replacement)] = BatterFigures()
        if dismissed == score.striker_id:
            score.striker_id = replacement
        else:
            score.non_striker_id = replacement

    if legal and score.legal_balls % 6 == 0 and not score.completed:
        score.striker_id, score.non_striker_id = score.non_striker_id, score.striker_id
        score.previous_bowler_id = bowler
        score.over_started = False
        index = bowling.index(bowler)
        score.bowler_id = bowling[(index + 1) % len(bowling)]
    return outcome
