import asyncio
from contextlib import suppress
from typing import Annotated
from uuid import UUID

from anyio import CancelScope, from_thread
from fastapi import APIRouter, Depends, Path, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from app.api.dependencies import FanUser, require_admin
from app.core.database import DbSession
from app.core.errors import ApiError
from app.models.engagement import ChatModeration
from app.models.user import User
from app.schemas.engagement import MessageInput, ModerationInput, RestrictionInput
from app.services import chat
from app.services.ai.moderation import BLOCKED_LABELS, assess
from app.services.competition import chat_room
from app.services.live import HEARTBEAT_INTERVAL, POLL_INTERVAL, send

router = APIRouter()
MAX_CURSOR = 2**63 - 1


@router.get("/api/matches/{match_id}/chat")
def chat_history(match_id: str, session: DbSession, before: int | None = Query(None, ge=1, le=MAX_CURSOR)):
    return chat.history(session, chat_room(session, match_id), before)


@router.get("/api/matches/{match_id}/chat/me")
def chat_status(match_id: str, fan: FanUser, session: DbSession):
    match_id = chat_room(session, match_id)
    chat.lock_room(session, match_id)
    return {"muted_until": chat.muted_until(session, match_id, fan.id)}


def commit_change(session: DbSession, request: Request, match_id: UUID, result: dict) -> dict:
    session.commit()
    from_thread.run_sync(request.app.state.chat_hub.notify, match_id)
    return result


@router.post("/api/matches/{match_id}/chat")
async def send_message(match_id: str, data: MessageInput, fan: FanUser, session: DbSession, request: Request):
    fan_id = fan.id
    room = await run_in_threadpool(chat_room, session, match_id)
    await run_in_threadpool(session.rollback)
    intelligence = request.app.state.intelligence
    moderation_input = (data.body, [], False)
    assessment = await assess(intelligence, moderation_input, external=False)
    if BLOCKED_LABELS.isdisjoint(assessment["labels"]) and intelligence.config.ai_external_moderation:
        assessment = await assess(intelligence, moderation_input, external=True)
    if not BLOCKED_LABELS.isdisjoint(assessment["labels"]):
        raise ApiError(422, "chat_abusive", "This message violates the match chat rules.")

    def publish():
        return commit_change(session, request, room, chat.post_message(session, room, fan_id, data))

    return await run_in_threadpool(publish)


@router.get("/api/admin/matches/{match_id}/chat", dependencies=[Depends(require_admin)])
def moderation_history(match_id: str, session: DbSession, before: int | None = Query(None, ge=1, le=MAX_CURSOR)):
    return chat.history(session, chat_room(session, match_id), before, admin=True)


@router.get("/api/admin/matches/{match_id}/chat/actions", dependencies=[Depends(require_admin)])
def moderation_actions(match_id: str, session: DbSession, before: int | None = Query(None, ge=1, le=MAX_CURSOR)):
    match_id = chat_room(session, match_id)
    chat.lock_room(session, match_id)
    query = select(ChatModeration).where(ChatModeration.match_id == match_id)
    if before is not None:
        query = query.where(ChatModeration.id < before)
    actions = session.scalars(query.order_by(ChatModeration.id.desc()).limit(chat.HISTORY_SIZE + 1)).all()
    return {"items": [chat.audit_view(action) for action in actions[:chat.HISTORY_SIZE]],
            "has_more": len(actions) > chat.HISTORY_SIZE}


@router.post("/api/admin/matches/{match_id}/chat/messages/{message_id}/remove")
def remove_message(
    match_id: str, data: ModerationInput, session: DbSession, request: Request,
    message_id: Annotated[int, Path(ge=1, le=MAX_CURSOR)], admin: Annotated[User, Depends(require_admin)],
):
    match_id = chat_room(session, match_id)
    return commit_change(session, request, match_id, chat.remove_message(session, match_id, message_id, admin, data))


@router.post("/api/admin/matches/{match_id}/chat/fans/{fan_id}")
def restrict_fan(
    match_id: str, fan_id: UUID, data: RestrictionInput, session: DbSession, request: Request,
    admin: Annotated[User, Depends(require_admin)],
):
    match_id = chat_room(session, match_id)
    return commit_change(session, request, match_id, chat.restrict_fan(session, match_id, fan_id, admin, data))


def resolve_room(factory, match_id):
    with factory() as session:
        return chat_room(session, match_id)


def initial_head(factory, match_id):
    with factory() as session:
        chat.lock_room(session, match_id)
        return chat.head(session, match_id)


def read_replay(factory, match_id, cursor):
    with factory() as session:
        return chat.replay(session, match_id, cursor)


async def stream(socket: WebSocket, match_id: UUID, since: int | None):
    factory = socket.app.state.session_factory
    with socket.app.state.chat_hub.subscribe(match_id) as wake:
        head = await run_in_threadpool(initial_head, factory, match_id)
        if since is not None and since > head:
            raise ApiError(422, "invalid_cursor", "The chat cursor is ahead of this room.")
        cursor = head if since is None else since
        await send(socket, {"type": "ready", "sequence": str(cursor)})
        loop = asyncio.get_running_loop()
        last_frame = loop.time()
        while True:
            wake.clear()
            events = await run_in_threadpool(read_replay, factory, match_id, cursor)
            for event in events:
                await send(socket, jsonable_encoder(event))
                cursor = int(event["sequence"])
                last_frame = loop.time()
            if loop.time() - last_frame >= HEARTBEAT_INTERVAL:
                await send(socket, {"type": "heartbeat"})
                last_frame = loop.time()
            if len(events) < chat.REPLAY_SIZE:
                with suppress(TimeoutError):
                    await asyncio.wait_for(wake.wait(), POLL_INTERVAL)


async def read_client(socket: WebSocket):
    if (await socket.receive())["type"] != "websocket.disconnect":
        raise ApiError(422, "read_only", "Send chat messages using the authenticated HTTP endpoint.")


@router.websocket("/ws/chat/{match_id}")
async def chat_socket(socket: WebSocket, match_id: str):
    origin = socket.headers.get("origin")
    scheme = "https" if socket.url.scheme == "wss" else "http"
    same_origin = f"{scheme}://{socket.headers.get('host', '')}"
    if origin != same_origin and origin not in socket.app.state.settings.cors_origins:
        await socket.close(code=1008)
        return
    await socket.accept()
    try:
        room = await run_in_threadpool(resolve_room, socket.app.state.session_factory, match_id)
        value = socket.query_params.get("since")
        if value is not None and (
            len(value) > 19 or not value.isascii() or not value.isdecimal() or int(value) > MAX_CURSOR
        ):
            raise ApiError(422, "invalid_cursor", "Use a valid nonnegative chat cursor.")
        tasks = [asyncio.create_task(stream(socket, room, int(value) if value is not None else None)),
                 asyncio.create_task(read_client(socket))]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            with CancelScope(shield=True):
                await asyncio.gather(*tasks, return_exceptions=True)
    except ApiError as exc:
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await send(socket, {"type": "error", "code": exc.code, "message": exc.detail})
            await socket.close(4404 if exc.status_code == 404 else 4400)
    except (SQLAlchemyError, TimeoutError):
        with suppress(WebSocketDisconnect, OSError, TimeoutError):
            await socket.close(1013)
    except (WebSocketDisconnect, OSError, asyncio.CancelledError):
        pass
