from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select

from app.models.external_cricket import ExternalFixture, ExternalMatchDetail, ExternalSyncState
from app.schemas.external_cricket import Fixture, FixtureView
from app.schemas.external_intelligence import DetailData, FeedSnapshot
from app.services.external_cricket.classification import classify, fixture_priority
from app.services.external_cricket.cricketdata import CricketDataProvider
from app.services.external_cricket.detail_normalization import legal_balls
from app.services.external_cricket.discovery import Observation, build_catalog, order_matches, ticker
from app.services.external_cricket.intelligence import innings_overs, rate_summaries, sanitize_timeline
from app.services.external_cricket.provider import FixtureBatch, ProviderError
from app.services.external_cricket.sync import CricketSync

NOW = datetime(2026, 12, 23, 16, tzinfo=UTC)
PROVIDER = CricketDataProvider.name


def sample(key="fixture", *, status="completed", name="India vs Australia, 2nd Test",
           series="Australia tour of India 2026", home="India", away="Australia", **extras):
    fields = {
        "external_id": key, "name": name, "series_name": series, "status": status, "format": "Test",
        "scheduled_at": NOW + (timedelta(hours=4) if status == "scheduled" else -timedelta(hours=1)),
        "teams": [{"name": home, "code": "IND"}, {"name": away, "code": "AUS"}],
        "result": "India won by 40 runs" if status == "completed" else None,
        "venue": "Example Oval", "scores": [{"label": "India 1", "runs": 98, "wickets": 4, "balls": 99}],
    }
    return Fixture.model_validate(fields | extras)


def view(match):
    return FixtureView(**match.model_dump(exclude={"phase"}), id=uuid4(), provider=PROVIDER, last_synced_at=NOW, stale=False)


def score_payload(key):
    return {"id": key, "scorecard": [
        {"inning": f"{team} {number}", "totals": {"r": 98, "w": 4, "o": 16.3},
         "batting": [{"batsman": {"id": "b1", "name": "Example Batter"}, "r": 50, "b": 0, "4s": 5, "6s": 2,
                      "dismissal-text": "not out"}],
         "bowling": [{"bowler": {"id": "p2", "name": "Example Bowler"}, "o": "16.3", "r": 30, "w": 2, "nb": 0}],
         "extras": {"r": 3, "wd": 3, "nb": 0},
         "fow": [{"batsman": {"name": "Example Wicket"}, "w": 1, "r": 20, "o": 5.1}],
         "didNotBat": [{"name": "Reserve Batter"}],
         "partnerships": [{"batsman1": {"name": "Example Batter"}, "batsman2": {"name": "Example Partner"}, "r": 40}]}
        for number in (1, 2) for team in ("India", "Australia")
    ]}


def squad_payload():
    return [{"teamName": "India", "players": [
        {"id": "b1", "name": "Example Batter", "role": "Batter", "playingXI": True, "captain": True},
        {"id": "p2", "name": "Example Bowler", "role": "Bowler"},
        {"id": "s1", "name": "Example Substitute", "substitute": True},
    ]}]


def timeline_payload():
    return DetailData(
        live={"innings": "india 1", "batting_team": "India", "bowling_team": "Australia",
              "runs": 98, "wickets": 4, "balls": 99, "target": 120, "allocated_balls": 120,
              "current_batters": [{"player": {"name": "Example Batter"}, "runs": 50, "fours": 5}],
              "current_bowlers": [{"player": {"name": "Example Bowler"}, "balls": 99, "wickets": 2}],
              "partnership": {"runs": 40}, "last_wicket": {"player": {"name": "Example Wicket"}}},
        overs=[{"innings": "india 1", "number": 1, "runs": 5, "wickets": 1, "cumulative_runs": 5}],
        deliveries=[
            {"id": "wide", "innings": "india 1", "sequence": 1, "over": 1, "notation": "0.1", "legal": False,
             "runs": 1, "extra": "Wide", "commentary": "Wide outside off."},
            {"id": "four", "innings": "india 1", "sequence": 2, "over": 1, "notation": "0.1", "legal": True,
             "runs": 4, "bat_runs": 4, "boundary": 4, "wicket": False, "commentary": "Driven for four."},
            {"id": "wicket", "innings": "india 1", "sequence": 3, "over": 1, "notation": "0.2", "legal": True,
             "runs": 0, "wicket": True, "commentary": "Caught at slip."},
        ],
    )


def test_ticker_status_quotas_and_promotion_of_international_fixtures():
    results = [
        sample("m", status="scheduled"), sample("w", home="India Women", away="Australia Women", series="Australia Women tour of India 2026"),
        sample("assoc", status="scheduled", home="Nepal", away="Scotland", series="ICC T20 World Cup 2026"),
        sample("other-intl", status="scheduled", home="England", away="South Africa", series="England tour of South Africa 2026"),
        sample("franchise", status="scheduled", home="Perth Scorchers", away="Sydney Sixers", series="Big Bash League 2026"),
    ]
    results.extend(sample(f"soft-{i}", status="live" if i < 3 else "scheduled", home="North", away="South",
                          series="Indian Softball Cricket League 2026") for i in range(16))
    observations = [Observation(view(row)) for row in results]
    catalog = build_catalog(observations, NOW)
    chosen = ticker(catalog, NOW)
    assert [entry.status for entry in chosen[:2]] == ["live", "live"]
    assert sum("Softball" in entry.series_name for entry in chosen) == 2
    ranked = order_matches(list(catalog.fixtures), by_priority=True)
    assert [item.priority for item in ranked if item.status == "scheduled"][:4] == [0, 2, 3, 4]
    assert any(item.status == "completed" and item.priority == 1 for item in chosen)
    assert ticker(build_catalog(list(reversed(observations)), NOW), NOW) == chosen
    assert fixture_priority(results[1], classify(results[1])) == 1


@pytest.mark.parametrize(("notation", "balls"), [(16.3, 99), ("19.5", 119), (20, 120), ("16.6", None), ("16.30", None), (None, None)])
def test_cricket_over_notation(notation, balls):
    assert legal_balls(notation) == balls


def test_documented_detail_feeds_require_opt_in_and_normalize_partial_fields(offline_settings, monkeypatch):
    provider = CricketDataProvider(offline_settings)
    with pytest.raises(ProviderError, match="feed_unsupported"):
        provider.fetch_enrichment("scorecard", "fixture", lambda: pytest.fail("unapproved request"))
    provider = CricketDataProvider(offline_settings.model_copy(update={"cricket_advanced_feeds": ("scorecard", "squads")}))
    calls = []

    def response(endpoint, params):
        calls.append(endpoint)
        return (score_payload(params["id"]) if endpoint == "match_scorecard" else squad_payload()), {}

    monkeypatch.setattr(provider, "_request", response)
    _, scores = provider.fetch_enrichment("scorecard", "fixture", lambda: None)
    _, squads = provider.fetch_enrichment("squads", "fixture", lambda: None)
    first = scores.innings[0]
    assert len(scores.innings) == 4 and first.balls == 99
    assert (first.batting[0].balls, first.batting[0].strike_rate) == (0, None)
    assert (first.bowling[0].no_balls, first.bowling[0].wides) == (0, None)
    assert first.extras.wides == 3 and first.falls[0].balls == 31
    assert first.did_not_bat[0].name == "Reserve Batter" and first.partnerships[0].runs == 40
    assert [row.playing for row in squads.squads[0].players] == [True, None, None]
    assert squads.squads[0].players[-1].substitute
    assert calls == ["match_scorecard", "match_squad"]


def test_timeline_deduplication_legal_balls_and_verified_graph_inputs():
    timeline = timeline_payload()
    events = timeline.deliveries
    copied = timeline.model_copy(update={"deliveries": [events[2], events[1], *events]})
    data = sanitize_timeline(copied)
    assert [row.id for row in data.deliveries] == ["wide", "four", "wicket"]
    assert not data.deliveries[0].legal and data.deliveries[0].notation == data.deliveries[1].notation
    assert innings_overs(data, "india 1")[0].runs == 5
    incomplete = data.model_copy(update={"overs": []})
    assert not innings_overs(incomplete, "india 1")
    complete = incomplete.model_copy(update={"complete_innings": ["india 1"]})
    assert innings_overs(complete, "india 1")[0].cumulative_runs == 5
    gap = complete.model_copy(update={"deliveries": events[1:]})
    assert not innings_overs(gap, "india 1")
    bad = data.model_copy(update={"deliveries": [*events, events[0].model_copy(update={"runs": 9})]})
    with pytest.raises(ProviderError, match="invalid_response"):
        sanitize_timeline(bad)
    totals = rate_summaries(view(sample(status="live")), DetailData(), timeline)
    assert totals[0].run_rate == 5.94
    assert (totals[0].runs_required, totals[0].balls_remaining, totals[0].required_rate) == (22, 21, 6.29)
    no_target = timeline.model_copy(update={"live": timeline.live.model_copy(update={"target": None})})
    assert rate_summaries(view(sample()), DetailData(), no_target)[0].required_rate is None


@pytest.fixture
def world(db_client, db_settings):
    class AuthorizedSample(CricketDataProvider):
        enrichment_feeds = ("info", "scorecard", "squads", "timeline")

        def fetch_fixtures(self, reserve):
            reserve()
            calls.append("fixtures")
            return FixtureBatch((match[0],))

        def fetch_enrichment(self, feed, external_id, reserve):
            reserve()
            calls.append(feed)
            if failure[0]:
                raise failure[0]
            if feed == "info":
                return match[0], DetailData(info={"toss_winner": "India", "toss_decision": "bat", "fantasy_available": True,
                                                   "player_of_match": {"name": "Example Batter"}})
            if feed == "scorecard":
                from app.services.external_cricket.detail_normalization import scorecard_payload
                return None, scorecard_payload(score_payload(external_id))
            if feed == "squads":
                from app.services.external_cricket.detail_normalization import squads_payload
                return None, squads_payload(squad_payload())
            return None, timeline_payload()

    tag = "intelligence-" + uuid4().hex
    match, clock, calls, failure = [sample(tag)], [NOW], [], [None]
    app = db_client.app
    factory = app.state.session_factory
    provider = AuthorizedSample(db_settings)
    provider.enrichment_feeds = ("info", "scorecard", "squads", "timeline")
    sync = CricketSync(factory, provider, db_settings, clock=lambda: clock[0])
    previous = getattr(app.state, "cricket_sync", None)
    app.state.cricket_sync = sync
    try:
        yield sync, match, clock, calls, failure, factory, tag
    finally:
        app.state.cricket_sync = previous
        with factory.begin() as session:
            session.execute(delete(ExternalFixture).where(ExternalFixture.external_id == tag))
            session.execute(delete(ExternalSyncState).where(ExternalSyncState.provider == PROVIDER))


@pytest.mark.postgres
def test_shared_detail_budget_final_cache_and_read_only_tabs(db_client, world):
    sync, _, clock, calls, _, factory, tag = world
    for _ in range(5):
        assert sync.run_once() == "ok"
        assert sync.run_once() == "not_due"
        clock[0] += timedelta(hours=1)
    assert calls == ["fixtures", "info", "fixtures", "scorecard", "fixtures", "squads", "fixtures", "timeline", "fixtures"]
    with factory() as session:
        row = session.scalar(select(ExternalFixture).where(ExternalFixture.external_id == tag))
        match_id = row.id
        budget = session.get(ExternalSyncState, PROVIDER).request_times
        assert len(budget) == 9 and row.details["scores"][0]["balls"] == 99
    clock[0] += timedelta(days=3)
    root = f"/api/external-cricket/matches/{match_id}/intelligence"
    assert db_client.get("/api/external-cricket/matches?window=recent").json() == []
    assert db_client.get(root, params={"section": "scorecard", "innings": "australia 2"}).json()["scorecard"]["label"] == "Australia 2"
    assert db_client.get(root, params={"section": "squads"}).json()["squads"][0]["players"][1]["playing"] is None
    result = db_client.get(root, params={"section": "overs", "innings": "india 1", "over": 1, "limit": 1}).json()
    assert result["has_more"] and result["deliveries"][0]["id"] == "wide"
    assert result["coverage"]["finalized"]
    assert db_client.get(root, params={"section": "graphs"}).json()["overs"][0]["runs"] == 5
    assert len(db_client.get(root, params={"section": "commentary"}).json()["deliveries"]) == 3
    assert len(db_client.get(root, params={"section": "highlights"}).json()["deliveries"]) == 2
    assert db_client.get(root, params={"limit": 61}).status_code == 422
    clock[0] += timedelta(days=31)
    expired = db_client.get(root, params={"section": "scorecard"}).json()
    assert expired["scorecard"] is None and expired["coverage"]["status"] == "unavailable"
    with factory() as session:
        assert session.get(ExternalMatchDetail, (match_id, "scorecard")) is not None
    assert len(calls) == 9


@pytest.mark.postgres
def test_detail_failure_retains_previous_snapshot_and_budget_stops_extra_request(db_client, world):
    sync, match, clock, calls, failure, factory, tag = world
    match[0] = sample(tag, status="live")
    sync.daily_budget = 1
    assert sync.run_once() == "partial"
    assert calls == ["fixtures"]
    sync.daily_budget = 80
    clock[0] += timedelta(days=1)
    assert sync.run_once() == "ok"
    with factory() as session:
        mid = session.scalar(select(ExternalFixture.id).where(ExternalFixture.external_id == tag))
        old = session.get(ExternalMatchDetail, (mid, "info"))
        stamp = FeedSnapshot.model_validate(old.snapshot)
    sync.provider.enrichment_feeds = ("info",)
    failure[0] = ProviderError("rate_limited", retry_after=timedelta(hours=3))
    clock[0] += timedelta(hours=2)
    assert sync.run_once() == "partial"
    root = f"/api/external-cricket/matches/{mid}/intelligence"
    result = db_client.get(root, params={"section": "info"}).json()
    assert result["info"]["toss_winner"] == "India"
    assert result["coverage"]["status"] == "stale"
    assert "Example Batter" in result["info"]["player_of_match"]["name"]
    with factory() as session:
        entry = FeedSnapshot.model_validate(session.get(ExternalMatchDetail, (mid, "info")).snapshot)
        assert entry.observed_at == stamp.observed_at
    assert sync.run_once() == "not_due"
