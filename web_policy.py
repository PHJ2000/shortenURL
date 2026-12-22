"""Per-application HTTP boundaries and request-scoped database sessions."""

import sqlite3
from collections import OrderedDict, deque
from time import monotonic
from typing import Annotated
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

import data
from config import Settings
from data import Problem


def db_session(request: Request):
    with data.connect(request.app.state.settings.db) as db:
        yield db


DB = Annotated[sqlite3.Connection, Depends(db_session)]


def failure(status, message):
    return JSONResponse({"detail": message}, status_code=status, headers={"Cache-Control": "no-store"})


def install_policy(service: FastAPI, config: Settings):
    allowed = ["localhost", "127.0.0.1"] if config.local else [config.domain]
    service.add_middleware(TrustedHostMiddleware, allowed_hosts=allowed)
    origins = {config.base}
    if config.local:
        url = urlsplit(config.base)
        origins.update(
            f"{url.scheme}://{name}" + (f":{url.port}" if url.port else "") for name in allowed
        )
    attempts = OrderedDict()

    @service.middleware("http")
    async def policy(request: Request, call_next):
        if request.method not in {"GET", "HEAD"}:
            headers = request.headers
            if (
                headers.get("origin")
                and headers["origin"] not in origins
                or headers.get("sec-fetch-site") in {"cross-site", "same-site"}
            ):
                return failure(403, "올바른 관리 화면에서 다시 시도하세요.")
            length = headers.get("content-length", "0")
            if (
                "transfer-encoding" in headers
                or not length.isdecimal()
                or len(length) > 7
                or int(length) > 32768
            ):
                return failure(413, "입력이 너무 깁니다.")
            if (
                int(length)
                and headers.get("content-type", "").split(";")[0].strip() != "application/json"
            ):
                return failure(415, "JSON만 허용됩니다.")
            if request.url.path.startswith("/api/account/"):
                addr = request.client.host if request.client else "local"
                bucket = attempts.setdefault(addr, deque())
                attempts.move_to_end(addr)
                if len(attempts) > 4096:
                    attempts.popitem(last=False)
                current = monotonic()
                while bucket and bucket[0] <= current - 60:
                    bucket.popleft()
                if len(bucket) >= 20:
                    return failure(429, "시도가 너무 많습니다. 1분 뒤에 다시 시도하세요.")
                bucket.append(current)
        response = await call_next(request)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Robots-Tag": "noindex, nofollow",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self';",
            }
        )
        return response

    @service.exception_handler(Problem)
    async def problem(_, exc):
        return failure(exc.status, str(exc))

    @service.exception_handler(ValueError)
    async def invalid(_, exc):
        return failure(422, str(exc))

    @service.exception_handler(RequestValidationError)
    async def validation(_, exc):
        return failure(422, "입력 형식과 길이를 확인하세요.")

    @service.exception_handler(sqlite3.Error)
    async def storage(_, exc):
        return failure(503, "저장소를 사용할 수 없습니다. 잠시 후 다시 시도하세요.")
