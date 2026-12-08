from typing import Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select

from ..models import User
from ..security import CurrentUser, Database, admin
from ..web import ok
from .models import File, Folder, Grant, Group, Log, Member, Task
from .policy import RIGHTS, chain, fail, get, log, name_of
from .storage import storage

router = APIRouter(prefix="/api/drive/admin", dependencies=[Depends(admin)])


class GroupBody(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(max_length=500, default="")
    members: list[int] = Field(default_factory=list, max_length=10000)


@router.get("/directory")
def directory(db: Database):
    users = [
        dict(id=u.id, name=u.nickname + " (" + u.username + ")")
        for u in db.scalars(select(User))
    ]
    groups = [
        dict(
            id=g.id,
            name=g.name,
            description=g.description,
            members=list(
                db.scalars(select(Member.user_id).where(Member.group_id == g.id))
            ),
        )
        for g in db.scalars(select(Group))
    ]
    folders = [
        dict(
            id=f.id,
            name="/".join(reversed([n.name for n in chain(db, f)])),
            inherit=f.inherit,
        )
        for f in db.scalars(select(Folder))
        if not any(n.deleted_at for n in chain(db, f))
    ]
    return ok(dict(users=users, groups=groups, folders=folders, rights=sorted(RIGHTS)))


@router.post("/groups")
def group(
    body: GroupBody,
    db: Database,
    user: CurrentUser,
    request: Request,
    id: int | None = None,
):
    name = name_of(body.name)
    same = db.scalar(select(Group).where(Group.name == name))
    if same and same.id != id:
        fail(409, "组名已存在")
    g = get(db, Group, id) if id else Group()
    g.name = name
    g.description = body.description
    db.add(g)
    db.flush()
    db.execute(delete(Member).where(Member.group_id == g.id))
    for uid in set(body.members):
        get(db, User, uid)
        db.add(Member(group_id=g.id, user_id=uid))
    log(db, user, request, "用户组成员修改", name)
    db.commit()
    return ok()


@router.delete("/groups/{id}")
def remove(id: int, db: Database, user: CurrentUser, request: Request):
    g = get(db, Group, id)
    db.execute(delete(Grant).where(Grant.subject == "group", Grant.subject_id == id))
    log(db, user, request, "删除用户组", g.name)
    db.delete(g)
    db.commit()
    return ok()


class Permission(BaseModel):
    subject: Literal["user", "group"]
    subject_id: int
    rights: list[str]


class Rules(BaseModel):
    inherit: bool
    grants: list[Permission]


@router.get("/permissions/{id}")
def rules(id: int, db: Database):
    f = get(db, Folder, id)
    return ok(
        dict(
            inherit=f.inherit,
            grants=[
                dict(subject=g.subject, subject_id=g.subject_id, rights=g.rights)
                for g in db.scalars(select(Grant).where(Grant.folder_id == id))
            ],
        )
    )


@router.put("/permissions/{id}")
def save(id: int, body: Rules, db: Database, user: CurrentUser, request: Request):
    f = get(db, Folder, id)
    f.inherit = body.inherit
    db.execute(delete(Grant).where(Grant.folder_id == id))
    seen = set()
    for g in body.grants:
        if not set(g.rights) <= RIGHTS or (g.subject, g.subject_id) in seen:
            fail(422, "授权项重复或权限无效")
        seen.add((g.subject, g.subject_id))
        get(db, User if g.subject == "user" else Group, g.subject_id)
        db.add(Grant(folder_id=id, **g.model_dump()))
    log(db, user, request, "权限修改", f.name)
    db.commit()
    return ok()


@router.get("/logs")
def logs(db: Database, page: int = 1):
    rows = db.scalars(
        select(Log).order_by(Log.id.desc()).offset(max(0, page - 1) * 100).limit(100)
    )
    return ok(
        [
            dict(
                id=l.id,
                user=get(db, User, l.user_id).username if l.user_id else "系统",
                action=l.action,
                target=l.target,
                time=l.created_at.isoformat() + "Z",
                ip=l.ip,
                result=l.result,
            )
            for l in rows
        ]
    )


@router.get("/storage")
def stats(db: Database):
    from collections import Counter
    from pathlib import PurePath

    types = Counter()
    dirs = Counter()
    total = trash = count = 0
    seen = set()
    for f in db.scalars(select(File)):
        count += 1
        if f.key not in seen:
            total += f.size
            seen.add(f.key)
        ancestors = list(chain(db, get(db, Folder, f.parent_id)))
        if f.deleted_at or any(n.deleted_at for n in ancestors):
            trash += f.size
        else:
            types[PurePath(f.name).suffix.lower() or "无扩展名"] += f.size
            for n in ancestors:
                dirs[str(n.id) + " · " + n.name] += f.size
    provider = storage()
    try:
        healthy = provider.health()
    except Exception:
        healthy = False
    return ok(
        dict(
            total=total,
            trash=trash,
            files=count,
            folders=len(db.scalars(select(Folder.id)).all()),
            types=types,
            directories=dirs,
            provider=type(provider).__name__,
            healthy=healthy,
            tasks=[
                dict(name=t.name, size=t.size, parts=len(t.parts), user=t.owner)
                for t in db.scalars(select(Task))
            ],
        )
    )
