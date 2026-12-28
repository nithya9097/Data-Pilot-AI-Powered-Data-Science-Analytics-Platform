import os
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

import duckdb
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.app.main import app as classic

from . import phase2
from . import providers, store


@asynccontextmanager
async def lifespan(app):
    store.migrate()
    phase2.migrate()
    yield
    store.db.dispose()


azure_host = os.getenv("WEBSITE_HOSTNAME", "").strip().lower()
allowed_hosts = ["127.0.0.1", "localhost", "testserver"]
allowed_hosts += [azure_host] if azure_host.endswith(".azurewebsites.net") and "*" not in azure_host else []
app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(
    TrustedHostMiddleware, allowed_hosts=allowed_hosts
)


@app.middleware("http")
async def headers(request: Request, call_next):
    if (
        request.url.path.startswith("/api/")
        and request.headers.get("X-DataPilot") != "local"
    ):
        return JSONResponse({"detail": "Use the DataPilot interface."}, status_code=403)
    r = await call_next(request)
    r.headers["Cache-Control"] = "no-store"
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'"
    )
    return r


@app.exception_handler(duckdb.Error)
async def invalid(request, exc):
    return JSONResponse(
        {
            "detail": "DuckDB could not process this file or query. Check column types, CSV formatting and memory usage."
        },
        status_code=400,
    )


@app.get("/api/status")
def status():
    redis_url = os.getenv("REDIS_URL")
    state = "off"
    if redis_url:
        try:
            import redis

            state = (
                "online"
                if redis.Redis.from_url(
                    redis_url, socket_connect_timeout=1, socket_timeout=1
                ).ping()
                else "offline"
            )
        except Exception:
            state = "offline"
    return dict(
        catalog=store.db.dialect.name, ai=bool(os.getenv("GROQ_API_KEY")), chat_ai=bool(os.getenv("GROQ_API_KEY")), redis=state
    )


@app.get("/api/datasets")
def datasets():
    return store.rows()


@app.post("/api/demo")
def demo():
    return store.ingest("Retail orders · synthetic")


@app.post("/api/upload")
async def upload(request: Request, name: str):
    suffix = Path(name).suffix.lower()
    if suffix not in (".csv", ".parquet"):
        raise HTTPException(400, "Choose a CSV or Parquet file.")
    store.check_space()
    with tempfile.NamedTemporaryFile(dir=store.HOME, suffix=suffix, delete=False) as f:
        path = Path(f.name)
    try:
        with path.open("wb") as out:
            async for block in request.stream():
                if out.tell() + len(block) > store.MAX:
                    raise HTTPException(413, "Upload limit is 1 GiB.")
                out.write(block)
        return await run_in_threadpool(store.ingest, name, path)
    finally:
        path.unlink(missing_ok=True)


@app.delete("/api/datasets/{key}")
def delete(key: str):
    phase2.remove(key)
    return {"removed": True}


@app.get("/api/preview/{key}")
def preview(key: str):
    return store.preview(key)


class Analysis(BaseModel):
    op: Literal["sum", "min", "max", "mean", "count"]
    metric: str = ""
    group: str = ""


@app.post("/api/summary/{key}")
def summarize(key: str, body: Analysis):
    return store.summary(key, **body.model_dump())


@app.get("/api/live")
def live():
    return providers.snapshot()

from .chat import router as chat_router  # noqa: E402
from .eda import router as eda_router
app.include_router(chat_router)
app.include_router(eda_router)
app.include_router(phase2.router)
from .ml import router as ml_router
app.include_router(ml_router)
from .reports import router as reports_router
app.include_router(reports_router)



app.mount(
    "/studio",
    StaticFiles(directory=store.ROOT / "frontend" / "dist", html=True, check_dir=False),
)
app.mount("/", classic)