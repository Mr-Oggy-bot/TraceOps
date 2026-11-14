"""Bounded ASGI ingress and one safe response/log finalization path."""
from __future__ import annotations
import asyncio
import json
import logging
import os
import time
from uuid import uuid4
from sqlalchemy.exc import SQLAlchemyError, TimeoutError as PoolTimeout
from starlette.responses import JSONResponse

log = logging.getLogger("traceops")


def database_error(exc: SQLAlchemyError) -> tuple[int, str]:
    state = getattr(getattr(exc, "orig", None), "sqlstate", None)
    if state and state.startswith(("22", "23")):
        return 422, "database_input_rejected"
    if state == "57014":
        return 504, "database_deadline_exceeded"
    if isinstance(exc, PoolTimeout):
        return 503, "database_capacity_exhausted"
    if getattr(exc, "connection_invalidated", False) or state is None or state.startswith(("08", "28", "53", "57")):
        return 503, "database_unavailable"
    return 500, "database_operation_failed"


class SecurityBoundary:
    def __init__(self, app):
        self.app = app
        self.active = 0
        self.maximum = int(os.getenv("HTTP_MAX_ACTIVE", "16"))
        self.body_timeout = float(os.getenv("HTTP_BODY_SECONDS", "5"))
        if not 1 <= self.maximum <= 32 or not 0.2 <= self.body_timeout <= 10:
            raise ValueError("invalid_ingress_limits")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        correlation, started = str(uuid4()), time.monotonic()
        status, response_started = 500, False

        async def finalized(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started, status = True, message["status"]
                headers = list(message.get("headers", []))
                headers.extend([(b"x-correlation-id", correlation.encode()), (b"cache-control", b"no-store"),
                                (b"x-content-type-options", b"nosniff")])
                message = dict(message, headers=headers)
            await send(message)

        async def deny(code: str, result: int):
            await JSONResponse({"error": code}, result)(scope, receive, finalized)

        owned = False
        try:
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
            host = headers.get("host", "").split(":")[0]
            if host not in {"localhost", "127.0.0.1", "api", "testserver"} or headers.get("origin") not in {None, "http://localhost:8000", "http://127.0.0.1:8000"}:
                return await deny("origin_or_host_denied", 403)
            if self.active >= self.maximum:
                return await deny("http_capacity_exhausted", 503)
            # Single event-loop process; no await between check and increment.
            self.active += 1
            owned = True
            if scope["method"] in {"POST", "PUT", "PATCH"}:
                chunks = bytearray()
                try:
                    async with asyncio.timeout(self.body_timeout):
                        while True:
                            message = await receive()
                            if message["type"] == "http.disconnect":
                                return await deny("request_disconnected", 400)
                            chunk = message.get("body", b"")
                            if len(chunks) + len(chunk) > 6 * 1024 * 1024:
                                return await deny("request_too_large", 413)
                            chunks.extend(chunk)
                            if not message.get("more_body", False):
                                break
                except TimeoutError:
                    return await deny("request_body_timeout", 408)
                consumed = False
                async def replay():
                    nonlocal consumed
                    if not consumed:
                        consumed = True
                        return {"type": "http.request", "body": bytes(chunks), "more_body": False}
                    return await receive()
                await self.app(scope, replay, finalized)
            else:
                await self.app(scope, receive, finalized)
        except SQLAlchemyError as exc:
            if response_started:
                raise
            result, code = database_error(exc)
            await deny(code, result)
        finally:
            if owned:
                self.active -= 1
            log.info(json.dumps({"event": "http_request", "correlation_id": correlation,
                                "status": status, "elapsed_ms": round((time.monotonic()-started)*1000)}))
