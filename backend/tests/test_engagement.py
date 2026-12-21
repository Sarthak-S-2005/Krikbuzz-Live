from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from secrets import token_hex, token_urlsafe
from threading import Barrier, Event
from time import monotonic, sleep
from uuid import UUID, uuid4

import pytest
from sqlalchemy import event, func, select, text, update
from starlette.websockets import WebSocketDisconnect

from app.api import matches as match_api, predictions as prediction_api
from app.core import security
from app.core.errors import ApiError
from app.core.security import issue_access_token
from app.models.cricket import Match
from app.models.engagement import ChatMessage, ChatModeration, Prediction
from app.models.user import Role
from app.schemas.auth import SignupInput
from app.schemas.cricket import StartInput
from app.services import matches
from app.services.accounts import create_account
from app.services.predictions import settle_predictions
from test_matches import World, receive

pytestmark = pytest.mark.postgres
ORIGIN = {"origin": "http://testserver"}


@pytest.fixture
def room(db_client):
    world = World(db_client)
    try:
        with world.factory() as session:
            fan = create_account(session, SignupInput(
                name="Second Fan", email=f"batch3-{token_hex(8)}@example.com", password=token_urlsafe(18),
            ), Role.FAN)
            world.user_ids.append(fan.id)
            world.second = {"Authorization": f"Bearer {issue_access_token(fan.id, db_client.app.state.settings)}"}
        match_id, teams = world.setup(start=False, size=2)
        with world.factory.begin() as session:
            session.execute(update(Match).where(Match.id == UUID(match_id)).values(
                scheduled_at=datetime.now(UTC) + timedelta(hours=2),
            ))
        yield world, match_id, teams
    finally:
        world.cleanup()
        with world.factory() as session:
            for model in (Prediction, ChatMessage, ChatModeration):
                assert session.scalar(select(func.count()).select_from(model).where(
                    model.match_id.in_(world.match_ids),
                )) == 0


def prediction(world, match_id, team, auth=None):
    return world.client.post(f"/api/matches/{match_id}/prediction", json={"team_id": team}, headers=auth)


def start(world, match_id, teams):
    return world.post(f"/matches/{match_id}/start", {"toss_winner_id": teams[0]["id"], "toss_decision": "bat"})


def test_prediction_access_selection_changes_and_scheduled_deadline(room):
    world, match_id, teams = room
    url = f"/api/matches/{match_id}/prediction"
    assert world.client.get(url).status_code == 401
    assert prediction(world, match_id, teams[0]["id"]).status_code == 401
    assert prediction(world, match_id, teams[0]["id"], world.admin).status_code == 403
    assert prediction(world, match_id, str(uuid4()), world.fan).status_code == 422
    assert world.client.get(url, headers=world.fan).json()["prediction"] is None
    upcoming = world.client.get("/api/predictions/upcoming").json()["items"]
    assert match_id in [item["id"] for item in upcoming]

    saved = prediction(world, match_id, teams[0]["id"], world.fan).json()["prediction"]
    assert saved["status"] == "pending"
    repeated = prediction(world, match_id, teams[0]["id"], world.fan).json()["prediction"]
    assert saved == repeated
    changed = prediction(world, match_id, teams[1]["id"], world.fan).json()["prediction"]
    assert changed["created_at"] == saved["created_at"]
    assert changed["updated_at"] > saved["updated_at"]
    assert changed["team_id"] == teams[1]["id"]
    assert world.client.get("/api/predictions/history", headers=world.fan).json()["items"] == [changed]
    assert not world.client.get("/api/predictions/history", headers=world.second).json()["items"]

    with world.factory.begin() as session:
        session.execute(update(Match).where(Match.id == UUID(match_id)).values(
            scheduled_at=datetime.now(UTC) - timedelta(seconds=1),
        ))
    assert prediction(world, match_id, teams[0]["id"], world.fan).status_code == 409
    assert world.client.get(url, headers=world.fan).json()["prediction"]["status"] == "locked"
    assert match_id not in [item["id"] for item in world.client.get("/api/predictions/upcoming").json()["items"]]


def test_prediction_waits_for_actual_start_before_checking_lock(room, monkeypatch):
    world, match_id, teams = room
    attempted = Event()
    original = prediction_api.get_match

    def observe(*args, **kwargs):
        attempted.set()
        return original(*args, **kwargs)

    monkeypatch.setattr(prediction_api, "get_match", observe)
    with ThreadPoolExecutor(2) as pool:
        with world.factory.begin() as session:
            row = matches.get_match(session, UUID(match_id), write=True)
            matches.start_match(session, row, StartInput(toss_winner_id=teams[0]["id"], toss_decision="bat"))
            submit = pool.submit(prediction, world, match_id, teams[0]["id"], world.fan)
            assert attempted.wait(3)
            assert not submit.done()
        assert submit.result(timeout=5).status_code == 409
    result = world.client.get(f"/api/matches/{match_id}/prediction", headers=world.fan).json()
    assert not result["open"] and result["prediction"] is None
    assert datetime.fromisoformat(result["deadline"]) < datetime.now(UTC)


def test_concurrent_predictions_keep_one_row(room):
    world, match_id, teams = room
    ready = Barrier(2)

    def pick(team):
        ready.wait(timeout=5)
        return prediction(world, match_id, team["id"], world.fan)

    with ThreadPoolExecutor(2) as pool:
        assert [response.status_code for response in pool.map(pick, teams)] == [200, 200]
    with world.factory() as session:
        assert session.scalar(select(func.count()).select_from(Prediction).where(
            Prediction.match_id == UUID(match_id),
        )) == 1


@pytest.mark.parametrize("tie", [False, True])
def test_manual_settlement_atomic_idempotent_and_ranked(room, tie):
    world, match_id, teams = room
    for team, fan in zip(teams, (world.fan, world.second), strict=True):
        assert prediction(world, match_id, team["id"], fan).status_code == 200
    assert world.client.get("/api/leaderboard/me", headers=world.fan).json()["rank"] is None
    assert start(world, match_id, teams).status_code == 200
    bowler = teams[1]["players"][0]["id"]
    assert world.deliver(match_id, bowler_id=bowler, dismissal="bowled").status_code == 200
    assert world.post(f"/matches/{match_id}/innings").status_code == 200
    data = {"submission_id": str(uuid4()), "bowler_id": teams[0]["players"][0]["id"]}
    data.update({"dismissal": "bowled"} if tie else {"bat_runs": 1})
    ready = Barrier(2)

    def deliver():
        ready.wait(timeout=5)
        return world.post(f"/matches/{match_id}/deliveries", data)

    with ThreadPoolExecutor(2) as pool:
        responses = [pool.submit(deliver) for _ in range(2)]
        results = [task.result(timeout=5) for task in responses]
    assert results[0].status_code == results[1].status_code == 200
    assert results[0].json() == results[1].json()
    first, second = [
        world.client.get("/api/predictions/history", headers=fan).json()["items"][0]
        for fan in (world.fan, world.second)
    ]
    assert (first["status"], second["status"]) == (("void", "void") if tie else ("incorrect", "correct"))
    assert (first["points"], second["points"]) == (0, 0 if tie else 10)
    assert first["winner"] == (None if tie else teams[1]["name"])

    def settle_again():
        with world.factory.begin() as session:
            settle_predictions(session, matches.get_match(session, UUID(match_id), write=True))

    with ThreadPoolExecutor(2) as pool:
        tasks = [pool.submit(settle_again) for _ in range(2)]
        for task in tasks:
            task.result(timeout=5)
    assert world.client.get("/api/predictions/history", headers=world.second).json()["items"] == [second]
    board = world.client.get("/api/leaderboard").json()["items"]
    mine = [world.client.get("/api/leaderboard/me", headers=fan).json() for fan in (world.fan, world.second)]
    if tie:
        ordered_ids = sorted([world.user_ids[1], world.user_ids[2]])
        assert (mine[0]["rank"] < mine[1]["rank"]) == (ordered_ids[0] == world.user_ids[1])
        assert both_void(mine)
    else:
        assert mine[1]["rank"] < mine[0]["rank"]
        assert mine[1]["accuracy"] == 100 and mine[0]["accuracy"] == 0
    assert all(row in board for row in mine)
    assert all(set(row) == {"rank", "name", "points", "correct", "incorrect", "settled", "accuracy"} for row in board)


def both_void(standings):
    return all(row["accuracy"] is None and row["settled"] == 1 for row in standings)


def test_final_score_and_settlement_roll_back_together(room, monkeypatch):
    world, match_id, teams = room
    assert prediction(world, match_id, teams[1]["id"], world.fan).status_code == 200
    assert start(world, match_id, teams).status_code == 200
    assert world.deliver(match_id, dismissal="bowled").status_code == 200
    assert world.post(f"/matches/{match_id}/innings").status_code == 200
    original = match_api.commit_event

    def abort_final(session, request, row):
        def fail(_):
            raise ApiError(409, "test_rollback", "Forced final score rollback.")

        event.listen(session, "before_commit", fail, once=True)
        return original(session, request, row)

    data = {"submission_id": str(uuid4()), "bowler_id": teams[0]["players"][0]["id"], "bat_runs": 1}
    with monkeypatch.context() as patch:
        patch.setattr(match_api, "commit_event", abort_final)
        assert world.post(f"/matches/{match_id}/deliveries", data).json()["error"]["code"] == "test_rollback"
    assert world.score(match_id)["status"] == "live"
    pick = world.client.get(f"/api/matches/{match_id}/prediction", headers=world.fan).json()["prediction"]
    assert pick["status"] == "locked" and pick["settled_at"] is None
    assert world.client.get("/api/leaderboard/me", headers=world.fan).json()["points"] == 0
    assert world.post(f"/matches/{match_id}/deliveries", data).status_code == 200
    assert world.client.get("/api/leaderboard/me", headers=world.fan).json()["points"] == 10


def test_simulator_completes_predictions(room):
    world, match_id, teams = room
    assert prediction(world, match_id, teams[0]["id"], world.fan).status_code == 200
    assert start(world, match_id, teams).status_code == 200
    assert world.post(f"/matches/{match_id}/simulator", {"action": "start", "interval": 0.05, "seed": 7}).status_code == 200
    stop = monotonic() + 8
    while monotonic() < stop:
        if world.score(match_id)["status"] == "completed":
            break
        sleep(0.05)
    result = world.client.get("/api/predictions/history", headers=world.fan).json()["items"][0]
    assert result["status"] in {"correct", "incorrect", "void"} and result["settled_at"]
    authoritative = world.score(match_id)["winner_id"]
    expected = "void" if not authoritative else "correct" if authoritative == teams[0]["id"] else "incorrect"
    assert result["status"] == expected


def chat_post(world, match_id, body, auth, *, submission=None, **fields):
    return world.client.post(f"/api/matches/{match_id}/chat", headers=auth, json={
        "body": body, "submission_id": str(submission or uuid4()), **fields,
    })


def test_chat_validation_retry_rate_limit_and_isolation(room, monkeypatch):
    world, match_id, _ = room
    other, _ = world.setup(start=False)
    assert chat_post(world, match_id, "Hello", None).status_code == 401
    assert chat_post(world, match_id, "Hello", {"Authorization": "Bearer invalid"}).status_code == 401
    assert chat_post(world, match_id, "Hello", world.admin).status_code == 403

    class Yesterday(datetime):
        @classmethod
        def now(cls, tz):
            return datetime.now(tz) - timedelta(days=1)

    with monkeypatch.context() as patch:
        patch.setattr(security, "datetime", Yesterday)
        expired = issue_access_token(world.user_ids[1], world.client.app.state.settings)
    assert chat_post(world, match_id, "Hello", {"Authorization": f"Bearer {expired}"}).status_code == 401
    for body in ("  \n ", "x" * 501, "foo\x00bar"):
        assert chat_post(world, match_id, body, world.fan).status_code == 422
    assert chat_post(world, match_id, "Impersonation", world.fan, sender="Other").status_code == 422
    submission = uuid4()
    first = chat_post(world, match_id, "  <img src=x>  ", world.fan, submission=submission)
    assert first.status_code == 200
    assert chat_post(world, match_id, "<img src=x>", world.fan, submission=submission).json() == first.json()
    assert chat_post(world, match_id, "Changed", world.fan, submission=submission).status_code == 409
    assert chat_post(world, match_id, "<img src=x>", world.fan).status_code == 409
    for index in range(4):
        assert chat_post(world, match_id, f"Message {index}", world.fan).status_code == 200
    limited = chat_post(world, match_id, "Sixth", world.fan)
    assert limited.status_code == 429 and limited.headers["retry-after"] == "10"
    assert chat_post(world, other, "Other match", world.fan).status_code == 200
    assert chat_post(world, match_id, "Second fan", world.second).status_code == 200
    rows = world.client.get(f"/api/matches/{match_id}/chat").json()["messages"]
    assert len(rows) == 6 and rows[0]["body"] == "<img src=x>" and rows[-1]["sender"] == "Second Fan"
    assert all(set(row) == {"id", "sender", "body", "created_at"} for row in rows)
    assert [row["body"] for row in world.client.get(f"/api/matches/{other}/chat").json()["messages"]] == ["Other match"]


def test_chat_replay_moderation_permissions_and_mute(room):
    world, match_id, _ = room
    url = f"/ws/chat/{match_id}"
    admin = f"/matches/{match_id}/chat"
    with pytest.raises(WebSocketDisconnect):
        with world.client.websocket_connect(url, headers={"origin": "https://denied.example"}):
            pytest.fail("Foreign origin was accepted")
    with world.client.websocket_connect(url + "?since=0", headers=ORIGIN) as offline:
        assert receive(offline) == {"type": "ready", "sequence": "0"}
    submission = uuid4()
    with world.client.websocket_connect(url + "?since=0", headers=ORIGIN) as first:
        assert receive(first)["type"] == "ready"
        second = chat_post(world, match_id, "Offensive fixture", world.second, submission=submission).json()
        assert receive(first)["message"]["id"] == second["id"]
        visible = chat_post(world, match_id, "Keep this", world.fan).json()
        assert receive(first)["message"]["id"] == visible["id"]

        path = f"/api/admin{admin}/messages/{second['id']}/remove"
        assert world.client.post(path, headers=world.fan, json={"reason": "Test"}).status_code == 403
        assert world.post(f"{admin}/messages/{second['id']}/remove", {"reason": "Synthetic report"}).status_code == 200
        assert receive(first)["message_id"] == second["id"]
        retry = chat_post(world, match_id, "Offensive fixture", world.second, submission=submission)
        assert retry.json() == {"id": second["id"], "removed": True}
        assert "Offensive fixture" not in retry.text

        review = world.client.get(f"/api/admin{admin}", headers=world.admin).json()["messages"]
        assert review[0]["removed"] and review[0]["body"] == "Offensive fixture"
        fan_id = review[0]["sender_id"]
        mute = world.post(f"{admin}/fans/{fan_id}", {"action": "mute", "reason": "Test mute", "minutes": 5})
        assert mute.status_code == 200
        assert set(receive(first)) == {"type", "sequence"}
        assert chat_post(world, match_id, "Blocked", world.second).status_code == 403
        assert world.client.get(f"/api/matches/{match_id}/chat/me", headers=world.second).json()["muted_until"]
        assert world.post(f"{admin}/fans/{fan_id}", {"action": "unmute", "reason": "Test unmute"}).status_code == 200
        assert receive(first)["type"] == "restriction"
        assert chat_post(world, match_id, "Back", world.second).status_code == 200
        assert receive(first)["message"]["body"] == "Back"

    with world.client.websocket_connect(url + "?since=0", headers=ORIGIN) as reconnected:
        assert receive(reconnected)["type"] == "ready"
        events = [receive(reconnected) for _ in range(6)]
        assert [event["type"] for event in events] == ["removed", "message", "removed", "restriction", "restriction", "message"]
        sequences = [int(event["sequence"]) for event in events]
        assert sequences == sorted(set(sequences))
        assert "Offensive fixture" not in str(events)
        reconnected.send_bytes(b"malformed")
        assert receive(reconnected)["code"] == "read_only"
        with pytest.raises(WebSocketDisconnect):
            receive(reconnected)
    public = world.client.get(f"/api/matches/{match_id}/chat").json()
    assert [message["body"] for message in public["messages"]] == ["Keep this", "Back"]
    audit = world.client.get(f"/api/admin{admin}/actions", headers=world.admin).json()["items"]
    assert [row["action"] for row in audit] == ["unmute", "mute", "remove"]
    assert all(UUID(row["admin_id"]) == world.user_ids[0] for row in audit)
    assert world.client.get(f"/api/admin{admin}/actions", headers=world.fan).status_code == 403
    deadline = monotonic() + 2
    while world.client.app.state.chat_hub.subscribers and monotonic() < deadline:
        sleep(0.01)
    assert not world.client.app.state.chat_hub.subscribers


def test_chat_bounded_pages_shared_cursor_and_concurrent_retry(room):
    world, match_id, _ = room
    submission = uuid4()
    match_uuid = UUID(match_id)
    with ThreadPoolExecutor(2) as pool:
        responses = [pool.submit(chat_post, world, match_id, "Same retry", world.fan, submission=submission) for _ in range(2)]
        results = [future.result(timeout=5) for future in responses]
    assert [item.status_code for item in results] == [200, 200]
    assert results[0].json() == results[1].json()
    with world.factory.begin() as session:
        assert tuple(session.execute(text("select current_database(), current_user")).one()) == (
            "krikbuzz_live_test", "krikbuzz_app",
        )
        session.add_all(ChatMessage(match_id=match_uuid, sender_id=world.user_ids[1],
                                    body=f"History {index}", submission_id=uuid4()) for index in range(105))
    path = f"/api/matches/{match_id}/chat"
    latest = world.client.get(path).json()
    assert latest["has_more"] and len(latest["messages"]) == 40
    older = world.client.get(path, params={"before": latest["messages"][0]["id"]}).json()
    assert len(older["messages"]) == 40 and older["cursor"] == latest["cursor"]
    assert int(older["messages"][-1]["id"]) < int(latest["messages"][0]["id"])
    with world.client.websocket_connect(f"/ws/chat/{match_id}?since=0", headers=ORIGIN) as socket:
        assert receive(socket)["type"] == "ready"
        events = [receive(socket) for _ in range(106)]
        assert events[0]["message"]["body"] == "Same retry"
        assert events[-1]["sequence"] == latest["cursor"]
        assert all(int(first["sequence"]) < int(second["sequence"]) for first, second in zip(events, events[1:]))
