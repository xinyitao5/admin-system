"""构建和校验 CI 发布包。只接受运行时所需的普通文件。"""

import argparse
import hashlib
import json
import re
import shutil
import sys
import tarfile
from pathlib import Path, PurePosixPath

MAX_ARCHIVE = 256 * 1024**2
MAX_EXPANDED = 768 * 1024**2
MAX_FILES = 6000
SHA = re.compile(r"[a-f0-9]{40}\Z")
REVISION = re.compile(r"[A-Za-z0-9_]{1,64}\Z")
NAME = re.compile(r"[A-Za-z0-9_.+-]+\Z")
REQUIRED = {
    "alembic.ini",
    "backend/app/preview.py",
    "backend/migrations/env.py",
    "backend/requirements.txt",
    "frontend/dist/index.html",
}


def permitted(name):
    parts = PurePosixPath(name).parts
    return (
        bool(parts)
        and "/".join(parts) == name
        and all(NAME.fullmatch(part) and not part.startswith(".") for part in parts)
        and "__pycache__" not in parts
        and not name.endswith((".pyc", ".db", ".sqlite3", ".env", ".key", ".pem"))
        and (
            name in {"alembic.ini", "RELEASE.json"}
            or name.startswith(("backend/", "scripts/", "frontend/dist/"))
            or (len(parts) == 2 and parts[0] == "wheelhouse" and name.endswith(".whl"))
        )
    )


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_metadata(metadata, sha):
    if (
        metadata["sha"] != sha
        or metadata["branch"] != "main"
        or not REVISION.fullmatch(metadata["schema"])
    ):
        raise ValueError("发布元数据与目标版本不符")


def main_asset(root):
    index = (root / "frontend/dist/index.html").read_text(encoding="utf-8")
    match = re.search(r'<script\b[^>]*\bsrc="(/assets/[A-Za-z0-9_.+-]+\.js)"', index)
    if not match or not (root / ("frontend/dist" + match[1])).is_file():
        raise ValueError("Vite 入口资源缺失")
    if (root / ("frontend/dist" + match[1])).stat().st_size == 0:
        raise ValueError("Vite 入口资源为空")
    return match[1]


def check_payload(root, names, use_server_wheelhouse):
    has_wheels = any(n.startswith("wheelhouse/") for n in names)
    if not REQUIRED.issubset(names) or has_wheels == use_server_wheelhouse:
        raise ValueError("发布包缺少运行文件或 Linux wheels")
    main_asset(root)


def pack(root, sha, schema, archive, use_server_wheelhouse=False):
    files = {}
    total = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("构建目录包含非普通文件")
        if path.is_file():
            name = path.relative_to(root).as_posix()
            if name == "RELEASE.json" or not permitted(name):
                raise ValueError("构建目录包含未经允许的文件")
            files[name] = digest(path)
            total += path.stat().st_size
    if len(files) >= MAX_FILES or total > MAX_EXPANDED:
        raise ValueError("构建目录超过大小限制")
    check_payload(root, files.keys(), use_server_wheelhouse)
    metadata = {"sha": sha, "branch": "main", "schema": schema, "files": files}
    if use_server_wheelhouse:
        metadata["server_wheelhouse"] = True
    check_metadata(metadata, sha)
    (root / "RELEASE.json").write_text(json.dumps(metadata), encoding="utf-8")
    with tarfile.open(archive, "w:gz") as bundle:
        for name in [*files, "RELEASE.json"]:
            bundle.add(root / name, arcname=name, recursive=False)
    if archive.stat().st_size > MAX_ARCHIVE:
        raise ValueError("构建包超过传输上限")


def receive(archive, expected):
    if not re.fullmatch(r"[a-f0-9]{64}", expected):
        raise ValueError("包 SHA-256 格式无效")
    sha = hashlib.sha256()
    size = 0
    with archive.open("xb") as output:
        while chunk := sys.stdin.buffer.read(1024**2):
            size += len(chunk)
            if size > MAX_ARCHIVE:
                raise ValueError("上传包超过大小限制")
            output.write(chunk)
            sha.update(chunk)
    if sha.hexdigest() != expected:
        raise ValueError("上传包 SHA-256 不符")


def extract(archive, root, sha):
    seen = set()
    total = 0
    with tarfile.open(archive, "r|gz") as bundle:
        for member in bundle:
            name = member.name
            if (
                not member.isfile()
                or member.issparse()
                or not permitted(name)
                or name in seen
            ):
                raise ValueError("发布包包含重复路径、链接或不允许的条目")
            seen.add(name)
            total += member.size
            if len(seen) > MAX_FILES or total > MAX_EXPANDED or member.size < 0:
                raise ValueError("发布包解压超过大小限制")
            destination = root / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(member) as source, destination.open("xb") as output:
                shutil.copyfileobj(source, output)
    metadata = json.loads((root / "RELEASE.json").read_text(encoding="utf-8"))
    check_metadata(metadata, sha)
    files = metadata["files"]
    if set(files) != seen - {"RELEASE.json"}:
        raise ValueError("发布包文件清单不匹配")
    if any(digest(root / name) != value for name, value in files.items()):
        raise ValueError("发布包内容校验失败")
    check_payload(root, files.keys(), metadata.get("server_wheelhouse") is True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("pack")
    build.add_argument("root", type=Path)
    build.add_argument("sha")
    build.add_argument("schema")
    build.add_argument("archive", type=Path)
    build.add_argument("--server-wheelhouse", action="store_true")
    upload = commands.add_parser("receive")
    upload.add_argument("archive", type=Path)
    upload.add_argument("hash")
    unpack = commands.add_parser("extract")
    unpack.add_argument("archive", type=Path)
    unpack.add_argument("root", type=Path)
    unpack.add_argument("sha")
    for verb in ("schema", "asset"):
        commands.add_parser(verb).add_argument("root", type=Path)
    args = parser.parse_args()
    if hasattr(args, "sha") and not SHA.fullmatch(args.sha):
        parser.error("需要完整的 Git Commit SHA")
    try:
        if args.command == "pack":
            pack(args.root, args.sha, args.schema, args.archive, args.server_wheelhouse)
        elif args.command == "receive":
            receive(args.archive, args.hash)
        elif args.command == "extract":
            extract(args.archive, args.root, args.sha)
        elif args.command == "schema":
            schema = json.loads(
                (args.root / "RELEASE.json").read_text(encoding="utf-8")
            )["schema"]
            if not REVISION.fullmatch(schema):
                raise ValueError("数据库版本格式无效")
            print(schema)
        else:
            print(main_asset(args.root))
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        EOFError,
        tarfile.TarError,
    ) as exc:
        print(
            str(exc)
            if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError)
            else "发布包或元数据不可用",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
