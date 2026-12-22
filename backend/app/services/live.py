import asyncio
from collections import defaultdict
from contextlib import contextmanager, suppress
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import sessionmaker
from starlette.concurrency import run_in_threadpool

from app.schemas.cricket import MAX_SEQUENCE
from app.services.matches import EVENT_PAGE_SIZE, get_match, match_view, read_events, snapshot
from app.services.scoring import CricketError

router = APIRouter()
SEND_TIMEOUT = 5
POLL_INTERVAL = 2
HEARTBEAT_INTERVAL = 12


class MatchHub:
    def __init__(self):
        self.subscribers: dict[UUID, set[asyncio.Event]] = defaultdict(set)

    @contextmanager
    def subscribe(self, match_id: UUID):
        wake = asyncio.Event()
        self.subscribers[match_id].add(wake)
        try:
            yield wake
        finally:
            listeners = self.subscribers[match_id]
            listeners.remove(wake)
            if not listeners:
                del self.subscribers[match_id]

    def notify(self, match_id: UUID) -> None:
        for wake in self.subscribers.get(match_id, ()):
            wake.set()


def initial_snapshot(factory: sessionmaker, match_id: UUID):
    with factory() as session:
        return snapshot(session, get_match(session, match_id))


def read_update(factory: sessionmaker, match_id: UUID, cursor: int):
    with factory() as session:
        match = get_match(session, match_id)
        page = read_events(session, match_id, cursor, EVENT_PAGE_SIZE)
        # Only send a new scorecard after the subscriber catches up to its sequence.
        view = match_view(match) if page.events and not page.has_more else None
        return page, view


async def send(socket: WebSocket, message: dict) -> None:
    async with asyncio.timeout(SEND_TIMEOUT):
        await socket.send_json(message)


async def stream(socket: WebSocket, match_id: UUID, cursor: int | None):
    factory = socket.app.state.session_factory
    hub = socket.app.state.match_hub
    with hub.subscribe(match_id) as wake:
        initial = await run_in_threadpool(initial_snapshot, factory, match_id)
        head = initial.match.last_sequence
        if cursor is not None and cursor > head:
            raise CricketError("The requested sequence is ahead of the match.", code="invalid_sequence", status=422)
        await send(socket, {
            "type": "snapshot", "match_id": str(match_id), "sequence": head,
            **initial.model_dump(mode="json"),
        })
        cursor = head if cursor is None else cursor
        loop = asyncio.get_running_loop()
        last_frame = loop.time()
        while True:
            # Subscribe before taking the snapshot and clear before each read. A commit during
            # the read either appears in the query or leaves a wake-up for the next pass.
            wake.clear()
            page, view = await run_in_threadpool(read_update, factory, match_id, cursor)
            for event in page.events:
                message = {
                    "type": event.kind, "match_id": str(match_id), "sequence": event.sequence,
                    "replay": event.sequence <= head, "event": event.model_dump(mode="json"),
                }
                if view and event.sequence == view.last_sequence:
                    message["match"] = view.model_dump(mode="json")
                await send(socket, message)
                cursor = event.sequence
                last_frame = loop.time()
            if loop.time() - last_frame >= HEARTBEAT_INTERVAL:
                await send(socket, {"type": "heartbeat", "match_id": str(match_id), "sequence": cursor})
                last_frame = loop.time()
            if not page.has_more:
                # Low-frequency catch-up also covers writers outside this process.
                with suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), POLL_INTERVAL)


async def watch_disconnect(socket: WebSocket):
    if (await socket.receive())["type"] != "websocket.disconnect":
        raise CricketError("The score stream is read-only.", code="read_only", status=422)


@router.websocket("/ws/matches/{match_id}")
async def match_socket(socket: WebSocket, match_id: str):
    await socket.accept()
    try:
        try:
            parsed_id = UUID(match_id)
        except ValueError:
            raise CricketError("Enter a valid match ID.", code="invalid_match_id", status=422) from None
        since = socket.query_params.get("since")
        cursor = None
        if since is not None:
            if not since or len(since) > 16 or not since.isascii() or not since.isdecimal() or int(since) > MAX_SEQUENCE:
                raise CricketError("Use a valid nonnegative sequence.", code="invalid_sequence", status=422)
            cursor = int(since)

        tasks = [asyncio.create_task(stream(socket, parsed_id, cursor)), asyncio.create_task(watch_disconnect(socket))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            # Drain cancelled child tasks even if the ASGI server cancels the connection scope.
            with CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
    except CricketError as exc:
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await send(socket, {"type": "error", "match_id": match_id, "code": exc.code, "message": str(exc)})
            await socket.close(4404 if exc.status == 404 else 4400)
    except SQLAlchemyError:
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await send(socket, {"type": "error", "match_id": match_id, "code": "unavailable",
                                "message": "Match updates are temporarily unavailable."})
            await socket.close(1011)
    except (WebSocketDisconnect, OSError, asyncio.CancelledError):
        pass
    except TimeoutError:
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            async with asyncio.timeout(SEND_TIMEOUT):
                await socket.close(1013)
