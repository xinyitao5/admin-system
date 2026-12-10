import sqlite3
import subprocess
import sys

import httpx
import pytest
from conftest import ROOT
from test_auth_users import HEADERS, activate, create, login


@pytest.mark.parametrize(
    "case",
    [
        "collectors",
        "retry_cache",
        "queue",
        "timezone",
        "failure_retains_data",
        "ai",
        "unconfigured",
        "social_history",
        "worker_success",
        "worker_retry",
        "reschedule",
        "expired_and_retention",
        "live_plan",
        "lease_fence",
        "rolling_snapshot",
    ],
)
def test_intelligence_scenarios(installation, case):
    subprocess.run(
        [sys.executable, "tests/intelligence_cases.py", case],
        cwd=ROOT,
        env=installation[0],
        check=True,
    )


def test_intelligence_permissions_and_configuration(live):
    base, setup, password = live
    with httpx.Client(base_url=base, headers=HEADERS) as admin:
        assert admin.get("/api/intelligence/dashboard").status_code == 401
        activate(admin, setup, password)
        data = admin.get("/api/intelligence/dashboard").json()["data"]
        assert data["topics"] == [] and data["games"] == [] and data["report"] is None
        assert [s["id"] for s in data["sources"]] == ["google_trends", "openai"]
        assert all("env" not in s for s in data["sources"])
        settings = admin.get("/api/intelligence/admin").json()["data"]["settings"]
        assert (
            settings["daily_time"] == "08:00"
            and settings["timezone"] == "Asia/Singapore"
        )
        assert (
            admin.put(
                "/api/intelligence/settings", json={**settings, "daily_time": "25:00"}
            ).status_code
            == 422
        )
        assert (
            admin.put(
                "/api/intelligence/sources/openai",
                json={"enabled": True, "api_key": "fixture-secret"},
            ).status_code
            == 422
        )
        for removed in ("nba", "nfl", "youtube", "tiktok"):
            assert (
                admin.put(
                    f"/api/intelligence/sources/{removed}", json={"enabled": True}
                ).status_code
                == 404
            )
        assert (
            admin.put(
                "/api/intelligence/sources/openai", json={"enabled": True}
            ).status_code
            == 200
        )
        configured = admin.get("/api/intelligence/admin").json()["data"]
        assert (
            next(s for s in configured["sources"] if s["id"] == "openai")["status"]
            == "unconfigured"
        )
        first = admin.post("/api/intelligence/update").json()["data"]
        second = admin.post("/api/intelligence/update").json()["data"]
        assert first["job_id"] == second["job_id"]
        assert (
            admin.post(
                "/api/intelligence/update", headers={"X-CSRF-Token": "wrong"}
            ).status_code
            == 403
        )
        assert create(admin, "intel-reader", password).status_code == 201
    with httpx.Client(base_url=base, headers=HEADERS) as reader:
        assert login(reader, "intel-reader", password).status_code == 200
        assert reader.get("/api/intelligence/dashboard").status_code == 200
        assert reader.get("/api/intelligence/reports").status_code == 200
        assert reader.get("/api/intelligence/admin").status_code == 403
        assert reader.get("/api/intelligence/logs").status_code == 403
        assert reader.post("/api/intelligence/update").status_code == 403
        assert (
            reader.put("/api/intelligence/settings", json=settings).status_code == 403
        )
        assert (
            reader.put(
                "/api/intelligence/sources/youtube", json={"enabled": False}
            ).status_code
            == 403
        )


def test_migration_round_trip_preserves_existing_business(installation):
    env = installation[0]
    path = env["DATABASE_URL"].removeprefix("sqlite:///")
    with sqlite3.connect(path) as db:
        user = db.execute("SELECT id, username, password_hash FROM users").fetchall()
        old_tables = {
            "user_groups",
            "user_group_members",
            "folders",
            "files",
            "folder_permissions",
            "upload_tasks",
            "recent_file_access",
            "operation_logs",
        }
        db.execute(
            "INSERT INTO folders (name, parent_id, owner, created_at, updated_at, deleted_at, inherit) VALUES (?,NULL,?,'2026-12-08','2026-12-08',NULL,1)",
            ("迁移保留测试", user[0][0]),
        )
        folders = db.execute("SELECT id, name, owner FROM folders").fetchall()
        db.commit()
    subprocess.run(
        [sys.executable, "-m", "alembic", "downgrade", "0002"],
        env=env,
        cwd=ROOT,
        check=True,
    )
    with sqlite3.connect(path) as db:
        assert (
            db.execute("SELECT id, username, password_hash FROM users").fetchall()
            == user
        )
        assert old_tables.issubset(
            {
                r[0]
                for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
        )
        assert db.execute("SELECT id, name, owner FROM folders").fetchall() == folders
    subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        env=env,
        cwd=ROOT,
        check=True,
    )
    subprocess.run(
        [sys.executable, "-m", "alembic", "check"], env=env, cwd=ROOT, check=True
    )
    with sqlite3.connect(path) as db:
        assert (
            db.execute("SELECT id, username, password_hash FROM users").fetchall()
            == user
        )
        assert db.execute("SELECT id, name, owner FROM folders").fetchall() == folders
