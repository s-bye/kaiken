import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import vault
from .bot.webhook import router as bot_router
from .db import migrate, pool
from .shortcut_api import router as shortcut_router, short_router
from .web import router as web_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


class NoQuery(logging.Filter):
    """The access log keeps the path only: a query holds search words and the signature of an export link (D-034)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple) and len(record.args) == 5:
            a = record.args
            record.args = (*a[:2], str(a[2]).partition("?")[0], *a[3:])
        return True


logging.getLogger("uvicorn.access").addFilter(NoQuery())
STATIC = Path(__file__).resolve().parent.parent / "static"


class Static(StaticFiles):
    """The Mini App is a set of ES modules: revalidate every file (ETag, a 304 costs little), so after a deploy
    Telegram's WebView never mixes cached old modules with new ones."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool.open(wait=True)
    migrate()
    with pool.connection() as c:
        vault.check(c)
    yield
    pool.close()


app = FastAPI(title="Tracker", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(shortcut_router)
app.include_router(short_router)
app.include_router(web_router)
app.include_router(bot_router)
app.mount("/static", Static(directory=STATIC), name="static")


@app.get("/healthz")
def healthz():
    with pool.connection() as c:
        c.execute("select 1")
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/manifest.webmanifest")
def manifest():
    return FileResponse(STATIC / "manifest.webmanifest", media_type="application/manifest+json")
