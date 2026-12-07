from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import case, func, or_, select
from sqlalchemy.exc import IntegrityError

from ..models import User
from ..schemas import CreateUser, NewPassword, Role, Status, UserFields
from ..security import Database, admin, hasher, present, revoke
from ..web import ok

router = APIRouter(prefix="/api/users", dependencies=[Depends(admin)])


def load_user(db, user_id):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "用户不存在")
    return user


@router.get("")
def list_users(
    db: Database,
    q: str = Query("", max_length=100),
    role: Role | None = None,
    status: Status | None = None,
    page: int = Query(1, ge=1, le=1000000),
    size: int = Query(10, ge=1, le=100),
):
    filters = []
    if q.strip():
        needle = q.strip().lower()
        filters.append(
            or_(
                *(
                    func.lower(column).contains(needle, autoescape=True)
                    for column in (User.username, User.nickname, User.email)
                )
            )
        )
    if role:
        filters.append(User.role == role)
    if status:
        filters.append(User.status == status)
    total = db.scalar(select(func.count()).select_from(User).where(*filters))
    rows = db.scalars(
        select(User)
        .where(*filters)
        .order_by(User.id.desc())
        .offset((page - 1) * size)
        .limit(size)
    )
    return ok({"items": [present(user) for user in rows], "total": total})


@router.get("/stats")
def stats(db: Database):
    total, active, admins = db.execute(
        select(
            func.count(User.id),
            func.sum(case((User.status == "active", 1), else_=0)),
            func.sum(case((User.role == "admin", 1), else_=0)),
        )
    ).one()
    return ok(
        {
            "total": total,
            "active": active or 0,
            "disabled": total - (active or 0),
            "admins": admins or 0,
        }
    )


@router.post("", status_code=201)
def create(body: CreateUser, db: Database):
    user = User(
        **body.model_dump(exclude={"password"}),
        password_hash=hasher.hash(body.password),
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "该登录账号已存在")
    return ok(present(user))


def update_access(db, user, role, status):
    if user.role == role and user.status == status:
        return
    if user.role == "admin" and user.status == "active":
        other_admin = db.scalar(
            select(User.id)
            .where(User.role == "admin", User.status == "active", User.id != user.id)
            .limit(1)
        )
        if other_admin is None:
            raise HTTPException(409, "至少需要保留一名已启用的管理员")
    user.role, user.status = role, status
    revoke(db, user.id)


@router.put("/{user_id}")
def edit(user_id: int, body: UserFields, db: Database):
    user = load_user(db, user_id)
    update_access(db, user, body.role, body.status)
    user.nickname, user.email = body.nickname, body.email
    db.commit()
    return ok(present(user))


@router.put("/{user_id}/status")
def change_status(user_id: int, db: Database, status: Status):
    user = load_user(db, user_id)
    update_access(db, user, user.role, status)
    db.commit()
    return ok(present(user))


@router.post("/{user_id}/password")
def reset_password(user_id: int, body: NewPassword, db: Database):
    user = load_user(db, user_id)
    user.password_hash = hasher.hash(body.password)
    revoke(db, user.id)
    db.commit()
    return ok()
