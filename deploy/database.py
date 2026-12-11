"""由应用账户执行 SQLite 版本检查、在线备份及经批准的 Alembic 迁移。"""

import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from pathlib import Path

from artifact import REVISION, SHA


def open_database(path):
    return sqlite3.connect(
        path.resolve(strict=True).as_uri() + "?mode=ro", uri=True, timeout=8
    )


def revision(path):
    with closing(open_database(path)) as db:
        versions = db.execute("SELECT version_num FROM alembic_version").fetchall()
        auth = db.execute("SELECT id FROM auth_guard WHERE id = 1").fetchone()
    if auth != (1,) or len(versions) != 1 or not REVISION.fullmatch(versions[0][0]):
        raise ValueError("需要单一 Alembic 数据库版本")
    return versions[0][0]


def backup(path, directory):
    deadline = time.monotonic() + 90

    def limit(_status, _remaining, _total):
        if time.monotonic() > deadline:
            raise TimeoutError("在线数据库备份超时")

    with tempfile.NamedTemporaryFile(
        dir=directory, prefix="before-", suffix=".sqlite3.partial", delete=False
    ) as dest:
        target = Path(dest.name)
    with (
        closing(open_database(path)) as source,
        closing(sqlite3.connect(target)) as copy,
    ):
        source.backup(copy, pages=512, progress=limit, sleep=0.1)
        if copy.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError("数据库备份完整性校验失败")
    target.rename(target.with_suffix(""))
    print("SQLite 在线备份已校验")


def migrate(root, path, directory):
    sha, previous_revision, expected_revision, previous = (
        (root / "state/migration-request").read_text(encoding="ascii").split()
    )
    if (
        not SHA.fullmatch(sha)
        or not SHA.fullmatch(previous)
        or not REVISION.fullmatch(previous_revision)
        or not REVISION.fullmatch(expected_revision)
    ):
        raise ValueError("迁移请求无效")
    approval = root / "deploy/migrations" / sha
    if (
        approval.is_symlink()
        or approval.read_text(encoding="ascii").strip()
        != f"{previous_revision} {expected_revision} {previous}"
        or revision(path) != previous_revision
        or (root / "current").resolve(strict=True) != root / "releases" / previous
    ):
        raise ValueError("数据库迁移未批准或生产基线已变化")
    release = root / "releases" / sha
    if release.resolve(strict=True) != release:
        raise ValueError("迁移目标目录无效")
    resolved_path = path.resolve(strict=True)
    with tempfile.NamedTemporaryFile(
        dir=directory, prefix=f"migration-{sha}-", suffix=".log", delete=False
    ) as log:
        subprocess.run(
            [str(release / ".venv/bin/python"), "-m", "alembic", "upgrade", "head"],
            cwd=release,
            env={**os.environ, "DATABASE_URL": f"sqlite:///{resolved_path}"},
            stdout=log,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=180,
        )
    print("Alembic 迁移完成")


def main():
    verb, root, path, directory = sys.argv[1:]
    try:
        if verb == "inspect":
            print(revision(Path(path)))
        elif verb == "backup":
            backup(Path(path), Path(directory))
        elif verb == "migrate":
            migrate(Path(root), Path(path), Path(directory))
        else:
            return 2
    except (sqlite3.Error, OSError, subprocess.SubprocessError, ValueError):
        print(
            f"数据库操作 {verb} 失败，详细迁移输出保存在服务器受保护目录。",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
