from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.schemas.cricket import DeliveryInput
from app.services.scoring import CricketError, new_score, overs, score_delivery


@pytest.fixture
def innings():
    batting = [uuid4() for _ in range(4)]
    bowling = [uuid4() for _ in range(3)]
    return new_score(batting, bowling), batting, bowling


def play(innings, **fields):
    score, batting, bowling = innings
    return score_delivery(score, DeliveryInput(submission_id=uuid4(), **fields), batting, bowling, 2)


def test_runs_boundaries_rotation_and_over(innings):
    score, bat, bowl = innings
    for runs in [1, 2, 3, 4, 6, 0]:
        play(innings, bat_runs=runs)
    assert (score.runs, score.wickets, overs(score.legal_balls)) == (16, 0, "1.0")
    assert (score.striker_id, score.non_striker_id, score.bowler_id) == (bat[1], bat[0], bowl[1])
    assert score.batting[str(bat[0])].model_dump() == dict(runs=11, balls=4, fours=1, sixes=1, dismissal=None)
    assert score.batting[str(bat[1])].runs == 5
    assert score.bowling[str(bowl[0])].legal_balls == 6
    with pytest.raises(CricketError, match="consecutive"):
        play(innings, bowler_id=bowl[0])
    play(innings, bowler_id=bowl[2])
    with pytest.raises(CricketError, match="mid-over"):
        play(innings, bowler_id=bowl[1])


def test_illegal_deliveries_byes_and_free_hit(innings):
    score, bat, bowl = innings
    wide = play(innings, extra_type="wide", extra_runs=2)
    no_ball = play(innings, extra_type="no_ball", extra_runs=1, bat_runs=4)
    assert not wide.legal and not no_ball.legal
    assert wide.ball_number == no_ball.ball_number == 1
    assert score.striker_id == bat[1]
    assert score.free_hit
    play(innings, extra_type="wide", extra_runs=1)
    with pytest.raises(CricketError, match="free hit"):
        play(innings, dismissal="caught")
    assert play(innings, extra_type="bye", extra_runs=1).free_hit
    assert not score.free_hit
    play(innings, extra_type="leg_bye", extra_runs=2)
    assert (score.runs, overs(score.legal_balls)) == (11, "0.2")
    assert score.extras == dict(wide=3, no_ball=1, bye=1, leg_bye=2)
    assert score.bowling[str(bowl[0])].model_dump() == dict(legal_balls=2, runs=8, wickets=0, wides=3, no_balls=1)
    assert score.batting[str(bat[1])].balls == 2


def test_replacements_run_out_and_all_out(innings):
    score, bat, bowl = innings
    play(innings, dismissal="caught")
    assert (score.striker_id, score.non_striker_id) == (bat[2], bat[1])
    play(innings, bat_runs=1, dismissal="run_out", dismissed_id=bat[1], crossed=True)
    assert (score.striker_id, score.non_striker_id) == (bat[2], bat[3])
    assert score.bowling[str(bowl[0])].wickets == 1
    assert score.batting[str(bat[1])].dismissal == "run_out"
    play(innings, extra_type="wide", extra_runs=1, dismissal="stumped")
    assert score.completed and score.wickets == 3 and score.legal_balls == 2
    with pytest.raises(CricketError, match="complete"):
        play(innings)


@pytest.mark.parametrize("fields", [
    {"bat_runs": -1}, {"bat_runs": 5}, {"bat_runs": True}, {"bat_runs": 1.0}, {"extra_type": "wide"},
    {"extra_type": "no_ball", "extra_runs": 2}, {"extra_type": "bye", "extra_runs": 1, "bat_runs": 1},
    {"extra_runs": 1}, {"dismissed_id": uuid4()}, {"crossed": True},
])
def test_schema_rejects_invalid_deliveries(fields):
    with pytest.raises(ValidationError):
        DeliveryInput(submission_id=uuid4(), **fields)


@pytest.mark.parametrize("fields", [
    {"extra_type": "wide", "extra_runs": 1, "dismissal": "lbw"},
    {"extra_type": "no_ball", "extra_runs": 1, "dismissal": "stumped"},
    {"extra_type": "wide", "extra_runs": 2, "dismissal": "stumped"},
    {"bat_runs": 1, "dismissal": "bowled"}, {"bat_runs": 6, "dismissal": "run_out"},
    {"bowler_id": uuid4()}, {"dismissal": "run_out", "dismissed_id": uuid4()},
])
def test_scoring_rejects_invalid_outcomes_without_mutation(innings, fields):
    score, _, _ = innings
    before = score.model_dump()
    with pytest.raises(CricketError):
        play(innings, **fields)
    assert score.model_dump() == before


def test_winning_boundary_and_penalty(innings):
    score, batting, bowling = innings
    for fields in [
        {"bat_runs": 2},
        {"bat_runs": 4, "extra_type": "no_ball", "extra_runs": 1},
        {"extra_type": "wide", "extra_runs": 1, "dismissal": "stumped"},
    ]:
        with pytest.raises(CricketError):
            score_delivery(score, DeliveryInput(submission_id=uuid4(), **fields), batting, bowling, 2, target=1)
    assert score.runs == 0
    score_delivery(score, DeliveryInput(submission_id=uuid4(), bat_runs=4), batting, bowling, 2, target=1)
    assert score.completed and score.runs == 4
