import secrets
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import httpx
from argon2 import PasswordHasher
from conftest import ROOT

HEADERS = {"X-Requested-With": "admin-system"}


def activate(client, setup, password):
    result = client.post(
        "/api/auth/activate", json={"token": setup.split("#")[1], "password": password}
    )
    assert result.status_code == 200, result.text
    client.headers["X-CSRF-Token"] = result.json()["data"]["csrf"]


def login(client, username, password, remember=False):
    response = client.post(
        "/api/auth/login",
        json={"username": username, "password": password, "remember": remember},
    )
    if response.is_success:
        client.headers["X-CSRF-Token"] = response.json()["data"]["csrf"]
    return response


def create(client, username, password, role="user"):
    return client.post(
        "/api/users",
        json={
            "username": username,
            "nickname": username,
            "password": password,
            "email": None,
            "role": role,
            "status": "active",
        },
    )


def test_sessions_and_csrf(live, installation):
    base, setup, password = live
    env = installation[0]
    with httpx.Client(base_url=base, headers=HEADERS) as c:
        assert c.get("/api/users").status_code == 401
        body = {"username": "admin", "password": password}
        assert (
            c.post(
                "/api/auth/login",
                json=body,
                headers={"Origin": "https://invalid.example"},
            ).status_code
            == 403
        )
        assert httpx.post(base + "/api/auth/login", json=body).status_code == 403
        password = password[:6]
        response = c.post(
            "/api/auth/activate",
            json={"token": setup.split("#")[1], "password": password[:5]},
        )
        assert response.status_code == 422
        activate(c, setup, password)
        assert (
            c.post(
                "/api/auth/activate",
                json={"password": password, "token": setup.split("#")[1]},
            ).status_code
            == 400
        )
        repeat = subprocess.run(
            [sys.executable, "-m", "scripts.init_admin", "--invite"],
            cwd=ROOT,
            env=env,
            capture_output=True,
            check=False,
        )
        assert repeat.returncode != 0
        assert (
            c.post("/api/auth/logout", headers={"X-CSRF-Token": ""}).status_code == 403
        )
        assert c.get("/api/auth/me").headers["cache-control"] == "no-store"
        assert c.post("/api/auth/logout").status_code == 200
        assert c.get("/api/auth/me").status_code == 401
        session = login(c, "ADMIN", password).headers["set-cookie"].lower()
        assert (
            "httponly" in session
            and "samesite=lax" in session
            and "max-age" not in session
        )
        assert (
            "max-age=1209600"
            in login(c, "admin", password, True).headers["set-cookie"].lower()
        )
        with sqlite3.connect(env["DATABASE_URL"].removeprefix("sqlite:///")) as db:
            hashed = db.execute("select password_hash from users").fetchone()[0]
            assert hashed.startswith("$argon2id$") and PasswordHasher().verify(
                hashed, password
            )
            assert (
                c.cookies["admin_session"]
                != db.execute("select digest from auth_sessions").fetchone()[0]
            )
            db.execute(
                "update auth_sessions set expires_at=?",
                (str(datetime.now() - timedelta(days=1)),),
            )
        assert c.get("/api/auth/me").status_code == 401


def test_user_lifecycle(live):
    base, setup, password = live
    second = secrets.token_urlsafe(20)
    with (
        httpx.Client(base_url=base, headers=HEADERS) as c,
        httpx.Client(base_url=base, headers=HEADERS) as u,
    ):
        activate(c, setup, password)
        assert c.put("/api/users/1/status?status=disabled").status_code == 409
        fields = {
            "nickname": "运营同事",
            "email": "ops@example.com",
            "role": "user",
            "status": "active",
        }
        assert c.put("/api/users/1", json=fields).status_code == 409
        result = create(c, "member", second)
        assert result.status_code == 201
        uid = result.json()["data"]["id"]
        assert "password_hash" not in result.text
        assert create(c, "MEMBER", second).status_code == 409
        assert c.put(f"/api/users/{uid}", json=fields).is_success
        assert (
            c.get(
                "/api/users", params={"q": "运营", "role": "user", "status": "active"}
            ).json()["data"]["total"]
            == 1
        )
        assert c.get("/api/users", params={"q": "%"}).json()["data"]["total"] == 0
        assert (
            c.get("/api/users?size=1&page=2").json()["data"]["items"][0]["username"]
            == "admin"
        )
        assert c.get("/api/users/stats").json()["data"] == {
            "total": 2,
            "active": 2,
            "disabled": 0,
            "admins": 1,
        }
        assert login(u, "member", second).is_success
        assert u.get("/api/auth/me").json()["data"]["user"]["last_login_at"]
        assert u.get("/api/users").status_code == 403
        assert create(u, "denied", second).status_code == 403
        assert c.put(f"/api/users/{uid}/status?status=disabled").is_success
        assert u.get("/api/auth/me").status_code == 401
        assert login(u, "member", second).status_code == 401
        assert c.put(f"/api/users/{uid}/status?status=active").is_success
        assert login(u, "member", second).is_success
        new = secrets.token_urlsafe(20)
        assert c.post(f"/api/users/{uid}/password", json={"password": new}).is_success
        assert u.get("/api/auth/me").status_code == 401
        assert login(u, "member", second).status_code == 401
        assert login(u, "member", new).is_success
        assert u.post(
            "/api/auth/password", json={"current_password": new, "password": second}
        ).is_success
        assert u.get("/api/auth/me").status_code == 401
        assert login(u, "member", second).is_success


def test_rate_limit(live):
    base, setup, password = live
    with httpx.Client(base_url=base, headers=HEADERS) as c:
        activate(c, setup, password)
        for _ in range(8):
            assert login(c, "admin", secrets.token_urlsafe()).status_code == 401
        assert login(c, "ADMIN", password).status_code == 429


def test_concurrent_admin_changes(live):
    base, setup, password = live
    with (
        httpx.Client(base_url=base, headers=HEADERS) as a,
        httpx.Client(base_url=base, headers=HEADERS) as b,
    ):
        activate(a, setup, password)
        uid = create(a, "secondadmin", password, "admin").json()["data"]["id"]
        assert login(b, "secondadmin", password).is_success
        with ThreadPoolExecutor(max_workers=2) as pool:
            calls = [
                pool.submit(c.put, f"/api/users/{user_id}/status?status=disabled")
                for c, user_id in [(a, 1), (b, uid)]
            ]
            assert sorted(f.result().status_code for f in calls) == [200, 409]


def test_role_changes_revoke_old_sessions(live):
    base, setup, password = live
    with (
        httpx.Client(base_url=base, headers=HEADERS) as owner,
        httpx.Client(base_url=base, headers=HEADERS) as colleague,
    ):
        activate(owner, setup, password)
        uid = create(owner, "colleague", password, "admin").json()["data"]["id"]
        assert login(colleague, "colleague", password).is_success
        assert colleague.get("/api/users").is_success
        fields = {"nickname": "同事", "email": None, "role": "user", "status": "active"}
        assert owner.put(f"/api/users/{uid}", json=fields).is_success
        assert colleague.get("/api/users").status_code == 401
        assert login(colleague, "colleague", password).is_success
        assert colleague.get("/api/users").status_code == 403


def test_pending_invite_can_be_reissued(installation):
    env, setup, _ = installation
    renewed = subprocess.check_output(
        [sys.executable, "-m", "scripts.init_admin", "--invite"],
        cwd=ROOT,
        env=env,
        text=True,
    ).strip()
    assert setup != renewed
    import hashlib

    with sqlite3.connect(env["DATABASE_URL"].removeprefix("sqlite:///")) as db:
        assert db.execute("select count(*) from users").fetchone()[0] == 1
        stored = db.execute("select digest from auth_sessions").fetchall()
        assert stored == [(hashlib.sha256(renewed.split("#")[1].encode()).hexdigest(),)]
