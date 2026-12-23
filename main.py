"""liinc application wiring, public previews and redirects."""

from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta, timezone
from html import escape

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

import data
from config import SITE, Settings
from data import Problem
from management import management_router
from web_policy import DB, install_policy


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
    install_policy(service, config)

    @service.get("/")
    def home():
        return FileResponse(SITE / "index.html")

    @service.get("/health")
    def health(db: DB):
        db.execute("SELECT code FROM links LIMIT 1")
        return {"status": "ok"}

    # Register the desk and assets before the catch-all short code.
    service.include_router(management_router(config))
    service.mount("/assets", StaticFiles(directory=SITE), name="assets")

    @service.api_route("/{code}", methods=["GET", "HEAD"])
    def redirect(code: str, request: Request, db: DB):
        preview = code.endswith("+")
        try:
            target = data.follow(
                db, config, code[:-1] if preview else code, count=request.method == "GET" and not preview
            )
        except data.Scheduled as exc:
            start = datetime.fromtimestamp(exc.starts, UTC)
            local = start.astimezone(timezone(timedelta(hours=9)))
            return landing(
                "공개 예정인 링크입니다",
                local.strftime(
                    "한국 시각 %Y년 %m월 %d일 %H시 %M분 %S초부터 열립니다. 그때 다시 확인해 주세요."
                ),
                exc.status,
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
