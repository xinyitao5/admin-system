from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select

from ..config import COOKIE_NAME, COOKIE_SECURE
from ..models import Ticket, User, now
from ..schemas import Activate, ChangePassword, Login
from ..security import (
    CurrentUser,
    Database,
    check_budget,
    csrf,
    digest,
    dummy_hash,
    failed,
    hasher,
    matches,
    present,
    revoke,
    start_session,
)
from ..web import ok

router = APIRouter(prefix="/api/auth")


@router.post("/login")
def login(
    body: Login,
    request: Request,
    response: Response,
    db: Database,
):
    username = body.username.strip().lower()
    buckets = check_budget(db, username, request.client.host)
    user = db.scalar(select(User).where(User.username == username))
    valid = matches(user.password_hash if user else dummy_hash, body.password)
    if not valid or not user or user.status != "active":
        failed(db, buckets)
        raise HTTPException(401, "账号或密码错误，或账号已被禁用")
    if buckets[0] in db:
        db.delete(buckets[0])
    if hasher.check_needs_rehash(user.password_hash):
        user.password_hash = hasher.hash(body.password)
    previous = db.get(Ticket, digest(request.cookies.get(COOKIE_NAME, "")))
    if previous and previous.kind == "session":
        db.delete(previous)
    return ok(start_session(db, user, response, body.remember))


@router.get("/me")
def me(request: Request, user: CurrentUser):
    return ok({"user": present(user), "csrf": csrf(request.cookies[COOKIE_NAME])})


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    user: CurrentUser,
    db: Database,
):
    db.delete(db.get(Ticket, digest(request.cookies[COOKIE_NAME])))
    db.commit()
    response.delete_cookie(
        COOKIE_NAME, secure=COOKIE_SECURE, httponly=True, samesite="lax"
    )
    return ok()


@router.post("/password")
def change_password(
    body: ChangePassword,
    request: Request,
    response: Response,
    user: CurrentUser,
    db: Database,
):
    buckets = check_budget(db, user.username, request.client.host)
    if not matches(user.password_hash, body.current_password):
        failed(db, buckets)
        raise HTTPException(400, "当前密码错误")
    if body.password == body.current_password:
        raise HTTPException(400, "新密码需与当前密码不同")
    user.password_hash = hasher.hash(body.password)
    revoke(db, user.id)
    db.commit()
    response.delete_cookie(
        COOKIE_NAME, secure=COOKIE_SECURE, httponly=True, samesite="lax"
    )
    return ok()


@router.post("/activate")
def activate(body: Activate, response: Response, db: Database):
    ticket = db.get(Ticket, digest(body.token))
    if not ticket or ticket.kind != "setup" or ticket.expires_at <= now():
        raise HTTPException(400, "初始化链接无效或已过期")
    user = db.get(User, ticket.user_id)
    user.password_hash = hasher.hash(body.password)
    user.status = "active"
    revoke(db, user.id)
    return ok(start_session(db, user, response, False))
