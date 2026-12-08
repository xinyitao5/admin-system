import hashlib
import secrets

import httpx
from test_auth_users import HEADERS, activate, create, login


def test_private_drive_lifecycle(live):
    base, setup, password = live
    with (
        httpx.Client(base_url=base, headers=HEADERS, timeout=60) as a,
        httpx.Client(base_url=base, headers=HEADERS) as employee,
        httpx.Client(base_url=base, headers=HEADERS) as other,
    ):
        activate(a, setup, password)

        def call(c, method, path, body=None):
            res = c.request(method, "/api/drive" + path, json=body)
            assert res.is_success, res.text
            return res.json()["data"]

        uid = create(a, "editor", password).json()["data"]["id"]
        create(a, "viewer", password)
        login(employee, "editor", password)
        login(other, "viewer", password)
        root = call(a, "POST", "/folders", {"name": "共享"})
        dest = call(a, "POST", "/folders", {"name": "财务"})
        assert call(employee, "GET", "/list")["items"] == []
        call(a, "POST", "/admin/groups", {"name": "运营", "members": [uid]})
        group = call(a, "GET", "/admin/directory")["groups"][0]["id"]
        rights = [
            "list",
            "preview",
            "download",
            "upload",
            "mkdir",
            "edit",
            "copy",
            "move",
            "delete",
        ]
        rule = {"subject": "group", "subject_id": group, "rights": rights}

        def grant(rules):
            call(
                a,
                "PUT",
                f"/admin/permissions/{root}",
                {"inherit": True, "grants": rules},
            )

        grant([rule])
        sub = call(employee, "POST", "/folders", {"name": "资料", "parent_id": root})
        assert (
            employee.post("/api/drive/folders", json={"name": "越权"}).status_code
            == 403
        )
        block = secrets.token_bytes(8 * 1024 * 1024)
        count = 9
        body = {"folder": sub, "name": "样片.mp4", "size": len(block) * count + 3}
        task = call(employee, "POST", "/tasks", body)["id"]

        def send(i, data):
            return employee.put(
                f"/api/drive/tasks/{task}/parts/{i}",
                params={"sha256": hashlib.sha256(data).hexdigest()},
                content=data,
            )

        for i in range(count):
            assert send(i, block).is_success
        assert other.get(f"/api/drive/tasks/{task}").status_code == 403
        assert len(call(employee, "GET", f"/tasks/{task}")["parts"]) == count
        assert employee.post(f"/api/drive/tasks/{task}/finish").status_code == 409
        assert send(count, b"end").is_success
        fid = call(employee, "POST", f"/tasks/{task}/finish")
        file = f"/api/drive/files/{fid}"
        assert (
            employee.get(file + "/preview", headers={"Range": "bytes=-3"}).content
            == b"end"
        )
        assert other.get(file + "/download").status_code == 403
        assert other.get(f"/api/drive/thumb/{fid}").status_code == 403
        assert call(other, "GET", "/list?q=样片")["items"] == []
        assert call(employee, "GET", "/list?view=recent")["items"][0]["id"] == fid
        assert (
            employee.post(
                "/api/drive/action",
                json={"kind": "file", "id": fid, "action": "move", "destination": dest},
            ).status_code
            == 403
        )
        grant([rule, {"subject": "user", "subject_id": uid, "rights": ["list"]}])
        assert employee.get(file + "/preview").status_code == 403
        grant([rule])
        assert employee.post("/api/drive/tasks", json=body).status_code == 409
        task = call(employee, "POST", "/tasks", {**body, "conflict": "overwrite"})["id"]
        assert employee.post(f"/api/drive/tasks/{task}/finish").status_code == 409
        assert (
            employee.get(file + "/download", headers={"Range": "bytes=-3"}).content
            == b"end"
        )
        call(employee, "DELETE", f"/tasks/{task}")
        for action in ("delete", "restore"):
            call(
                employee,
                "POST",
                "/action",
                {"id": sub, "kind": "folder", "action": action},
            )
            if action == "delete":
                assert employee.get(file + "/download").status_code == 404
                assert call(other, "GET", "/list?view=trash")["items"] == []
        assert (
            employee.get(file + "/preview", headers={"Range": "bytes=-3"}).content
            == b"end"
        )
        assert call(a, "GET", "/admin/storage")["files"] == 1
        assert call(a, "GET", "/admin/logs")


def test_recovery_and_retention(live, installation):
    import io
    import json
    import sqlite3
    import subprocess
    import sys
    import zipfile
    from pathlib import Path

    from conftest import ROOT

    base, setup, password = live
    env = installation[0]
    with (
        httpx.Client(base_url=base + "/api/drive", headers=HEADERS) as c,
        httpx.Client(base_url=base, headers=HEADERS) as auth,
    ):
        activate(auth, setup, password)
        c.cookies.update(auth.cookies)
        c.headers.update({"X-CSRF-Token": auth.headers["X-CSRF-Token"]})

        def post(path, body):
            r = c.post(path, json=body)
            assert r.is_success, r.text
            return r.json()["data"]

        root = post("folders", dict(name="文档"))
        sub = post("folders", dict(name="共享", parent_id=root))
        assert (
            c.post("folders", json=dict(name="../无效", parent_id=sub)).status_code
            == 422
        )
        task = post("tasks", dict(folder=sub, name="笔记.txt", size=0))["id"]
        fid = post(f"tasks/{task}/finish", {})
        post("action", dict(kind="file", id=fid, action="copy", destination=root))
        refs = [dict(kind="folder", id=sub)]
        zipped = c.get("archive", params={"items": json.dumps(refs)})
        assert zipfile.ZipFile(io.BytesIO(zipped.content)).read("共享/笔记.txt") == b""
        post("action", dict(kind="folder", id=sub, action="delete"))
        post("folders", dict(name="共享", parent_id=root))
        op = dict(kind="folder", id=sub, action="restore")
        assert c.post("action", json=op).status_code == 409
        post("action", {**op, "keep": True})
        post("action", dict(kind="folder", id=sub, action="delete"))
        assert (
            c.post(
                "action", json=dict(kind="folder", id=sub, action="purge")
            ).status_code
            == 403
        )
        with sqlite3.connect(env["DATABASE_URL"].removeprefix("sqlite:///")) as db:
            db.execute(
                "update folders set deleted_at=datetime('now','-31 days') where id=?",
                (sub,),
            )
        subprocess.run(
            [
                sys.executable,
                "-c",
                "from backend.app.drive.cleanup import cleanup;cleanup()",
            ],
            env=env,
            cwd=ROOT,
            check=True,
        )
        rows = c.get("list", params={"folder": root}).json()["data"]["items"]
        survivor = next(r for r in rows if r["kind"] == "file")
        assert c.get(f"files/{survivor['id']}/download").is_success
        assert c.get(f"files/{fid}/download").status_code == 404
        assert len(list(Path(env["DRIVE_ROOT"]).iterdir())) == 1
