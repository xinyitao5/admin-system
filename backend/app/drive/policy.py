import re
import unicodedata
from pathlib import PurePath

from fastapi import HTTPException
from sqlalchemy import select

from ..models import User
from .models import File, Folder, Grant, Log, Member

RIGHTS = {
    "list",
    "preview",
    "download",
    "upload",
    "mkdir",
    "edit",
    "copy",
    "move",
    "delete",
}
MIME = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".gif": "image/gif",
    ".mp4": "video/mp4",
    ".webm": "video/webm",
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".mp3": "audio/mpeg",
    ".wav": "audio/wav",
    ".ogg": "audio/ogg",
}


def fail(code, msg):
    raise HTTPException(code, msg)


def name_of(value):
    value = unicodedata.normalize("NFC", value.strip())
    if (
        not value
        or len(value) > 200
        or value in {".", ".."}
        or value.split(".", 1)[0].upper()
        in {
            "CON",
            "PRN",
            "AUX",
            "NUL",
            *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10)),
        }
        or value.endswith(".")
        or re.search(r'[<>:"/\\|?*]', value)
        or any(unicodedata.category(c).startswith("C") for c in value)
    ):
        fail(422, "名称含无效字符或超过 200 字")
    return value


def chain(db, folder):
    seen = set()
    while folder is not None:
        if folder.id in seen:
            fail(409, "目录结构异常")
        seen.add(folder.id)
        yield folder
        folder = db.get(Folder, folder.parent_id) if folder.parent_id else None


def rights(db, user, folder):
    if user.role == "admin":
        return RIGHTS
    if folder is None:
        return set()
    groups = select(Member.group_id).where(Member.user_id == user.id)
    allowed = set()
    for node in chain(db, folder):
        direct = db.get(Grant, (node.id, "user", user.id))
        if direct:
            return set(direct.rights)
        for row in db.scalars(
            select(Grant).where(
                Grant.folder_id == node.id,
                Grant.subject == "group",
                Grant.subject_id.in_(groups),
            )
        ):
            allowed.update(row.rights)
        if not node.inherit:
            break
    return allowed


def require(db, user, folder, *actions, trash=False):
    if folder and not trash and any(n.deleted_at for n in chain(db, folder)):
        fail(404, "目录不可用")
    allowed = rights(db, user, folder)
    if not {"list", *actions} <= allowed:
        fail(403, "没有相应文件夹权限")
    return allowed


def get(db, model, id):
    obj = db.get(model, id)
    if obj is None:
        fail(404, "对象不存在")
    return obj


def parent(db, obj):
    return db.get(Folder, obj.parent_id) if obj.parent_id else None


def content(db, folder, model):
    return db.scalars(
        select(model).where(model.parent_id == folder, model.deleted_at.is_(None))
    ).all()


def collision(db, folder, name, exclude=None):
    for model in (Folder, File):
        for row in content(db, folder, model):
            if row is not exclude and row.name.casefold() == name.casefold():
                return row


def unique(db, folder, name):
    stem, ext = PurePath(name).stem, PurePath(name).suffix
    i = 2
    while collision(db, folder, name):
        name = name_of(f"{stem} ({i}){ext}")
        i += 1
    return name


def info(db, obj):
    u = db.get(User, obj.owner)
    return dict(
        id=obj.id,
        name=obj.name,
        parent_id=obj.parent_id,
        kind="folder" if isinstance(obj, Folder) else "file",
        size=getattr(obj, "size", 0),
        owner=u.nickname,
        created=obj.created_at.isoformat() + "Z",
        updated=obj.updated_at.isoformat() + "Z",
        mime=MIME.get(PurePath(obj.name).suffix.lower()),
        deleted=obj.deleted_at,
    )


def log(db, user, req, action, target):
    db.add(
        Log(
            user_id=user.id,
            ip=req.client.host,
            action=action,
            target=str(target)[:250],
            result="成功",
        )
    )
