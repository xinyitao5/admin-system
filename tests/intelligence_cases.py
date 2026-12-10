"""仅由 pytest 在临时数据库中执行。所有测试响应均为明确的人工测试夹具。"""

import asyncio
import copy
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
from sqlalchemy import func, select

from backend.app.db import SessionLocal, lock_writes
from backend.app.intelligence import providers, service
from backend.app.intelligence.config import (
    SECTIONS,
    initialize,
    market_date,
    source_view,
)
from backend.app.intelligence.models import (
    Game,
    Job,
    Log,
    Player,
    Report,
    Social,
    Source,
    Team,
    Topic,
)
from backend.app.intelligence.providers import FeedError, Gateway, Item
from backend.app.intelligence.scheduler import claim, enqueue, plan
from backend.app.models import now

DAY = market_date()


def setup():
    with SessionLocal() as db:
        lock_writes(db)
        initialize(db)
        db.commit()


def job():
    with SessionLocal() as db:
        lock_writes(db)
        row = enqueue(db, "manual", DAY, "fixture-job")
        db.commit()
        return row


class FixtureGateway:
    def __init__(self):
        self.calls = []

    async def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        if "trends.google.com" in url:
            return """<rss xmlns:ht="https://trends.google.com/trending/rss"><channel><item><title>Fixture Keyword</title><pubDate>Mon, 07 Dec 2026 19:00:00 -0500</pubDate><ht:approx_traffic>20K+</ht:approx_traffic></item></channel></rss>"""
        if "youtube.googleapis.com" in url:
            return {
                "items": [
                    {
                        "id": "fixture1234",
                        "snippet": {
                            "title": "测试夹具视频，非真实热门",
                            "categoryId": "17",
                            "publishedAt": "2026-12-07T20:00:00Z",
                        },
                        "statistics": {"viewCount": "100"},
                    }
                ]
            }
        if url.endswith("CurrentSeason"):
            return 2026
        if url.endswith("Teams"):
            return [
                {
                    "Key": "TEST",
                    "TeamID": 99,
                    "City": "Fixture",
                    "Name": "Team",
                    "Conference": "East",
                    "Division": "Test",
                }
            ]
        if "/Standings/" in url:
            return [
                {
                    "Key": "TEST",
                    "Conference": "East",
                    "Division": "Test",
                    "Wins": 2,
                    "Losses": 1,
                    "ConferenceRank": 1,
                    "DivisionRank": 1,
                }
            ]
        if "/PlayerSeasonStats/" in url:
            return [
                {
                    "PlayerID": 101,
                    "Name": "Fixture Player",
                    "Team": "TEST",
                    "Points": 50,
                    "Assists": 10,
                    "Rebounds": 20,
                    "ThreePointersMade": 5,
                    "PassingYards": 200,
                }
            ]
        if "RotoBallerPremiumNews" in url:
            return [
                {
                    "NewsID": 1,
                    "Title": "明确的测试新闻夹具",
                    "Url": "https://example.com/fixture",
                    "Team": "TEST",
                    "PlayerID": 101,
                }
            ]
        if "BoxScore" in url:
            return {
                "PlayerGames": [
                    {
                        "PlayerID": 101,
                        "Name": "Fixture Player",
                        "Team": "TEST",
                        "Points": 20,
                    }
                ],
                "TeamGames": [{"Team": "TEST", "Points": 100}],
            }
        if "/GamesByDate/" in url or "/ScoresByDate/" in url:
            if not url.endswith(str(DAY)):
                return []
            return [
                {
                    "GameID": 10,
                    "ScoreID": 11,
                    "DateTimeUTC": str(DAY) + "T20:00:00",
                    "Status": "Final",
                    "AwayTeam": "TEST",
                    "HomeTeam": "FIX",
                    "HomeTeamScore": 100,
                    "AwayTeamScore": 99,
                    "HomeScore": 21,
                    "AwayScore": 20,
                    "Season": 2026,
                }
            ]
        raise AssertionError("未预期的数据端点：" + url)


async def collectors():
    gateway = FixtureGateway()
    os.environ.update(
        YOUTUBE_API_KEY="fixture-not-a-real-key",
        SPORTSDATAIO_NBA_KEY="fixture-not-a-real-key",
        SPORTSDATAIO_NFL_KEY="fixture-not-a-real-key",
    )
    with SessionLocal() as db:
        lock_writes(db)
        for source in ["google_trends", "youtube", "nfl", "nba"]:
            batch = await providers.COLLECTORS[source](gateway, DAY, {})
            service.persist(db, source, batch.items)
            service.persist(db, source, batch.items)
        db.commit()
        assert db.scalar(select(func.count()).select_from(Topic)) == 1
        assert db.scalar(select(func.count()).select_from(Social)) == 1
        social = db.scalar(select(Social))
        assert social.payload["likes"] is None and len(social.payload["charts"]) == 3
        assert db.scalar(select(func.count()).select_from(Game)) == 2
        assert db.scalar(select(func.count()).select_from(Team)) == 2
        assert db.scalar(select(func.count()).select_from(Player)) == 2
        games = list(db.scalars(select(Game)))
        assert all(g.payload["players"][0]["stats"]["Points"] == 20 for g in games)
        assert any("BoxScoreByScoreIDV3/11" in url for url, _ in gateway.calls)
        assert db.scalar(select(Topic)).payload["change"] is None


async def retry_cache():
    calls = []

    async def respond(request):
        calls.append(request)
        return (
            httpx.Response(429, headers={"retry-after": "0"})
            if len(calls) == 1
            else httpx.Response(200, json={"value": "fixture"})
        )

    original_sleep = asyncio.sleep

    async def no_wait(_):
        pass

    providers.asyncio.sleep = no_wait
    try:
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            gateway = Gateway(client)
            a = await gateway.get("https://example.com/fixture", ttl=60)
            b = await gateway.get("https://example.com/fixture", ttl=60)
            assert a == b == {"value": "fixture"} and len(calls) == 2

        async def broken(request):
            raise httpx.ConnectError("fixture-secret-must-not-leak", request=request)

        async with httpx.AsyncClient(transport=httpx.MockTransport(broken)) as client:
            try:
                await Gateway(client).get("https://example.com/fixture")
                raise AssertionError("应拒绝错误响应")
            except FeedError as exc:
                assert "fixture-secret" not in str(exc)
    finally:
        providers.asyncio.sleep = original_sleep


def queue():
    with SessionLocal() as db:
        lock_writes(db)
        at = datetime(2026, 12, 8, 0, 0, tzinfo=UTC)
        plan(db, at)
        plan(db, at)
        assert db.scalar(select(func.count()).select_from(Job)) == 2
        row = db.scalar(select(Job).where(Job.kind == "daily"))
        assert (
            row.unique_key == "daily:2026-12-08" and str(row.data_date) == "2026-12-07"
        )
        row.data_date = DAY  # 领取测试使用当前日，避免被过期任务保护拒绝。
        first = claim(db, "first-worker")
        assert first.status == "running"
        db.commit()
    with SessionLocal() as db:
        lock_writes(db)
        assert claim(db, "second-worker") is None
        row = db.get(Job, first.id)
        row.lease_until = now() - timedelta(seconds=1)
        db.flush()
        recovered = claim(db, "second-worker")
        assert recovered.id == first.id and recovered.attempts == 2
        db.commit()


def timezone():
    assert providers.instant("2026-07-01T20:00:00", "America/New_York") == datetime(
        2026, 7, 2, 0
    )
    assert providers.instant("2026-12-01T20:00:00", "America/New_York") == datetime(
        2026, 12, 2, 1
    )
    scheduled = providers.game_item(
        {"GameID": 1, "Status": "Scheduled", "HomeTeamScore": 0, "AwayTeamScore": 0},
        "nba",
        DAY,
    )
    assert (
        scheduled.payload["home_score"] is None and scheduled.attrs["starts_at"] is None
    )
    assert providers.number(None) is None and providers.number("nan") is None


async def failure_retains_data():
    old = now() - timedelta(days=1)
    with SessionLocal() as db:
        lock_writes(db)
        service.persist(
            db,
            "google_trends",
            [
                Item(
                    "topics",
                    "fixture-topic",
                    DAY,
                    {"keyword": "Fixture", "heat": "20K+", "rank": 1},
                    {"keyword": "Fixture", "category": "Unclassified"},
                )
            ],
        )
        row = db.get(Source, "google_trends")
        row.last_success_at, row.status = old, "ready"
        db.commit()

    async def broken(*args, **kwargs):
        raise FeedError("测试：供应商不可用")

    service.COLLECTORS["google_trends"] = broken
    assert not await service.collect_source(job(), "google_trends", FixtureGateway())
    with SessionLocal() as db:
        source = db.get(Source, "google_trends")
        assert source.status == "error" and source.last_success_at == old
        assert db.scalar(select(Topic)).payload["heat"] == "20K+"
        assert db.scalar(select(Log)).status == "error"


async def ai():
    os.environ.update(
        OPENAI_API_KEY="fixture-not-a-real-key", OPENAI_MODEL="fixture-model"
    )
    await collectors()
    with SessionLocal() as db:
        lock_writes(db)
        db.get(Source, "openai").enabled = True
        service.persist(
            db,
            "nfl",
            [
                Item(
                    "games",
                    "fixture-upcoming",
                    DAY + timedelta(days=1),
                    {
                        "away": "TEST",
                        "home": "FUTURE",
                        "game_status": "Scheduled",
                        "season": 2026,
                    },
                    {"league": "nfl"},
                )
            ],
        )
        evidence = service.evidence_for(db, DAY)
        assert any(e["external_id"] == "fixture-upcoming" for e in evidence)
        db.commit()
    ref = next(x["ref"] for x in evidence if x["kind"] == "topics")
    value = {
        "sections": [
            {
                "title": title,
                "claims": [
                    {
                        "text": "测试关键词受到关注，持续性需要继续观察。",
                        "keywords": ["Fixture Keyword"],
                        "sources": [
                            next(
                                (
                                    e["ref"]
                                    for e in evidence
                                    if e.get("league")
                                    == ("nfl" if title == SECTIONS[2] else "nba")
                                    and e["external_id"] != "fixture-upcoming"
                                ),
                                ref,
                            )
                        ]
                        if title in {SECTIONS[2], SECTIONS[3]}
                        else [ref],
                        "insufficient": False,
                    }
                ],
            }
            for title in SECTIONS
        ],
        "translations": [{"ref": ref, "zh": "测试关键词", "category": "Technology"}],
    }

    class AI:
        calls = 0

        async def request(self, method, url, **kwargs):
            self.calls += 1
            assert kwargs["body"]["store"] is False
            assert kwargs["body"]["text"]["format"]["strict"] is True
            assert "最值得关注的比赛" in kwargs["body"]["instructions"]
            return {
                "status": "completed",
                "output": [
                    {"content": [{"type": "output_text", "text": json.dumps(value)}]}
                ],
            }

    gateway = AI()
    assert await service.generate_report(job(), gateway)
    assert await service.generate_report(job(), gateway)
    assert gateway.calls == 1
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Report)) == 1
        assert db.scalar(select(Topic)).payload["translation"] == "测试关键词"
    forged = copy.deepcopy(value)
    forged["sections"][0]["claims"][0]["text"] = "虚构比分987654321"
    try:
        service.validate_report(forged, evidence, ["Technology"])
        raise AssertionError("应拒绝无证据数字")
    except FeedError:
        pass
    search_only = copy.deepcopy(value)
    search_only["sections"][2]["claims"][0].update(
        text="搜索条目反映部分橄榄球关注，缺少赛况记录。", sources=[ref]
    )
    rss_evidence = copy.deepcopy(evidence)
    next(e for e in rss_evidence if e["ref"] == ref)["news"] = [
        {"title": "NFL fixture"}
    ]
    assert service.validate_report(search_only, rss_evidence, ["Technology"])
    search_only["sections"][2]["claims"][0]["text"] = "搜索结果中的比分是20比19。"
    try:
        service.validate_report(search_only, rss_evidence, ["Technology"])
        raise AssertionError("只有搜索证据时应拒绝赛事数字")
    except FeedError:
        pass
    forged["sections"][0]["claims"][0].update(text="无来源结论", sources=["missing:0"])
    try:
        service.validate_report(forged, evidence, ["Technology"])
        raise AssertionError("应拒绝无效来源")
    except FeedError:
        pass


async def unconfigured():
    for name in [
        "OPENAI_API_KEY",
        "YOUTUBE_API_KEY",
        "SPORTSDATAIO_NFL_KEY",
        "SPORTSDATAIO_PRODUCTION",
    ]:
        os.environ.pop(name, None)
    with SessionLocal() as db:
        lock_writes(db)
        row = db.get(Source, "openai")
        row.enabled = True
        assert source_view(row)["status"] == "unconfigured"
        assert "env" not in source_view(row)
        db.commit()

    class Never:
        async def get(self, *args, **kwargs):
            raise AssertionError("缺少授权不得请求 API")

    assert await service.generate_report(job(), Never())
    os.environ.update(
        OPENAI_API_KEY="fixture-not-a-real-key", OPENAI_MODEL="fixture-model"
    )
    with SessionLocal() as db:
        row = db.get(Source, "openai")
        row.enabled, row.status, row.last_success_at = (
            True,
            "ready",
            now() - timedelta(hours=3),
        )
        assert (
            source_view(row)["status"] == "ready"
        )  # 日报不会被当成每小时数据错误标记过期。
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(Game)) == 0
        assert db.get(Source, "nfl") is None


async def social_history():
    with SessionLocal() as db:
        lock_writes(db)
        service.persist(
            db,
            "youtube",
            [
                Item(
                    "social",
                    "fixture",
                    DAY - timedelta(days=1),
                    {"views": 100},
                    {"category": "Sports"},
                )
            ],
        )
        db.flush()
        service.persist(
            db,
            "youtube",
            [Item("social", "fixture", DAY, {"views": 150}, {"category": "Sports"})],
        )
        db.commit()
        row = db.scalar(select(Social).where(Social.data_date == DAY))
        assert row.payload["change"] is None
        assert row.payload["views"] == 150
        assert db.scalar(select(func.count()).select_from(Social)) == 2


async def worker_success():
    from backend.app.intelligence import scheduler
    from backend.app.intelligence.models import Settings

    with SessionLocal() as db:
        lock_writes(db)
        db.get(Settings, 1).payload = {"enabled": False}
        for source in ("nba", "nfl", "youtube", "tiktok"):
            db.add(
                Source(
                    id=source,
                    enabled=True,
                    options={},
                    status="ready",
                    message="旧配置",
                )
            )
        db.commit()
    current = job()

    gateway = FixtureGateway()

    async def execute_fixture(value):
        return await service.execute(value, gateway)

    scheduler.execute = execute_fixture
    await scheduler.tick()
    with SessionLocal() as db:
        assert db.get(Job, current.id).status == "success"
        assert db.scalar(select(func.count()).select_from(Topic)) == 1
        assert db.get(Source, "google_trends").last_full_success_at is not None
        assert db.scalar(select(func.count()).select_from(Log)) == 2
        assert len(gateway.calls) == 1 and "trends.google.com" in gateway.calls[0][0]


async def worker_retry():
    from backend.app.intelligence import scheduler
    from backend.app.intelligence.models import Settings

    with SessionLocal() as db:
        lock_writes(db)
        db.get(Settings, 1).payload = {"enabled": False}
        db.commit()
    current = job()

    async def fail(value):
        return False

    scheduler.execute = fail
    for attempt in range(3):
        await scheduler.tick()
        with SessionLocal() as db:
            lock_writes(db)
            row = db.get(Job, current.id)
            assert row.attempts == attempt + 1
            assert row.status == ("failed" if attempt == 2 else "retry")
            row.available_at = now() - timedelta(seconds=1)
            db.commit()


def reschedule():
    with SessionLocal() as db:
        lock_writes(db)
        for target in [DAY, DAY + timedelta(days=1)]:
            service.persist(
                db,
                "nba",
                [
                    Item(
                        "games",
                        "fixture-rescheduled",
                        target,
                        {"game_status": "Scheduled", "players": [], "team_stats": []},
                        {"league": "nba", "starts_at": None},
                    )
                ],
            )
        db.commit()
        assert db.scalar(select(func.count()).select_from(Game)) == 1
        assert db.scalar(select(Game)).data_date == DAY + timedelta(days=1)


async def expired_and_retention():
    from backend.app.intelligence import scheduler
    from backend.app.intelligence.models import Settings

    with SessionLocal() as db:
        lock_writes(db)
        db.get(Settings, 1).payload = {"enabled": False}
        expired = enqueue(db, "manual", DAY - timedelta(days=1), "fixture-expired")
        service.persist(
            db,
            "youtube",
            [
                Item(
                    "social",
                    "fixture-expired",
                    DAY - timedelta(days=40),
                    {"views": 100},
                    {"category": "Sports"},
                )
            ],
        )
        db.add(
            Report(
                source="openai",
                external_id="fixture-old",
                data_date=DAY - timedelta(days=40),
                input_hash="fixture",
                status="ready",
                payload={"evidence": []},
            )
        )
        db.commit()
    await scheduler.tick()
    with SessionLocal() as db:
        assert db.get(Job, expired.id).status == "failed"
        assert db.scalar(select(Log)).status == "expired"
        assert db.scalar(select(func.count()).select_from(Social)) == 0
        assert db.scalar(select(func.count()).select_from(Report)) == 0


def live_plan():
    from backend.app.intelligence.models import Settings

    utc = datetime.fromisoformat(f"{DAY}T03:00:00+00:00")
    with SessionLocal() as db:
        lock_writes(db)
        db.get(Settings, 1).payload = {
            "enabled": True,
            "daily_time": "23:59",
            "refresh_enabled": False,
            "live_enabled": True,
        }
        service.persist(
            db,
            "nba",
            [
                Item(
                    "games",
                    "fixture-live",
                    DAY,
                    {"game_status": "InProgress"},
                    {
                        "league": "nba",
                        "starts_at": utc.replace(tzinfo=None) - timedelta(hours=1),
                    },
                )
            ],
        )
        db.flush()
        plan(db, utc)
        plan(db, utc)
        assert (
            db.scalar(select(func.count()).select_from(Job).where(Job.kind == "live"))
            == 0
        )
        legacy = enqueue(db, "live", DAY, "old-live-job")
        assert claim(db, "fixture-worker") is None
        assert legacy.status == "skipped"
        assert db.scalar(select(Log)).message == "比分采集已移除，跳过旧任务"
        db.commit()


async def lease_fence():
    current = job()
    current.owner = "old-worker"
    with SessionLocal() as db:
        lock_writes(db)
        stored = db.get(Job, current.id)
        stored.status, stored.owner, stored.lease_until = (
            "running",
            "new-worker",
            now() + timedelta(minutes=3),
        )
        db.commit()
    gateway = FixtureGateway()
    assert not await service.collect_source(current, "google_trends", gateway)
    assert gateway.calls == []


def rolling_snapshot():
    def keyword(value):
        return Item(
            "topics",
            value,
            DAY,
            {"keyword": value, "rank": 1},
            {"keyword": value, "category": "Unclassified"},
        )

    with SessionLocal() as db:
        lock_writes(db)
        service.persist(
            db, "google_trends", [keyword("fixture-left"), keyword("fixture-kept")]
        )
        db.commit()
        old = db.scalar(select(Topic).where(Topic.external_id == "fixture-left"))
        timestamp = old.updated_at
    with SessionLocal() as db:
        lock_writes(db)
        service.persist(
            db, "google_trends", [keyword("fixture-kept"), keyword("fixture-new")]
        )
        db.commit()
        active = list(db.scalars(select(Topic).where(Topic.status == "observed")))
        assert {x.external_id for x in active} == {"fixture-kept", "fixture-new"}
        old = db.scalar(select(Topic).where(Topic.external_id == "fixture-left"))
        assert old.status == "archived" and old.updated_at == timestamp
        assert all(
            e["keyword"] != "fixture-left" for e in service.evidence_for(db, DAY)
        )


if __name__ == "__main__":
    setup()
    result = globals()[sys.argv[1]]()
    if result is not None:
        asyncio.run(result)
