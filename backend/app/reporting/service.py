from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select

from ..models import User
from .models import Audit, DailyReport, Member, Operator, Policy, Project

CENT = Decimal("0.01")


def today():
    return datetime.now(ZoneInfo("Asia/Shanghai")).date()


def stamp(value):
    return value.replace(tzinfo=UTC).isoformat() if value else None


def amount(cents):
    return Decimal(cents) / 100 if cents is not None else None


def fixed(value, places=CENT):
    if value is None:
        return None
    rounded = value.quantize(places, rounding=ROUND_HALF_UP)
    return str(rounded if rounded else rounded.copy_abs())


def select_policy(rows, project_id, operator_id, day):
    for project_scope, scope in (
        (project_id, operator_id),
        (project_id, None),
        (None, operator_id),
        (None, None),
    ):
        row = next(
            (
                r
                for r in rows
                if r.project_id == project_scope
                and r.operator_id == scope
                and r.effective_date <= day
            ),
            None,
        )
        if row:
            return row
    return None


def roi_for(db, project_id, operator_id, day):
    for project_scope, scope in (
        (project_id, operator_id),
        (project_id, None),
        (None, operator_id),
        (None, None),
    ):
        row = db.scalar(
            select(Policy)
            .where(
                Policy.project_id == project_scope,
                Policy.operator_id == scope,
                Policy.effective_date <= day,
            )
            .order_by(Policy.effective_date.desc(), Policy.id.desc())
            .limit(1)
        )
        if row:
            return row
    return None


def estimated_profit(revenue, spend, roi):
    if revenue == 0:
        return -spend if spend else Decimal(0)
    if roi is None:
        return None
    return (revenue - spend * roi).quantize(CENT, rounding=ROUND_HALF_UP)


def metrics(revenue, spend, orders, roi, checkout=None):
    profit = estimated_profit(revenue, spend, roi)
    return {
        "revenue_usd": fixed(revenue),
        "ad_spend_usd": fixed(spend),
        "orders": orders,
        "roas": fixed(revenue / spend, Decimal("0.0001")) if spend else None,
        "aov_usd": fixed(revenue / orders) if orders else None,
        "estimated_profit_usd": fixed(profit),
        "estimated_margin_percent": fixed(profit / revenue * 100)
        if profit is not None and revenue
        else None,
        "checkout_count": checkout,
        "success_percent": fixed(Decimal(orders) / checkout * 100)
        if checkout
        else None,
    }


def present(row):
    result = {
        "id": row.id,
        "operator_id": row.operator_id,
        "project_id": row.project_id,
        "data_date": str(row.data_date),
        "status": row.status,
        "version": row.version,
        "note": row.note,
        "breakeven_roi": fixed(row.roi_snapshot, Decimal("0.000001")),
        "policy_id": row.policy_id,
        "created_at": stamp(row.created_at),
        "updated_at": stamp(row.updated_at),
        "updated_by": row.updated_by,
    }
    if row.status == "saved":
        result.update(
            metrics(
                amount(row.revenue_cents),
                amount(row.ad_spend_cents),
                row.orders,
                row.roi_snapshot,
                row.checkout_count,
            )
        )
    return result


def summarize(rows, usd_to_cny=None):
    saved = [r for r in rows if r.status == "saved"]
    revenue = sum((amount(r.revenue_cents) for r in saved), Decimal(0))
    spend = sum((amount(r.ad_spend_cents) for r in saved), Decimal(0))
    orders = sum(r.orders for r in saved)
    checkout_complete = bool(saved) and all(r.checkout_count is not None for r in saved)
    checkout = sum(r.checkout_count for r in saved) if checkout_complete else None
    estimates = [
        estimated_profit(
            amount(r.revenue_cents), amount(r.ad_spend_cents), r.roi_snapshot
        )
        for r in saved
    ]
    known = [estimate for estimate in estimates if estimate is not None]
    profit = sum(known, Decimal(0))
    profit_cny = profit * usd_to_cny if usd_to_cny is not None else None
    complete = bool(saved) and len(known) == len(saved)
    result = metrics(revenue, spend, orders, None, checkout)
    result.update(
        estimated_profit_usd=fixed(profit) if complete else None,
        estimated_profit_known_usd=fixed(profit) if known else None,
        estimated_profit_cny=fixed(profit_cny) if complete else None,
        estimated_profit_known_cny=fixed(profit_cny) if known else None,
        estimated_margin_percent=fixed(profit / revenue * 100)
        if complete and revenue
        else None,
        saved_count=len(saved),
        skipped_count=sum(r.status == "skipped" for r in rows),
        profit_covered_count=len(known),
        profit_missing_count=len(saved) - len(known),
    )
    return result


def permitted(user, operator_id):
    if user.role != "admin" and operator_id != user.id:
        raise HTTPException(403, "只能访问自己的填报数据")


def writable(db, user, project_id, operator_id, day):
    permitted(user, operator_id)
    person, profile = db.get(User, operator_id), db.get(Operator, operator_id)
    project = db.get(Project, project_id)
    member = db.get(Member, (project_id, operator_id))
    if not project or not member:
        raise HTTPException(403, "该运营未加入此项目")
    if not person or not profile:
        raise HTTPException(409, "管理员尚未开通该运营的填报")
    if user.role != "admin" and (
        not profile.enabled or not project.enabled or not member.enabled
    ):
        raise HTTPException(403, "该运营已停用填报，历史数据仍可查看")
    if (
        day > today()
        or day < max(profile.start_date, project.start_date)
        or day.year < 2000
    ):
        raise HTTPException(422, "填报日期不能晚于今天或早于启用日期")
    return profile


def load_version(db, project_id, operator_id, day, version):
    row = db.scalar(
        select(DailyReport).where(
            DailyReport.project_id == project_id,
            DailyReport.operator_id == operator_id,
            DailyReport.data_date == day,
        )
    )
    if (row.version if row else 0) != version:
        raise HTTPException(409, "记录已被修改，请刷新后再保存")
    return row


def audit(db, user, operator_id, action, before, after, day=None, project_id=None):
    db.add(
        Audit(
            actor_id=user.id,
            operator_id=operator_id,
            project_id=project_id,
            action=action,
            before=before,
            after=after,
            data_date=day,
        )
    )
