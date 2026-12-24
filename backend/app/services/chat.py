from datetime import timedelta
from uuid import UUID

from sqlalchemy import and_, func, literal, select, union_all
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session, aliased

from app.core.errors import ApiError
from app.models.cricket import Match
from app.models.engagement import ChatMessage, ChatModeration
from app.models.user import Role, User
from app.schemas.engagement import MessageInput, ModerationInput, RestrictionInput

HISTORY_SIZE = 40
REPLAY_SIZE = 100
RATE_LIMIT = 5
RATE_WINDOW = timedelta(seconds=10)


def lock_room(session: Session, match_id: UUID, *, write: bool = False) -> None:
    # Independent of score locks. A same-room ID always commits before the next is assigned.
    key = func.hashtextextended(f"chat:{match_id}", 0)
    lock = func.pg_advisory_xact_lock if write else func.pg_advisory_xact_lock_shared
    session.execute(select(lock(key)))
    if not session.scalar(select(Match.id).where(Match.id == match_id)):
        raise ApiError(404, "match_not_found", "Match not found.")


def removal_join():
    removed = aliased(ChatModeration)
    link = and_(removed.match_id == ChatMessage.match_id, removed.message_id == ChatMessage.id,
                removed.action == "remove")
    return removed, link


def head(session: Session, match_id: UUID) -> int:
    return session.scalar(select(func.greatest(
        select(func.max(ChatMessage.id)).where(ChatMessage.match_id == match_id).scalar_subquery(),
        select(func.max(ChatModeration.id)).where(ChatModeration.match_id == match_id).scalar_subquery(),
        0,
    )))


def message_view(message: ChatMessage, name: str) -> dict:
    return {"id": str(message.id), "sender": name, "body": message.body, "created_at": message.created_at}


def history(session: Session, match_id: UUID, before: int | None, *, admin: bool = False) -> dict:
    lock_room(session, match_id)
    removed, link = removal_join()
    query = (
        select(ChatMessage, User.name, removed.id).join(User, User.id == ChatMessage.sender_id)
        .outerjoin(removed, link).where(ChatMessage.match_id == match_id)
    )
    if before is not None:
        query = query.where(ChatMessage.id < before)
    if not admin:
        query = query.where(removed.id.is_(None))
    rows = session.execute(query.order_by(ChatMessage.id.desc()).limit(HISTORY_SIZE + 1)).all()
    restrictions = {}
    if admin and rows:
        fan_ids = {message.sender_id for message, _, _ in rows[:HISTORY_SIZE]}
        latest = session.execute(
            select(ChatModeration.fan_id, ChatModeration.muted_until)
            .where(ChatModeration.match_id == match_id, ChatModeration.fan_id.in_(fan_ids))
            .ext(distinct_on(ChatModeration.fan_id)).order_by(ChatModeration.fan_id, ChatModeration.id.desc())
        )
        now = session.scalar(select(func.clock_timestamp()))
        restrictions = {fan_id: expiry for fan_id, expiry in latest if expiry and expiry > now}
    messages = []
    for message, name, removal_id in reversed(rows[:HISTORY_SIZE]):
        item = message_view(message, name)
        if admin:
            item.update(sender_id=message.sender_id, removed=removal_id is not None,
                        muted_until=restrictions.get(message.sender_id))
        messages.append(item)
    return {"messages": messages, "cursor": str(head(session, match_id)), "has_more": len(rows) > HISTORY_SIZE}


def muted_until(session: Session, match_id: UUID, fan_id: UUID):
    expiry = session.scalar(
        select(ChatModeration.muted_until).where(ChatModeration.match_id == match_id, ChatModeration.fan_id == fan_id)
        .order_by(ChatModeration.id.desc()).limit(1)
    )
    return expiry if expiry and expiry > session.scalar(select(func.clock_timestamp())) else None


def post_message(session: Session, match_id: UUID, fan_id: UUID, data: MessageInput) -> dict:
    lock_room(session, match_id, write=True)
    removed, link = removal_join()
    previous = session.execute(select(ChatMessage, removed.id).outerjoin(removed, link).where(
        ChatMessage.match_id == match_id, ChatMessage.sender_id == fan_id,
        ChatMessage.submission_id == data.submission_id,
    )).one_or_none()
    if previous:
        message, removal_id = previous
        if message.body != data.body:
            raise ApiError(409, "submission_conflict", "This submission ID was used for a different message.")
        return {"id": str(message.id), "removed": removal_id is not None}
    if muted_until(session, match_id, fan_id):
        raise ApiError(403, "chat_muted", "You are temporarily muted in this match chat.")
    cutoff = session.scalar(select(func.clock_timestamp())) - RATE_WINDOW
    recent = session.scalars(select(ChatMessage.body).where(
        ChatMessage.match_id == match_id, ChatMessage.sender_id == fan_id, ChatMessage.created_at >= cutoff,
    ).limit(RATE_LIMIT)).all()
    if len(recent) >= RATE_LIMIT:
        raise ApiError(429, "chat_rate_limited", "Wait a few seconds before sending another message.",
                       headers={"Retry-After": "10"})
    if data.body in recent:
        raise ApiError(409, "chat_repeated", "You recently sent the same message.")
    message = ChatMessage(match_id=match_id, sender_id=fan_id, submission_id=data.submission_id, body=data.body)
    session.add(message)
    session.flush()
    return {"id": str(message.id), "removed": False}


def remove_message(session: Session, match_id: UUID, message_id: int, admin: User, data: ModerationInput):
    lock_room(session, match_id, write=True)
    if session.get(ChatMessage, (match_id, message_id)) is None:
        raise ApiError(404, "chat_message_not_found", "Message not found in this match.")
    record = session.scalar(select(ChatModeration).where(
        ChatModeration.match_id == match_id, ChatModeration.message_id == message_id, ChatModeration.action == "remove",
    ))
    if record is None:
        record = ChatModeration(match_id=match_id, admin_id=admin.id, action="remove", message_id=message_id,
                                reason=data.reason)
        session.add(record)
        session.flush()
    return audit_view(record)


def restrict_fan(session: Session, match_id: UUID, fan_id: UUID, admin: User, data: RestrictionInput):
    lock_room(session, match_id, write=True)
    fan = session.get(User, fan_id)
    if fan is None or fan.role != Role.FAN:
        raise ApiError(404, "fan_not_found", "Fan not found.")
    expiry = None
    if data.action == "mute":
        expiry = session.scalar(select(func.clock_timestamp())) + timedelta(minutes=data.minutes)
    record = ChatModeration(match_id=match_id, admin_id=admin.id, action=data.action,
                            fan_id=fan_id, muted_until=expiry, reason=data.reason)
    session.add(record)
    session.flush()
    return audit_view(record)


def audit_view(record: ChatModeration) -> dict:
    return {
        "id": str(record.id), "admin_id": record.admin_id, "action": record.action, "fan_id": record.fan_id,
        "message_id": str(record.message_id) if record.message_id else None, "reason": record.reason,
        "muted_until": record.muted_until, "created_at": record.created_at,
    }


def replay(session: Session, match_id: UUID, since: int) -> list[dict]:
    # A single page includes both sources in allocation order. Deleted originals are projected as tombstones.
    message_rows = select(ChatMessage.id, literal("message").label("source")).where(
        ChatMessage.match_id == match_id, ChatMessage.id > since,
    )
    action_rows = select(ChatModeration.id, literal("action")).where(
        ChatModeration.match_id == match_id, ChatModeration.id > since,
    )
    changes = union_all(message_rows, action_rows).subquery()
    page = select(changes).order_by(changes.c.id).limit(REPLAY_SIZE).subquery()
    removed, link = removal_join()
    rows = session.execute(
        select(page.c.id, ChatMessage, User.name, removed.id, ChatModeration)
        .outerjoin(ChatMessage, and_(page.c.source == "message", ChatMessage.match_id == match_id,
                                    ChatMessage.id == page.c.id))
        .outerjoin(User, User.id == ChatMessage.sender_id)
        .outerjoin(removed, link)
        .outerjoin(ChatModeration, and_(page.c.source == "action", ChatModeration.match_id == match_id,
                                       ChatModeration.id == page.c.id))
        .order_by(page.c.id)
    )
    events = []
    for sequence, message, name, removal_id, action in rows:
        event = {"sequence": str(sequence)}
        if message and removal_id is None:
            event.update(type="message", message=message_view(message, name))
        elif message or action.action == "remove":
            event.update(type="removed", message_id=str(message.id if message else action.message_id))
        else:
            event.update(type="restriction")
        events.append(event)
    return events
