from datetime import date, datetime

from sqlalchemy import JSON, Date, DateTime, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ..models import now


class Observation:
    id: Mapped[int] = mapped_column(primary_key=True)
    source: Mapped[str] = mapped_column(String(32))
    external_id: Mapped[str] = mapped_column(String(160))
    data_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(24), default="observed")
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Topic(Observation, Base):
    __tablename__ = "us_trending_topics"
    keyword: Mapped[str] = mapped_column(String(300), index=True)
    category: Mapped[str] = mapped_column(
        String(48), index=True, default="Unclassified"
    )
    __table_args__ = (UniqueConstraint("source", "external_id", "data_date"),)


class Game(Observation, Base):
    __tablename__ = "sports_games"
    league: Mapped[str] = mapped_column(String(8))
    starts_at: Mapped[datetime | None] = mapped_column(DateTime)
    __table_args__ = (
        UniqueConstraint("source", "external_id"),
        Index("ix_games_league_start", "league", "starts_at"),
    )


class Team(Observation, Base):
    __tablename__ = "sports_teams"
    league: Mapped[str] = mapped_column(String(8), index=True)
    __table_args__ = (UniqueConstraint("source", "external_id", "data_date"),)


class Player(Observation, Base):
    __tablename__ = "sports_players"
    league: Mapped[str] = mapped_column(String(8), index=True)
    __table_args__ = (UniqueConstraint("source", "external_id", "data_date"),)


class Social(Observation, Base):
    __tablename__ = "social_trending_content"
    category: Mapped[str] = mapped_column(String(48), index=True)
    __table_args__ = (UniqueConstraint("source", "external_id", "data_date"),)


class News(Observation, Base):
    __tablename__ = "sports_news"
    league: Mapped[str] = mapped_column(String(8), index=True)
    __table_args__ = (UniqueConstraint("source", "external_id", "data_date"),)


class Report(Observation, Base):
    __tablename__ = "daily_market_reports"
    input_hash: Mapped[str] = mapped_column(String(64))
    __table_args__ = (UniqueConstraint("data_date"),)


class Source(Base):
    __tablename__ = "data_source_configs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    options: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(24), default="unconfigured")
    message: Mapped[str] = mapped_column(Text, default="尚未接入")
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_full_success_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Settings(Base):
    __tablename__ = "intelligence_settings"
    id: Mapped[int] = mapped_column(primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Job(Base):
    __tablename__ = "intelligence_jobs"
    id: Mapped[int] = mapped_column(primary_key=True)
    unique_key: Mapped[str] = mapped_column(String(100), unique=True)
    kind: Mapped[str] = mapped_column(String(16))
    data_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime)
    owner: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class Log(Base):
    __tablename__ = "data_collection_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(index=True)
    source: Mapped[str] = mapped_column(String(32), index=True)
    data_date: Mapped[date] = mapped_column(Date, index=True)
    status: Mapped[str] = mapped_column(String(24))
    message: Mapped[str] = mapped_column(Text)
    count: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=now, onupdate=now)


class HttpCache(Base):
    __tablename__ = "intelligence_http_cache"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    payload: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime, index=True)
