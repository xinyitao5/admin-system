import os
import secrets
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture
def installation(tmp_path):
    """每个测试独立迁移磁盘 SQLite，执行正式的一次性初始化命令。"""
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite:///{tmp_path / 'test.sqlite3'}",
        "COOKIE_SECURE": "false",
        "DRIVE_ROOT": str(tmp_path / "objects"),
        "DRIVE_PROVIDER": "local",
        "INTELLIGENCE_WORKER": "false",  # 接口回归不访问外网；采集与队列另有隔离测试。
        "APP_ORIGINS": "http://127.0.0.1:38117,http://testserver",
    }
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=ROOT,
        env=env,
        check=True,
    )
    setup = subprocess.check_output(
        [sys.executable, "-m", "scripts.init_admin", "--invite"],
        cwd=ROOT,
        env=env,
        text=True,
    ).strip()
    return env, setup, secrets.token_urlsafe(20)


@pytest.fixture
def live(installation):
    import socket
    import time
    from urllib.request import urlopen

    env, setup, password = installation
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env["APP_ORIGINS"] = base
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "backend.app.preview:app",
            "--port",
            str(port),
            "--no-access-log",
        ],
        cwd=ROOT,
        env=env,
    )
    try:
        for _ in range(150):
            if proc.poll() is not None:
                pytest.fail("测试服务提前退出，请检查前端是否已构建")
            try:
                with urlopen(base + "/api/health", timeout=0.3) as response:
                    if response.status == 200:
                        break
            except OSError:
                time.sleep(0.1)
        else:
            pytest.fail("测试服务启动超时")
        yield base, setup, password
    finally:
        proc.terminate()
        proc.wait(timeout=10)
