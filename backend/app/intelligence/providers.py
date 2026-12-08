"""仅访问公开 RSS、官方 API 或服务器明确授权的 TikTok HTTPS 连接器。"""

import asyncio
import hashlib
import ipaddress
import json
import os
import re
import socket
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import quote, urlsplit
from zoneinfo import ZoneInfo

import httpx
from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException

from ..db import SessionLocal, lock_writes
from ..models import now
from .config import SOURCES
from .models import HttpCache


class FeedError(Exception):
    """仅使用可安全显示的固定错误说明，禁止把请求和令牌写入日志。"""


@dataclass
class Item:
    kind: str
    external_id: str
    data_date: date
    payload: dict
    attrs: dict = field(default_factory=dict)


@dataclass
class Batch:
    items: list[Item] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def link(value):
    if not isinstance(value, str) or len(value) > 2000:
        return None
    u = urlsplit(value)
    return (
        value
        if u.scheme == "https" and u.hostname and not u.username and not u.password
        else None
    )


def number(value):
    # 保留缺失值，不能把未提供的比分、点赞或流量变成 0。
    if isinstance(value, bool):
        return None
    try:
        result = float(value)
        return result if result >= 0 and result < 1e16 else None
    except (ValueError, TypeError):
        return None


def instant(value, zone="UTC"):
    if not value:
        return None
    dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if not dt.tzinfo:
        dt = dt.replace(tzinfo=ZoneInfo(zone))
    return dt.astimezone(UTC).replace(tzinfo=None)


class Gateway:
    def __init__(self, client=None):
        self.client = client

    async def request(
        self, method, url, *, params=None, headers=None, body=None, ttl=0, text=False
    ):
        identity = json.dumps([method, url, params, headers, body], sort_keys=True)
        key = hashlib.sha256(identity.encode()).hexdigest()
        if ttl:
            with SessionLocal() as db:
                cached = db.get(HttpCache, key)
                if cached and cached.expires_at > now():
                    return cached.payload["value"]
        own = self.client is None
        client = self.client or httpx.AsyncClient(
            proxy=os.getenv("INTELLIGENCE_HTTPS_PROXY") or None,
            timeout=httpx.Timeout(35, connect=10),
            follow_redirects=False,
            trust_env=False,
        )
        try:
            for attempt in range(3):
                try:
                    async with client.stream(
                        method, url, params=params, headers=headers, json=body
                    ) as response:
                        if response.status_code == 429 or response.status_code >= 500:
                            if attempt < 2:
                                wait = (
                                    min(
                                        20,
                                        max(
                                            1,
                                            int(
                                                response.headers.get("retry-after", "0")
                                            ),
                                        ),
                                    )
                                    if response.headers.get("retry-after", "").isdigit()
                                    else 2**attempt
                                )
                                await asyncio.sleep(wait)
                                continue
                        if response.status_code != 200:
                            raise FeedError(
                                f"数据源返回 HTTP {response.status_code}，请检查授权、配额或地区可用性"
                            )
                        chunks, size = [], 0
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > 12_000_000:
                                raise FeedError("数据源响应超过安全大小限制")
                            chunks.append(chunk)
                        raw = b"".join(chunks).decode("utf-8")
                        result = raw if text else json.loads(raw)
                        break
                except (httpx.TransportError, UnicodeError, json.JSONDecodeError):
                    if attempt == 2:
                        raise FeedError(
                            "数据源连接失败或响应格式无效；保留上次成功数据"
                        ) from None
                    await asyncio.sleep(2**attempt)
            if ttl:
                with SessionLocal() as db:
                    lock_writes(db)
                    row = db.get(HttpCache, key) or HttpCache(id=key)
                    row.payload, row.expires_at = (
                        {"value": result},
                        now() + timedelta(seconds=ttl),
                    )
                    db.add(row)
                    db.commit()
            return result
        finally:
            if own:
                await client.aclose()

    async def get(self, url, **kwargs):
        return await self.request("GET", url, **kwargs)


async def google_trends(gateway, day, options, live=False):
    raw = await gateway.get(
        "https://trends.google.com/trending/rss",
        params={"geo": "US"},
        ttl=1800,
        text=True,
    )
    try:
        root = ElementTree.fromstring(raw)
    except (ElementTree.ParseError, DefusedXmlException):
        raise FeedError("Google Trends RSS 无法解析") from None
    if root.tag != "rss" or root.find("channel") is None:
        raise FeedError("Google Trends 未返回有效 RSS，保留上次成功数据")
    batch = Batch()
    for rank, node in enumerate(root.findall("./channel/item")[:20], 1):
        title = (node.findtext("title") or "").strip()[:300]
        if not title:
            continue

        def field(name, element=node):
            found = element.find("{*}" + name)
            return found.text if found is not None else None

        published = (
            parsedate_to_datetime(node.findtext("pubDate"))
            if node.findtext("pubDate")
            else None
        )
        observed_date = (
            published.astimezone(ZoneInfo("America/New_York")).date()
            if published
            else day
        )
        # RSS 是滚动热门榜；采集日快照不冒充历史完整的每日搜索量。
        traffic = field("approx_traffic")
        news = [
            {
                "title": x.findtext("{*}news_item_title"),
                "url": link(x.findtext("{*}news_item_url")),
            }
            for x in node.findall("{*}news_item")[:3]
        ]
        payload = {
            "keyword": title,
            "translation": None,
            "category": "Unclassified",
            "rank": rank,
            "heat": traffic,
            "heat_unit": "RSS 近似流量区间（非精确搜索量）",
            "change": None,
            "published_at": published.isoformat() if published else None,
            "trend_date": str(observed_date),
            "url": "https://trends.google.com/trends/explore?geo=US&q=" + quote(title),
            "news": news,
        }
        batch.items.append(
            Item(
                "topics",
                hashlib.sha256(title.casefold().encode()).hexdigest(),
                day,
                payload,
                {"keyword": title, "category": "Unclassified"},
            )
        )
    return batch


async def youtube(gateway, day, options, live=False):
    batch = Batch()
    # 全站、体育、娱乐三个榜；相同视频只保存一条，并保留实际榜单成员资格。
    for category, category_id in [
        ("All", None),
        ("Sports", "17"),
        ("Entertainment", "24"),
    ]:
        params = {
            "part": "snippet,statistics",
            "chart": "mostPopular",
            "regionCode": "US",
            "maxResults": 20,
            "key": os.environ["YOUTUBE_API_KEY"],
        }
        if category_id:
            params["videoCategoryId"] = category_id
        data = await gateway.get(
            "https://youtube.googleapis.com/youtube/v3/videos", params=params, ttl=3600
        )
        if not isinstance(data, dict) or not isinstance(data.get("items"), list):
            raise FeedError("YouTube 响应缺少视频列表")
        for rank, item in enumerate(data["items"], 1):
            vid = str(item.get("id", ""))
            if not re.fullmatch(r"[\w-]{6,64}", vid):
                continue
            snippet, stats = item.get("snippet", {}), item.get("statistics", {})
            existing = next((x for x in batch.items if x.external_id == vid), None)
            if existing:
                existing.payload["charts"].append(category)
                continue
            mapped = {
                "17": "Sports",
                "24": "Entertainment",
                "10": "Entertainment",
                "28": "Technology",
            }.get(snippet.get("categoryId"), "Lifestyle")
            payload = {
                "title": str(snippet.get("title", ""))[:500],
                "url": f"https://www.youtube.com/watch?v={vid}",
                "views": number(stats.get("viewCount")),
                "likes": number(stats.get("likeCount")),
                "published_at": snippet.get("publishedAt"),
                "category": mapped,
                "rank": rank,
                "charts": [category],
                "change": None,
                "channel": snippet.get("channelTitle"),
            }
            batch.items.append(Item("social", vid, day, payload, {"category": mapped}))
    return batch


PLAYER_FIELDS = [
    "Points",
    "Assists",
    "Rebounds",
    "ThreePointersMade",
    "ThreePointersAttempted",
    "ThreePointersPercentage",
    "Games",
    "PassingYards",
    "PassingTouchdowns",
    "RushingYards",
    "ReceivingYards",
    "Touchdowns",
    "Minutes",
    "Steals",
    "BlockedShots",
    "Turnovers",
]
TEAM_FIELDS = [
    "Points",
    "Assists",
    "Rebounds",
    "ThreePointersMade",
    "FieldGoalsPercentage",
    "Turnovers",
    "TotalYards",
    "PassingYards",
    "RushingYards",
    "FirstDowns",
    "TimeOfPossession",
]


def player_payload(row):
    return {
        "name": str(
            row.get("Name")
            or (str(row.get("FirstName", "")) + " " + str(row.get("LastName", "")))
        ).strip()[:200],
        "team": row.get("Team"),
        "player_id": str(row.get("PlayerID", "")),
        "stats": {
            key: number(row.get(key))
            for key in PLAYER_FIELDS
            if row.get(key) is not None
        },
    }


def game_item(row, league, day):
    key = row.get("GameID") if league == "nba" else row.get("ScoreID")
    if key is None:
        return None
    dt = (
        instant(row.get("DateTimeUTC"))
        if row.get("DateTimeUTC")
        else instant(row.get("DateTime"), "America/New_York")
    )
    game_day = (
        dt.replace(tzinfo=UTC).astimezone(ZoneInfo("America/New_York")).date()
        if dt
        else day
    )
    status = row.get("Status") or ("Final" if row.get("IsOver") else "Unknown")
    # 未开赛或延期时不得把供应商占位的 0:0 显示成赛果。
    scores_valid = status in {"Final", "F/OT", "InProgress", "Suspended"}
    home_key, away_key = (
        ("HomeTeamScore", "AwayTeamScore")
        if league == "nba"
        else ("HomeScore", "AwayScore")
    )
    payload = {
        "home": row.get("HomeTeam"),
        "away": row.get("AwayTeam"),
        "home_score": number(row.get(home_key)) if scores_valid else None,
        "away_score": number(row.get(away_key)) if scores_valid else None,
        "game_status": status,
        "starts_at": dt.replace(tzinfo=UTC).isoformat() if dt else None,
        "season": row.get("Season"),
        "week": row.get("Week"),
        "url": SOURCES[league]["url"],
        "players": [],
        "team_stats": [],
        "detail_status": "尚未采集技术统计",
    }
    return Item(
        "games", str(key), game_day, payload, {"league": league, "starts_at": dt}
    )


async def sports(gateway, day, options, live=False, league="nba"):
    base = f"https://api.sportsdata.io/v3/{league}"
    headers = {
        "Ocp-Apim-Subscription-Key": os.environ[f"SPORTSDATAIO_{league.upper()}_KEY"]
    }

    async def get(path, ttl=3600):
        return await gateway.get(base + path, headers=headers, ttl=ttl)

    batch = Batch()
    dates = [day + timedelta(days=i) for i in ([-1, 0] if live else range(-7, 8))]
    for target in dates:
        endpoint = "GamesByDate" if league == "nba" else "ScoresByDate"
        rows = await get(
            f"/scores/json/{endpoint}/{target}", 300 if target <= day else 3600
        )
        if not isinstance(rows, list):
            raise FeedError("体育接口未返回比赛列表，请检查 API 套餐")
        for row in rows:
            item = game_item(row, league, target)
            if item:
                batch.items.append(item)
    if live:
        return batch
    # 由供应商决定赛季，避免跨年和休赛期猜错赛季。
    season = await get("/scores/json/CurrentSeason")
    if not isinstance(season, (int, str)) or not re.fullmatch(r"\d{4}", str(season)):
        raise FeedError("体育接口没有提供有效的当前赛季")
    teams = {}

    async def optional(path, ttl=3600):
        try:
            value = await get(path, ttl)
            return value
        except FeedError:
            batch.warnings.append("部分排名、新闻或技术统计未取得授权或暂时不可用")
            return []

    for row in await optional("/scores/json/Teams", 86400):
        key = str(row.get("Key") or row.get("TeamID"))
        teams[key] = {
            "name": " ".join(str(row.get(k) or "") for k in ["City", "Name"]).strip(),
            "key": key,
            "logo": link(row.get("WikipediaLogoUrl")),
            "conference": row.get("Conference"),
            "division": row.get("Division"),
            "standing": None,
            "season": season,
            "url": SOURCES[league]["url"],
        }
    for row in await optional(f"/scores/json/Standings/{season}"):
        key = str(row.get("Key") or row.get("Team"))
        team = teams.setdefault(
            key,
            {
                "name": row.get("Name") or key,
                "key": key,
                "logo": None,
                "url": SOURCES[league]["url"],
            },
        )
        team.update(
            conference=row.get("Conference"),
            division=row.get("Division"),
            season=season,
            standing={
                k: row.get(k)
                for k in [
                    "Wins",
                    "Losses",
                    "Ties",
                    "Percentage",
                    "ConferenceRank",
                    "DivisionRank",
                    "StreakDescription",
                    "Conference",
                    "Division",
                ]
            },
        )
    batch.items.extend(
        Item("teams", key, day, payload, {"league": league})
        for key, payload in teams.items()
    )
    for row in await optional(f"/stats/json/PlayerSeasonStats/{season}", 3600):
        if row.get("PlayerID") is not None:
            payload = player_payload(row)
            payload.update(
                season=season,
                url=SOURCES[league]["url"],
                stats_basis="赛季累计；百分比字段按供应商原值",
            )
            batch.items.append(
                Item("players", str(row["PlayerID"]), day, payload, {"league": league})
            )
    for row in (await optional("/news-rotoballer/json/RotoBallerPremiumNews", 3600))[
        :50
    ]:
        if row.get("NewsID") is not None:
            batch.items.append(
                Item(
                    "news",
                    str(row["NewsID"]),
                    day,
                    {
                        "title": str(row.get("Title", ""))[:500],
                        "url": link(row.get("Url")),
                        "team": row.get("Team"),
                        "player_id": row.get("PlayerID"),
                        "published_at": row.get("Updated"),
                        "time_zone": "America/New_York",
                    },
                    {"league": league},
                )
            )
    # 详情随采集落库，页面读取不直接调用付费 API。
    for item in batch.items:
        if (
            item.kind != "games"
            or item.data_date < day - timedelta(days=1)
            or item.data_date > day
            or item.payload["game_status"] not in {"Final", "F/OT", "InProgress"}
        ):
            continue
        endpoint = "BoxScore" if league == "nba" else "BoxScoreByScoreIDV3"
        box = await optional(f"/stats/json/{endpoint}/{item.external_id}", 300)
        if isinstance(box, dict):
            item.payload["players"] = [
                player_payload(x) for x in box.get("PlayerGames", [])
            ]
            item.payload["team_stats"] = [
                {
                    "team": x.get("Team"),
                    "stats": {k: x.get(k) for k in TEAM_FIELDS if x.get(k) is not None},
                }
                for x in box.get("TeamGames", [])
            ]
            item.payload["detail_status"] = (
                "已采集"
                if item.payload["players"] or item.payload["team_stats"]
                else "数据源暂未提供技术统计"
            )
    return batch


async def nfl(gateway, day, options, live=False):
    return await sports(gateway, day, options, live, "nfl")


async def nba(gateway, day, options, live=False):
    return await sports(gateway, day, options, live, "nba")


async def tiktok(gateway, day, options, live=False):
    # TikTok 普通 Display API 不提供全美热门榜；只接受有合法榜单使用权的服务器连接器。
    url = os.environ["TIKTOK_FEED_URL"]
    u = urlsplit(url)
    allowed = os.getenv("INTELLIGENCE_FEED_HOSTS", "").split(",")
    if (
        u.scheme != "https"
        or not u.hostname
        or u.hostname not in allowed
        or u.port not in (None, 443)
        or u.username
        or u.password
        or u.query
        or u.fragment
    ):
        raise FeedError(
            "TikTok 连接器必须使用服务器白名单内的 HTTPS 地址，不得包含令牌参数"
        )
    try:
        addresses = await asyncio.to_thread(socket.getaddrinfo, u.hostname, 443)
        if not addresses or any(
            not ipaddress.ip_address(x[4][0]).is_global for x in addresses
        ):
            raise FeedError("TikTok 连接器不能访问内网地址")
    except OSError:
        raise FeedError("TikTok 连接器域名不可解析") from None
    data = await gateway.get(
        url,
        headers={"Authorization": "Bearer " + os.environ["TIKTOK_FEED_TOKEN"]},
        ttl=3600,
    )
    if (
        not isinstance(data, dict)
        or data.get("region") != "US"
        or data.get("data_date") != str(day)
        or not isinstance(data.get("items"), list)
    ):
        raise FeedError("TikTok 连接器必须返回 US 地区、采集日期及 items 列表")
    batch = Batch()
    for i, row in enumerate(data["items"][:50], 1):
        url = link(row.get("url"))
        if (
            not url
            or urlsplit(url).hostname not in {"www.tiktok.com", "tiktok.com"}
            or not row.get("id")
        ):
            continue
        payload = {
            "title": str(row.get("title", ""))[:500],
            "url": url,
            "views": number(row.get("views")),
            "likes": number(row.get("likes")),
            "published_at": row.get("published_at"),
            "category": "Unclassified",
            "rank": i,
            "change": None,
            "charts": ["US"],
        }
        batch.items.append(
            Item(
                "social",
                str(row["id"])[:160],
                day,
                payload,
                {"category": "Unclassified"},
            )
        )
    return batch


COLLECTORS = {
    "google_trends": google_trends,
    "nfl": nfl,
    "nba": nba,
    "youtube": youtube,
    "tiktok": tiktok,
}
