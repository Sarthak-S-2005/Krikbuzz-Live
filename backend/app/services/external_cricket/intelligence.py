from collections import defaultdict
from datetime import datetime, timedelta
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.external_cricket import ExternalFixture, ExternalMatchDetail
from app.schemas.external_cricket import TERMINAL, Fixture, FixtureView
from app.schemas.external_intelligence import (
    DetailData, Feed, FeedSnapshot, InningsChoice, MatchIntelligence, Over, RateSummary, SectionCoverage, Tab,
)
from app.services.external_cricket.classification import classify, fixture_priority
from app.services.external_cricket.provider import CricketProvider, ProviderError, ReserveRequest

STATES = {"live": 0, "recent": 1, "upcoming": 2}
FINAL_DETAIL_WINDOW = timedelta(days=30)
TAB_FEED = {
    "info": "info", "summary": "timeline", "scorecard": "scorecard", "squads": "squads",
    "overs": "timeline", "graphs": "timeline", "highlights": "timeline",
    "commentary": "timeline", "statistics": "timeline",
}


def due(previous: FeedSnapshot | None, status: str, feed: Feed, now: datetime) -> bool:
    if previous is None:
        return True
    final = status in TERMINAL
    if final and previous.final and previous.state in {"ready", "unsupported"}:
        return False
    wait = timedelta(hours=1 if status == "live" else 6)
    if feed == "squads" and previous.state == "ready":
        wait = timedelta(hours=12)
    if previous.state == "unsupported":
        wait = timedelta(days=1)
    if final and not previous.final:
        return True
    return now - previous.attempted_at >= wait


def plan_enrichment(
    session: Session, fixtures: tuple[Fixture, ...], rows: dict[str, ExternalFixture],
    feeds: tuple[Feed, ...], now: datetime,
) -> tuple[Fixture, ExternalFixture, Feed] | None:
    if not feeds or not rows:
        return None
    model = ExternalMatchDetail
    statements = select(
        model.fixture_id, model.feed, model.snapshot.op("-")("data"),
        model.snapshot["data"]["info"]["fantasy_available"].as_boolean(),
    ).where(model.fixture_id.in_([row.id for row in rows.values()]))
    previous = {}
    eligible = set()
    for match_id, feed, stamp, fantasy in session.execute(statements):
        previous[match_id, feed] = FeedSnapshot.model_validate(stamp)
        if feed == "info" and fantasy is True:
            eligible.add(match_id)

    candidates = []
    for match in fixtures:
        row = rows.get(match.external_id)
        if row is None or (window := match.window(now, row.last_seen_live_at)) not in STATES:
            continue
        rank = fixture_priority(match, classify(match))
        for feed in feeds:
            if feed != "info" and row.id not in eligible:
                continue
            existing = previous.get((row.id, feed))
            if due(existing, match.status, feed, now):
                distance = match.scheduled_at.timestamp() if window == "upcoming" else -match.scheduled_at.timestamp()
                order = (STATES[window], rank, existing.attempted_at.timestamp() if existing else 0,
                         distance, match.external_id, feeds.index(feed))
                candidates.append((order, match, row, feed))
    if candidates:
        _, match, row, feed = min(candidates, key=lambda item: item[0])
        return match, row, feed
    return None


def has_data(data: DetailData) -> bool:
    return bool(data.innings or data.squads or data.deliveries or data.overs or data.live or
                (data.info and data.info.model_dump(exclude_none=True, exclude_defaults=True)))


def covers(incoming, previous) -> bool:
    if previous is None or previous == [] or previous == {}:
        return True
    if incoming is None:
        return False
    if isinstance(previous, dict):
        return isinstance(incoming, dict) and all(covers(incoming.get(key), value) for key, value in previous.items())
    if isinstance(previous, list):
        if not isinstance(incoming, list) or len(incoming) < len(previous):
            return False
        # Lists with a source identity may be reordered. Other arrays retain provider order.
        if all(isinstance(item, dict) and item.get("id") for item in previous + incoming):
            by_id = {item["id"]: item for item in incoming}
            return all(covers(by_id.get(item["id"]), item) for item in previous)
        return all(covers(new, old) for new, old in zip(incoming, previous))
    return True


def sanitize_timeline(data: DetailData) -> DetailData:
    events = {}
    for event in data.deliveries:
        key = (event.innings, event.sequence)
        previous = events.setdefault(key, event)
        if previous != event:
            raise ProviderError("invalid_response")
    seen = {}
    for event in events.values():
        key = (event.innings, event.id)
        if seen.setdefault(key, event.sequence) != event.sequence:
            raise ProviderError("invalid_response")
    known_overs = {}
    for over in data.overs:
        key = (over.innings, over.number)
        if known_overs.setdefault(key, over) != over:
            raise ProviderError("invalid_response")
    return data.model_copy(update={"deliveries": sorted(events.values(), key=lambda item: (item.innings, item.sequence)),
                                   "overs": sorted(known_overs.values(), key=lambda item: (item.innings, item.number))})


def merge_base(row: ExternalFixture, detail: Fixture, final: bool) -> None:
    details = dict(row.details)
    for field in ("name", "venue", "series_id", "series_name", "provider_updated_at"):
        if value := getattr(detail, field):
            details[field] = value.isoformat() if isinstance(value, datetime) else value
    if detail.scores and (row.status not in TERMINAL or final):
        details["scores"] = [entry.model_dump(mode="json") for entry in detail.scores]
    by_name = {team.name.casefold(): team for team in detail.teams}
    teams = [dict(team) for team in details["teams"]]
    if len(by_name) == 2:
        for team in teams:
            if richer := by_name.get(team["name"].casefold()):
                team["external_id"] = team["external_id"] or richer.external_id
                team["code"] = team["code"] or richer.code
    details["teams"] = teams
    row.details = details


def enrich(
    session: Session, provider: CricketProvider, fixtures: tuple[Fixture, ...],
    rows: dict[str, ExternalFixture], now: datetime, reserve: ReserveRequest,
) -> ProviderError | None:
    plan = plan_enrichment(session, fixtures, rows, provider.enrichment_feeds, now)
    if plan is None:
        return None
    match, row, feed = plan
    entry = session.get(ExternalMatchDetail, (row.id, feed))
    prior = FeedSnapshot.model_validate(entry.snapshot) if entry else None
    failure = None
    final = match.status in TERMINAL
    data = None
    try:
        detail, data = provider.fetch_enrichment(feed, match.external_id, reserve)
        if feed == "timeline":
            data = sanitize_timeline(data)
        if detail is not None:
            final = final and detail.status in TERMINAL
            merge_base(row, detail, final)
    except ProviderError as error:
        if error.code in {"sync_stopped", "budget_exhausted"}:
            return error
        failure = error

    observed = prior.observed_at if prior else None
    saved = prior.data if prior else None
    sufficient = data is not None and has_data(data)
    if sufficient and saved is not None:
        sufficient = covers(data.model_dump(), saved.model_dump())
    if sufficient:
        saved, observed, state = data, now, "ready"
    elif saved:
        state = "partial"
    elif failure and failure.code in {"feed_unsupported", "authentication_failed"}:
        state = "unsupported"
    elif failure:
        state = "unavailable"
    else:
        state = "pending"
    stamp = FeedSnapshot(
        attempted_at=now, observed_at=observed, data=saved, state=state,
        final=final if sufficient or saved is None else prior.final,
    )
    if entry is None:
        entry = ExternalMatchDetail(fixture_id=row.id, feed=feed)
        session.add(entry)
    entry.snapshot = stamp.model_dump(mode="json")
    return failure


def rate(runs: int | None, balls: int | None) -> float | None:
    return round(runs * 6 / balls, 2) if runs is not None and balls else None


def rate_summaries(match: FixtureView, detail: DetailData, timeline: DetailData) -> list[RateSummary]:
    by_innings = {row.label.casefold(): RateSummary(
        innings=row.label, runs=row.runs, wickets=row.wickets, balls=row.balls, run_rate=rate(row.runs, row.balls),
    ) for row in match.scores or ()}
    for row in detail.innings:
        by_innings.setdefault(row.id, RateSummary(
            innings=row.label, runs=row.runs, wickets=row.wickets, balls=row.balls, run_rate=rate(row.runs, row.balls),
        ))
    live = timeline.live if match.status == "live" else None
    if live and live.innings:
        remaining = max(0, live.allocated_balls - live.balls) if live.allocated_balls is not None and live.balls is not None else None
        needed = max(0, live.target - live.runs) if live.target is not None and live.runs is not None else None
        by_innings[live.innings.casefold()] = RateSummary(
            innings=live.innings, runs=live.runs, wickets=live.wickets, balls=live.balls,
            run_rate=rate(live.runs, live.balls), target=live.target, runs_required=needed,
            balls_remaining=remaining, required_rate=rate(needed, remaining),
        )
    return list(by_innings.values())


def innings_overs(data: DetailData, innings: str) -> list[Over]:
    official = [over for over in data.overs if over.innings == innings]
    if official:
        return official
    if innings not in data.complete_innings:
        return []
    events = [event for event in data.deliveries if event.innings == innings]
    if not events or any(event.sequence != index or event.runs is None for index, event in enumerate(events, 1)):
        return []
    groups = defaultdict(list)
    for event in events:
        groups[event.over].append(event)
    if list(groups) != list(range(1, len(groups) + 1)):
        return []
    totals = []
    cumulative = 0
    for number, deliveries in groups.items():
        runs = sum(item.runs for item in deliveries)
        wickets = sum(item.wicket is True for item in deliveries) if all(item.wicket is not None for item in deliveries) else None
        cumulative += runs
        totals.append(Over(innings=innings, number=number, runs=runs, wickets=wickets, cumulative_runs=cumulative))
    return totals


def coverage(
    section: Tab, exists: bool, snapshot: FeedSnapshot | None, supported: bool,
    match: FixtureView, now: datetime, stale_after: timedelta,
) -> SectionCoverage:
    if section == "info" and snapshot is None:
        return SectionCoverage(status="partial", observed_at=match.last_synced_at)
    if snapshot is None:
        return SectionCoverage(status="pending" if supported else "unsupported")
    observed = snapshot.observed_at
    status = snapshot.state
    if exists and observed and not snapshot.final and now - observed >= stale_after:
        status = "stale"
    elif not exists and status in {"ready", "partial"}:
        status = "unavailable" if snapshot.final else "pending"
    return SectionCoverage(status=status, observed_at=observed, finalized=snapshot.final)


def read_intelligence(
    session: Session, match: FixtureView, section: Tab, enabled: tuple[Feed, ...],
    now: datetime, stale_after: timedelta, innings: str | None, over: int | None, offset: int, limit: int,
) -> MatchIntelligence:
    feed = TAB_FEED[section]
    required = {"info", feed}
    if section in {"summary", "statistics", "overs", "graphs"}:
        required.add("scorecard")
    feeds = {
        entry.feed: FeedSnapshot.model_validate(entry.snapshot)
        for entry in session.scalars(select(ExternalMatchDetail).where(
            ExternalMatchDetail.fixture_id == match.id, ExternalMatchDetail.feed.in_(required),
        ))
    }
    expired = {key for key, snapshot in feeds.items() if key != "info" and snapshot.final
               and snapshot.observed_at and now - snapshot.observed_at >= FINAL_DETAIL_WINDOW}
    for key in expired:
        feeds.pop(key)
    def data(feed: Feed) -> DetailData:
        entry = feeds.get(feed)
        return entry.data if entry and entry.data else DetailData()

    info, scorecard, squads, timeline = (data(feed) for feed in ("info", "scorecard", "squads", "timeline"))
    labels = {item.id: item.label for item in scorecard.innings}
    for event in (*timeline.overs, *timeline.deliveries):
        labels.setdefault(event.innings, event.innings)
    key = innings if innings in labels else next(iter(labels), None)
    answer = MatchIntelligence(coverage=SectionCoverage(status="unsupported"))
    answer.info = info.info
    if section in {"summary", "statistics"}:
        answer.rates = rate_summaries(match, scorecard, timeline)
    if section == "summary":
        answer.live = timeline.live if match.status == "live" else None
        answer.deliveries = timeline.deliveries[-6:]
    if section in {"scorecard", "overs", "graphs"}:
        answer.innings = [InningsChoice(id=identity, label=label) for identity, label in labels.items()]
    if section == "scorecard":
        answer.scorecard = next((item for item in scorecard.innings if item.id == key), None)
    if section == "squads":
        answer.squads = squads.squads
    if section in {"overs", "graphs"} and key:
        answer.overs = innings_overs(timeline, key)
    if section == "overs" and key:
        events = [event for event in timeline.deliveries if event.innings == key]
        answer.available_overs = sorted({item.over for item in events} | {item.number for item in answer.overs})
        if over is not None:
            events = [event for event in events if event.over == over]
        answer.deliveries = events[offset:offset+limit]
        answer.has_more = offset + limit < len(events)
    if section in {"commentary", "highlights"}:
        events = [event for event in timeline.deliveries if
                  (event.commentary if section == "commentary" else event.wicket is True or event.boundary in (4, 6))]
        answer.deliveries = events[offset:offset+limit]
        answer.has_more = offset + limit < len(events)
    exists = bool(answer.scorecard or answer.squads or answer.overs or answer.deliveries or answer.live or
                  (section == "info" and answer.info))
    allowed = feed in enabled and (feed == "info" or not info.info or info.info.fantasy_available is not False)
    answer.coverage = (SectionCoverage(status="unavailable", finalized=True) if feed in expired else
                       coverage(section, exists, feeds.get(feed), allowed, match, now, stale_after))
    return answer
