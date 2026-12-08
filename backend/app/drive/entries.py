import tempfile
from pathlib import Path, PurePath
from shutil import copyfileobj
from typing import Literal
from zipfile import ZipFile

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from starlette.background import BackgroundTask

from ..models import now
from ..security import CurrentUser, Database
from ..web import ok
from .models import File, Folder, Recent
from .policy import (
    MIME,
    chain,
    collision,
    content,
    fail,
    get,
    info,
    log,
    name_of,
    parent,
    require,
    rights,
    unique,
)
from .storage import storage

router = APIRouter(prefix="/api/drive")


class NewFolder(BaseModel):
    name: str
    parent_id: int | None = None


class Ref(BaseModel):
    kind: Literal["file", "folder"]
    id: int


class Action(Ref):
    action: Literal["rename", "copy", "move", "delete", "restore", "purge"]
    name: str = ""
    destination: int | None = None
    keep: bool = False
    confirmed: bool = False


@router.get("/list")
def listing(
    db: Database,
    user: CurrentUser,
    folder: int | None = None,
    q: str = "",
    view: Literal["all", "recent", "trash"] = "all",
):
    nodes = db.scalars(select(Folder)).all()

    def visible(f):
        return not any(n.deleted_at for n in chain(db, f)) and "list" in rights(
            db, user, f
        )

    path = []
    allowed = []
    if view == "recent":
        rows = [
            get(db, File, r.file_id)
            for r in db.scalars(
                select(Recent)
                .where(Recent.user_id == user.id)
                .order_by(Recent.accessed.desc())
            )
        ]
        rows = [r for r in rows if not r.deleted_at and visible(parent(db, r))]
    elif view == "trash":
        rows = []
        for model in (Folder, File):
            for obj in db.scalars(select(model).where(model.deleted_at.is_not(None))):
                f = parent(db, obj)
                if user.role != "admin" and f and not visible(f):
                    continue
                try:
                    check_tree(db, user, obj, "delete", trash=True)
                except HTTPException as e:
                    if e.status_code == 403:
                        continue
                    raise
                rows.append(obj)
    elif folder:
        f = get(db, Folder, folder)
        allowed = sorted(require(db, user, f))
        path = list(
            reversed([{"id": n.id, "name": n.name} for n in chain(db, f) if visible(n)])
        )
        rows = [s for s in content(db, folder, Folder) if visible(s)] + content(
            db, folder, File
        )
    else:
        rows = [
            f
            for f in nodes
            if visible(f) and (not f.parent_id or not visible(parent(db, f)))
        ]
        allowed = ["mkdir"] if user.role == "admin" else []
    if q.strip() and view == "all":
        # 按可见目录筛选，包含授权子树，也允许单独授权的子目录作为入口。
        search = q.strip().casefold()

        def in_scope(f):
            return visible(f) and (
                not folder or any(n.id == folder for n in chain(db, f))
            )

        folders = [f for f in nodes if in_scope(f)]
        ids = {f.id for f in folders}
        rows = [f for f in folders if f.id != folder and search in f.name.casefold()]
        rows.extend(
            f
            for f in db.scalars(select(File).where(File.deleted_at.is_(None)))
            if f.parent_id in ids and search in f.name.casefold()
        )
    elif q:
        rows = [r for r in rows if q.casefold() in r.name.casefold()]
    return ok(
        dict(
            items=[
                dict(
                    **info(db, r),
                    rights=sorted(
                        rights(db, user, r if isinstance(r, Folder) else parent(db, r))
                    ),
                )
                for r in rows
            ],
            path=path,
            rights=allowed,
        )
    )


@router.post("/folders")
def mkdir(body: NewFolder, db: Database, user: CurrentUser, request: Request):
    f = get(db, Folder, body.parent_id) if body.parent_id else None
    require(db, user, f, "mkdir")
    name = name_of(body.name)
    if collision(db, body.parent_id, name):
        fail(409, "同名目录或文件已存在")
    obj = Folder(name=name, parent_id=body.parent_id, owner=user.id)
    db.add(obj)
    log(db, user, request, "文件夹创建", name)
    db.commit()
    return ok(obj.id)


def check_tree(db, user, obj, action, trash=False):
    f = parent(db, obj)
    require(db, user, f, action, trash=trash)
    if isinstance(obj, Folder):
        require(db, user, obj, action, trash=trash)
        for sub in content(db, obj.id, Folder):
            check_tree(db, user, sub, action, trash)


def duplicate(db, user, obj, destination, name):
    if isinstance(obj, File):
        db.add(
            File(
                name=name,
                parent_id=destination,
                owner=user.id,
                key=obj.key,
                size=obj.size,
                checksum=obj.checksum,
            )
        )
    else:
        folder = Folder(name=name, parent_id=destination, owner=user.id)
        db.add(folder)
        db.flush()
        for model in (File, Folder):
            for child in content(db, obj.id, model):
                duplicate(db, user, child, folder.id, child.name)


@router.post("/action")
def mutate(body: Action, db: Database, user: CurrentUser, request: Request):
    obj = get(db, Folder if body.kind == "folder" else File, body.id)
    action = body.action
    if action in ("restore", "purge"):
        if not obj.deleted_at:
            fail(409, "项目未进入回收站")
        if action == "purge":
            if user.role != "admin" or not body.confirmed:
                fail(403, "永久删除需要管理员再次确认")
            db.delete(obj)
        else:
            require(db, user, parent(db, obj), "delete")
            check_tree(db, user, obj, "delete", trash=True)
            if collision(db, obj.parent_id, obj.name):
                if not body.keep:
                    fail(409, "原位置存在同名项目")
                obj.name = unique(db, obj.parent_id, obj.name)
            obj.deleted_at = None
    else:
        if obj.deleted_at:
            fail(404, "项目已删除")
        check_tree(db, user, obj, "edit" if action == "rename" else action)
        if action == "delete":
            obj.deleted_at = now()
        elif action == "rename":
            name = name_of(body.name)
            if collision(db, obj.parent_id, name, obj):
                fail(409, "名称已存在")
            obj.name = name
        else:
            target = get(db, Folder, body.destination) if body.destination else None
            if target is None and isinstance(obj, File):
                fail(400, "文件必须放在共享文件夹内")
            require(db, user, target, "mkdir" if isinstance(obj, Folder) else "upload")
            if isinstance(obj, Folder):
                require(db, user, target, "upload")
            if isinstance(obj, Folder) and any(
                n.id == obj.id for n in chain(db, target)
            ):
                fail(409, "不能选择自身或下级目录")
            if collision(db, body.destination, obj.name):
                fail(409, "目标目录已有同名项目")
            if action == "move":
                obj.parent_id = body.destination
            else:
                duplicate(db, user, obj, body.destination, obj.name)
    log(
        db,
        user,
        request,
        {
            "rename": "重命名",
            "delete": "移入回收站",
            "restore": "恢复",
            "purge": "永久删除",
            "move": "移动",
            "copy": "复制",
        }[action],
        obj.name,
    )
    db.commit()
    return ok()


@router.get("/files/{id}/{mode}")
def read(
    id: int,
    mode: Literal["preview", "download"],
    request: Request,
    db: Database,
    user: CurrentUser,
):
    f = get(db, File, id)
    if f.deleted_at:
        fail(404, "文件已删除")
    require(db, user, parent(db, f), mode)
    mime = MIME.get(PurePath(f.name).suffix.lower())
    if mode == "preview" and not mime:
        fail(415, "此格式暂不支持在线预览")
    res = storage().response(
        f.key, f.name, mime or "application/octet-stream", mode == "preview"
    )
    db.merge(Recent(user_id=user.id, file_id=f.id, accessed=now()))
    log(db, user, request, "文件下载" if mode == "download" else "在线预览", f.name)
    db.commit()
    return res


class Selection(BaseModel):
    items: list[Ref] = Field(min_length=1, max_length=500)


@router.post("/archive")
def archive(body: Selection, request: Request, db: Database, user: CurrentUser):
    tmp = tempfile.NamedTemporaryFile(delete=False)
    tmp.close()

    def write(z, obj, path):
        if obj.deleted_at:
            fail(404, "项目已删除")
        require(
            db, user, obj if isinstance(obj, Folder) else parent(db, obj), "download"
        )
        if isinstance(obj, Folder):
            z.writestr(path + "/", b"")
            for model in (Folder, File):
                for child in content(db, obj.id, model):
                    write(z, child, path + "/" + child.name)
        else:
            with (
                storage().open(obj.key) as src,
                z.open(path, "w", force_zip64=True) as out,
            ):
                copyfileobj(src, out, 1024 * 1024)

    try:
        with ZipFile(tmp.name, "w", allowZip64=True) as z:
            for ref in body.items:
                obj = get(db, Folder if ref.kind == "folder" else File, ref.id)
                write(z, obj, obj.name)
        log(db, user, request, "打包下载", f"{len(body.items)} 项")
        db.commit()
        return FileResponse(
            tmp.name,
            filename="共享文件.zip",
            background=BackgroundTask(Path(tmp.name).unlink),
        )
    except BaseException:
        Path(tmp.name).unlink(missing_ok=True)
        raise


@router.get("/archive")
def download_selection(items: str, request: Request, db: Database, user: CurrentUser):
    import json

    try:
        body = Selection(items=json.loads(items))
    except ValueError:
        fail(422, "选择无效")
    return archive(body, request, db, user)


@router.get("/destinations")
def destinations(db: Database, user: CurrentUser):
    out = []
    for f in db.scalars(select(Folder)):
        ancestors = list(chain(db, f))
        if "list" in rights(db, user, f) and not any(n.deleted_at for n in ancestors):
            out.append(
                dict(
                    id=f.id,
                    name="/".join(
                        n.name
                        for n in reversed(ancestors)
                        if "list" in rights(db, user, n)
                    ),
                )
            )
    return ok(out)


@router.get("/thumb/{id}")
def thumbnail(id: int, db: Database, user: CurrentUser):
    f = get(db, File, id)
    if f.deleted_at:
        fail(404, "文件已删除")
    require(db, user, parent(db, f), "preview")
    mime = MIME.get(PurePath(f.name).suffix.lower(), "")
    if not mime.startswith("image/"):
        fail(415, "不支持缩略图")
    from io import BytesIO

    from fastapi.responses import Response
    from PIL import Image, UnidentifiedImageError

    if f.size > 16 * 1024**2:
        fail(413, "图片过大，请打开预览")
    try:
        with (
            storage().open(f.key) as source,
            Image.open(
                BytesIO(source.read(16 * 1024**2 + 1)),
                formats=["JPEG", "PNG", "GIF", "WEBP"],
            ) as image,
        ):
            if image.width * image.height > 24_000_000:
                fail(413, "图像像素超过缩略图上限")
            image.thumbnail((256, 192))
            result = BytesIO()
            image.convert("RGB").save(result, format="JPEG", quality=80)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError):
        fail(415, "图片无法生成缩略图")
    return Response(result.getvalue(), media_type="image/jpeg")
