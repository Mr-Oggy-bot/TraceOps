"""Bounded ASGI ingress and one safe response/log finalization path."""
from __future__ import annotations
import asyncio
import json
import logging
import os
import time
from urllib.parse import urlsplit
from uuid import uuid4
from sqlalchemy.exc import SQLAlchemyError, TimeoutError as PoolTimeout
from starlette.responses import JSONResponse
from app.telemetry import span,correlation_id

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
        from app.config import validate_runtime
        validate_runtime('api')
        self.app = app
        self.active = 0
        self.maximum = int(os.getenv("HTTP_MAX_ACTIVE", "16"))
        self.body_timeout = float(os.getenv("HTTP_BODY_SECONDS", "5"))
        self.origins={None,'http://localhost:8000','http://127.0.0.1:8000'}
        for origin in os.getenv('TRACEOPS_UI_ORIGINS','http://localhost:3000,http://127.0.0.1:3000').split(','):
            parsed=urlsplit(origin)
            if parsed.scheme!='http' or parsed.hostname not in {'localhost','127.0.0.1'} or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
                raise ValueError('invalid_ui_origin')
            self.origins.add(origin)
        if not 1 <= self.maximum <= 32 or not 0.2 <= self.body_timeout <= 10:
            raise ValueError("invalid_ingress_limits")

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        correlation, started = str(uuid4()), time.monotonic()
        correlation_token=correlation_id.set(correlation)
        telemetry=span('api',operation=scope['method'])
        current=telemetry.__enter__()
        status, response_started = 500, False

        async def finalized(message):
            nonlocal status, response_started
            if message["type"] == "http.response.start":
                response_started, status = True, message["status"]
                headers = list(message.get("headers", []))
                headers.extend([(b"x-correlation-id", correlation.encode()), (b"cache-control", b"no-store"),
                                (b"x-content-type-options", b"nosniff")])
                message = dict(message, headers=headers)
            if message['type']=='http.response.body' and scope['path'].endswith('/events'):
                # A slow/disconnected consumer cannot hold an ingress slot forever.
                async with asyncio.timeout(2): await send(message)
            else:
                await send(message)

        async def deny(code: str, result: int):
            await JSONResponse({"error": code}, result)(scope, receive, finalized)

        owned = False
        try:
            headers = {k.decode("latin1").lower(): v.decode("latin1") for k, v in scope["headers"]}
            host = headers.get("host", "").split(":")[0]
            if host not in {"localhost", "127.0.0.1", "api", "testserver"} or headers.get("origin") not in self.origins:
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
            current.set_attribute('status',str(status))
            telemetry.__exit__(None,None,None)
            correlation_id.reset(correlation_token)
