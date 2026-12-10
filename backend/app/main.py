import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException

from .config import ORIGINS
from .db import engine
from .drive import admin as drive_admin
from .drive import entries, uploads
from .drive.audit import record_failure
from .drive.cleanup import periodic
from .routes import auth, users
from .intelligence import routes as intelligence_routes
from .intelligence.scheduler import periodic as intelligence_periodic
from .intelligence.config import initialize as initialize_intelligence
from .db import SessionLocal, lock_writes
from .web import ok
from .reporting import routes as reporting_routes


def storage_origin():
    value = os.getenv("S3_BROWSER_ORIGIN", "")
    if not value:
        return ""
    url = urlsplit(value)
    if (
        url.scheme not in {"https", "http"}
        or not url.hostname
        or url.username
        or url.password
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or any(c.isspace() for c in value)
    ):
        raise ValueError("S3_BROWSER_ORIGIN 必须是对象存储的源地址")
    return " " + url.scheme + "://" + url.netloc


OBJECT_ORIGIN = storage_origin()


@asynccontextmanager
async def lifespan(app):
    app.state.transfer_slots = asyncio.Semaphore(8)
    with SessionLocal() as db:
        lock_writes(db)
        initialize_intelligence(db)
        db.commit()
    worker = asyncio.create_task(periodic())
    intelligence_worker = asyncio.create_task(intelligence_periodic())
    try:
        yield
    finally:
        intelligence_worker.cancel()
        with suppress(asyncio.CancelledError):
            await intelligence_worker
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


app = FastAPI(
    lifespan=lifespan,
    title="后台管理系统",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(intelligence_routes.router)
app.include_router(reporting_routes.router)
for module in (drive_admin, entries, uploads):
    app.include_router(module.router)


def error(status, message):
    return JSONResponse(
        {"code": status, "message": message, "data": None}, status_code=status
    )


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return error(
        exc.status_code, exc.detail if exc.status_code != 404 else "资源不存在"
    )


@app.exception_handler(RequestValidationError)
async def invalid_input(request, exc):
    return error(422, "输入格式不正确，请检查各项内容")


@app.exception_handler(Exception)
async def internal_error(request, exc):
    return error(500, "服务器暂时无法完成请求")


@app.middleware("http")
async def secure_requests(request: Request, call_next):
    if request.url.path.startswith("/api/") and request.method not in (
        "GET",
        "HEAD",
        "OPTIONS",
    ):
        origin = request.headers.get("origin")
        if (origin and origin not in ORIGINS) or request.headers.get(
            "x-requested-with"
        ) != "admin-system":
            return error(403, "请求来源验证失败")
    costly = request.url.path == "/api/drive/archive" or (
        request.url.path.startswith("/api/drive/tasks/")
        and (request.method == "PUT" or request.url.path.endswith("/finish"))
    )
    if costly:
        slots = request.app.state.transfer_slots
        if slots.locked():
            return error(429, "传输繁忙，请稍后重试")
        async with slots:
            response = await call_next(request)
    else:
        response = await call_next(request)
    if (
        request.url.path.startswith("/api/drive/")
        and response.status_code >= 400
        and getattr(request.state, "user_id", None)
    ):
        try:
            await asyncio.to_thread(
                record_failure,
                request.state.user_id,
                request.url.path,
                request.client.host,
                response.status_code,
            )
        except Exception:
            logging.exception("文件操作失败日志写入异常")
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        f"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: https://upload.wikimedia.org https://s3-us-west-2.amazonaws.com https://static.sportsdata.io{OBJECT_ORIGIN}; media-src 'self'{OBJECT_ORIGIN}; font-src 'self'; connect-src 'self'{OBJECT_ORIGIN}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    with engine.connect() as connection:
        connection.execute(text("SELECT id FROM auth_guard WHERE id = 1")).one()
    return ok({"status": "online"})
