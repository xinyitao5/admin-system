import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from ..models import now
from .models import Settings, Source

CATEGORIES = [
    "Sports",
    "Entertainment",
    "Technology",
    "Business",
    "Politics",
    "Fashion",
    "Shopping",
    "Lifestyle",
    "Breaking News",
]
SECTIONS = [
    "今日美国最热门的10个话题",
    "今日美国搜索趋势变化",
    "NFL赛事热点分析",
    "NBA赛事热点分析",
    "美国娱乐及科技热点",
    "社交媒体热门内容分析",
    "最值得关注的5个美国市场话题",
    "话题英文关键词",
    "热点持续性分析",
    "明日值得继续跟踪的内容",
]
SOURCES = {
    "google_trends": {
        "name": "Google Trends 美国公开 RSS",
        "env": [],
        "url": "https://trends.google.com/trending?geo=US",
        "interval": 1800,
    },
    "nfl": {
        "name": "SportsDataIO NFL",
        "env": ["SPORTSDATAIO_NFL_KEY", "SPORTSDATAIO_PRODUCTION"],
        "url": "https://sportsdata.io/developers/api-documentation/nfl",
        "interval": 3600,
    },
    "nba": {
        "name": "SportsDataIO NBA",
        "env": ["SPORTSDATAIO_NBA_KEY", "SPORTSDATAIO_PRODUCTION"],
        "url": "https://sportsdata.io/developers/api-documentation/nba",
        "interval": 3600,
    },
    "youtube": {
        "name": "YouTube Data API v3 · 美国热门榜",
        "env": ["YOUTUBE_API_KEY"],
        "url": "https://developers.google.com/youtube/v3/docs/videos/list",
        "interval": 3600,
    },
    "tiktok": {
        "name": "TikTok 授权数据连接器",
        "env": ["TIKTOK_FEED_URL", "TIKTOK_FEED_TOKEN", "TIKTOK_AUTHORIZED"],
        "url": "https://developers.tiktok.com/",
        "interval": 3600,
    },
    "openai": {
        "name": "OpenAI 中文分析",
        "env": ["OPENAI_API_KEY", "OPENAI_MODEL"],
        "url": "https://developers.openai.com/api/docs/guides/structured-outputs",
        "interval": 86400,
    },
}
DEFAULTS = {
    "enabled": True,
    "daily_time": "08:00",
    "timezone": "Asia/Singapore",
    "refresh_enabled": True,
    "live_enabled": False,
    "live_seconds": 300,
    "categories": CATEGORIES,
    "ai_max_output_tokens": 8000,
}
ACTIVE_SOURCES = ("google_trends", "openai")


def stamp(value):
    return value.replace(tzinfo=UTC).isoformat() if value else None


def market_date():
    return datetime.now(ZoneInfo("America/New_York")).date()


def initialize(db):
    if not db.get(Settings, 1):
        db.add(Settings(id=1, payload=DEFAULTS.copy()))
    for key in ACTIVE_SOURCES:
        if not db.get(Source, key):
            db.add(
                Source(
                    id=key,
                    enabled=key == "google_trends",
                    options={},
                    status="pending",
                    message="等待首次采集",
                )
            )
    db.flush()


def missing(key):
    names = [name for name in SOURCES[key]["env"] if not os.getenv(name, "").strip()]
    if key in {"nfl", "nba"} and os.getenv("SPORTSDATAIO_PRODUCTION") != "true":
        names = list(
            dict.fromkeys(
                names + ["SPORTSDATAIO_PRODUCTION=true（正式、未扰动数据授权）"]
            )
        )
    if key == "tiktok" and os.getenv("TIKTOK_AUTHORIZED") != "true":
        names = list(dict.fromkeys(names + ["TIKTOK_AUTHORIZED=true（合法使用权）"]))
    return names


def source_view(row, private=False):
    spec = SOURCES[row.id]
    required = missing(row.id)
    state = (
        "disabled" if not row.enabled else "unconfigured" if required else row.status
    )
    freshness = (
        row.last_full_success_at if row.id in {"nba", "nfl"} else row.last_success_at
    )
    if (
        state == "ready"
        and freshness
        and freshness
        < now()
        - timedelta(
            seconds=2
            * max(spec["interval"], row.options.get("min_interval_seconds", 0))
        )
    ):
        state = "stale"
    result = {
        "id": row.id,
        "name": spec["name"],
        "url": spec["url"],
        "enabled": row.enabled,
        "status": state,
        "message": "缺少服务器环境配置" if required and row.enabled else row.message,
        "last_success_at": stamp(row.last_success_at),
        "last_attempt_at": stamp(row.last_attempt_at),
        "updated_at": stamp(row.updated_at),
    }
    if private:
        result.update(
            options=row.options,
            env=[
                {"name": name, "configured": bool(os.getenv(name))}
                for name in spec["env"]
            ],
            missing=required,
        )
    return result


def settings(db):
    row = db.get(Settings, 1)
    return {**DEFAULTS, **(row.payload if row else {}), "live_enabled": False}
