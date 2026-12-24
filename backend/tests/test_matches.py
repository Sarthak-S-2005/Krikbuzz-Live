from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from datetime import UTC, datetime
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import UUID, uuid4

import anyio
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import delete, event, func, inspect, select, text
from sqlalchemy.exc import IntegrityError
from starlette.websockets import WebSocketDisconnect

from app.api import matches as match_api
from app.core.errors import ApiError
from app.core.security import issue_access_token
from app.demo import DEMO_ID, seed
from app.main import create_app
from app.models.cricket import Match, MatchEvent, Team
from app.models.user import Role, User
from app.schemas.auth import SignupInput
from app.schemas.cricket import DeliveryInput, InningsScore
from app.services import live, matches
from app.services.accounts import create_account
from app.services.scoring import new_score, score_delivery

pytestmark = pytest.mark.postgres


class World:
    def __init__(self, client):
        self.client = client
        self.factory = client.app.state.session_factory
        self.team_ids = []
        self.match_ids = []
        self.user_ids = []
        with self.factory() as session:
            for role in [Role.ADMIN, Role.FAN]:
                user = create_account(session, SignupInput(
                    name="Batch Two Test", email=f"batch2-{token_hex(8)}@example.com", password=token_urlsafe(18),
                ), role)
                self.user_ids.append(user.id)
                token = issue_access_token(user.id, client.app.state.settings)
                setattr(self, role.value, {"Authorization": f"Bearer {token}"})

    def post(self, path, data=None):
        return self.client.post(f"/api/admin{path}", json=data, headers=self.admin)

    def setup(self, *, overs=1, start=True, size=4):
        teams = []
        for name in ["Test Home", "Test Away"]:
            response = self.post("/teams", dict(name=name, code=token_hex(3).upper(),
                                               players=[f"{name} {i + 1}" for i in range(size)]))
            assert response.status_code == 201, response.text
            team = response.json()
            self.team_ids.append(UUID(team["id"]))
            teams.append(team)
        data = dict(home_team_id=teams[0]["id"], away_team_id=teams[1]["id"], venue="Batch Two Ground",
                    format="Custom", overs_limit=overs, scheduled_at=datetime.now(UTC).isoformat(), simulated=True)
        response = self.post("/matches", data)
        assert response.status_code == 201, response.text
        match_id = response.json()["id"]
        self.match_ids.append(UUID(match_id))
        if start:
            response = self.post(f"/matches/{match_id}/start", dict(toss_winner_id=teams[0]["id"], toss_decision="bat"))
            assert response.status_code == 200, response.text
        return match_id, teams

    def deliver(self, match_id, **fields):
        return self.post(f"/matches/{match_id}/deliveries", {"submission_id": str(uuid4()), **fields})

    def score(self, match_id):
        response = self.client.get(f"/api/matches/{match_id}/scorecard")
        assert response.status_code == 200, response.text
        return response.json()

    def cleanup(self):
        with self.factory.begin() as session:
            assert tuple(session.execute(text("select current_database(), current_user")).one()) == (
                "krikbuzz_live_test", "krikbuzz_app",
            )
            session.execute(delete(Match).where(Match.id.in_(self.match_ids)))
            session.execute(delete(Team).where(Team.id.in_(self.team_ids)))
            session.execute(delete(User).where(User.id.in_(self.user_ids)))


@pytest.fixture
def world(db_client):
    fixtures = World(db_client)
    try:
        yield fixtures
    finally:
        fixtures.cleanup()


def test_public_api_and_admin_authorization(world):
    match_id, teams = world.setup(start=False)
    client = world.client
    detail = client.get(f"/api/matches/{match_id}").json()
    assert detail["match"]["status"] == "scheduled" and detail["recent_events"] == []
    assert any(match["id"] == match_id for match in client.get("/api/matches").json())
    for path, data in [
        ("/teams", {"name": "Valid Team", "code": "VT1", "players": ["One", "Two"]}),
        ("/matches", {"home_team_id": teams[0]["id"], "away_team_id": teams[1]["id"], "venue": "Ground",
                      "format": "T20", "overs_limit": 20, "scheduled_at": datetime.now(UTC).isoformat()}),
        (f"/matches/{match_id}/start", {"toss_winner_id": teams[0]["id"], "toss_decision": "bowl"}),
        (f"/matches/{match_id}/deliveries", {"submission_id": str(uuid4()), "bat_runs": 4}),
        (f"/matches/{match_id}/innings", {}),
        (f"/matches/{match_id}/simulator", {"action": "start"}),
    ]:
        assert client.post(f"/api/admin{path}", json=data).status_code == 401
        assert client.post(f"/api/admin{path}", json=data, headers=world.fan).status_code == 403
    assert client.get(f"/api/admin/matches/{match_id}/simulator", headers=world.fan).status_code == 403
    assert client.get("/api/matches/invalid-id").status_code == 422
    assert client.get(f"/api/matches/{uuid4()}").json()["error"]["code"] == "match_not_found"
    assert client.get(f"/api/matches/{match_id}/events?limit=999").status_code == 422
    assert client.get(f"/api/matches/{match_id}/events?since=-1").status_code == 422
    assert client.get(f"/api/matches/{match_id}/events?since=1").status_code == 422
    assert world.post(f"/matches/{match_id}/simulator", {"action": "start"}).status_code == 409
    assert world.post(f"/matches/{match_id}/start", {"toss_winner_id": str(uuid4()), "toss_decision": "bat"}).status_code == 422
    assert world.deliver(match_id).status_code == 409
    assert world.post(f"/matches/{match_id}/innings").status_code == 409
    assert world.post(f"/matches/{match_id}/start", {"toss_winner_id": teams[0]["id"], "toss_decision": "bowl"}).status_code == 200
    assert world.score(match_id)["innings"][0]["batting_team_id"] == teams[1]["id"]
    assert world.post(f"/matches/{match_id}/start", {"toss_winner_id": teams[0]["id"], "toss_decision": "bowl"}).status_code == 409
    assert world.deliver(match_id, bat_runs=-1).status_code == 422
    scored = world.deliver(match_id, bat_runs=6)
    assert scored.status_code == 200 and scored.json()["sequence"] == 2


@pytest.mark.parametrize("closing_shot,expected,margin,balls", [
    (6, "wickets", 3, 1), (2, "runs", 2, 6), (4, "tie", None, 6),
])
def test_results_and_persisted_reconstruction(world, closing_shot, expected, margin, balls):
    match_id, teams = world.setup()
    for runs in [4, 0, 0, 0, 0, 0]:
        assert world.deliver(match_id, bat_runs=runs).status_code == 200
    assert world.score(match_id)["phase"] == "innings_break"
    assert world.deliver(match_id).status_code == 409
    assert world.post(f"/matches/{match_id}/innings").status_code == 200
    chase = world.score(match_id)["innings"][-1]
    assert (chase["target"], chase["required_run_rate"]) == (5, 5.0)
    assert world.deliver(match_id, bat_runs=closing_shot).status_code == 200
    for _ in range(balls - 1):
        assert world.deliver(match_id).status_code == 200
    view = world.score(match_id)
    assert (view["status"], view["result"], view["margin"]) == ("completed", expected, margin)
    winner = teams[1]["id"] if expected == "wickets" else teams[0]["id"] if expected == "runs" else None
    assert view["winner_id"] == winner
    assert world.deliver(match_id).status_code == 409
    assert world.post(f"/matches/{match_id}/innings").status_code == 409

    event_url = f"/api/matches/{match_id}/events"
    page = world.client.get(f"{event_url}?since=0&limit=2").json()
    assert [row["sequence"] for row in page["events"]] == [1, 2]
    assert page["has_more"] and page["next_since"] == 2
    rest = world.client.get(f"{event_url}?since=2").json()
    assert [row["sequence"] for row in rest["events"]] == list(range(3, view["last_sequence"] + 1))
    old = world.client.get(f"{event_url}?before=5&limit=2").json()
    assert [row["sequence"] for row in old["events"]] == [3, 4] and old["has_more"]

    with world.factory() as session:
        match = session.get(Match, UUID(match_id))
        for innings in match.innings:
            batting = matches.lineup(match, innings.batting_team_id)
            bowling = matches.lineup(match, innings.bowling_team_id)
            score = new_score(batting, bowling)
            rows = session.scalars(select(MatchEvent).where(
                MatchEvent.match_id == match.id, MatchEvent.innings_number == innings.number,
                MatchEvent.kind == "delivery",
            ).order_by(MatchEvent.sequence)).all()
            for row in rows:
                target = match.innings[0].score["runs"] + 1 if innings.number == 2 else None
                outcome = score_delivery(score, DeliveryInput.model_validate(row.data["input"]), batting, bowling, 1, target)
                assert (outcome.striker_id, outcome.bowler_id, outcome.legal) == (row.striker_id, row.bowler_id, row.legal)
            assert score == InningsScore.model_validate(innings.score)


def test_discovery_filters_before_pagination(world):
    live_id, teams = world.setup()
    scheduled_id, _ = world.setup(start=False)
    with world.factory.begin() as session:
        session.get(Match, UUID(live_id)).venue = "Batch Five 100%_Park"
        session.get(Match, UUID(scheduled_id)).format = "ODI"
    client = world.client
    path = "/api/matches"
    assert client.get(path, params={"limit": 1, "live_first": "true"}).json()[0]["id"] == live_id
    assert client.get(path, params={"limit": 1, "status": "scheduled", "format": "ODI"}).json()[0]["id"] == scheduled_id
    assert client.get(path, params={"q": teams[1]["code"].lower(), "limit": 1}).json()[0]["id"] == live_id
    assert client.get(path, params={"q": "%_park"}).json()[0]["id"] == live_id
    assert client.get(path, params={"q": "%nomatch%"}).json() == []
    assert client.get(path, params={"status": "unknown"}).status_code == 422
    assert client.get(path, params={"q": "x" * 121}).status_code == 422


def test_favorites_are_idempotent_and_private(world):
    match_id, _ = world.setup(start=False)
    client = world.client
    listing = "/api/account/favorites"
    path = f"{listing}/{match_id}"
    for method in ("GET", "PUT", "DELETE"):
        assert client.request(method, path).status_code == 401
    assert client.put(f"{listing}/{uuid4()}", headers=world.fan).status_code == 404
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: client.put(path, headers=world.fan), range(2)))
    assert all(response.status_code == 200 and response.json() == {"saved": True} for response in responses)
    assert client.get(path, headers=world.admin).json() == {"saved": False}
    assert client.delete(path, headers=world.admin).json() == {"saved": False}
    result = client.get(listing, headers=world.fan)
    assert result.headers["cache-control"] == "no-store"
    assert [item["id"] for item in result.json()] == [match_id]
    assert client.get(listing, params={"offset": 1}, headers=world.fan).json() == []
    for _ in range(2):
        assert client.delete(path, headers=world.fan).json() == {"saved": False}
    assert client.get(listing, headers=world.fan).json() == []


def test_analytics_groups_legal_deliveries_and_extras(world):
    match_id, teams = world.setup(overs=2)
    url = f"/api/matches/{match_id}/analytics"
    empty = world.client.get(url).json()
    assert empty == {"sequence": 1, "innings": [{
        "number": 1, "batting_team_id": teams[0]["id"], "completed": False, "overs": [],
    }]}
    for fields in [
        {"extra_type": "wide", "extra_runs": 1},
        {"extra_type": "no_ball", "extra_runs": 1, "bat_runs": 4},
        {"extra_type": "bye", "extra_runs": 1},
        {}, {"bat_runs": 6}, {}, {}, {},
        {"bowler_id": teams[1]["players"][1]["id"], "bat_runs": 1},
    ]:
        assert world.deliver(match_id, **fields).status_code == 200
    payload = world.client.get(url).json()
    assert payload["sequence"] == 10
    assert payload["innings"][0]["completed"] is False
    assert payload["innings"][0]["overs"] == [
        {"over": 1, "total_runs": 13, "legal_balls": 6, "dots": 4, "fours": 1, "sixes": 1},
        {"over": 2, "total_runs": 14, "legal_balls": 1, "dots": 0, "fours": 0, "sixes": 0},
    ]


def test_concurrent_serialization_and_retry(world):
    match_id, _ = world.setup(overs=2)
    barrier = Barrier(6, timeout=5)
    identical = str(uuid4())

    def deliver(index):
        barrier.wait()
        return world.deliver(match_id, bat_runs=1, submission_id=identical if index < 2 else str(uuid4()))

    with ThreadPoolExecutor(max_workers=6) as pool:
        replies = list(pool.map(deliver, range(6)))
    assert all(reply.status_code == 200 for reply in replies)
    assert replies[0].json() == replies[1].json()
    assert sorted({reply.json()["sequence"] for reply in replies}) == [2, 3, 4, 5, 6]
    assert world.score(match_id)["innings"][0]["runs"] == 5
    assert world.deliver(match_id, bat_runs=4, submission_id=identical).json()["error"]["code"] == "submission_conflict"
    assert world.deliver(match_id, expected_sequence=5).json()["error"]["code"] == "sequence_conflict"


def test_database_constraints(world):
    match_id, _ = world.setup()
    assert world.deliver(match_id).status_code == 200
    with world.factory() as session:
        event_row = session.get(MatchEvent, (UUID(match_id), 2))
        fields = {column.key: getattr(event_row, column.key) for column in MatchEvent.__table__.columns}
    for updates, constraint in [
        ({"submission_id": uuid4()}, "match_events_pkey"),
        ({"sequence": 3}, "uq_match_events_submission"),
        ({"sequence": 3, "submission_id": uuid4(), "innings_number": 2}, "match_events_match_id_innings_number_fkey"),
        ({"sequence": 3, "submission_id": uuid4(), "bat_runs": -1}, "ck_match_events_shape"),
    ]:
        with pytest.raises(IntegrityError) as error, world.factory.begin() as session:
            session.add(MatchEvent(**{**fields, **updates}))
        assert error.value.orig.diag.constraint_name == constraint
    assert world.score(match_id)["last_sequence"] == 2


def receive(ws):
    async def bounded():
        with anyio.fail_after(4):
            return await ws._send_rx.receive()
    message = ws.portal.call(bounded)
    if message["type"] == "websocket.close":
        raise WebSocketDisconnect(message["code"])
    import json
    return json.loads(message["text"])


def connect(client, stack, match_id, since=None):
    url = f"/ws/matches/{match_id}" + (f"?since={since}" if since is not None else "")
    ws = stack.enter_context(client.websocket_connect(url))
    message = receive(ws)
    assert message["type"] == "snapshot"
    return ws, message


def test_websocket_order_reconnect_isolation_and_fanout(world):
    match_id, _ = world.setup(overs=2)
    other, _ = world.setup()
    observations = []
    with ExitStack() as stack:
        one, initial = connect(world.client, stack, match_id, 0)
        two, _ = connect(world.client, stack, match_id, 1)
        isolated, _ = connect(world.client, stack, other, 1)
        assert initial["sequence"] == 1
        replay = receive(one)
        assert replay["sequence"] == 1 and replay["replay"]
        for idx, runs in enumerate([0, 1, 2, 4, 6], 2):
            sent = monotonic()
            committed = world.deliver(match_id, bat_runs=runs)
            assert committed.status_code == 200
            for ws in [one, two]:
                update = receive(ws)
                observations.append(monotonic() - sent)
                assert (update["match_id"], update["sequence"], update["replay"]) == (match_id, idx, False)
        assert max(observations) < 1
        assert world.deliver(other, bat_runs=3).status_code == 200
        isolated_update = receive(isolated)
        assert isolated_update["match_id"] == other and isolated_update["event"]["bat_runs"] == 3
    with ExitStack() as stack:
        one, initial = connect(world.client, stack, match_id, 3)
        assert initial["sequence"] == 6
        assert [(frame["sequence"], frame["replay"]) for frame in [receive(one) for _ in range(3)]] == [
            (4, True), (5, True), (6, True),
        ]
        assert world.deliver(match_id).status_code == 200
        assert receive(one)["sequence"] == 7
    assert not world.client.app.state.match_hub.subscribers


def test_websocket_replays_multiple_pages_and_continues_live(world):
    match_id, _ = world.setup()
    with world.factory.begin() as session:
        match = matches.get_match(session, UUID(match_id), write=True)
        for _ in range(matches.EVENT_PAGE_SIZE + 2):
            matches.submit_delivery(session, match, DeliveryInput(
                submission_id=uuid4(), extra_type="wide", extra_runs=1,
            ))
    with ExitStack() as stack:
        ws, initial = connect(world.client, stack, match_id, 1)
        head = initial["sequence"]
        for sequence in range(2, head + 1):
            frame = receive(ws)
            assert frame["sequence"] == sequence and frame["replay"]
            assert ("match" in frame) == (sequence == head)
        assert world.deliver(match_id, bat_runs=4).status_code == 200
        frame = receive(ws)
        assert frame["sequence"] == head + 1 and not frame["replay"]
        assert frame["match"]["innings"][0]["runs"] == matches.EVENT_PAGE_SIZE + 6


def test_websocket_handoff_includes_commit_during_snapshot(world, monkeypatch):
    match_id, _ = world.setup()
    taken, release = Event(), Event()
    original = live.initial_snapshot

    def snapshot(*args):
        view = original(*args)
        taken.set()
        assert release.wait(4)
        return view

    monkeypatch.setattr(live, "initial_snapshot", snapshot)
    with world.client.websocket_connect(f"/ws/matches/{match_id}?since=0") as ws:
        try:
            assert taken.wait(4)
            assert world.deliver(match_id, bat_runs=4).status_code == 200
        finally:
            release.set()
        assert receive(ws)["sequence"] == 1
        assert [(frame["sequence"], frame["replay"]) for frame in [receive(ws), receive(ws)]] == [(1, True), (2, False)]


def test_rollback_has_no_event_revision_or_notification(world, monkeypatch):
    match_id, _ = world.setup()
    original = match_api.commit_event

    def fail(session, request, row):
        if row.bat_runs == 6:
            def abort_commit(_):
                raise ApiError(409, "test_rollback", "Forced test rollback.")
            event.listen(session, "before_commit", abort_commit, once=True)
        return original(session, request, row)

    hub = world.client.app.state.match_hub
    notified = []
    notify = hub.notify

    def record(id):
        notified.append(id)
        notify(id)

    monkeypatch.setattr(match_api, "commit_event", fail)
    monkeypatch.setattr(hub, "notify", record)
    with ExitStack() as stack:
        listener, _ = connect(world.client, stack, match_id, 1)
        assert world.deliver(match_id, bat_runs=6).json()["error"]["code"] == "test_rollback"
        assert notified == []
        assert world.score(match_id)["innings"][0]["runs"] == 0
        assert world.client.get(f"/api/matches/{match_id}/events?since=1").json()["events"] == []
        assert world.deliver(match_id, bat_runs=1).status_code == 200
        frame = receive(listener)
        assert (frame["sequence"], frame["event"]["bat_runs"]) == (2, 1)
        assert notified == [UUID(match_id)]


@pytest.mark.parametrize("cursor,code", [("-1", "invalid_sequence"), ("x", "invalid_sequence"), ("100", "invalid_sequence")])
def test_websocket_rejects_invalid_cursor(world, cursor, code):
    match_id, _ = world.setup(start=False)
    with world.client.websocket_connect(f"/ws/matches/{match_id}?since={cursor}") as ws:
        assert receive(ws)["code"] == code
        with pytest.raises(WebSocketDisconnect) as error:
            receive(ws)
        assert error.value.code == 4400


def test_websocket_unknown_match(world):
    with world.client.websocket_connect(f"/ws/matches/{uuid4()}") as ws:
        assert receive(ws)["code"] == "match_not_found"
        with pytest.raises(WebSocketDisconnect) as error:
            receive(ws)
        assert error.value.code == 4404


def wait_for(predicate, timeout=5):
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if predicate():
            return
        sleep(0.03)
    pytest.fail("Expected condition was not reached in time.")


def test_seeded_simulator_pause_resume_stop_and_finish(world):
    match_id, _ = world.setup()
    path = f"/matches/{match_id}/simulator"
    start = {"action": "start", "interval": 0.05, "seed": 27}
    assert world.post(path, start).json()["status"] == "running"
    assert world.post(path, start).status_code == 409
    paused = world.post(path, {"action": "pause"})
    assert paused.json()["status"] == "paused"
    sequence = world.score(match_id)["last_sequence"]
    sleep(0.13)
    assert world.score(match_id)["last_sequence"] == sequence
    assert world.post(path, {"action": "resume"}).json()["status"] == "running"
    wait_for(lambda: world.score(match_id)["last_sequence"] > sequence)
    assert world.post(path, {"action": "stop"}).json()["status"] == "stopped"
    stopped = world.score(match_id)["last_sequence"]
    sleep(0.12)
    assert world.score(match_id)["last_sequence"] == stopped
    assert world.post(path, start).json()["status"] == "running"
    wait_for(lambda: world.score(match_id)["status"] == "completed")
    wait_for(lambda: world.client.get(f"/api/admin{path}", headers=world.admin).json()["status"] == "stopped")
    events = world.client.get(f"/api/matches/{match_id}/events").json()["events"]
    assert len([event for event in events if event["kind"] == "state"]) == 2
    assert all(event["data"]["generated"] for event in events if event["kind"] == "delivery")


def test_shutdown_stops_and_restart_replays(world, db_settings):
    match_id, _ = world.setup()
    path = f"/api/admin/matches/{match_id}/simulator"
    app = create_app(db_settings)
    with TestClient(app) as client:
        assert client.post(path, headers=world.admin, json={"action": "start", "interval": 0.08}).status_code == 200
        wait_for(lambda: world.score(match_id)["last_sequence"] > 1)
    assert not app.state.simulator.entries
    head = world.score(match_id)["last_sequence"]
    with TestClient(create_app(db_settings)) as client, ExitStack() as stack:
        ws, snapshot = connect(client, stack, match_id, 0)
        assert snapshot["sequence"] == head
        assert [receive(ws)["sequence"] for _ in range(head)] == list(range(1, head + 1))
        assert client.get(path, headers=world.admin).json()["status"] == "stopped"


def test_demo_seed_is_explicit_and_repeatable(db_client):
    with db_client.app.state.session_factory() as session:
        assert session.get(Match, DEMO_ID) is None
        assert seed(session) == seed(session) == DEMO_ID
        fixture = session.get(Match, DEMO_ID)
        assert fixture.simulated and fixture.status == "scheduled"
        assert len(fixture.home.players) == len(fixture.away.players) == 6
        session.rollback()


def test_migration_downgrade_upgrade_in_rolled_back_transaction(db_client):
    from pathlib import Path

    engine = db_client.app.state.session_factory.kw["bind"]
    with engine.connect() as connection:
        assert tuple(connection.execute(text("select current_database(), current_user")).one()) == (
            "krikbuzz_live_test", "krikbuzz_app",
        )
        users = connection.scalar(select(func.count()).select_from(User))
        cricket_tables = {"match_events", "innings", "players", "teams", "matches"}
        engagement_tables = {"predictions", "chat_messages", "chat_moderation"}
        config = Config(Path(__file__).resolve().parents[1] / "alembic.ini")
        config.attributes["connection"] = connection
        external_tables = {"external_cricket_fixtures", "external_cricket_sync"}
        assert connection.scalar(text("select version_num from alembic_version")) == "0009"
        assert "ai_request_attempts" in inspect(connection).get_table_names()
        command.downgrade(config, "0008")
        assert "ai_request_attempts" not in inspect(connection).get_table_names()
        competition_tables = {"demo_cycles", "over_predictions"}
        assert competition_tables <= set(inspect(connection).get_table_names())
        command.downgrade(config, "0007")
        assert competition_tables.isdisjoint(inspect(connection).get_table_names())
        assert "external_cricket_details" in inspect(connection).get_table_names()
        command.downgrade(config, "0006")
        assert "external_cricket_details" not in inspect(connection).get_table_names()
        assert external_tables <= set(inspect(connection).get_table_names())
        command.downgrade(config, "0005")
        assert external_tables.isdisjoint(inspect(connection).get_table_names())
        assert "match_favorites" in inspect(connection).get_table_names()
        command.downgrade(config, "0004")
        assert "match_favorites" not in inspect(connection).get_table_names()
        assert "ai_work" in inspect(connection).get_table_names()
        command.downgrade(config, "0003")
        assert "ai_work" not in inspect(connection).get_table_names()
        assert engagement_tables <= set(inspect(connection).get_table_names())
        command.downgrade(config, "0002")
        assert set(inspect(connection).get_table_names()) == cricket_tables | {"users", "alembic_version"}
        assert connection.scalar(select(func.count()).select_from(User)) == users
        command.downgrade(config, "0001")
        assert set(inspect(connection).get_table_names()) == {"users", "alembic_version"}
        assert connection.scalar(select(func.count()).select_from(User)) == users
        command.upgrade(config, "head")
        assert connection.scalar(text("select version_num from alembic_version")) == "0009"
        assert "ai_request_attempts" in inspect(connection).get_table_names()
        assert cricket_tables | engagement_tables | external_tables | {"ai_work", "match_favorites", "external_cricket_details"} <= set(
            inspect(connection).get_table_names()
        )
        assert connection.scalar(select(func.count()).select_from(User)) == users
        command.check(config)
        connection.rollback()
