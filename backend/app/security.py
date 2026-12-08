import hashlib
import hmac
import secrets
from datetime import UTC, timedelta
from typing import Annotated

from argon2 import PasswordHasher, Type
from argon2.exceptions import VerificationError
from fastapi import Depends, HTTPException, Request, Response
from sqlalchemy import delete
from sqlalchemy.orm import Session

from .config import COOKIE_NAME, COOKIE_SECURE
from .db import database, lock_writes
from .models import Attempt, Ticket, User, now

hasher = PasswordHasher(type=Type.ID)
dummy_hash = hasher.hash(secrets.token_urlsafe(32))


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def csrf(raw):
    return hmac.new(raw.encode(), b"csrf-v1", hashlib.sha256).hexdigest()


def matches(encoded, password):
    try:
        return hasher.verify(encoded, password)
    except VerificationError:
        return False


def transaction(request: Request, db: Annotated[Session, Depends(database)]):
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        lock_writes(db)
    return db


Database = Annotated[Session, Depends(transaction)]


def identity(request: Request, db: Database):
    raw = request.cookies.get(COOKIE_NAME, "")
    ticket = db.get(Ticket, digest(raw)) if raw else None
    if not ticket or ticket.kind != "session" or ticket.expires_at <= now():
        raise HTTPException(401, "请登录后继续")
    user = db.get(User, ticket.user_id)
    if not user or user.status != "active":
        raise HTTPException(401, "登录状态已失效，请重新登录")
    if request.method not in ("GET", "HEAD") and not secrets.compare_digest(
        request.headers.get("x-csrf-token", "").encode(), csrf(raw).encode()
    ):
        raise HTTPException(403, "请求验证失败，请刷新页面")
    request.state.user_id = user.id
    return user


CurrentUser = Annotated[User, Depends(identity)]


def admin(user: CurrentUser):
    if user.role != "admin":
        raise HTTPException(403, "需要管理员权限")
    return user


def issue(db, user, kind, lifetime):
    raw = secrets.token_urlsafe(32)
    db.add(
        Ticket(
            digest=digest(raw), user_id=user.id, kind=kind, expires_at=now() + lifetime
        )
    )
    return raw


def revoke(db, user_id):
    db.execute(delete(Ticket).where(Ticket.user_id == user_id))


def present(user):
    def timestamp(value):
        return value.replace(tzinfo=UTC).isoformat() if value else None

    return {
        "id": user.id,
        "username": user.username,
        "nickname": user.nickname,
        "email": user.email,
        "role": user.role,
        "status": user.status,
        "last_login_at": timestamp(user.last_login_at),
        "created_at": timestamp(user.created_at),
        "updated_at": timestamp(user.updated_at),
    }


def start_session(db, user, response: Response, remember):
    lifetime = timedelta(days=14) if remember else timedelta(hours=8)
    raw = issue(db, user, "session", lifetime)
    user.last_login_at = now()
    db.commit()
    response.set_cookie(
        COOKIE_NAME,
        raw,
        max_age=int(lifetime.total_seconds()) if remember else None,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
        path="/",
    )
    return {"user": present(user), "csrf": csrf(raw)}


def check_budget(db, username, address):
    t = now()
    db.execute(delete(Attempt).where(Attempt.expires_at <= t))
    db.execute(delete(Ticket).where(Ticket.kind == "session", Ticket.expires_at <= t))
    buckets = []
    for key, limit in [(f"user:{username}", 8), (f"ip:{address}", 60)]:
        hashed = digest(key)
        bucket = db.get(Attempt, hashed)
        if bucket and bucket.count >= limit:
            raise HTTPException(429, "尝试次数过多，请在 15 分钟后再试")
        if not bucket:
            bucket = Attempt(
                key_hash=hashed, count=0, expires_at=t + timedelta(minutes=15)
            )
        buckets.append(bucket)
    return buckets


def failed(db, buckets):
    for bucket in buckets:
        bucket.count += 1
        db.add(bucket)
    db.commit()
