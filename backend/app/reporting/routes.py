from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select

from ..models import User
from ..security import CurrentUser, Database, admin
from ..web import ok
from .models import (
    Audit,
    DailyReport,
    Member,
    Operator,
    Policy,
    Project,
    ReportingSettings,
)
from .schemas import (
    ActionInput,
    OperatorInput,
    PolicyInput,
    ProjectInput,
    ReportingSettingsInput,
    ReportInput,
    SkipInput,
    month_bounds,
)
from .service import (
    audit,
    load_version,
    permitted,
    present,
    roi_for,
    select_policy,
    stamp,
    summarize,
    today,
    writable,
)

router = APIRouter(prefix="/api/reporting", tags=["运营数据填报"])


def profile_view(person, row):
    return {
        "id": person.id,
        "username": person.username,
        "nickname": person.nickname,
        "account_status": person.status,
        "registered": row is not None,
        "enabled": bool(row and row.enabled),
        "start_date": str(row.start_date) if row else None,
        "version": row.version if row else 0,
    }


def project_view(row, members):
    return {
        "id": row.id,
        "code": row.code,
        "name": row.name,
        "enabled": row.enabled,
        "start_date": str(row.start_date),
        "version": row.version,
        "members": [
            {"operator_id": m.operator_id, "enabled": m.enabled}
            for m in members
            if m.project_id == row.id
        ],
        "updated_at": stamp(row.updated_at),
    }


def visible_projects(db, user):
    query = select(Project).order_by(Project.id)
    if user.role != "admin":
        query = query.join(Member, Member.project_id == Project.id).where(
            Member.operator_id == user.id
        )
    return list(db.scalars(query))


@router.get("/operators")
def operators(db: Database, user: CurrentUser):
    query = select(User).order_by(User.id)
    if user.role != "admin":
        query = query.where(User.id == user.id)
    profiles = (
        {
            p.user_id: p
            for p in db.scalars(select(Operator).where(Operator.user_id == user.id))
        }
        if user.role != "admin"
        else {p.user_id: p for p in db.scalars(select(Operator))}
    )
    return ok([profile_view(p, profiles.get(p.id)) for p in db.scalars(query)])


@router.put("/operators/{operator_id}", dependencies=[Depends(admin)])
def save_operator(
    operator_id: int, body: OperatorInput, db: Database, user: CurrentUser
):
    person = db.get(User, operator_id)
    if not person:
        raise HTTPException(404, "账号不存在，请先创建运营账号")
    row = db.get(Operator, operator_id)
    if (row.version if row else 0) != body.version:
        raise HTTPException(409, "运营设置已更新，请刷新")
    earliest = db.scalar(
        select(func.min(DailyReport.data_date)).where(
            DailyReport.operator_id == operator_id, DailyReport.status != "deleted"
        )
    )
    if not 2000 <= body.start_date.year <= 2099 or (
        earliest and body.start_date > earliest
    ):
        raise HTTPException(422, "启用日期无效或晚于已有填报日期")
    before = profile_view(person, row)
    if row is None:
        row = Operator(user_id=operator_id, version=0)
        db.add(row)
    row.enabled, row.start_date, row.updated_by, row.version = (
        body.enabled,
        body.start_date,
        user.id,
        row.version + 1,
    )
    db.flush()
    result = profile_view(person, row)
    audit(db, user, operator_id, "operator_settings", before, result)
    db.commit()
    return ok(result)


@router.get("/projects")
def projects(db: Database, user: CurrentUser):
    rows = visible_projects(db, user)
    query = select(Member).where(Member.project_id.in_([p.id for p in rows]))
    if user.role != "admin":
        query = query.where(Member.operator_id == user.id)
    members = list(db.scalars(query))
    return ok([project_view(p, members) for p in rows])


def write_project(db, user, body, project_id=None):
    if not 2000 <= body.start_date.year <= 2099:
        raise HTTPException(422, "启用日期必须在2000—2099年")
    row = db.get(Project, project_id) if project_id else None
    if project_id and not row:
        raise HTTPException(404)
    if (row.version if row else 0) != body.version:
        raise HTTPException(409, "项目已被修改，请刷新后重试")
    people = list(db.scalars(select(User).where(User.id.in_(body.member_ids))))
    if len(people) != len(body.member_ids):
        raise HTTPException(422, "参与运营中包含不存在的账号")
    existing = (
        list(db.scalars(select(Member).where(Member.project_id == project_id)))
        if row
        else []
    )
    before = project_view(row, existing) if row else None
    earliest = (
        db.scalar(
            select(func.min(DailyReport.data_date)).where(
                DailyReport.project_id == project_id, DailyReport.status != "deleted"
            )
        )
        if row
        else None
    )
    if earliest and body.start_date > earliest:
        raise HTTPException(422, "启用日期不能晚于已有填报日期")
    if db.scalar(
        select(Project.id).where(
            Project.code == body.code.upper(), Project.id != (project_id or 0)
        )
    ):
        raise HTTPException(409, "项目编号已存在")
    if row is None:
        row = Project(version=0)
        db.add(row)
    row.code, row.name, row.enabled, row.start_date = (
        body.code.upper(),
        body.name,
        body.enabled,
        body.start_date,
    )
    row.version, row.updated_by = row.version + 1, user.id
    db.flush()
    for person in people:
        profile = db.get(Operator, person.id)
        if profile is None:
            db.add(
                Operator(
                    user_id=person.id,
                    start_date=body.start_date,
                    enabled=True,
                    updated_by=user.id,
                )
            )
        elif body.start_date < profile.start_date:
            # 新增较早启用的项目时，允许回填该项目历史，不能被首次开通日期误挡住。
            previous_profile = profile_view(person, profile)
            profile.start_date = body.start_date
            profile.version += 1
            profile.updated_by = user.id
            audit(
                db,
                user,
                person.id,
                "operator_settings",
                previous_profile,
                profile_view(person, profile),
                project_id=row.id,
            )
    db.flush()
    mapping = {m.operator_id: m for m in existing}
    for member in existing:
        member.enabled = member.operator_id in body.member_ids
    for person in people:
        if person.id not in mapping:
            member = Member(project_id=row.id, operator_id=person.id, enabled=True)
            db.add(member)
            existing.append(member)
    db.flush()
    result = project_view(row, existing)
    audit(db, user, None, "project_settings", before, result, project_id=row.id)
    db.commit()
    return result


@router.post("/projects", dependencies=[Depends(admin)], status_code=201)
def create_project(body: ProjectInput, db: Database, user: CurrentUser):
    return ok(write_project(db, user, body))


@router.put("/projects/{project_id}", dependencies=[Depends(admin)])
def update_project(
    project_id: int, body: ProjectInput, db: Database, user: CurrentUser
):
    return ok(write_project(db, user, body, project_id))


@router.get("/policies", dependencies=[Depends(admin)])
def policies(db: Database):
    rows = db.scalars(
        select(Policy)
        .order_by(Policy.effective_date.desc(), Policy.id.desc())
        .limit(200)
    )
    return ok(
        [
            {
                "id": p.id,
                "project_id": p.project_id,
                "operator_id": p.operator_id,
                "effective_date": str(p.effective_date),
                "breakeven_roi": str(p.breakeven_roi),
                "note": p.note,
                "created_by": p.created_by,
                "created_at": stamp(p.created_at),
            }
            for p in rows
        ]
    )


@router.post("/policies", dependencies=[Depends(admin)], status_code=201)
def add_policy(body: PolicyInput, db: Database, user: CurrentUser):
    if not 2000 <= body.effective_date.year <= 2099:
        raise HTTPException(422, "生效日期无效")
    if body.project_id and not db.get(Project, body.project_id):
        raise HTTPException(422, "项目不存在")
    if body.operator_id and not db.get(Operator, body.operator_id):
        raise HTTPException(422, "该运营尚未开通填报")
    if (
        body.project_id
        and body.operator_id
        and not db.get(Member, (body.project_id, body.operator_id))
    ):
        raise HTTPException(422, "该运营不属于所选项目")
    row = Policy(**body.model_dump(), created_by=user.id)
    db.add(row)
    db.flush()
    result = {
        "id": row.id,
        "project_id": row.project_id,
        "operator_id": row.operator_id,
        "effective_date": str(row.effective_date),
        "breakeven_roi": str(row.breakeven_roi),
        "note": row.note,
    }
    audit(
        db,
        user,
        body.operator_id,
        "roi_policy",
        None,
        result,
        body.effective_date,
        body.project_id,
    )
    db.commit()
    return ok(result)


def settings_view(settings):
    return {
        "usd_to_cny": str(settings.usd_to_cny) if settings else None,
        "version": settings.version if settings else 0,
    }


@router.put("/settings", dependencies=[Depends(admin)])
def save_settings(body: ReportingSettingsInput, db: Database, user: CurrentUser):
    settings = db.get(ReportingSettings, 1)
    before = settings_view(settings)
    if before["version"] != body.version:
        raise HTTPException(409, "汇率已由其他管理员更新，请刷新后再保存")
    if settings is None:
        settings = ReportingSettings(id=1)
        db.add(settings)
    settings.usd_to_cny = body.usd_to_cny
    settings.version = body.version + 1
    result = settings_view(settings)
    audit(db, user, None, "exchange_rate", before, result)
    db.commit()
    return ok(result)


@router.get("/month")
def monthly(
    db: Database,
    user: CurrentUser,
    month: str = Query(max_length=7),
    project_id: int | None = Query(None, gt=0),
    operator_id: int | None = Query(None, gt=0),
):
    try:
        start, end = month_bounds(month)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None
    settings = db.get(ReportingSettings, 1)
    usd_to_cny = settings.usd_to_cny if settings else None
    if user.role != "admin":
        operator_id = user.id if operator_id is None else operator_id
        permitted(user, operator_id)
    project_rows = visible_projects(db, user)
    if project_id and project_id not in {p.id for p in project_rows}:
        raise HTTPException(403, "无权访问该项目")
    project_rows = [p for p in project_rows if not project_id or p.id == project_id]
    pids = [p.id for p in project_rows]
    member_query = (
        select(Member, Operator, User)
        .join(Operator, Operator.user_id == Member.operator_id)
        .join(User, User.id == Member.operator_id)
        .where(Member.project_id.in_(pids))
    )
    if operator_id:
        member_query = member_query.where(Member.operator_id == operator_id)
    memberships = list(db.execute(member_query))
    people = {u.id: (o, u) for _, o, u in memberships}
    ids = list(people)
    rows = (
        list(
            db.scalars(
                select(DailyReport)
                .where(
                    DailyReport.project_id.in_(pids),
                    DailyReport.operator_id.in_(ids),
                    DailyReport.data_date.between(start, end),
                )
                .order_by(
                    DailyReport.data_date,
                    DailyReport.project_id,
                    DailyReport.operator_id,
                )
            )
        )
        if ids
        else []
    )
    policy_rows = list(
        db.scalars(
            select(Policy)
            .where(
                Policy.effective_date <= end,
                (Policy.project_id.in_(pids) | Policy.project_id.is_(None)),
                (Policy.operator_id.in_(ids) | Policy.operator_id.is_(None)),
            )
            .order_by(Policy.effective_date.desc(), Policy.id.desc())
        )
    )
    project_map = {p.id: p for p in project_rows}
    by_day = {}
    for row in rows:
        by_day.setdefault(row.data_date, []).append(row)
    days, day, missing_total = [], start, 0
    while day <= end:
        entries = by_day.get(day, [])
        expected = {
            (m.project_id, m.operator_id)
            for m, o, u in memberships
            if m.enabled
            and o.enabled
            and u.status == "active"
            and project_map[m.project_id].enabled
            and max(o.start_date, project_map[m.project_id].start_date)
            <= day
            <= today()
        }
        submitted = {
            (r.project_id, r.operator_id)
            for r in entries
            if r.status in {"saved", "skipped"}
        }
        missing = sorted(expected - submitted)
        missing_total += len(missing)
        effective = {}
        for member, _, _ in memberships:
            rule = select_policy(
                policy_rows, member.project_id, member.operator_id, day
            )
            effective[f"{member.project_id}:{member.operator_id}"] = (
                str(rule.breakeven_roi) if rule else None
            )
        days.append(
            {
                "date": str(day),
                "future": day > today(),
                "expected_count": len(expected),
                "missing_targets": [
                    {"project_id": p, "operator_id": o} for p, o in missing
                ],
                "items": [present(r) for r in entries],
                "summary": summarize(entries, usd_to_cny),
                "effective_roi": effective,
            }
        )
        day += timedelta(days=1)
    totals = summarize(rows, usd_to_cny)
    totals["missing_count"] = missing_total
    breakdown = [
        {
            "operator": profile_view(u, o),
            "summary": summarize(
                [r for r in rows if r.operator_id == u.id], usd_to_cny
            ),
        }
        for o, u in people.values()
    ]
    return ok(
        {
            "month": month,
            "today": str(today()),
            "timezone": "Asia/Shanghai",
            "currency": "USD",
            "settings": settings_view(settings),
            "projects": [
                project_view(p, [m for m, _, _ in memberships]) for p in project_rows
            ],
            "operators": [profile_view(u, o) for o, u in people.values()],
            "days": days,
            "summary": totals,
            "by_operator": breakdown,
            "formula": "毛利预估 = 营业额 −（填报广告消耗 × 保本ROI）；营业额为零时为负的实际广告消耗",
        }
    )


def finish(db, user, row, before, action, reason=""):
    db.flush()
    result = present(row)
    audit(
        db,
        user,
        row.operator_id,
        action,
        before,
        {**result, "reason": reason} if reason else result,
        row.data_date,
        row.project_id,
    )
    db.commit()
    return ok(result)


@router.put("/entries/{project_id}/{operator_id}/{day}")
def save_entry(
    project_id: int,
    operator_id: int,
    day: date,
    body: ReportInput,
    db: Database,
    user: CurrentUser,
):
    writable(db, user, project_id, operator_id, day)
    row = load_version(db, project_id, operator_id, day, body.version)
    before = present(row) if row else None
    keep_snapshot = (
        row is not None and row.status == "saved" and row.roi_snapshot is not None
    )
    if row is None:
        row = DailyReport(
            project_id=project_id, operator_id=operator_id, data_date=day, version=0
        )
    if not keep_snapshot:
        policy = roi_for(db, project_id, operator_id, day)
        row.policy_id, row.roi_snapshot = (
            (policy.id, policy.breakeven_roi) if policy else (None, None)
        )
    row.revenue_cents, row.ad_spend_cents = (
        int(body.revenue_usd * 100),
        int(body.ad_spend_usd * 100),
    )
    row.orders, row.checkout_count, row.note = (
        body.orders,
        body.checkout_count,
        body.note.strip(),
    )
    row.status, row.updated_by, row.version = "saved", user.id, row.version + 1
    db.add(row)
    return finish(db, user, row, before, "save")


@router.post("/entries/{project_id}/{operator_id}/{day}/skip")
def skip_entry(
    project_id: int,
    operator_id: int,
    day: date,
    body: SkipInput,
    db: Database,
    user: CurrentUser,
):
    writable(db, user, project_id, operator_id, day)
    row = load_version(db, project_id, operator_id, day, body.version)
    before = present(row) if row else None
    if row is None:
        row = DailyReport(
            project_id=project_id, operator_id=operator_id, data_date=day, version=0
        )
    row.status, row.note, row.updated_by, row.version = (
        "skipped",
        body.reason,
        user.id,
        row.version + 1,
    )
    row.revenue_cents = row.ad_spend_cents = row.orders = row.checkout_count = (
        row.roi_snapshot
    ) = row.policy_id = None
    db.add(row)
    return finish(db, user, row, before, "skip")


@router.post("/entries/{project_id}/{operator_id}/{day}/delete")
def delete_entry(
    project_id: int,
    operator_id: int,
    day: date,
    body: ActionInput,
    db: Database,
    user: CurrentUser,
):
    writable(db, user, project_id, operator_id, day)
    row = load_version(db, project_id, operator_id, day, body.version)
    if not row or row.status == "deleted":
        raise HTTPException(404, "填报记录不存在")
    before = present(row)
    row.status, row.version, row.updated_by, row.note = (
        "deleted",
        row.version + 1,
        user.id,
        "",
    )
    return finish(db, user, row, before, "delete", body.reason)


@router.post(
    "/entries/{project_id}/{operator_id}/{day}/recalculate",
    dependencies=[Depends(admin)],
)
def recalculate(
    project_id: int,
    operator_id: int,
    day: date,
    body: ActionInput,
    db: Database,
    user: CurrentUser,
):
    writable(db, user, project_id, operator_id, day)
    row = load_version(db, project_id, operator_id, day, body.version)
    if not row or row.status != "saved":
        raise HTTPException(409, "仅已保存的填报支持重新估算")
    policy = roi_for(db, project_id, operator_id, day)
    if not policy:
        raise HTTPException(409, "该日期没有生效的保本ROI规则")
    before = present(row)
    row.roi_snapshot, row.policy_id, row.updated_by, row.version = (
        policy.breakeven_roi,
        policy.id,
        user.id,
        row.version + 1,
    )
    return finish(db, user, row, before, "recalculate", body.reason)


@router.get("/audit", dependencies=[Depends(admin)])
def logs(
    db: Database,
    page: int = Query(1, ge=1),
    project_id: int | None = Query(None, gt=0),
    operator_id: int | None = Query(None, gt=0),
):
    query = select(Audit)
    if operator_id:
        query = query.where(Audit.operator_id == operator_id)
    if project_id:
        query = query.where(Audit.project_id == project_id)
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(Audit.id.desc()).offset((page - 1) * 30).limit(30))
    return ok(
        {
            "total": count,
            "items": [
                {
                    "id": r.id,
                    "actor_id": r.actor_id,
                    "project_id": r.project_id,
                    "operator_id": r.operator_id,
                    "action": r.action,
                    "data_date": str(r.data_date) if r.data_date else None,
                    "before": r.before,
                    "after": r.after,
                    "created_at": stamp(r.created_at),
                }
                for r in rows
            ],
        }
    )
