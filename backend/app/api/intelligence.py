import asyncio
from contextlib import suppress
from typing import Annotated
from uuid import UUID

from anyio import CancelScope
from fastapi import APIRouter, Depends, Path, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import CurrentUser, require_admin
from app.core.database import DbSession
from app.core.errors import ApiError
from app.models.user import User
from app.schemas.cricket import MAX_SEQUENCE
from app.schemas.intelligence import Answer, Insights, Question
from app.services.ai.assistant import ask
from app.services.ai.context import context_for
from app.services.ai.views import acknowledge, flags, insight_view
from app.services.ai.worker import consistent_read
from app.services.competition import chat_room, resolve_match
from app.services.live import HEARTBEAT_INTERVAL, POLL_INTERVAL, send

router = APIRouter()


@router.get("/api/ai/status")
def status(request: Request):
    return request.app.state.intelligence.status()


@router.get("/api/matches/{match_id}/insights")
def insights(match_id: UUID, request: Request, before: int | None = Query(None, ge=1, le=MAX_SEQUENCE)) -> Insights:
    state = request.app.state
    return insight_view(state.session_factory, match_id, before, state.intelligence.status()["mode"])


def read_context(factory, match_id):
    with consistent_read(factory) as session:
        return context_for(session, resolve_match(session, match_id))


@router.post("/api/matches/{match_id}/ask/details")
async def question_details(match_id: str, payload: Question, user: CurrentUser, session: DbSession, request: Request) -> Answer:
    user_id = user.id
    state = request.app.state
    await run_in_threadpool(session.rollback)
    with state.ask_limits.acquire(user_id):
        context = await run_in_threadpool(read_context, state.session_factory, match_id)
        return Answer.model_validate(await ask(state.intelligence, context, payload.question))


@router.post("/api/matches/{match_id}/ask")
async def question(match_id: str, payload: Question, user: CurrentUser, session: DbSession,
                   request: Request) -> dict[str, str]:
    result = await question_details(match_id, payload, user, session, request)
    return {"answer": result.answer}


@router.get("/api/admin/matches/{match_id}/chat/recommendations", dependencies=[Depends(require_admin)])
def recommendations(match_id: str, session: DbSession, before: int | None = Query(None, ge=1, le=2**63-1)):
    return flags(session, chat_room(session, match_id), before)


@router.post("/api/admin/matches/{match_id}/chat/recommendations/{work_id}/review")
def review(match_id: str, work_id: Annotated[int, Path(ge=1, le=2**63-1)], session: DbSession,
           admin: Annotated[User, Depends(require_admin)]):
    return acknowledge(session, chat_room(session, match_id), work_id, admin)


async def stream(socket: WebSocket, match_id: UUID):
    state = socket.app.state
    previous = None
    loop = asyncio.get_running_loop()
    last_frame = loop.time()
    with state.insight_hub.subscribe(match_id) as wake:
        while True:
            wake.clear()
            snapshot = await run_in_threadpool(insight_view, state.session_factory, match_id, None,
                                               state.intelligence.status()["mode"])
            if snapshot != previous:
                await send(socket, {"type": "insights", **snapshot.model_dump(mode="json")})
                previous = snapshot
                last_frame = loop.time()
            elif loop.time() - last_frame >= HEARTBEAT_INTERVAL:
                await send(socket, {"type": "heartbeat"})
                last_frame = loop.time()
            with suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), POLL_INTERVAL)


async def read_only(socket: WebSocket):
    if (await socket.receive())["type"] != "websocket.disconnect":
        raise ApiError(422, "read_only", "The insights stream is read-only.")


@router.websocket("/ws/insights/{match_id}")
async def insights_socket(socket: WebSocket, match_id: str):
    origin = socket.headers.get("origin")
    scheme = "https" if socket.url.scheme == "wss" else "http"
    host_origin = f"{scheme}://{socket.headers.get('host', '')}"
    if origin != host_origin and origin not in socket.app.state.settings.cors_origins:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        try:
            room = UUID(match_id)
        except ValueError:
            raise ApiError(422, "invalid_match_id", "Enter a valid match ID.") from None
        tasks = [asyncio.create_task(stream(socket, room)), asyncio.create_task(read_only(socket))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            with CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
    except ApiError as error:
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await send(socket, {"type": "error", "message": error.detail})
            await socket.close(4404 if error.status_code == 404 else 4400)
    except (SQLAlchemyError, TimeoutError):
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await socket.close(1013)
    except (WebSocketDisconnect, OSError, asyncio.CancelledError):
        pass
