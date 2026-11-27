import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .bot.webhook import router as bot_router
from .db import migrate, pool
from .shortcut_api import router as shortcut_router, short_router
from .web import router as web_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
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
