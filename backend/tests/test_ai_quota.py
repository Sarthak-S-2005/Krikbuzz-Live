import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

import httpx
import pytest
from sqlalchemy import delete, func, select, text

from app.models.intelligence import AIRequestAttempt
from app.services.ai.assistant import ask
from app.services.ai.moderation import assess
from app.services.ai.providers import Intelligence
from app.services.ai.quota import reserve_attempt
from test_ai_providers import completion, settings

pytestmark = pytest.mark.postgres


@pytest.fixture
def ledger(db_client):
    factory = db_client.app.state.session_factory
    with factory.begin() as session:
        assert tuple(session.execute(text("select current_database(), current_user")).one()) == (
            "krikbuzz_live_test", "krikbuzz_app",
        )
        assert not session.scalar(select(AIRequestAttempt.id).limit(1))
    try:
        yield factory
    finally:
        with factory.begin() as session:
            session.execute(delete(AIRequestAttempt))


def test_concurrent_reservations_respect_shared_total(ledger):
    config = settings(ai_daily_limit=3, ai_qa_daily_limit=5)
    barrier = Barrier(8)

    def attempt(_):
        barrier.wait()
        return reserve_attempt(ledger, config, "groq", "qa")

    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(attempt, range(8))) == 3
    assert not reserve_attempt(ledger, config, "groq", "moderation")
    assert reserve_attempt(ledger, config, "gemini", "moderation")
    with ledger() as session:
        assert session.scalar(select(func.count()).select_from(AIRequestAttempt)) == 4
        assert set(AIRequestAttempt.__table__.columns.keys()) == {"id", "provider", "category", "reserved_at"}


def test_pacing_and_independent_rolling_windows(ledger):
    config = settings(ai_requests_per_minute=2, ai_qa_daily_limit=1, ai_moderation_daily_limit=1)
    assert reserve_attempt(ledger, config, "groq", "commentary")
    assert not reserve_attempt(ledger, config, "groq", "commentary")
    assert reserve_attempt(ledger, config, "groq", "qa")
    assert not reserve_attempt(ledger, config, "groq", "moderation")
    with ledger.begin() as session:
        session.execute(text("UPDATE ai_request_attempts SET reserved_at = clock_timestamp() - interval '61 seconds'"))
    assert not reserve_attempt(ledger, config, "groq", "qa")
    assert not reserve_attempt(ledger, config, "groq", "commentary")
    assert reserve_attempt(ledger, config, "groq", "moderation")
    assert not reserve_attempt(ledger, config, "groq", "moderation")
    with ledger.begin() as session:
        session.execute(text("UPDATE ai_request_attempts SET reserved_at = clock_timestamp() - interval '49 minutes'"))
    assert reserve_attempt(ledger, config, "groq", "commentary")
    with ledger.begin() as session:
        session.execute(text("UPDATE ai_request_attempts SET reserved_at = clock_timestamp() - interval '24 hours'"))
    assert reserve_attempt(ledger, config, "groq", "qa")
    with ledger() as session:
        assert session.scalar(select(func.count()).select_from(AIRequestAttempt)) == 1


def test_commentary_reserves_the_last_minute_slot_for_interactive_use(ledger):
    config = settings(ai_requests_per_minute=2)
    assert reserve_attempt(ledger, config, "gemini", "qa")
    assert not reserve_attempt(ledger, config, "gemini", "commentary")
    assert reserve_attempt(ledger, config, "gemini", "moderation")
    assert not reserve_attempt(ledger, settings(ai_commentary_daily_limit=0), "groq", "commentary")


def test_failed_retry_is_charged_and_new_client_cannot_call_after_restart(ledger):
    calls = []
    config = settings("groq", ai_qa_daily_limit=2, ai_timeout_seconds=1)

    def failure(request):
        # A separate connection must see the reservation and be able to take the lock during HTTP.
        with ledger.begin() as session:
            assert session.scalar(select(func.pg_try_advisory_xact_lock(702)))
            calls.append(session.scalar(select(func.count()).select_from(AIRequestAttempt)))
        return httpx.Response(503)

    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(failure)) as client:
            for _ in range(2):
                fresh = Intelligence(config, client, factory=ledger)
                assert await fresh.select("Choose", ["first", "second"], {}) == ("first", "local")
    asyncio.run(execute())
    assert calls == [1, 2]


def test_per_minute_persists_and_successful_selection_has_real_adapter_source(ledger):
    async def execute():
        calls = []

        def remote(request):
            calls.append(request.url.host)
            return completion(gemini=False)

        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as client:
            config = settings("groq", ai_requests_per_minute=1)
            first = Intelligence(config, client, factory=ledger)
            assert await first.select("Choose", ["first", "second"], {}) == ("second", "groq")
            second = Intelligence(config, client, factory=ledger)
            assert await second.select("Choose", ["first", "second"], {}) == ("first", "local")
        assert len(calls) == 1
    asyncio.run(execute())


@pytest.mark.parametrize("problem", ["exhausted", "offline"])
def test_denied_attempts_preserve_chat_qa_and_narration(ledger, problem):
    def offline():
        raise RuntimeError("Simulated storage outage")

    async def execute():
        config = settings("groq", ai_external_moderation=True, ai_daily_limit=0 if problem == "exhausted" else 80)
        transport = httpx.MockTransport(lambda _: pytest.fail("Transport must stay idle"))
        async with httpx.AsyncClient(transport=transport) as client:
            service = Intelligence(config, client, factory=ledger if problem == "exhausted" else offline)
            assert await service.select("Narrate", ["recorded", "alternative"], {}, category="commentary") == (
                "recorded", "local",
            )
            context = {"sequence": 1, "simulated": True, "teams": ["A", "B"], "innings": []}
            known = await ask(service, context, "What is the current score?")
            assert known["source"] == "local" and "scheduled" in known["answer"]
            unknown = await ask(service, context, "Tell me an unsupported statistic")
            assert unknown["source"] == "local" and unknown["topic"] == "unavailable"
            outcome = await assess(service, ("I will hurt you.", [], False), external=True)
            assert outcome["source"] == "local" and outcome["labels"] == ["threat"]
    asyncio.run(execute())


def test_default_eighty_attempt_window_keeps_interactive_capacity(ledger):
    config = settings("groq")
    with ledger.begin() as session:
        now = session.scalar(select(func.clock_timestamp()))
        for category, count in [("commentary", 29), ("qa", 29), ("moderation", 19)]:
            session.add_all(AIRequestAttempt(
                provider="groq", category=category, reserved_at=now - timedelta(minutes=49 + index),
            ) for index in range(count))
    for category in ("commentary", "qa", "moderation"):
        assert reserve_attempt(ledger, config, "groq", category)
        assert not reserve_attempt(ledger, config, "groq", category)
    with ledger() as session:
        assert session.scalar(select(func.count()).select_from(AIRequestAttempt)) == 80


def test_provider_failover_preserves_interactive_slot_and_truthful_sources(ledger):
    # The configured rate is higher than Groq's observed ten-per-minute ceiling.
    config = settings("groq,gemini", ai_requests_per_minute=12)
    with ledger.begin() as session:
        session.add_all(
            AIRequestAttempt(provider="groq", category="qa", reserved_at=func.clock_timestamp())
            for _ in range(9)
        )
    # The last slot is for an interactive request. Gemini's independent window is still open.
    assert not reserve_attempt(ledger, config, "groq", "commentary")
    calls = []

    def remote(request):
        calls.append(request.url.host)
        if request.url.host == "api.groq.com":
            return httpx.Response(429)
        return completion()

    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as client:
            service = Intelligence(config, client, factory=ledger)
            assert await service.select("Choose", ["first", "second"], {}) == ("second", "gemini")
            fresh = Intelligence(settings("groq", ai_requests_per_minute=12), client, factory=ledger)
            assert await fresh.select("Choose", ["first", "second"], {}) == ("first", "local")
        assert calls == ["api.groq.com", "generativelanguage.googleapis.com"]

    asyncio.run(execute())
    with ledger() as session:
        counts = session.execute(select(
            AIRequestAttempt.provider, func.count(),
        ).group_by(AIRequestAttempt.provider)).all()
        assert dict(counts) == {"groq": 10, "gemini": 1}
