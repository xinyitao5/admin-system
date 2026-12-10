import re
from datetime import date, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select

from ..security import CurrentUser, Database, admin
from ..web import ok
from .config import (
    ACTIVE_SOURCES,
    CATEGORIES,
    SOURCES,
    market_date,
    settings,
    source_view,
    stamp,
)
from .models import (
    Game,
    Job,
    Log,
    News,
    Player,
    Report,
    Settings,
    Social,
    Source,
    Team,
    Topic,
)
from .scheduler import enqueue
from .service import observation

router = APIRouter(prefix="/api/intelligence", tags=["美国市场热点"])


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SettingsInput(StrictInput):
    enabled: bool = True
    daily_time: str = "08:00"
    timezone: Literal["Asia/Singapore"] = "Asia/Singapore"
    refresh_enabled: bool = True
    live_enabled: bool = False
    live_seconds: int = Field(default=300, ge=300, le=3600)
    categories: list[str] = Field(
        default_factory=lambda: CATEGORIES.copy(), min_length=9, max_length=24
    )
    ai_max_output_tokens: int = Field(default=8000, ge=2000, le=16000)

    @field_validator("daily_time")
    @classmethod
    def valid_time(cls, value):
        if not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
            raise ValueError("请使用 HH:mm 格式")
        return value

    @field_validator("categories")
    @classmethod
    def valid_categories(cls, value):
        if (
            not set(CATEGORIES).issubset(value)
            or len(set(value)) != len(value)
            or any(not re.fullmatch(r"[A-Za-z][A-Za-z &-]{0,47}", x) for x in value)
        ):
            raise ValueError("保留内置分类；新增分类仅支持英文名称")
        return value


class SourceInput(StrictInput):
    enabled: bool
    min_interval_seconds: int = Field(default=3600, ge=1800, le=86400)


class TopicInput(StrictInput):
    category: str = Field(max_length=48)


@router.get("/dashboard")
def dashboard(
    db: Database,
    user: CurrentUser,
    day: date | None = None,
    q: str = Query("", max_length=200),
    category: str = Query("", max_length=48),
):
    day = day or market_date()
    query = select(Topic).where(Topic.data_date == day, Topic.status == "observed")
    if q:
        query = query.where(Topic.keyword.contains(q, autoescape=True))
    if category:
        query = query.where(Topic.category == category)
    topics = sorted(db.scalars(query), key=lambda x: x.payload.get("rank", 999))[:20]
    games = list(
        db.scalars(
            select(Game)
            .where(
                Game.data_date.between(day - timedelta(days=7), day + timedelta(days=7))
            )
            .order_by(Game.starts_at, Game.id)
            .limit(400)
        )
    )
    social = list(
        db.scalars(
            select(Social)
            .where(Social.data_date == day, Social.status == "observed")
            .order_by(Social.id)
            .limit(100)
        )
    )
    leagues = {}
    for league in ["nba", "nfl"]:
        latest = db.scalar(
            select(func.max(Team.data_date)).where(
                Team.league == league, Team.data_date <= day
            )
        )
        teams = (
            list(
                db.scalars(
                    select(Team).where(Team.league == league, Team.data_date == latest)
                )
            )
            if latest
            else []
        )
        player_day = db.scalar(
            select(func.max(Player.data_date)).where(
                Player.league == league, Player.data_date <= day
            )
        )
        players = (
            list(
                db.scalars(
                    select(Player).where(
                        Player.league == league, Player.data_date == player_day
                    )
                )
            )
            if player_day
            else []
        )
        leaderboards = {}
        for metric in (
            ["Points", "Assists", "Rebounds", "ThreePointersMade"]
            if league == "nba"
            else ["PassingYards", "PassingTouchdowns", "RushingYards", "ReceivingYards"]
        ):
            actual = [
                p for p in players if p.payload.get("stats", {}).get(metric) is not None
            ]
            leaderboards[metric] = [
                observation(p)
                for p in sorted(
                    actual, key=lambda p: p.payload["stats"][metric], reverse=True
                )[:10]
            ]
        news = list(
            db.scalars(
                select(News)
                .where(News.league == league, News.data_date == day)
                .order_by(News.id.desc())
                .limit(20)
            )
        )
        mentions = {}
        for row in news:
            team = row.payload.get("team")
            if team:
                mentions[team] = mentions.get(team, 0) + 1
        popular_players = {}
        for row in news:
            pid = row.payload.get("player_id")
            if pid is not None:
                popular_players[str(pid)] = popular_players.get(str(pid), 0) + 1
        leagues[league] = {
            "teams": [observation(t) for t in teams],
            "standings_date": str(latest) if latest else None,
            "leaderboards": leaderboards,
            "news": [observation(n) for n in news],
            "hot_teams": sorted(mentions.items(), key=lambda x: x[1], reverse=True)[:8],
            "hot_players": [
                {
                    "name": p.payload.get("name"),
                    "mentions": popular_players[p.external_id],
                }
                for p in players
                if p.external_id in popular_players
            ],
            "popularity_basis": "当日已采集新闻的提及次数，非全网热度",
        }
    report = db.scalar(select(Report).where(Report.data_date == day))
    history = (
        list(
            db.scalars(
                select(Topic)
                .where(
                    Topic.data_date.between(day - timedelta(days=13), day),
                    Topic.external_id.in_([t.external_id for t in topics]),
                )
                .order_by(Topic.data_date)
            )
        )
        if topics
        else []
    )
    return ok(
        {
            "data_date": str(day),
            "today": str(market_date()),
            "categories": settings(db)["categories"],
            "sources": [
                source_view(s)
                for s in db.scalars(
                    select(Source)
                    .where(Source.id.in_(ACTIVE_SOURCES))
                    .order_by(Source.id)
                )
            ],
            "topics": [observation(t) for t in topics],
            "games": [observation(g) for g in games],
            "social": [observation(s) for s in social],
            "leagues": leagues,
            "report": observation(report) if report else None,
            "topic_history": [observation(t) for t in history],
            "snapshot_notice": "搜索榜是美国滚动热点的每日采集快照，非完整日搜索量；未提供的增幅不作估算。",
        }
    )


@router.get("/games/{game_id}")
def game_detail(game_id: int, db: Database, user: CurrentUser):
    row = db.get(Game, game_id)
    if not row:
        raise HTTPException(404)
    return ok(observation(row))


@router.get("/reports")
def reports(
    db: Database,
    user: CurrentUser,
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=50),
):
    rows = db.scalars(
        select(Report)
        .order_by(Report.data_date.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return ok(
        {
            "items": [
                {
                    "id": r.id,
                    "data_date": str(r.data_date),
                    "status": r.status,
                    "generated_at": r.payload.get("generated_at"),
                    "model": r.payload.get("model"),
                }
                for r in rows
            ],
            "total": db.scalar(select(func.count()).select_from(Report)),
        }
    )


@router.get("/admin", dependencies=[Depends(admin)])
def management(db: Database):
    rows = db.scalars(
        select(Source).where(Source.id.in_(ACTIVE_SOURCES)).order_by(Source.id)
    )
    return ok(
        {
            "settings": settings(db),
            "sources": [source_view(r, True) for r in rows],
            "jobs": [
                {
                    "id": j.id,
                    "kind": j.kind,
                    "data_date": str(j.data_date),
                    "status": j.status,
                    "attempts": j.attempts,
                    "created_at": stamp(j.created_at),
                    "updated_at": stamp(j.updated_at),
                }
                for j in db.scalars(select(Job).order_by(Job.id.desc()).limit(30))
            ],
        }
    )


@router.put("/settings", dependencies=[Depends(admin)])
def save_settings(data: SettingsInput, db: Database):
    row = db.get(Settings, 1) or Settings(id=1)
    row.payload = {**data.model_dump(), "live_enabled": False}
    db.add(row)
    db.commit()
    return ok(row.payload)


@router.put("/sources/{source_id}", dependencies=[Depends(admin)])
def save_source(source_id: str, data: SourceInput, db: Database):
    if source_id not in ACTIVE_SOURCES:
        raise HTTPException(404)
    row = db.get(Source, source_id) or Source(id=source_id)
    row.enabled, row.options = (
        data.enabled,
        {
            "min_interval_seconds": max(
                data.min_interval_seconds, SOURCES[source_id]["interval"]
            )
        },
    )
    db.add(row)
    db.commit()
    return ok(source_view(row, True))


@router.put("/topics/{topic_id}", dependencies=[Depends(admin)])
def classify(topic_id: int, data: TopicInput, db: Database):
    if data.category not in settings(db)["categories"] + ["Unclassified"]:
        raise HTTPException(422, "分类不存在")
    row = db.get(Topic, topic_id)
    if not row:
        raise HTTPException(404)
    row.category = data.category
    row.payload = {
        **row.payload,
        "category": data.category,
        "category_origin": "管理员",
    }
    db.commit()
    return ok(observation(row))


@router.post("/update", dependencies=[Depends(admin)])
def update(db: Database):
    from ..models import now

    # 同一分钟的重复点击复用队列项；跨分钟仍受各来源缓存与报告哈希保护。
    row = enqueue(db, "manual", market_date(), "manual:" + now().strftime("%Y%m%d%H%M"))
    db.commit()
    return ok(
        {
            "job_id": row.id,
            "status": row.status,
            "message": "更新已入队，后台任务将在15秒内领取；请查看执行日志",
        }
    )


@router.get("/logs", dependencies=[Depends(admin)])
def logs(db: Database, page: int = Query(1, ge=1), size: int = Query(30, ge=1, le=100)):
    rows = db.scalars(
        select(Log).order_by(Log.id.desc()).offset((page - 1) * size).limit(size)
    )
    return ok(
        {
            "items": [
                {
                    "id": r.id,
                    "job_id": r.job_id,
                    "source": r.source,
                    "data_date": str(r.data_date),
                    "status": r.status,
                    "message": r.message,
                    "count": r.count,
                    "created_at": stamp(r.created_at),
                }
                for r in rows
            ],
            "total": db.scalar(select(func.count()).select_from(Log)),
        }
    )
