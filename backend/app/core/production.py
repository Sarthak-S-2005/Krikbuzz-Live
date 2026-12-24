import asyncio
import logging
from collections import Counter
from contextlib import aclosing
from time import monotonic

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

LOGGER = logging.getLogger(__name__)
AUTH_PATHS = {"/api/auth/login", "/api/auth/signup"}
AUTH_WINDOW = 60
AUTH_PER_ADDRESS = 12
AUTH_TOTAL = 120
AUTH_CONCURRENCY = 4
BODY_BYTES = 64 * 1024
BODY_TIMEOUT = 10
SOCKETS_PER_ADDRESS = 24
SOCKETS_TOTAL = 240


class ProductionMiddleware:
    def __init__(self, app: ASGIApp, *, origins: set[str]):
        self.app = app
        self.origins = origins
        self.auth_counts: Counter[str] = Counter()
        self.auth_total = self.auth_active = 0
        self.auth_reset = 0.0
        self.socket_counts: Counter[str] = Counter()
        self.competition_counts: Counter[str] = Counter()
        self.socket_total = 0

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope.get("path", "")
        if scope["type"] == "websocket":
            await self.websocket(scope, receive, send)
        elif scope["type"] == "http" and (path == "/api" or path.startswith("/api/")):
            await self.http(scope, receive, send)
        else:
            await self.app(scope, receive, send)

    async def websocket(self, scope: Scope, receive: Receive, send: Send) -> None:
        origins = Headers(scope=scope).getlist("origin")
        address = (scope.get("client") or ("unknown", 0))[0]
        competition_stream = scope["path"] == "/ws"
        counts = self.competition_counts if competition_stream else self.socket_counts
        origin_valid = len(origins) == 1 and origins[0] in self.origins
        if (
            not (origin_valid or (competition_stream and not origins))
            or self.socket_total >= SOCKETS_TOTAL
            or counts[address] >= (64 if competition_stream else SOCKETS_PER_ADDRESS)
        ):
            await send({"type": "websocket.close", "code": 1008})
            return
        counts[address] += 1
        self.socket_total += 1
        try:
            await self.app(scope, receive, send)
        finally:
            counts[address] -= 1
            if not counts[address]:
                del counts[address]
            self.socket_total -= 1

    async def http(self, scope: Scope, receive: Receive, send: Send) -> None:
        auth = scope["method"] == "POST" and scope["path"] in AUTH_PATHS
        started = False

        async def no_store(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        async def reject(status: int, code: str, message: str, headers: dict[str, str] | None = None):
            await JSONResponse({"error": {"code": code, "message": message}}, status, headers)(
                scope, receive, no_store,
            )

        if auth:
            address = (scope.get("client") or ("unknown", 0))[0]
            now = monotonic()
            if now >= self.auth_reset:
                self.auth_counts.clear()
                self.auth_total = 0
                self.auth_reset = now + AUTH_WINDOW
            if self.auth_active >= AUTH_CONCURRENCY:
                await reject(429, "auth_rate_limited", "Try again shortly.", {"Retry-After": "1"})
                return
            if self.auth_total >= AUTH_TOTAL or self.auth_counts[address] >= AUTH_PER_ADDRESS:
                retry = str(max(1, int(self.auth_reset - now) + 1))
                await reject(429, "auth_rate_limited", "Try again shortly.", {"Retry-After": retry})
                return
            self.auth_counts[address] += 1
            self.auth_total += 1
            self.auth_active += 1

        try:
            if scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}:
                body = bytearray()
                try:
                    async with asyncio.timeout(BODY_TIMEOUT), aclosing(Request(scope, receive).stream()) as stream:
                        async for chunk in stream:
                            if len(body) + len(chunk) > BODY_BYTES:
                                await reject(413, "body_too_large", "The request body exceeds 64 KiB.")
                                return
                            body.extend(chunk)
                except TimeoutError:
                    await reject(408, "request_timeout", "The request body took too long to arrive.")
                    return

                payload = bytes(body)

                async def replay():
                    nonlocal payload
                    if payload is None:
                        return await receive()
                    message = {"type": "http.request", "body": payload, "more_body": False}
                    payload = None
                    return message

                await self.app(scope, replay, no_store)
            else:
                await self.app(scope, receive, no_store)
        except ClientDisconnect:
            return
        except Exception as error:
            LOGGER.error("API request failed (%s)", type(error).__name__)
            if started:
                raise RuntimeError("API response interrupted.") from None
            await reject(500, "internal_error", "An unexpected error occurred.")
        finally:
            if auth:
                self.auth_active -= 1
