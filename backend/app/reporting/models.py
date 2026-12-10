from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base
from ..models import now


class Operator(Base):
    __tablename__ = "reporting_operators"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=True)
    start_date: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class Project(Base):
    __tablename__ = "reporting_projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    enabled: Mapped[bool] = mapped_column(default=True)
    start_date: Mapped[date] = mapped_column(Date)
    version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class Member(Base):
    __tablename__ = "reporting_project_members"
    project_id: Mapped[int] = mapped_column(
        ForeignKey("reporting_projects.id"), primary_key=True
    )
    operator_id: Mapped[int] = mapped_column(
        ForeignKey("reporting_operators.user_id"), primary_key=True
    )
    enabled: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(default=now)


class Policy(Base):
    __tablename__ = "reporting_roi_policies"
    __table_args__ = (
        CheckConstraint(
            "breakeven_roi >= 1 AND breakeven_roi <= 1000", name="reporting_roi_range"
        ),
        Index(
            "ix_reporting_policy_scope_date",
            "project_id",
            "operator_id",
            "effective_date",
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    operator_id: Mapped[int | None] = mapped_column(
        ForeignKey("reporting_operators.user_id")
    )
    project_id: Mapped[int | None] = mapped_column(ForeignKey("reporting_projects.id"))
    # 同日允许新增修订，按生效日期、ID选择最新一版；从不覆盖旧配置。
    effective_date: Mapped[date] = mapped_column(Date)
    breakeven_roi: Mapped[Decimal] = mapped_column(Numeric(10, 6))
    note: Mapped[str] = mapped_column(String(500), default="")
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=now)


class ReportingSettings(Base):
    __tablename__ = "reporting_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="reporting_settings_singleton"),
        CheckConstraint(
            "usd_to_cny > 0 AND usd_to_cny <= 1000", name="reporting_cny_rate_range"
        ),
    )
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    usd_to_cny: Mapped[Decimal] = mapped_column(Numeric(10, 6))
    version: Mapped[int]


class DailyReport(Base):
    __tablename__ = "operator_daily_reports"
    __table_args__ = (
        UniqueConstraint(
            "project_id",
            "operator_id",
            "data_date",
            name="uq_reporting_project_operator_date",
        ),
        CheckConstraint(
            "status IN ('saved','skipped','deleted')", name="reporting_status"
        ),
        CheckConstraint(
            "revenue_cents IS NULL OR revenue_cents >= 0", name="reporting_revenue"
        ),
        CheckConstraint(
            "ad_spend_cents IS NULL OR ad_spend_cents >= 0", name="reporting_spend"
        ),
        CheckConstraint("orders IS NULL OR orders >= 0", name="reporting_orders"),
        CheckConstraint(
            "checkout_count IS NULL OR checkout_count >= 0", name="reporting_checkout"
        ),
        CheckConstraint(
            "status != 'saved' OR (revenue_cents IS NOT NULL AND ad_spend_cents IS NOT NULL AND orders IS NOT NULL)",
            name="reporting_saved_values",
        ),
        Index("ix_reporting_date_status", "data_date", "status"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    operator_id: Mapped[int] = mapped_column(ForeignKey("reporting_operators.user_id"))
    data_date: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(12))
    revenue_cents: Mapped[int | None] = mapped_column(BigInteger)
    ad_spend_cents: Mapped[int | None] = mapped_column(BigInteger)
    orders: Mapped[int | None]
    checkout_count: Mapped[int | None]
    note: Mapped[str] = mapped_column(String(500), default="")
    roi_snapshot: Mapped[Decimal | None] = mapped_column(Numeric(10, 6))
    project_id: Mapped[int] = mapped_column(
        ForeignKey("reporting_projects.id"), index=True
    )
    policy_id: Mapped[int | None] = mapped_column(
        ForeignKey("reporting_roi_policies.id")
    )
    version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(default=now)
    updated_at: Mapped[datetime] = mapped_column(default=now, onupdate=now)


class Audit(Base):
    __tablename__ = "reporting_audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    project_id: Mapped[int | None] = mapped_column(
        ForeignKey("reporting_projects.id"), index=True
    )
    operator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(32))
    data_date: Mapped[date | None] = mapped_column(Date)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(default=now, index=True)
