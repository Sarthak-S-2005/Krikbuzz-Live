import asyncio
import json

import httpx
import pytest
from pydantic import SecretStr

from app.services.ai.moderation import assess
from app.services.ai.providers import AISettings, Intelligence, load_settings


@pytest.fixture(autouse=True)
def mock_admission(monkeypatch):
    # This suite exercises transport and response handling in isolation from the PostgreSQL ledger.
    async def admit(self, provider, category):
        return True
    monkeypatch.setattr(Intelligence, "admitted", admit)


def settings(order="gemini,groq", **overrides):
    return AISettings.model_construct(**{
        "ai_providers": order, "gemini_model": "test-model", "groq_model": "test/model",
        "gemini_api_key": SecretStr("test-gemini"), "groq_api_key": SecretStr("test-groq"),
        "ai_timeout_seconds": 0.1, **overrides,
    })


def completion(index=1, *, gemini=True):
    text = json.dumps({"index": index})
    return httpx.Response(200, json=(
        {"candidates": [{"content": {"parts": [{"text": text}]}}]} if gemini
        else {"choices": [{"message": {"content": text}}]}
    ))


def test_missing_and_invalid_configuration_never_call_provider(monkeypatch):
    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: pytest.fail("Network called"))) as client:
            for config, valid in (
                (settings(gemini_api_key=SecretStr(""), groq_model=""), True),
                (settings("invalid"), True),
                (settings("gemini", gemini_model="../test"), True),
                (AISettings.model_construct(), False),
            ):
                service = Intelligence(config, client, valid=valid)
                assert service.status()["mode"] == "unconfigured"
                assert await service.select("Pick", ["one", "two"], {}) == ("one", "local")
    monkeypatch.setitem(AISettings.model_config, "env_file", None)
    monkeypatch.setenv("AI_CONCURRENCY", "invalid")
    assert load_settings()[1] is False
    asyncio.run(execute())


def test_headers_rate_limit_failover_and_status():
    seen = []

    def remote(request):
        data = json.loads(request.content)
        seen.append(request.url.host)
        assert not request.url.query
        if request.url.host == "generativelanguage.googleapis.com":
            assert request.headers["x-goog-api-key"] == "test-gemini"
            assert data["generationConfig"]["responseMimeType"] == "application/json"
            return httpx.Response(429, headers={"Retry-After": "60"})
        assert request.headers["Authorization"] == "Bearer test-groq"
        assert request.url.path == "/openai/v1/chat/completions"
        assert data["response_format"] == {"type": "json_object"}
        return completion(gemini=False)

    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as client:
            service = Intelligence(settings(ai_requests_per_minute=1), client)
            assert service.status()["mode"] == "configured"
            assert await service.select("Pick", ["one", "two"], {}) == ("two", "groq")
            assert service.status()["providers"] == {"gemini": "rate_limited", "groq": "available"}
            assert await service.select("Pick", ["one", "two"], {}) == ("one", "local")
    asyncio.run(execute())
    assert len(seen) == 2


@pytest.mark.parametrize("failure", ["timeout", "server", "invalid", "invalid_parts", "range", "oversize"])
def test_remote_failures_fall_back_with_bounded_attempts(failure):
    calls = []

    async def remote(request):
        calls.append(request.url.path)
        if failure == "timeout":
            await asyncio.sleep(0.5)
        elif failure == "server":
            return httpx.Response(503)
        elif failure == "invalid":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": '{"index":"1"}'}]}}]})
        elif failure == "invalid_parts":
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [4]}}]})
        elif failure == "range":
            return completion(index=9)
        return httpx.Response(200, content=b"x" * 34_000)

    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as client:
            service = Intelligence(settings("gemini"), client)
            assert await service.select("Pick", ["one", "two"], {}) == ("one", "local")
            assert service.status()["mode"] == "degraded"
            assert await service.select("Pick", ["one", "two"], {}) == ("one", "local")
    asyncio.run(execute())
    assert len(calls) == (2 if failure in {"timeout", "server"} else 1)


def test_success_and_global_concurrency_and_input_limits():
    async def execute():
        entered, release = asyncio.Event(), asyncio.Event()
        calls = 0

        async def remote(request):
            nonlocal calls
            calls += 1
            entered.set()
            await release.wait()
            return completion()
        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as client:
            service = Intelligence(settings("gemini", ai_concurrency=1, ai_timeout_seconds=1), client)
            task = asyncio.create_task(service.select("Pick", ["one", "two"], {}))
            await entered.wait()
            assert await service.select("Pick", ["one", "two"], {}) == ("one", "local")
            release.set()
            assert await task == ("two", "gemini")
            assert await service.select("Pick", ["one", "two"], {"big": "x" * 8100}) == ("one", "local")
            assert calls == 1
    asyncio.run(execute())


def test_moderation_opt_in_redaction_and_strict_schema():
    calls = []

    def remote(request):
        data = json.loads(request.content)
        calls.append(json.loads(data["contents"][0]["parts"][0]["text"]))
        text = '{"labels":["harassment","ban_account"]}'
        return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": text}]}}]})

    async def execute():
        async with httpx.AsyncClient(transport=httpx.MockTransport(remote)) as client:
            config = settings("gemini", ai_external_moderation=True)
            service = Intelligence(config, client)
            body = "I will hurt you. Try fan@example.test https://example.test/contact or 123-456-7890."
            assert (await assess(service, (body, [], True), external=True))["labels"] == ["threat"]
            assert (await assess(service, ("My password is a synthetic test phrase", [], False), external=True))[
                "source"] == "local"
            assert not calls
            answer = await assess(service, (body, [], False), external=True)
            assert answer["labels"] == ["threat"] and answer["source"] == "local"
            assert (await assess(service, ("That bowling was terrible", [], False), external=False))["labels"] == []
            assert (await assess(service, ("repeat this", ["REPEAT THIS", "repeat  this"], False), external=False))["labels"] == ["disruption"]
    asyncio.run(execute())
    assert len(calls) == 1 and set(calls[0]) == {"message"}
    assert "[link]" in calls[0]["message"] and "[contact]" in calls[0]["message"]
    assert not any(private in calls[0]["message"] for private in ("fan@example", "example.test", "123-456"))
