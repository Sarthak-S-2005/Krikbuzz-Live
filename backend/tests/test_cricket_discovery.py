from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete

from app.models.external_cricket import ExternalFixture, ExternalSyncState
from app.schemas.external_cricket import FixtureView
from app.services.external_cricket.classification import classify
from app.services.external_cricket.cricketdata import CricketDataProvider, normalize_compact
from app.services.external_cricket.discovery import Observation, build_catalog, stage_label, ticker
from app.services.external_cricket.provider import FixtureBatch
from app.services.external_cricket.sync import CricketSync

NOW = datetime(2026, 12, 23, 16, tzinfo=UTC)


def fixture(home="India", away="Australia", series="Australia tour of India 2026", **changes):
    values = {
        "id": uuid4(), "external_id": str(uuid4()), "provider": "cricketdata",
        "name": f"{home} vs {away}, 2nd ODI", "series_name": series,
        "teams": [{"name": home, "code": "IDH"}, {"name": away, "code": "IDA"}],
        "format": "ODI", "status": "scheduled", "scheduled_at": NOW + timedelta(hours=4),
        "last_synced_at": NOW, "stale": False,
    }
    return FixtureView.model_validate(values | changes)


@pytest.mark.parametrize(("home", "away", "series", "category", "india", "country"), [
    ("India", "Australia", "Australia tour of India 2026", "international", True, "India"),
    ("India Women", "South Africa Women", "India Women tour of South Africa 2026", "women", True, "India"),
    ("India A", "England A", "England A tour of India 2026", "youth", True, "India"),
    ("India Under-19", "Australia Under-19", "ICC Under-19 World Cup 2026", "youth", True, "India"),
    ("Nepal", "Scotland", "ICC T20 World Cup 2026", "associate", False, "Nepal"),
    ("Karnataka", "Tamil Nadu", "Vijay Hazare Trophy Elite 2026-27", "domestic", True, "India"),
    ("Nepal", "Karnataka", "Vijay Hazare Trophy 2026", "domestic", True, None),
    ("Foreign XI", "Mumbai Indians", "Indian Premier League 2026", "franchise", True, None),
    ("India", "Australia", "Community Invitational 2026", "other", False, None),
    ("India", "Australia", None, "other", False, None),
])
def test_classification_requires_competition_evidence(home, away, series, category, india, country):
    result = classify(fixture(home, away, series))
    assert (result.category, result.india, result.teams[0].country) == (category, india, country)


def test_catalog_identity_uses_season_and_team_designation_and_keeps_provider_ids():
    first = fixture(status="live")
    second = fixture(series="Australia tour of India 2027")
    women = fixture("India", "Australia", "Australia Women tour of India 2026")
    enriched = first.model_copy(update={"series_id": "original-series"})
    rows = [Observation(row) for row in (first, second, women)]
    before = build_catalog(rows, NOW)
    after = build_catalog([Observation(enriched), *rows[1:]], NOW)
    a, b, c = after.fixtures
    assert a.series_id == before.fixtures[0].series_id
    assert after.series[a.series_id].external_ids == ("original-series",)
    assert a.series_id != b.series_id and after.series[b.series_id].season == "2027"
    assert a.team_ids[0] == b.team_ids[0] and a.team_ids[0] != c.team_ids[0]
    assert after.teams[c.team_ids[0]].category == "women"
    assert after.teams[a.team_ids[0]].fixture_count == 2
    assert a.fixture_label == "2nd ODI"
    assert stage_label("Hawks vs Strikers, Round Trip Cricket") is None


def test_collision_and_ticker_preserve_distinct_competitions_and_coverage():
    a = fixture(status="live", series_id="one")
    b = fixture(series_id="two")
    c = fixture("Sydney Sixers", "Perth Scorchers", "Big Bash League 2026-27", status="completed", scheduled_at=NOW)
    catalog = build_catalog([Observation(row) for row in (a, b, c)], NOW)
    assert len(catalog.series) == 3
    tiles = ticker(catalog, NOW)
    assert tiles[0].id == a.id
    assert {row.id for row in tiles} == {a.id, b.id, c.id}
    assert not tiles[-1].india


@pytest.mark.parametrize(("kind", "message", "status", "phase"), [
    ("fixture", "Adelaide Strikers opt to bowl", "scheduled", "toss"),
    ("fixture", "Start delayed due to rain", "scheduled", "delayed"),
    ("live", "Innings break", "live", "innings_break"),
    ("live", "Rain stops play", "live", "interrupted"),
    ("live", "In progress", "live", "live"),
    ("result", "Match abandoned", "abandoned", "abandoned"),
    ("result", "Match cancelled", "cancelled", "cancelled"),
    ("result", "Australia won by 2 runs", "completed", "completed"),
    ("fixture", "Fixture rescheduled", "postponed", "postponed"),
    ("unrecognized", "Waiting for official update", "unknown", "unknown"),
])
def test_phase_keeps_provider_state_separate_from_the_clock(kind, message, status, phase):
    match = normalize_compact({
        "id": "fixture", "t1": "Adelaide Strikers", "t2": "Sydney Thunder",
        "dateTimeGMT": "2026-12-23T12:40:00", "ms": kind, "status": message,
    })
    assert (match.status, match.phase, match.status_text) == (status, phase, message)
    if kind == "fixture":
        assert match.window(NOW) is None


@pytest.mark.postgres
def test_cache_discovery_routes_filters_and_pagination(db_client, db_settings, monkeypatch):
    app = db_client.app
    provider = CricketDataProvider(db_settings)
    monkeypatch.setattr(provider, "fetch_fixtures", lambda *_: pytest.fail("Discovery contacted the provider"))
    sync = CricketSync(app.state.session_factory, provider, db_settings, clock=lambda: NOW)
    tag = "discovery-" + uuid4().hex
    live = fixture(external_id=tag+"a", status="live")
    upcoming = fixture(external_id=tag+"b")
    recent = fixture("Sydney Sixers", "Perth Scorchers", "Big Bash League 2026-27", external_id=tag+"c",
                     scheduled_at=NOW-timedelta(days=3), status="completed")
    with sync.factory.begin() as session:
        assert session.get(ExternalSyncState, provider.name) is None
        session.add(ExternalSyncState(provider=provider.name, last_successful_sync_at=NOW))
        sync.save_fixtures(session, FixtureBatch((live, upcoming)), NOW)
        sync.save_fixtures(session, FixtureBatch((recent,)), NOW-timedelta(days=2))
    root = "/api/external-cricket/discovery"
    previous_sync = getattr(app.state, 'cricket_sync', None)
    app.state.cricket_sync = sync
    try:
        nav = db_client.get(f"{root}/navigation").json()
        assert len(nav["ticker"]) == 2 and nav["ticker"][0]["status"] == "live"
        series = nav["series"]["current"][0]
        summary = db_client.get(f"{root}/series/{series['id']}").json()
        assert summary["states"] == ["current", "upcoming"]
        assert summary["fixture_count"] == 2 and len(summary["teams"]) == 2
        india_id = nav["teams"]["india"][0]["id"]
        assert db_client.get(f"{root}/teams/{india_id}").json()["country"] == "India"
        assert db_client.get(f"{root}/series?state=recent").json()["items"] == []
        assert len(db_client.get(f"{root}/series?state=upcoming&country=India").json()["items"]) == 1
        assert len(db_client.get(f"{root}/teams?country=India&category=international").json()["items"]) == 1
        matches = db_client.get(f"{root}/fixtures?india=true&limit=1").json()
        assert matches["has_more"] and len(matches["items"]) == 1
        assert db_client.get(f"{root}/fixtures?window=upcoming&day=2026-12-24&tz=Asia/Kolkata").json()["items"]
        assert db_client.get(f"{root}/fixtures?window=upcoming&day=2026-12-23&tz=Asia/Kolkata").json()["items"] == []
        assert db_client.get(f"{root}/fixtures?window=recent&day=2026-12-20&tz=UTC").json()["items"][0]["category"] == "franchise"
        assert db_client.get(f"{root}/fixtures?window=recent").json()["items"] == []
        assert db_client.get(f"{root}/fixtures?tz=Not/AZone").status_code == 422
        assert db_client.get(f"{root}/india").json()["matches"]["upcoming"][0]["india"]
        assert db_client.get(f"{root}/series/not-an-id").status_code == 422
        assert db_client.get(f"{root}/teams/{uuid4()}").status_code == 404
        options = db_client.get(f"{root}/options").json()
        assert options["countries"] == ["Australia", "India"]
    finally:
        app.state.cricket_sync = previous_sync
        with sync.factory.begin() as session:
            session.execute(delete(ExternalFixture).where(ExternalFixture.external_id.startswith(tag, autoescape=True)))
            session.execute(delete(ExternalSyncState).where(ExternalSyncState.provider == provider.name))
