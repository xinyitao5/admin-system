from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import text
from starlette.exceptions import HTTPException

from .config import ORIGINS
from .db import engine
from .routes import auth, users
from .web import ok

import asyncio
from contextlib import asynccontextmanager, suppress
from .drive import admin as drive_admin, entries, uploads
from .drive.cleanup import periodic

@asynccontextmanager
async def lifespan(app):
    worker=asyncio.create_task(periodic())
    try: yield
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError): await worker

app = FastAPI(lifespan=lifespan,title="后台管理系统", docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(auth.router)
app.include_router(users.router)
for module in (drive_admin, entries, uploads): app.include_router(module.router)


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
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    )
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/api/health")
def health():
    with engine.connect() as connection:
        connection.execute(text("SELECT id FROM auth_guard WHERE id = 1")).one()
    return ok({"status": "online"})
