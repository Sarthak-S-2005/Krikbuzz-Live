import json
from datetime import UTC, datetime, timedelta
from random import Random
from threading import Event, Thread
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from app import main
from app.api.dependencies import require_admin
from app.main import create_app
from app.models.external_cricket import ExternalFixture, ExternalSyncState
from app.services.external_cricket import cricketdata
from app.services.external_cricket.cricketdata import CricketDataProvider, configured_provider, normalize
from app.services.external_cricket.provider import FixtureBatch, MockCricketProvider, ProviderError
from app.services.external_cricket.sync import CricketSync
from app.services.scoring import CricketError

NOW = datetime(2026, 12, 22, 12, tzinfo=UTC)
KEY = "test-cricket-provider-secret-unique"


def vendor_row(**values):
    return {
        "id": "fixture-1", "name": "North vs South", "matchType": "test", "venue": "Cricket ground",
        "dateTimeGMT": "2026-12-21T13:00:00", "teams": ["North", "South"],
        "teamInfo": [{"name": "South", "id": 26}, {"name": "North", "id": "north", "shortname": "NTH"}],
        "series_id": "series-1", "seriesName": "Test series", "matchStarted": True, "matchEnded": False,
        "status": "Stumps", "score": [{"r": 164, "w": 6, "o": 46.3, "inning": "North innings 1"}],
        **values,
    }


def configured(settings, **values):
    return settings.model_copy(update={
        "cricket_provider": "cricketdata", "cricket_sync_enabled": True, "cricket_api_key": SecretStr(KEY),
        **values,
    })


@pytest.fixture
def http(monkeypatch):
    class Response:
        def __init__(self, status, data, headers):
            self.status = status
            self.data = json.dumps(data).encode()
            self.headers = headers

        def getheader(self, key):
            return self.headers.get(key)

        def read(self, limit):
            return self.data[:limit]

    class Connection:
        def __init__(self, host, port, *, timeout):
            calls.append((host, port, timeout))

        def request(self, method, target, *, headers):
            calls.append((method, target, headers))

        def getresponse(self):
            result = replies.pop(0)
            if isinstance(result, Exception):
                raise result
            return Response(*result)

        def close(self):
            closed.append(True)

    calls, closed, replies = [], [], []
    monkeypatch.setattr(cricketdata, "HTTPSConnection", Connection)
    monkeypatch.setattr(cricketdata, "sleep", lambda _: None)
    return calls, closed, replies


def envelope(rows, *, total=1, **info):
    return {"status": "success", "apikey": KEY, "data": rows, "info": {"totalRows": total, **info}}


def test_provider_normalizes_detail_and_optional_scorecard(offline_settings, http):
    calls, closed, replies = http
    row = vendor_row(dateTimeGMT="2026-12-21T18:30:00+05:30")
    replies.extend([(200, envelope(row), {}), (200, envelope(row), {})])
    provider = configured_provider(configured(offline_settings))
    reserved = []
    match = provider.fetch_match("fixture-1", lambda: reserved.append(True))
    scorecard = provider.fetch_scorecard("fixture-1", lambda: reserved.append(True))
    assert match.scheduled_at == datetime(2026, 12, 21, 13, tzinfo=UTC)
    assert match.status == "live" and match.format == "Test" and match.series_name == "Test series"
    assert [team.external_id for team in match.teams] == ["north", "26"]
    assert scorecard == match.scores and scorecard[0].balls == 279
    assert match.result is None and match.completed_at is None
    assert reserved == closed == [True, True]
    assert calls[0] == ("api.cricapi.com", None, 5)
    assert calls[1][1].startswith("/v1/match_info?")
    assert KEY not in match.model_dump_json()
    assert normalize(vendor_row(score=[{"r": 0, "w": 0, "o": "1.6", "inning": "North"}])).scores[0].balls is None
    with pytest.raises(ValueError):
        normalize(vendor_row(dateTimeGMT="2026-12-21"))


@pytest.mark.parametrize(("message", "started", "ended", "expected"), [
    ("Match starts at 12:30 GMT", None, None, "scheduled"),
    ("Rain stops play", True, False, "live"),
    ("North won by an innings and 8 runs", None, None, "completed"),
    ("Match drawn", True, True, "completed"),
    ("Match abandoned without a ball bowled", False, True, "abandoned"),
    ("Match cancelled", False, False, "cancelled"),
    ("Match postponed", False, False, "postponed"),
    ("Score unavailable", None, None, "unknown"),
])
def test_status_mapping(message, started, ended, expected):
    fixture = normalize(vendor_row(status=message, matchStarted=started, matchEnded=ended))
    assert fixture.status == expected
    assert fixture.result == (message if expected in {"completed", "abandoned", "cancelled"} else None)
    assert fixture.scheduled_at.utcoffset() == timedelta(0)


def test_mock_and_exact_rolling_boundaries():
    mock = MockCricketProvider(NOW)
    batch = mock.fetch_fixtures(lambda: pytest.fail("Offline provider spent quota"))
    assert batch == MockCricketProvider(NOW).fetch_fixtures(lambda: None)
    assert [fixture.external_id for fixture in batch.in_window("live", NOW)] == ["mock-live"]
    upcoming = batch.in_window("upcoming", NOW)[0]
    recent = batch.in_window("recent", NOW)[0]
    tick = timedelta(microseconds=1)
    assert upcoming.model_copy(update={"scheduled_at": NOW}).window(NOW) == "upcoming"
    assert upcoming.model_copy(update={"scheduled_at": NOW - tick}).window(NOW) is None
    assert upcoming.model_copy(update={"scheduled_at": NOW + timedelta(hours=48)}).window(NOW) == "upcoming"
    assert upcoming.model_copy(update={"scheduled_at": NOW + timedelta(hours=48) + tick}).window(NOW) is None
    assert recent.model_copy(update={"completed_at": NOW - timedelta(hours=48)}).window(NOW) == "recent"
    assert recent.model_copy(update={"completed_at": NOW - timedelta(hours=48) - tick}).window(NOW) is None
    assert recent.model_copy(update={"completed_at": NOW + tick}).window(NOW) is None
    unknown_finish = recent.model_copy(update={"completed_at": None, "scheduled_at": NOW - timedelta(days=4)})
    assert unknown_finish.window(NOW) is None
    assert unknown_finish.window(NOW, NOW - timedelta(hours=1)) == "recent"


def compact_row(**values):
    return {
        "id": "fixture-1", "t1": "North [NTH]", "t2": "South", "series": "Test series",
        "dateTimeGMT": "2026-12-21T13:00:00", "ms": "live", "matchType": "test",
        "t1s": "164/6 (46.3)", "t2s": "", "status": "Stumps",
        **values,
    }


def test_compact_feed_and_match_info_are_normalized_separately(offline_settings, http):
    calls, _, replies = http
    replies.extend([
        (200, envelope([compact_row(), compact_row(), compact_row(id="fixture-2", ms="result")]), {}),
        (200, envelope(vendor_row()), {}),
    ])
    provider = CricketDataProvider(configured(offline_settings))
    batch = provider.fetch_fixtures(lambda: None)
    assert [fixture.external_id for fixture in batch.fixtures] == ["fixture-1", "fixture-2"]
    match, result = batch.fixtures
    detail, metadata = provider.fetch_enrichment("info", match.external_id, lambda: None)
    assert match.venue is None and detail.venue == "Cricket ground" and detail.scores[0].balls == 279
    assert (match.teams[0].name, match.teams[0].code) == ("North", "NTH")
    assert [team.external_id for team in detail.teams] == ["north", "26"]
    assert metadata.info is not None
    assert match.team_scores == ("164/6 (46.3)", None)
    assert match.series_name == "Test series" and match.status == "live"
    assert result.status == "completed" and result.completed_at is None
    assert match.scheduled_at == datetime(2026, 12, 21, 13, tzinfo=UTC)
    assert calls[1][1].startswith("/v1/cricScore?")
    assert calls[3][1].startswith("/v1/match_info?")
    assert not batch.partial and not replies


def test_discovery_retains_rows_when_upstream_quota_is_exhausted(offline_settings, http):
    calls, _, replies = http
    replies.append((200, envelope([compact_row()], hitsToday=100, hitsLimit=100), {}))
    batch = CricketDataProvider(configured(offline_settings)).fetch_fixtures(lambda: None)
    assert [fixture.external_id for fixture in batch.fixtures] == ["fixture-1"]
    assert batch.retry_after == timedelta(hours=1) and len(calls) == 2


def test_one_request_budget_and_malformed_compact_rows(offline_settings, http):
    calls, _, replies = http
    replies.append((200, envelope([compact_row(), compact_row(id="long", ms="fixture", dateTimeGMT="invalid")]), {}))
    batch = CricketDataProvider(configured(offline_settings, cricket_max_pages=1)).fetch_fixtures(lambda: None)
    assert len(calls) == 2 and batch.partial
    assert batch.fixtures[0].venue is None


def test_timeouts_retries_and_rate_limits_are_bounded(offline_settings, http):
    calls, closed, replies = http
    provider = CricketDataProvider(configured(offline_settings, cricket_timeout_seconds=1.25))
    reserved = []
    reserve = lambda: reserved.append(True)
    replies.extend([TimeoutError(KEY), TimeoutError(KEY)])
    with pytest.raises(ProviderError, match="^timeout$"):
        provider.fetch_fixtures(reserve)
    assert reserved == closed == [True, True]
    assert calls[0][2] == 1.25
    replies.append((429, {"error": KEY}, {"Retry-After": "120"}))
    with pytest.raises(ProviderError, match="^rate_limited$") as caught:
        provider.fetch_fixtures(reserve)
    assert caught.value.retry_after == timedelta(seconds=120)
    assert len(reserved) == 3
    replies.append((200, {"status": "failure", "reason": f"Hits limit exceeded for {KEY}"}, {}))
    with pytest.raises(ProviderError, match="^rate_limited$"):
        provider.fetch_fixtures(reserve)
    assert len(reserved) == 4


def test_provider_url_and_errors_keep_credentials_private(offline_settings, http, caplog):
    calls, _, replies = http
    settings = configured(offline_settings)
    assert KEY not in repr(settings) and KEY not in settings.model_dump_json()
    provider = CricketDataProvider(settings)
    replies.extend([
        (302, {"error": KEY}, {"Location": f"https://other.invalid/?apikey={KEY}"}),
        (200, envelope([vendor_row(venue=KEY)]), {}),
        (403, {"error": KEY}, {}),
    ])
    for code in ("invalid_response", "invalid_response", "authentication_failed"):
        with pytest.raises(ProviderError, match=f"^{code}$"):
            provider.fetch_fixtures(lambda: None)
    assert len(calls) == 6 and all(calls[i][0] == "api.cricapi.com" for i in (0, 2, 4))
    assert KEY not in caplog.text


def test_disabled_provider_makes_no_network_or_database_calls(offline_settings, http):
    calls, _, _ = http
    for settings in (
        offline_settings,
        configured(offline_settings, cricket_api_key=None),
        configured(offline_settings, cricket_api_key=SecretStr(" ")),
        configured(offline_settings, cricket_sync_enabled=False),
        configured(offline_settings, cricket_base_url="https://unapproved.example/v1"),
    ):
        with TestClient(create_app(settings)) as client:
            assert client.app.state.cricket_sync is None
            assert client.get("/api/external-cricket/status").json()["status"] == "disabled"
            assert client.get("/api/external-cricket/matches").json() == []
            assert client.get(f"/api/external-cricket/matches/{uuid4()}").status_code == 404
            assert KEY not in client.get("/openapi.json").text
    assert not calls


@pytest.fixture
def sync_world(db_client, db_settings):
    class OfflineFeed(MockCricketProvider):
        name = f"test-{uuid4().hex[:20]}"
        failure = None
        entered = None
        release = None

        def fetch_fixtures(self, reserve_request):
            reserve_request()
            if self.entered:
                self.entered.set()
                assert self.release.wait(5)
            if self.failure:
                raise self.failure
            # Duplicate rows can occur at a changing upstream page boundary.
            return FixtureBatch((*self.fixtures, self.fixtures[0]))

    factory = db_client.app.state.session_factory
    provider = OfflineFeed(NOW)
    clock = [NOW]
    settings = configured(db_settings, cricket_sync_interval_seconds=60, cricket_stale_after_seconds=120)
    sync = CricketSync(factory, provider, settings, clock=lambda: clock[0])
    try:
        yield sync, provider, clock, factory, settings
    finally:
        with factory.begin() as session:
            session.execute(delete(ExternalFixture).where(ExternalFixture.provider == provider.name))
            session.execute(delete(ExternalSyncState).where(ExternalSyncState.provider == provider.name))


@pytest.mark.postgres
def test_db_upsert_is_idempotent_and_provider_ids_are_unique(sync_world):
    sync, provider, clock, factory, _ = sync_world
    assert sync.run_once() == "ok"
    with factory() as session:
        original = {row.external_id: row for row in sync.list_fixtures(session, "all", 10, 0)}
        assert set(original) == {"mock-live", "mock-scheduled", "mock-completed"}
    assert sync.run_once() == "not_due"
    clock[0] += timedelta(minutes=1)
    assert sync.run_once() == "ok"
    with factory() as session:
        current = {row.external_id: row for row in sync.list_fixtures(session, "all", 10, 0)}
        assert {key: row.id for key, row in current.items()} == {key: row.id for key, row in original.items()}
        assert all(row.last_synced_at == clock[0] and not row.stale for row in current.values())
        live = session.get(ExternalFixture, current["mock-live"].id)
        values = {
            "external_id": live.external_id, "status": live.status, "scheduled_at": live.scheduled_at,
            "last_synced_at": live.last_synced_at, "details": live.details,
        }
        session.add(ExternalFixture(provider=provider.name, **values))
        with pytest.raises(IntegrityError):
            session.flush()
        session.rollback()
        session.add(ExternalFixture(provider="other-provider", **values))
        session.flush()
        session.rollback()


@pytest.mark.postgres
def test_db_filters_windows_and_tracks_long_running_results(sync_world):
    sync, provider, clock, factory, _ = sync_world
    live, upcoming, recent = provider.fixtures
    provider.fixtures = (
        live.model_copy(update={"scheduled_at": NOW - timedelta(days=5)}),
        upcoming.model_copy(update={"scheduled_at": NOW + timedelta(hours=48)}),
        recent.model_copy(update={"completed_at": NOW - timedelta(hours=48)}),
        recent.model_copy(update={"external_id": "older", "completed_at": NOW - timedelta(hours=48, seconds=1)}),
        upcoming.model_copy(update={"external_id": "later", "scheduled_at": NOW + timedelta(hours=48, seconds=1)}),
    )
    assert sync.run_once() == "ok"
    with factory() as session:
        assert [row.external_id for row in sync.list_fixtures(session, "all", 10, 0)] == [
            "mock-live", "mock-scheduled", "mock-completed",
        ]
    clock[0] += timedelta(minutes=1)
    provider.fixtures = (
        provider.fixtures[0].model_copy(update={"status": "completed"}),
        provider.fixtures[1].model_copy(update={"scheduled_at": NOW + timedelta(days=3)}),
    )
    assert sync.run_once() == "ok"
    with factory() as session:
        assert sync.list_fixtures(session, "upcoming", 10, 0) == []
        assert sync.list_fixtures(session, "live", 10, 0) == []
        results = sync.list_fixtures(session, "recent", 10, 0)
        assert [row.external_id for row in results] == ["mock-live"]
        assert results[0].completed_at is None


@pytest.mark.postgres
def test_outage_preserves_cache_and_persists_backoff_and_budget(sync_world):
    sync, provider, clock, factory, settings = sync_world
    sync.daily_budget = 2
    assert sync.run_once() == "ok"
    clock[0] += timedelta(minutes=2)
    provider.failure = ProviderError("rate_limited", retry_after=timedelta(hours=3))
    assert sync.run_once() == "degraded"
    restarted = CricketSync(factory, provider, settings, clock=lambda: clock[0])
    restarted.daily_budget = 2
    with factory() as session:
        health = restarted.health(session)
        assert health.status == "degraded" and health.stale and health.error == "rate_limited"
        assert health.last_successful_sync_at == NOW and health.next_sync_at == clock[0] + timedelta(hours=3)
        cached = restarted.list_fixtures(session, "live", 10, 0)[0]
        assert cached.stale and cached.last_synced_at == NOW and cached.scores[0].runs == 120
    assert restarted.run_once() == "not_due"
    clock[0] += timedelta(hours=3)
    provider.failure = None
    assert restarted.run_once() == "degraded"
    with factory() as session:
        health = restarted.health(session)
        assert health.error == "budget_exhausted" and health.next_sync_at == NOW + timedelta(days=1)
    clock[0] = NOW + timedelta(days=1)
    assert restarted.run_once() == "ok"


@pytest.mark.postgres
def test_concurrent_sync_workers_cannot_overlap(sync_world):
    sync, provider, clock, factory, settings = sync_world
    provider.entered, provider.release = Event(), Event()
    result = []
    thread = Thread(target=lambda: result.append(sync.run_once()))
    thread.start()
    try:
        assert provider.entered.wait(5)
        competing = CricketSync(factory, provider, settings, clock=lambda: clock[0])
        assert competing.run_once() == "busy"
    finally:
        provider.release.set()
        thread.join(5)
    assert result == ["ok"]
    with factory() as session:
        state = session.get(ExternalSyncState, provider.name)
        assert len(state.request_times) == 1


@pytest.mark.postgres
def test_only_registered_provider_cache_is_readable_and_cannot_be_scored(db_client, sync_world, monkeypatch):
    sync, provider, _, factory, _ = sync_world
    assert sync.run_once() == "ok"
    app = db_client.app
    monkeypatch.setitem(app.state._state, "cricket_sync", sync)
    base = "/api/external-cricket"
    assert db_client.get(f"{base}/matches").json() == []
    monkeypatch.setattr(CricketDataProvider, "name", provider.name)  # Register this isolated provider in this test only.
    fixture, = db_client.get(f"{base}/matches?window=live").json()
    assert fixture["source"] == "external" and fixture["provider"] == provider.name
    assert db_client.get(f"{base}/matches/{fixture['id']}").json() == fixture
    assert len(db_client.get(f"{base}/matches", params={"q": "mock harbour", "format": "t20", "window": "live"}).json()) == 1
    assert db_client.get(f"{base}/matches", params={"q": "%", "window": "live"}).json() == []
    assert db_client.get(f"{base}/matches", params={"format": "ODI", "window": "live"}).json() == []
    assert KEY not in db_client.get(f"{base}/status").text
    assert KEY not in json.dumps(fixture)
    with factory() as session:
        before = session.scalar(select(func.count()).select_from(ExternalFixture).where(
            ExternalFixture.provider == provider.name))
    monkeypatch.setitem(app.dependency_overrides, require_admin, lambda: None)
    match_id = fixture["id"]
    admin = f"/api/admin/matches/{match_id}"
    assert db_client.post(f"{admin}/start", json={"toss_winner_id": str(uuid4()), "toss_decision": "bat"}).status_code == 404
    assert db_client.post(f"{admin}/deliveries", json={"submission_id": str(uuid4())}).status_code == 404
    assert db_client.post(f"{admin}/innings").status_code == 404
    assert db_client.post(f"{admin}/simulator", json={"action": "start"}).status_code == 404
    with pytest.raises(CricketError) as caught:
        app.state.simulator.advance(UUID(match_id), Random(1))
    assert caught.value.code == "match_not_found"
    assert db_client.get(f"/api/matches/{match_id}").status_code == 404
    with db_client.websocket_connect(f"/ws/matches/{match_id}") as socket:
        assert socket.receive_json()["code"] == "match_not_found"
    assert db_client.get(f"{base}/matches/{match_id}").json() == fixture
    with factory() as session:
        assert session.scalar(select(func.count()).select_from(ExternalFixture).where(
            ExternalFixture.provider == provider.name)) == before



@pytest.mark.postgres
def test_enabled_lifespan_runs_worker_and_serves_cached_results(sync_world, monkeypatch):
    _, provider, _, _, settings = sync_world
    finished = Event()
    run_once = CricketSync.run_once

    def signal_run(sync):
        try:
            return run_once(sync)
        finally:
            finished.set()

    monkeypatch.setattr(main, "configured_provider", lambda _: provider)
    monkeypatch.setattr(CricketDataProvider, "name", provider.name)
    monkeypatch.setattr(CricketSync, "run_once", signal_run)
    with TestClient(create_app(settings)) as client:
        assert finished.wait(5)
        health = client.get("/api/external-cricket/status").json()
        assert health["status"] == "ok"
        response = client.get("/api/external-cricket/matches?window=live")
        assert response.status_code == 200 and len(response.json()) == 1
        assert KEY not in response.text
        task = client.app.state.cricket_sync.task
    assert task.done()
