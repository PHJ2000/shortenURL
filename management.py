"""Owner account, link management, and legacy creation endpoints."""

import io
import sqlite3
from typing import Annotated, Literal

import segno
from fastapi import APIRouter, Depends, Header, Query, Request, Response
from pydantic import (
    AliasChoices,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    model_validator,
)

import auth
import data
import shorten
from config import Settings
from data import Problem
from web_policy import DB, db_session, failure


class Password(BaseModel):
    model_config = ConfigDict(extra="forbid")
    password: SecretStr = Field(max_length=128)


class Rotate(Password):
    current: SecretStr = Field(max_length=128)


class Form(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


LinkStatus = Literal["all", "active", "scheduled", "expired", "paused", "archived"]


class Traffic(Form):
    q: str = Field("", max_length=140)
    status: LinkStatus = "all"
    tag: str = Field("", max_length=32)


class PrintLink(Form):
    code: str = Field(min_length=3, max_length=48, pattern=r"^[A-Za-z0-9_-]+$")
    version: int = Field(ge=1, strict=True)


class Sheet(Form):
    base: str = Field(min_length=1, max_length=300)
    links: list[PrintLink] = Field(min_length=1, max_length=12)


def qr_code(config, code):
    return segno.make_qr(config.base + "/" + code, error="m")


class NewLink(Form):
    target: str = Field(min_length=1, max_length=4096, validation_alias=AliasChoices("target", "url"))
    title: str = Field("", max_length=100)
    tag: str = Field("", max_length=32)
    code: str = Field("", max_length=48)
    starts: AwareDatetime | None = None
    expires: AwareDatetime | None = None


class Update(Form):
    version: int = Field(ge=1, strict=True)
    title: str | None = Field(None, max_length=100)
    target: str | None = Field(None, min_length=1, max_length=4096)
    tag: str | None = Field(None, max_length=32)
    starts: AwareDatetime | None = None
    expires: AwareDatetime | None = None
    paused: bool | None = Field(None, strict=True)
    archived: bool | None = Field(None, strict=True)

    @model_validator(mode="after")
    def valid(self):
        changed = self.model_fields_set - {"version"}
        if not changed or any(getattr(self, k) is None for k in changed - {"starts", "expires"}):
            raise ValueError("수정할 값을 확인하세요.")
        if "archived" in changed and len(changed) > 1:
            raise ValueError("보관은 별도로 처리하세요.")
        return self


def manager(request: Request, db=Depends(db_session)):
    if not auth.signed_in(db, request):
        raise Problem(401, "로그인이 필요합니다.")
    return db


Admin = Annotated[sqlite3.Connection, Depends(manager)]


def management_router(config: Settings):
    router = APIRouter()

    @router.get("/api/account")
    def account(db: DB, request: Request):
        ready = bool(auth.owner(db))
        signed_in = auth.signed_in(db, request)
        return {
            "signed_in": signed_in,
            "initialized": ready,
            "setup": bool(not ready and auth.can_setup(request)),
            "base": config.base,
            "local": config.local,
            "domains": config.allowed if signed_in else [],
        }

    @router.post("/api/account/setup", status_code=201)
    def setup(db: DB, request: Request, response: Response, payload: Password):
        if not auth.can_setup(request):
            raise Problem(403, "서버에서 계정을 먼저 설정하세요.")
        encoded = auth.encode(payload.password.get_secret_value())
        auth.change(db, encoded)
        return auth.start(db, encoded, request, response)

    @router.post("/api/account/login")
    def login(db: DB, request: Request, response: Response, payload: Password):
        encoded = auth.owner(db)
        if not auth.matches(encoded, payload.password.get_secret_value()):
            raise Problem(401, "비밀번호를 확인하세요.")
        return auth.start(db, encoded, request, response)

    @router.post("/api/account/logout")
    def logout(db: Admin, request: Request, response: Response):
        db.execute("DELETE FROM sessions WHERE digest=?", (auth.session(request),))
        response.delete_cookie(auth.COOKIE)
        return {"ok": True}

    @router.post("/api/account/password")
    def password(db: Admin, request: Request, response: Response, payload: Rotate):
        prior = auth.owner(db)
        if not auth.matches(prior, payload.current.get_secret_value()):
            raise Problem(400, "현재 비밀번호를 확인하세요.")
        encoded = auth.encode(payload.password.get_secret_value())
        auth.change(db, encoded, prior)
        return auth.start(db, encoded, request, response)

    @router.get("/api/links")
    def links(
        db: Admin,
        q: str = Query("", max_length=140),
        status: LinkStatus = "all",
        tag: str = Query("", max_length=32),
        order: Literal["recent", "popular", "expires", "starts"] = "recent",
        limit: int = Query(20, ge=1, le=100),
        offset: int = Query(0, ge=0),
    ):
        return data.catalog(db, config, q, status, tag, order, limit, offset)

    @router.post("/api/traffic")
    def traffic(selection: Traffic, db: Admin):
        return data.traffic(db, selection.q, selection.status, selection.tag)

    @router.get("/url/short")
    def legacy_creation():
        # Never echo the query or create records from a link preview / GET.
        response = failure(405, "로그인 후 POST /url/short에 JSON으로 url을 보내세요.")
        response.headers["Allow"] = "POST"
        return response

    @router.post("/url/short", status_code=201)
    @router.post("/api/links", status_code=201)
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
            # Unscheduled requests retain their original pre-upgrade retry fingerprint.
            excluded = {"starts"} if payload.starts is None else set()
            signature = shorten.fingerprint(payload.model_dump(mode="json", exclude=excluded))
            row, created = data.create(
                db, config, values, at, code=payload.code, request_id=request_id, fingerprint=signature
            )
        if not created:
            response.status_code = 200
        return {**data.detail(row, config, at), "message": "success"}

    @router.get("/api/links/{code}")
    def detail(code: str, db: Admin):
        with data.transaction(db, write=False):
            at = data.now()
            return {
                **data.detail(data.find(db, code), config, at),
                "days": data.series(db, at, 30, code),
            }

    @router.patch("/api/links/{code}")
    def update(code: str, payload: Update, db: Admin):
        patch = payload.model_dump(exclude_unset=True, exclude={"version"})
        with data.transaction(db):
            at = data.now()
            row = data.change(db, config, code, payload.version, patch, at)
        return data.detail(row, config, at)

    @router.post("/api/print-sheet")
    def print_sheet(db: Admin, payload: Sheet):
        # Confirm all selections in one read snapshot. A server URL change also
        # invalidates a preview, even when no individual record was edited.
        if payload.base != config.base:
            raise Problem(409, "짧은 주소의 도메인이 바뀌었습니다. 화면을 다시 여세요.")
        if len({item.code for item in payload.links}) != len(payload.links):
            raise Problem(422, "같은 링크는 수량으로 지정하세요.")
        cards = []
        with data.transaction(db, write=False):
            at = data.now()
            for item in payload.links:
                row = data.find(db, item.code)
                state = data.state(row, at)
                if row["version"] != item.version or state not in ("active", "scheduled"):
                    raise Problem(
                        409, f"/{item.code} 상태나 내용이 바뀌었습니다. 새로고침 후 다시 담으세요."
                    )
                cards.append({"code": item.code, "status": state})
        # Generate symbols outside the DB transaction. Include the quiet zone.
        for card in cards:
            card["rows"] = [
                "".join("1" if cell else "0" for cell in row)
                for row in qr_code(config, card["code"]).matrix_iter(border=4)
            ]
        return {"cards": cards}

    @router.get("/api/links/{code}/qr.svg")
    def qr(code: str, db: Admin):
        row = data.find(db, code)
        out = io.BytesIO()
        qr_code(config, row["code"]).save(
            out, kind="svg", scale=8, border=4, light="white", dark="black", xmldecl=False
        )
        return Response(
            out.getvalue(),
            media_type="image/svg+xml",
            headers={"Content-Disposition": f'inline; filename="liinc-{row["code"]}.svg"'},
        )

    return router
