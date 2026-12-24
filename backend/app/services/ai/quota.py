from datetime import timedelta
from typing import Literal

from sqlalchemy import delete, func, select, text

from app.models.intelligence import AIRequestAttempt

Category = Literal["commentary", "qa", "moderation"]
# One transaction lock per provider. Keep these stable across application restarts.
PROVIDER_LOCK = {"gemini": 701, "groq": 702}


def reserve_attempt(factory, config, provider: str, category: Category) -> bool:
    """Commit the reservation before the caller can open an HTTP stream."""
    limit = {
        "commentary": config.ai_commentary_daily_limit,
        "qa": config.ai_qa_daily_limit,
        "moderation": config.ai_moderation_daily_limit,
    }[category]
    minute_limit = config.ai_requests_per_minute
    if provider == "groq":
        minute_limit = min(minute_limit, 10)
    background = category == "commentary"
    if background:
        # Preserve both interactive allocations even if the total has been lowered.
        headroom = config.ai_daily_limit - config.ai_qa_daily_limit - config.ai_moderation_daily_limit
        limit = min(limit, headroom)
    if limit <= 0 or config.ai_daily_limit == 0 or (background and minute_limit == 1):
        return False

    with factory.begin() as session:
        session.execute(text("SET LOCAL lock_timeout = '1s'"))
        session.execute(text("SET LOCAL statement_timeout = '2s'"))
        session.execute(select(func.pg_advisory_xact_lock(PROVIDER_LOCK[provider])))
        # Read the DB clock and committed history only after acquiring this provider's lock.
        now = session.scalar(select(func.clock_timestamp()))
        attempt = AIRequestAttempt
        scope = attempt.provider == provider
        session.execute(delete(attempt).where(scope, attempt.reserved_at <= now - timedelta(hours=24)))
        total, used, minute, latest = session.execute(select(
            func.count(), func.count().filter(attempt.category == category),
            func.count().filter(attempt.reserved_at > now - timedelta(minutes=1)),
            func.max(attempt.reserved_at).filter(attempt.category == category),
        ).where(scope)).one()
        if total >= config.ai_daily_limit or used >= limit or minute >= minute_limit:
            return False
        if background and (minute >= minute_limit - 1 or
                           (latest and now - latest < timedelta(hours=24) / limit)):
            return False
        session.add(attempt(provider=provider, category=category, reserved_at=now))
    return True
