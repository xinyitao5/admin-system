"""持久化队列 + 数据库租约。请求只入队，不在 HTTP 事务里访问第三方。"""

import asyncio
import os
import secrets
from contextlib import suppress
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select

from ..db import SessionLocal, lock_writes
from ..models import now
from .config import initialize, market_date, settings
from .models import Game, HttpCache, Job, Log, Report, Social
from .service import execute


def enqueue(db, kind, day, key):
    row = db.scalar(select(Job).where(Job.unique_key == key))
    if row:
        return row
    row = Job(unique_key=key, kind=kind, data_date=day)
    db.add(row)
    db.flush()
    return row


def plan(db, utc=None):
    utc = utc or datetime.now(UTC)
    config = settings(db)
    if not config["enabled"]:
        return
    singapore = utc.astimezone(ZoneInfo(config["timezone"]))
    if singapore.strftime("%H:%M") >= config["daily_time"]:
        enqueue(
            db,
            "daily",
            utc.astimezone(ZoneInfo("America/New_York")).date(),
            "daily:" + str(singapore.date()),
        )
    if config["refresh_enabled"] and not db.scalar(
        select(Job.id)
        .where(Job.kind == "refresh", Job.status.in_(["queued", "running", "retry"]))
        .limit(1)
    ):
        slot = int(utc.timestamp()) // 1800
        enqueue(
            db,
            "refresh",
            utc.astimezone(ZoneInfo("America/New_York")).date(),
            f"refresh:{slot}",
        )
    if config["live_enabled"]:
        # 有进行中或临近开赛的比赛时才轮询；最终赛果最多在结束后的窗口补采。
        lower, upper = (
            utc.replace(tzinfo=None) - timedelta(hours=8),
            utc.replace(tzinfo=None) + timedelta(minutes=15),
        )
        games = db.scalars(select(Game).where(Game.starts_at.between(lower, upper)))
        if any(
            g.payload.get("game_status")
            in {"InProgress", "Scheduled", "Suspended", "Delayed"}
            for g in games
        ):
            slot = int(utc.timestamp()) // config["live_seconds"]
            enqueue(
                db,
                "live",
                utc.astimezone(ZoneInfo("America/New_York")).date(),
                f"live:{slot}",
            )


def claim(db, owner):
    t = now()
    # 全局串行采集避免多 worker 同时扣 API 配额；锁只覆盖领取事务。
    if db.scalar(
        select(Job.id).where(Job.status == "running", Job.lease_until > t).limit(1)
    ):
        return None
    stale = list(
        db.scalars(select(Job).where(Job.status == "running", Job.lease_until <= t))
    )
    for row in stale:
        row.status = "retry" if row.attempts < 3 else "failed"
        row.available_at = t
    # 停机后不能把今天的滚动榜写成过去日期的真实快照。
    for expired in db.scalars(
        select(Job).where(
            Job.status.in_(["queued", "retry"]), Job.data_date < market_date()
        )
    ):
        expired.status = "failed"
        db.add(
            Log(
                job_id=expired.id,
                source="scheduler",
                data_date=expired.data_date,
                status="expired",
                message="任务日期已过期；公开滚动榜无法补采，等待当前日期任务",
                count=0,
            )
        )
    row = db.scalar(
        select(Job)
        .where(Job.status.in_(["queued", "retry"]), Job.available_at <= t)
        .order_by(Job.created_at, Job.id)
        .limit(1)
    )
    if not row:
        return None
    row.status, row.owner, row.lease_until = "running", owner, t + timedelta(minutes=3)
    row.attempts += 1
    db.flush()
    return row


async def heartbeat(job_id, owner):
    while True:
        await asyncio.sleep(30)
        with SessionLocal() as db:
            lock_writes(db)
            row = db.get(Job, job_id)
            if not row or row.owner != owner or row.status != "running":
                return
            row.lease_until = now() + timedelta(minutes=3)
            db.commit()


async def tick():
    owner = secrets.token_hex(16)
    with SessionLocal() as db:
        lock_writes(db)
        initialize(db)
        plan(db)
        db.execute(
            delete(HttpCache).where(HttpCache.expires_at < now() - timedelta(days=1))
        )
        # YouTube 非用户授权统计按保守的29天窗口保存；含这些证据的日报同步到期。
        cutoff = market_date() - timedelta(days=29)
        db.execute(
            delete(Social).where(Social.source == "youtube", Social.data_date < cutoff)
        )
        db.execute(delete(Report).where(Report.data_date < cutoff))
        job = claim(db, owner)
        db.commit()
    if job is None:
        return
    beat = asyncio.create_task(heartbeat(job.id, owner))
    try:
        try:
            success = await execute(job)
        except Exception:
            success = False
            with SessionLocal() as db:
                lock_writes(db)
                db.add(
                    Log(
                        job_id=job.id,
                        source="scheduler",
                        data_date=job.data_date,
                        status="error",
                        message="任务内部异常，已进入重试流程；未记录第三方响应或密钥",
                        count=0,
                    )
                )
                db.commit()
        with SessionLocal() as db:
            lock_writes(db)
            row = db.get(Job, job.id)
            if row.owner == owner:
                row.status = (
                    "success" if success else "retry" if row.attempts < 3 else "failed"
                )
                row.available_at = now() + timedelta(seconds=60 * 2**row.attempts)
                row.lease_until = None
                db.commit()
    finally:
        beat.cancel()
        with suppress(asyncio.CancelledError):
            await beat


async def periodic():
    if os.getenv("INTELLIGENCE_WORKER", "true").lower() != "true":
        return
    while True:
        try:
            await tick()
        except Exception:
            # 不输出第三方异常，避免 URL/响应携带的密钥进入日志。
            import logging

            logging.getLogger(__name__).warning(
                "美国市场采集调度暂时失败，将在下一轮恢复"
            )
        await asyncio.sleep(15)
