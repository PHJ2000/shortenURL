"""liinc link desk and public redirects."""

import io
import sqlite3
from collections import OrderedDict, deque
from contextlib import asynccontextmanager
from html import escape
from time import monotonic
from typing import Annotated, Literal
from urllib.parse import urlsplit

import segno
from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import (
    AliasChoices,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)
from starlette.middleware.trustedhost import TrustedHostMiddleware

import auth
import data
import shorten
from config import SITE, Settings
from data import Problem


class Password(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(max_length=128)


class Rotate(Password):
    current: SecretStr = Field(max_length=128)


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class NewLink(Form):
    target: str = Field(min_length=1, max_length=4096, validation_alias=AliasChoices("target", "url"))
    title: str = Field("", max_length=100)
    tag: str = Field("", max_length=32)
    code: str = Field("", max_length=48)
    expires: AwareDatetime | None = None


class Update(Form):
    version: int = Field(ge=1, strict=True)
    title: str | None = Field(None, max_length=100)
    target: str | None = Field(None, min_length=1, max_length=4096)
    tag: str | None = Field(None, max_length=32)
    expires: AwareDatetime | None = None
    paused: bool | None = Field(None, strict=True)
    archived: bool | None = Field(None, strict=True)

    @model_validator(mode="after")
    def valid(self):
        changed = self.model_fields_set - {"version"}
        if not changed or any(getattr(self, k) is None for k in changed - {"expires"}):
            raise ValueError("수정할 값을 확인하세요.")
        if "archived" in changed and len(changed) > 1:
            raise ValueError("보관은 별도로 처리하세요.")
        return self


def db_session(request: Request):
    with data.connect(request.app.state.settings.db) as db:
        yield db


def manager(request: Request, db=Depends(db_session)):
    if not auth.signed_in(db, request):
        raise Problem(401, "로그인이 필요합니다.")
    return db


Admin = Annotated[sqlite3.Connection, Depends(manager)]
DB = Annotated[sqlite3.Connection, Depends(db_session)]


def failure(status, message):
    return JSONResponse({"detail": message}, status_code=status, headers={"Cache-Control": "no-store"})


def landing(title, message, status=200, code=None):
    action = ""
    if code:
        action = f'<a class="primary" rel="noreferrer" href="/{escape(code)}">원래 주소로 이동</a>'
    return HTMLResponse(
        f"""<!doctype html><html lang="ko"><head>
    <meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <title>{escape(title)} · liinc</title><link rel="stylesheet" href="/assets/css/styles.css">
    <link rel="icon" href="/assets/mark.svg"></head><body><main class="center">
    <section class="sheet public"><div class="brand"><img src="/assets/mark.svg" alt="">liinc</div>
    <h1>{escape(title)}</h1><p dir="ltr">{escape(message)}</p>{action}</section></main></body></html>""",
        status_code=status,
    )


def create_app(settings=None):
    config = settings or Settings.load()

    @asynccontextmanager
    async def lifespan(_):
        data.initialize(config.db)
        yield

    service = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    service.state.settings = config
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

    @service.get("/")
    def home():
        return FileResponse(SITE / "index.html")

    @service.get("/health")
    def health(db: DB):
        db.execute("SELECT code FROM links LIMIT 1")
        return {"status": "ok"}

    @service.get("/api/account")
    def account(db: DB, request: Request):
        ready = bool(auth.owner(db))
        return {
            "signed_in": auth.signed_in(db, request),
            "initialized": ready,
            "setup": bool(not ready and auth.can_setup(request)),
            "base": config.base,
            "local": config.local,
            "domains": config.allowed if auth.signed_in(db, request) else [],
        }

    @service.post("/api/account/setup", status_code=201)
    def setup(db: DB, request: Request, response: Response, payload: Password):
        if not auth.can_setup(request):
            raise Problem(403, "서버에서 계정을 먼저 설정하세요.")
        encoded = auth.encode(payload.password.get_secret_value())
        auth.change(db, encoded)
        return auth.start(db, encoded, request, response)

    @service.post("/api/account/login")
    def login(db: DB, request: Request, response: Response, payload: Password):
        encoded = auth.owner(db)
        if not auth.matches(encoded, payload.password.get_secret_value()):
            raise Problem(401, "비밀번호를 확인하세요.")
        return auth.start(db, encoded, request, response)

    @service.post("/api/account/logout")
    def logout(db: Admin, request: Request, response: Response):
        db.execute("DELETE FROM sessions WHERE digest=?", (auth.session(request),))
        response.delete_cookie(auth.COOKIE)
        return {"ok": True}

    @service.post("/api/account/password")
    def password(db: Admin, request: Request, response: Response, payload: Rotate):
        prior = auth.owner(db)
        if not auth.matches(prior, payload.current.get_secret_value()):
            raise Problem(400, "현재 비밀번호를 확인하세요.")
        encoded = auth.encode(payload.password.get_secret_value())
        auth.change(db, encoded, prior)
        return auth.start(db, encoded, request, response)

    @service.get("/api/links")
    def links(
        db: Admin,
        q: str = Query("", max_length=140),
        status: Literal["all", "active", "expired", "paused", "archived"] = "all",
        tag: str = Query("", max_length=32),
        order: Literal["recent", "popular", "expires"] = "recent",
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return data.catalog(db, config, q, status, tag, order, limit, offset)

    @service.get("/url/short")
    def legacy_creation():
        # Never echo the query or create records from a link preview / GET.
        response = failure(405, "로그인 후 POST /url/short에 JSON으로 url을 보내세요.")
        response.headers["Allow"] = "POST"
        return response

    @service.post("/url/short", status_code=201)
    @service.post("/api/links", status_code=201)
    def create(
        payload: NewLink,
        db: Admin,
        response: Response,
        request_id: Annotated[
            str | None, Header(alias="Idempotency-Key", pattern=r"^[A-Za-z0-9_-]{16,100}$")
        ] = None,
    ):
        with data.transaction(db):
            at = data.now()
            values = payload.model_dump()
            signature = shorten.fingerprint(payload.model_dump(mode="json"))
            values["expires"] = shorten.deadline(payload.expires, at)
            row, created = data.create(
                db, config, values, at, code=payload.code, request_id=request_id, fingerprint=signature
            )
        if not created:
            response.status_code = 200
        return {**data.detail(row, config, at), "message": "success"}

    @service.get("/api/links/{code}")
    def detail(code: str, db: Admin):
        with data.transaction(db, write=False):
            at = data.now()
            return {
                **data.detail(data.find(db, code), config, at),
                "days": data.series(db, at, 30, code),
            }

    @service.patch("/api/links/{code}")
    def update(code: str, payload: Update, db: Admin):
        patch = payload.model_dump(exclude_unset=True, exclude={"version"})
        with data.transaction(db):
            at = data.now()
            if "expires" in patch:
                patch["expires"] = shorten.deadline(payload.expires, at)
            row = data.change(db, config, code, payload.version, patch, at)
        return data.detail(row, config, at)

    @service.get("/api/links/{code}/qr.svg")
    def qr(code: str, db: Admin):
        row = data.find(db, code)
        out = io.BytesIO()
        segno.make_qr(config.base + "/" + row["code"], error="m").save(
            out, kind="svg", scale=8, border=4, light="white", dark="black", xmldecl=False
        )
        return Response(
            out.getvalue(),
            media_type="image/svg+xml",
            headers={"Content-Disposition": f'inline; filename="liinc-{row["code"]}.svg"'},
        )

    service.mount("/assets", StaticFiles(directory=SITE), name="assets")

    @service.api_route("/{code}", methods=["GET", "HEAD"])
    def redirect(code: str, request: Request, db: DB):
        preview = code.endswith("+")
        try:
            target = data.follow(
                db, config, code[:-1] if preview else code, count=request.method == "GET" and not preview
            )
        except Problem as exc:
            return landing(
                "링크를 열 수 없습니다", str(exc) + " 주소를 보내신 분에게 확인해 주세요.", exc.status
            )
        if preview:
            return landing("이 주소로 이동합니다", target, code=code[:-1])
        return RedirectResponse(url=target, status_code=302)

    return service


app = create_app()
