"""部署回归。故障注入使用临时目录、SQLite 和替代的服务控制命令。"""

import hashlib
import io
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tarfile
import time
from pathlib import Path
from urllib.request import urlopen

import pytest

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parent
OLD = "1" * 40
NEW = "2" * 40
NEXT = "3" * 40
URL = "https://example.invalid/api/health"
LINUX = pytest.mark.skipif(
    sys.platform != "linux", reason="需要 Linux flock 和 GNU 工具"
)


def run(*args, **kwargs):
    return subprocess.run(args, capture_output=True, check=False, **kwargs)


def file_at(root, name, content):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def make_package(tmp_path, sha=NEW, schema="0005", build=True, server_wheelhouse=False):
    stage = tmp_path / f"stage-{sha}"
    for file in (
        "alembic.ini",
        "backend/app/preview.py",
        "backend/migrations/env.py",
        "backend/requirements.txt",
    ):
        file_at(stage, file, "")
    if not server_wheelhouse:
        file_at(stage, "wheelhouse/fixture.whl", "")
    file_at(
        stage,
        "frontend/dist/index.html",
        '<script type="module" src="/assets/app.js"></script>',
    )
    if build:
        file_at(stage, "frontend/dist/assets/app.js", "export {};")
    archive = tmp_path / f"{sha}.tar.gz"
    mode = ["--server-wheelhouse"] if server_wheelhouse else []
    result = run(
        sys.executable,
        str(SCRIPTS / "artifact.py"),
        "pack",
        str(stage),
        sha,
        schema,
        str(archive),
        *mode,
    )
    if build:
        assert result.returncode == 0, result.stderr
        return archive.read_bytes()
    assert result.returncode != 0 and not archive.exists()


def test_artifact_round_trip_and_build_failure(tmp_path):
    make_package(tmp_path, sha=OLD, build=False)
    body = make_package(tmp_path)
    digest = hashlib.sha256(body).hexdigest()
    archive, release = tmp_path / "upload.bin", tmp_path / "expanded"
    tool = str(SCRIPTS / "artifact.py")
    bad = run(
        sys.executable,
        tool,
        "receive",
        str(tmp_path / "truncated"),
        digest,
        input=body[:-10],
    )
    assert bad.returncode != 0
    assert (
        run(
            sys.executable, tool, "receive", str(archive), digest, input=body
        ).returncode
        == 0
    )
    assert (
        run(sys.executable, tool, "extract", str(archive), str(release), NEW).returncode
        == 0
    )
    assert (release / "frontend/dist/assets/app.js").is_file()
    assert json.loads((release / "RELEASE.json").read_text())["sha"] == NEW


def test_slim_artifact_declares_server_wheelhouse(tmp_path):
    make_package(tmp_path, server_wheelhouse=True)
    archive = tmp_path / f"{NEW}.tar.gz"
    release = tmp_path / "expanded"
    result = run(
        sys.executable,
        str(SCRIPTS / "artifact.py"),
        "extract",
        str(archive),
        str(release),
        NEW,
    )
    assert result.returncode == 0, result.stderr
    assert not (release / "wheelhouse").exists()
    assert (
        json.loads((release / "RELEASE.json").read_text())["server_wheelhouse"] is True
    )


@pytest.mark.parametrize("kind", ["traversal", "symlink", "duplicate"])
def test_bad_tar_paths_rejected(tmp_path, kind):
    archive = tmp_path / "hostile.tar.gz"
    with tarfile.open(archive, "w:gz") as bundle:
        name = "../outside" if kind == "traversal" else "scripts/link"
        member = tarfile.TarInfo(name)
        if kind == "symlink":
            member.type = tarfile.SYMTYPE
            member.linkname = str(tmp_path / "outside")
            bundle.addfile(member)
        else:
            member.size = 1
            bundle.addfile(member, io.BytesIO(b"x"))
            if kind == "duplicate":
                bundle.addfile(member, io.BytesIO(b"y"))
    result = run(
        sys.executable,
        str(SCRIPTS / "artifact.py"),
        "extract",
        str(archive),
        str(tmp_path / "out"),
        NEW,
    )
    assert result.returncode != 0
    assert not (tmp_path / "outside").exists()


def test_sqlite_online_backup_and_unapproved_migration(tmp_path):
    database = tmp_path / "app.sqlite3"
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    with sqlite3.connect(database) as db:
        db.executescript(
            "CREATE TABLE alembic_version(version_num); INSERT INTO alembic_version VALUES ('0005');"
            "CREATE TABLE auth_guard(id); INSERT INTO auth_guard VALUES (1);"
            "CREATE TABLE user_data(value); INSERT INTO user_data VALUES ('preserve');"
        )
    command = [sys.executable, str(SCRIPTS / "database.py")]
    args = [str(tmp_path), str(database), str(backup_dir)]
    assert run(*command, "inspect", *args).stdout.strip() == b"0005"
    assert run(*command, "backup", *args).returncode == 0
    (copy,) = backup_dir.glob("*.sqlite3")
    with sqlite3.connect(copy) as db:
        assert db.execute("SELECT value FROM user_data").fetchone() == ("preserve",)
    file_at(tmp_path, "state/migration-request", f"{NEW} 0005 0006 {OLD}\n")
    assert run(*command, "migrate", *args).returncode != 0
    assert run(*command, "inspect", *args).stdout.strip() == b"0005"


@pytest.fixture
def server(tmp_path):
    root = tmp_path / "server"
    for name in (
        "deploy",
        "state",
        "logs",
        "releases",
        "shared/storage",
        "shared/database",
        "backups",
    ):
        (root / name).mkdir(parents=True, exist_ok=True)
    for name in (
        "common.sh",
        "deploy.sh",
        "rollback.sh",
        "database.sh",
        "database.py",
        "ssh-entry.sh",
        "artifact.py",
    ):
        shutil.copyfile(SCRIPTS / name, root / "deploy" / name)
        (root / "deploy" / name).chmod(0o755)
    env_file = file_at(root, "shared/.env", "DEMO_VALUE=preserved\n")
    upload = file_at(root, "shared/storage/customer-upload", "keep")
    database = root / "shared/database/admin.sqlite3"
    with sqlite3.connect(database) as db:
        db.executescript(
            "CREATE TABLE auth_guard(id); INSERT INTO auth_guard VALUES (1);"
            "CREATE TABLE alembic_version(version_num); INSERT INTO alembic_version VALUES ('0005');"
            "CREATE TABLE rows(value); INSERT INTO rows VALUES ('persistent');"
        )
    root_path = str(root)
    sudo = file_at(
        root,
        "mock-sudo",
        """#!/usr/bin/env bash
set -Eeuo pipefail
shift
if [[ $1 == -u ]]; then shift 2; fi
[[ $1 == -- ]]; shift
exec "$@"
""",
    )
    systemctl = file_at(
        root,
        "mock-systemctl",
        f"""#!/usr/bin/env bash
set -Eeuo pipefail
[[ $* == 'restart admin-system.service' ]]
readlink '{root_path}/current' >> '{root_path}/logs/restarts'
""",
    )
    health = file_at(
        root,
        "deploy/health-check.sh",
        f"""#!/usr/bin/env bash
set -Eeuo pipefail
[[ $(basename "$(realpath '{root_path}/current')") == "$1" ]]
[[ ! -f '{root_path}/state/fail-health' || $(cat '{root_path}/state/fail-health') != "$1" ]]
""",
    )
    for script in (sudo, systemctl, health):
        script.chmod(0o755)
    file_at(
        root,
        "deploy/server.conf",
        f"DEPLOY_PYTHON='{sys.executable}'\nDATABASE_PATH='{database}'\nBACKUP_DIR='{root}/backups'\n"
        f"HEALTHCHECK_URL='{URL}'\nSYSTEMCTL='{systemctl}'\nSUDO='{sudo}'\n",
    )
    ready_release(root, OLD)
    (root / "current").symlink_to(root / "releases" / OLD)
    file_at(root, "state/successful", OLD + "\n")
    return root, env_file, upload, database


def ready_release(root, sha):
    path = root / "releases" / sha
    file_at(path, ".ready", "")
    file_at(path, "RELEASE.json", json.dumps({"schema": "0005"}))
    (path / ".venv/bin").mkdir(parents=True)
    (path / ".venv/bin/python").symlink_to(sys.executable)
    return path


def apply_release(root, sha, archive, number, checksum=None):
    checksum = checksum or hashlib.sha256(archive).hexdigest()
    return run(
        "bash",
        str(root / "deploy" / "deploy.sh"),
        sha,
        checksum,
        str(number),
        URL,
        input=archive,
    )


@LINUX
def test_deploy_duplicate_failed_health_and_manual_rollback(server, tmp_path):
    root, env_file, upload, database = server
    valid = make_package(tmp_path)
    result = apply_release(root, NEW, valid, 1)
    assert result.returncode == 0, result.stderr
    assert (root / "current").resolve().name == NEW
    first_restarts = (root / "logs/restarts").read_text()
    assert apply_release(root, NEW, valid, 1).returncode == 0
    assert (root / "logs/restarts").read_text() == first_restarts

    broken = make_package(tmp_path, sha=NEXT)
    file_at(root, "state/fail-health", NEXT)
    result = apply_release(root, NEXT, broken, 2)
    assert result.returncode != 0
    assert (root / "current").resolve().name == NEW
    assert not (root / "releases" / NEXT).exists()
    assert "rolled_back" in (root / "logs/history.tsv").read_text()
    assert (
        "0005"
        in run(
            sys.executable,
            str(root / "deploy/database.py"),
            "inspect",
            str(root),
            str(database),
            str(root / "backups"),
        ).stdout.decode()
    )

    result = run("bash", str(root / "deploy/rollback.sh"))
    assert result.returncode == 0, result.stderr
    assert (root / "current").resolve().name == OLD
    assert env_file.read_text() == "DEMO_VALUE=preserved\n"
    assert upload.read_text() == "keep"
    with sqlite3.connect(database) as db:
        assert db.execute("SELECT value FROM rows").fetchone() == ("persistent",)
    assert apply_release(root, NEW, valid, 1).returncode != 0


@LINUX
def test_truncated_upload_lock_migration_guard_and_ssh_rejection(server, tmp_path):
    import fcntl

    root, *_ = server
    body = make_package(tmp_path, schema="0006")
    checksum = hashlib.sha256(body).hexdigest()
    assert apply_release(root, NEW, body[:-3], 1, checksum).returncode != 0
    with (root / "state/deploy.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert apply_release(root, NEW, body, 1).returncode != 0
    result = apply_release(root, NEW, body, 1)
    assert result.returncode != 0
    assert "数据库需要管理员批准迁移" in result.stdout.decode()
    process = run(
        "bash",
        str(root / "deploy/ssh-entry.sh"),
        env={**os.environ, "SSH_ORIGINAL_COMMAND": "sudo -s"},
    )
    assert process.returncode != 0
    assert (root / "current").resolve().name == OLD
    assert not (root / "logs/restarts").exists()


@LINUX
def test_cleanup_preserves_current_and_data(server):
    root, env_file, upload, database = server
    with (root / "state/successful").open("a") as history:
        for number in range(20, 32):
            sha = f"{number:040x}"
            ready_release(root, sha)
            history.write(sha + "\n")
    result = run(
        "bash",
        "-c",
        'source "$1"; acquire_lock; prune_releases',
        "_",
        str(root / "deploy/common.sh"),
    )
    assert result.returncode == 0, result.stderr
    assert (root / "current").resolve().name == OLD
    assert len(list((root / "releases").iterdir())) == 11
    assert all(path.exists() for path in (env_file, upload, database))


@LINUX
def test_uvicorn_can_inherit_existing_tcp_listener(tmp_path):
    """用真实 FastAPI 和 SQLite 验证二次启动复用同一个监听套接字。"""
    database = tmp_path / "tcp.sqlite3"
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{database}",
        "DRIVE_ROOT": str(tmp_path / "storage"),
        "INTELLIGENCE_WORKER": "false",
    }
    initial = run(sys.executable, "-m", "alembic", "upgrade", "head", cwd=REPO, env=env)
    assert initial.returncode == 0, initial.stderr
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(128)
        url = f"http://127.0.0.1:{listener.getsockname()[1]}/api/health"
        for _ in range(2):
            proc = subprocess.Popen(
                [
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "backend.app.preview:app",
                    "--fd",
                    str(listener.fileno()),
                    "--workers",
                    "1",
                ],
                cwd=REPO,
                env=env,
                pass_fds=(listener.fileno(),),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
            )
            try:
                for attempt in range(50):
                    assert proc.poll() is None, proc.stderr.read()
                    try:
                        with urlopen(url, timeout=0.25) as response:
                            assert json.load(response)["data"]["status"] == "online"
                        break
                    except OSError:
                        if attempt == 49:
                            pytest.fail("Uvicorn 未从继承的 TCP 监听套接字响应")
                        time.sleep(0.1)
            finally:
                proc.terminate()
                proc.communicate(timeout=10)
