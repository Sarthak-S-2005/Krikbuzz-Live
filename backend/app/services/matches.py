from random import Random
from uuid import UUID, uuid4

from sqlalchemy import case, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased, selectinload

from app.models.competition import DemoCycle
from app.models.cricket import Innings, Match, MatchEvent, Player, Team
from app.schemas.cricket import (
    DeliveryInput, EventsPage, EventView, InningsScore, InningsView, MatchInput,
    InningsAnalytics, MatchAnalytics, MatchFormat, MatchStatus, MatchView, OverAnalytics,
    PlayerView, Snapshot, StartInput, TeamInput, TeamView,
)
from app.services.overs import settle as settle_over
from app.services.predictions import settle_predictions
from app.services.scoring import CricketError, eligible_bowlers, new_score, overs, rate, score_delivery

EVENT_PAGE_SIZE = 100
RECENT_EVENTS = 40


def team_view(team: Team) -> TeamView:
    return TeamView(
        id=team.id, name=team.name, code=team.code,
        players=[PlayerView(id=player.id, name=player.name) for player in team.players],
    )


def create_team(session: Session, data: TeamInput) -> TeamView:
    team = session.scalars(
        insert(Team).values(id=uuid4(), name=data.name, code=data.code)
        .on_conflict_do_nothing(index_elements=[Team.code]).returning(Team)
    ).one_or_none()
    if team is None:
        raise CricketError("A team already uses this code.", code="team_code_in_use")
    team.players = [Player(name=name, position=i) for i, name in enumerate(data.players, 1)]
    session.flush()
    return team_view(team)


def list_teams(session: Session) -> list[TeamView]:
    teams = session.scalars(select(Team).options(selectinload(Team.players)).order_by(Team.name, Team.id))
    return [team_view(team) for team in teams]


def get_match(session: Session, match_id: UUID, *, write: bool = False) -> Match:
    # Every writer locks this row first. Readers that assemble multiple queries hold a
    # shared lock so match counters, innings and the event slice describe the same head.
    statement = select(Match).where(Match.id == match_id).with_for_update(read=not write)
    match = session.scalars(statement).one_or_none()
    if match is None:
        raise CricketError("Match not found.", code="match_not_found", status=404)
    return match


def create_match(session: Session, data: MatchInput, *, match_id: UUID | None = None) -> MatchView:
    teams = session.scalars(
        select(Team).where(Team.id.in_([data.home_team_id, data.away_team_id])).options(selectinload(Team.players))
    ).all()
    if len(teams) != 2 or any(not 2 <= len(team.players) <= 11 for team in teams):
        raise CricketError("Select two teams with valid lineups.", code="invalid_teams", status=422)
    match = Match(**data.model_dump())
    if match_id is not None:
        match.id = match_id
    session.add(match)
    session.flush()
    return match_view(match)


def lineup(match: Match, team_id: UUID) -> list[UUID]:
    team = match.home if team_id == match.home_team_id else match.away
    return [player.id for player in team.players]


def phase(match: Match) -> str:
    if match.status == "live":
        return "innings_break" if match.innings[-1].score["completed"] else "playing"
    return match.status


def match_view(match: Match) -> MatchView:
    innings = []
    for item in match.innings:
        score = InningsScore.model_validate(item.score)
        target = match.innings[0].score["runs"] + 1 if item.number == 2 else None
        remaining = match.overs_limit * 6 - score.legal_balls
        innings.append(InningsView(
            number=item.number, batting_team_id=item.batting_team_id, bowling_team_id=item.bowling_team_id,
            **score.model_dump(include={"runs", "wickets", "legal_balls", "extras", "batting", "bowling", "completed"}),
            overs=overs(score.legal_balls), run_rate=rate(score.runs, score.legal_balls),
            striker_id=None if score.completed else score.striker_id,
            non_striker_id=None if score.completed else score.non_striker_id,
            bowler_id=None if score.completed else score.bowler_id,
            eligible_bowler_ids=eligible_bowlers(score, lineup(match, item.bowling_team_id)),
            free_hit=score.free_hit and not score.completed, target=target,
            required_run_rate=rate(max(0, target - score.runs), remaining)
            if target and remaining and not score.completed else None,
        ))
    return MatchView(
        **{name: getattr(match, name) for name in MatchView.model_fields if name not in {"home", "away", "phase", "innings"}},
        home=team_view(match.home), away=team_view(match.away), innings=innings, phase=phase(match),
    )


def match_listing():
    return (
        select(Match).with_for_update(read=True, of=Match)
        .options(selectinload(Match.home).selectinload(Team.players), selectinload(Match.away).selectinload(Team.players),
                 selectinload(Match.innings))
    )


def list_matches(
    session: Session, limit: int, offset: int, *, search: str = "", status: MatchStatus | None = None,
    format: MatchFormat | None = None, live_first: bool = False, simulated: bool | None = None,
) -> list[MatchView]:
    active_demo = select(DemoCycle.match_id).order_by(DemoCycle.sequence_offset.desc()).limit(1).scalar_subquery()
    statement = match_listing().where(or_(
        Match.id == active_demo, ~select(DemoCycle.match_id).where(DemoCycle.match_id == Match.id).exists(),
    )).order_by(case((Match.id == active_demo, 0), else_=1))
    if search := search.strip():
        home, away = aliased(Team), aliased(Team)
        pattern = "%" + search.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"
        statement = statement.join(home, Match.home).join(away, Match.away).where(or_(*(
            column.ilike(pattern, escape="!") for column in (home.name, home.code, away.name, away.code, Match.venue)
        )))
    if status is not None:
        statement = statement.where(Match.status == status)
    if format is not None:
        statement = statement.where(Match.format == format)
    if simulated is not None:
        statement = statement.where(Match.simulated == simulated)
    if live_first:
        statement = statement.order_by(
            case((Match.status == "live", 0), (Match.status == "scheduled", 1), else_=2),
            case((Match.status == "scheduled", Match.scheduled_at)).asc(),
        )
    statement = statement.order_by(Match.scheduled_at.desc(), Match.id).offset(offset).limit(limit)
    return [match_view(match) for match in session.scalars(statement)]


def analytics(session: Session, match: Match) -> MatchAnalytics:
    event = MatchEvent
    rows = session.execute(
        select(
            event.innings_number, event.over_number.label("over"),
            func.max(event.data["runs"].as_integer()).label("total_runs"),
            func.count().filter(event.legal).label("legal_balls"),
            func.count().filter(event.legal, event.bat_runs == 0, event.extra_runs == 0).label("dots"),
            func.count().filter(event.bat_runs == 4).label("fours"),
            func.count().filter(event.bat_runs == 6).label("sixes"),
        ).where(event.match_id == match.id, event.kind == "delivery")
        .group_by(event.innings_number, event.over_number).order_by(event.innings_number, event.over_number)
    ).mappings()
    by_innings = {inning.number: [] for inning in match.innings}
    for row in rows:
        by_innings[row["innings_number"]].append(OverAnalytics.model_validate(row))
    return MatchAnalytics(sequence=match.last_sequence, innings=[
        InningsAnalytics(number=inning.number, batting_team_id=inning.batting_team_id,
                        completed=inning.score["completed"], overs=by_innings[inning.number])
        for inning in match.innings
    ])


def read_events(session: Session, match_id: UUID, since: int, limit: int) -> EventsPage:
    events = session.scalars(
        select(MatchEvent).where(MatchEvent.match_id == match_id, MatchEvent.sequence > since)
        .order_by(MatchEvent.sequence).limit(limit + 1)
    ).all()
    page = events[:limit]
    return EventsPage(
        events=[EventView.model_validate(event) for event in page],
        next_since=page[-1].sequence if page else since, has_more=len(events) > limit,
    )


def snapshot(session: Session, match: Match) -> Snapshot:
    events = read_events(session, match.id, max(0, match.last_sequence - RECENT_EVENTS), RECENT_EVENTS)
    return Snapshot(match=match_view(match), recent_events=events.events)


def append_event(session: Session, match: Match, **fields) -> MatchEvent:
    match.last_sequence += 1
    event = MatchEvent(match_id=match.id, sequence=match.last_sequence, innings_number=match.current_innings, **fields)
    session.add(event)
    session.flush()
    return event


def begin_innings(session: Session, match: Match, batting: UUID, bowling: UUID, action: str) -> MatchEvent:
    with session.no_autoflush:
        score = new_score(lineup(match, batting), lineup(match, bowling))
        innings = match.innings
    match.current_innings += 1
    innings.append(Innings(number=match.current_innings, batting_team_id=batting, bowling_team_id=bowling,
                           score=score.model_dump(mode="json")))
    # Flush the parent and innings together with the new sequence before the FK-dependent event.
    match.last_sequence += 1
    session.flush()
    event = MatchEvent(
        match_id=match.id, sequence=match.last_sequence, innings_number=match.current_innings, kind="state",
        created_at=session.scalar(select(func.clock_timestamp())),
        data={
            "action": action, "phase": "playing", "simulated": match.simulated,
            "batting_team_id": str(batting), "bowling_team_id": str(bowling),
            "toss_winner_id": str(match.toss_winner_id), "toss_decision": match.toss_decision,
        },
    )
    session.add(event)
    session.flush()
    return event


def start_match(session: Session, match: Match, data: StartInput) -> MatchEvent:
    if match.status != "scheduled":
        raise CricketError("Only a scheduled match can be started.")
    teams = [match.home_team_id, match.away_team_id]
    if data.toss_winner_id not in teams:
        raise CricketError("The toss winner must be one of the match teams.", status=422)
    other = teams[1 - teams.index(data.toss_winner_id)]
    batting, bowling = (data.toss_winner_id, other) if data.toss_decision == "bat" else (other, data.toss_winner_id)
    match.status = "live"
    match.toss_winner_id = data.toss_winner_id
    match.toss_decision = data.toss_decision
    return begin_innings(session, match, batting, bowling, "match_started")


def next_innings(session: Session, match: Match) -> MatchEvent:
    if phase(match) != "innings_break" or match.current_innings != 1:
        raise CricketError("The second innings can start after the first innings ends.")
    first = match.innings[0]
    return begin_innings(session, match, first.bowling_team_id, first.batting_team_id, "innings_started")


def submit_delivery(
    session: Session, match: Match, data: DeliveryInput, *, simulated: bool = False,
) -> MatchEvent:
    previous = session.scalars(select(MatchEvent).where(
        MatchEvent.match_id == match.id, MatchEvent.submission_id == data.submission_id,
    )).one_or_none()
    if previous is not None:
        if previous.data["input"] != data.model_dump(mode="json"):
            raise CricketError("This submission ID was already used for a different delivery.", code="submission_conflict")
        return previous
    if data.expected_sequence is not None and data.expected_sequence != match.last_sequence:
        raise CricketError("The match has advanced. Check the current score before submitting.", code="sequence_conflict")
    if phase(match) != "playing":
        raise CricketError("Deliveries can only be scored during an active innings.")

    current = match.innings[-1]
    batting = lineup(match, current.batting_team_id)
    bowling = lineup(match, current.bowling_team_id)
    score = InningsScore.model_validate(current.score)
    first_runs = match.innings[0].score["runs"]
    target = first_runs + 1 if current.number == 2 else None
    outcome = score_delivery(score, data, batting, bowling, match.overs_limit, target)
    current.score = score.model_dump(mode="json")

    if current.number == 2 and score.completed:
        match.status = "completed"
        if score.runs > first_runs:
            match.result, match.winner_id = "wickets", current.batting_team_id
            match.margin = len(batting) - 1 - score.wickets
        elif score.runs < first_runs:
            match.result, match.winner_id = "runs", current.bowling_team_id
            match.margin = first_runs - score.runs
        else:
            match.result = "tie"

        settle_predictions(session, match)

    match.simulated = match.simulated or simulated
    event = append_event(
        session, match, kind="delivery", submission_id=data.submission_id, striker_id=outcome.striker_id,
        bowler_id=outcome.bowler_id, over_number=outcome.over_number, ball_number=outcome.ball_number,
        bat_runs=data.bat_runs, extra_type=data.extra_type, extra_runs=data.extra_runs, dismissal=data.dismissal,
        dismissed_id=outcome.dismissed_id, legal=outcome.legal,
        data={
            "input": data.model_dump(mode="json"), "runs": score.runs, "wickets": score.wickets,
            "legal_balls": score.legal_balls, "phase": phase(match), "free_hit": outcome.free_hit,
            "simulated": match.simulated, "generated": simulated,
        },
    )
    if score.completed or (outcome.legal and outcome.ball_number == 6):
        if settle_over(session, event, finished=score.completed):
            event.data = {**event.data, "leaderboard_changed": True}
    return event


def simulate_step(session: Session, match: Match, rng: Random) -> MatchEvent | None:
    current_phase = phase(match)
    if current_phase == "innings_break":
        match.simulated = True
        return next_innings(session, match)
    if current_phase != "playing":
        return None
    roll = rng.random()
    fields = {}
    if roll < 0.035 and not match.innings[-1].score["free_hit"]:
        fields = {"dismissal": rng.choice(["bowled", "caught", "lbw"])}
    elif roll < 0.075:
        fields = {"extra_type": "wide", "extra_runs": 1}
    elif roll < 0.093:
        fields = {"extra_type": "no_ball", "extra_runs": 1, "bat_runs": rng.choice([0, 1, 4])}
    elif roll < 0.112:
        fields = {"extra_type": rng.choice(["bye", "leg_bye"]), "extra_runs": rng.choice([1, 1, 2])}
    else:
        fields = {"bat_runs": rng.choices([0, 1, 2, 3, 4, 6], [33, 36, 10, 2, 14, 5])[0]}
    if match.current_innings == 2:
        needed = match.innings[0].score["runs"] + 1 - match.innings[-1].score["runs"]
        if fields.get("extra_type") == "no_ball" and needed == 1:
            fields["bat_runs"] = 0
        elif fields.get("bat_runs") in {2, 3}:
            fields["bat_runs"] = min(fields["bat_runs"], needed)
        elif fields.get("extra_type") in {"bye", "leg_bye"}:
            fields["extra_runs"] = min(fields["extra_runs"], needed)
    return submit_delivery(session, match, DeliveryInput(submission_id=uuid4(), **fields), simulated=True)
