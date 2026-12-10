import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx
import pytest
from conftest import ROOT
from test_auth_users import HEADERS, activate, create, login


def checked(response, code=200):
    assert response.status_code == code, response.text
    return response.json()["data"]


@pytest.fixture
def reporting(live):
    base, setup, password = live
    today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
    start = today.replace(day=1)
    with httpx.Client(base_url=base, headers=HEADERS) as admin:
        activate(admin, setup, password)
        ids = [
            checked(create(admin, "operator" + name, password), 201)["id"]
            for name in ["a", "b", "c"]
        ]
        p = checked(
            admin.post(
                "/api/reporting/projects",
                json={
                    "code": "POD",
                    "name": "测试项目POD",
                    "enabled": True,
                    "start_date": str(start),
                    "version": 0,
                    "member_ids": ids[:2],
                },
            ),
            201,
        )
        q = checked(
            admin.post(
                "/api/reporting/projects",
                json={
                    "code": "SHOP",
                    "name": "另一个测试项目",
                    "enabled": True,
                    "start_date": str(start),
                    "version": 0,
                    "member_ids": [ids[0]],
                },
            ),
            201,
        )
        with (
            httpx.Client(base_url=base, headers=HEADERS) as a,
            httpx.Client(base_url=base, headers=HEADERS) as b,
            httpx.Client(base_url=base, headers=HEADERS) as outsider,
        ):
            checked(login(a, "operatora", password))
            checked(login(b, "operatorb", password))
            checked(login(outsider, "operatorc", password))
            yield {
                "admin": admin,
                "a": a,
                "b": b,
                "outsider": outsider,
                "ids": ids,
                "p": p,
                "q": q,
                "day": start,
                "today": today,
                "month": today.strftime("%Y-%m"),
            }


def rule(ctx, roi="2", pid=None, oid=None, day=None):
    return checked(
        ctx["admin"].post(
            "/api/reporting/policies",
            json={
                "project_id": pid,
                "operator_id": oid,
                "effective_date": str(day or ctx["day"]),
                "breakeven_roi": roi,
                "note": "测试规则",
            },
        ),
        201,
    )


def path(ctx, operator=0, project="p", day=None):
    return f"/api/reporting/entries/{ctx[project]['id']}/{ctx['ids'][operator]}/{day or ctx['day']}"


def report_body(**changes):
    return {
        "version": 0,
        "revenue_usd": "1000.00",
        "ad_spend_usd": "400.00",
        "orders": 20,
        "note": "明确的隔离测试数据",
        **changes,
    }


def monthly(ctx, client="admin", **params):
    return checked(
        ctx[client].get(
            "/api/reporting/month", params={"month": ctx["month"], **params}
        )
    )


def test_reporting_real_persistence_math_and_total(reporting, installation):
    c = reporting
    rule(c, "1.8")
    rule(c, "3", c["p"]["id"], c["ids"][1])
    a = checked(c["a"].put(path(c), json=report_body(ad_spend_usd="500")))
    b = checked(
        c["b"].put(
            path(c, 1),
            json=report_body(revenue_usd="600", ad_spend_usd="300", orders=10),
        )
    )
    assert (a["estimated_profit_usd"], a["roas"], a["aov_usd"]) == (
        "100.00",
        "2.0000",
        "50.00",
    )
    assert b["estimated_profit_usd"] == "-300.00"
    data = monthly(c, project_id=c["p"]["id"])
    assert data["summary"]["revenue_usd"] == "1600.00"
    assert data["summary"]["roas"] == "2.0000"
    assert data["summary"]["estimated_profit_usd"] == "-200.00"
    assert data["summary"]["estimated_profit_cny"] is None
    rate_form = {"usd_to_cny": "7.20", "version": data["settings"]["version"]}
    assert c["a"].put("/api/reporting/settings", json=rate_form).status_code == 403
    rate = checked(c["admin"].put("/api/reporting/settings", json=rate_form))
    assert c["admin"].put("/api/reporting/settings", json=rate_form).status_code == 409
    assert monthly(c)["summary"]["estimated_profit_cny"] == "-1440.00"
    assert monthly(c, "a")["summary"]["estimated_profit_cny"] == "720.00"
    checked(
        c["admin"].put(
            "/api/reporting/settings",
            json={"usd_to_cny": "7.10", "version": rate["version"]},
        )
    )
    assert monthly(c, "a")["summary"]["estimated_profit_cny"] == "710.00"
    assert len(data["by_operator"]) == 2
    checked(
        c["a"].put(
            path(c, project="q"),
            json=report_body(revenue_usd="100", ad_spend_usd="10", orders=2),
        )
    )
    assert monthly(c)["summary"]["revenue_usd"] == "1700.00"
    mine = monthly(c, "a")
    assert mine["summary"]["revenue_usd"] == "1100.00"
    assert all(
        i["operator_id"] == c["ids"][0] for d in mine["days"] for i in d["items"]
    )
    db_path = installation[0]["DATABASE_URL"].removeprefix("sqlite:///")
    with sqlite3.connect(db_path) as db:
        assert (
            db.execute(
                "SELECT revenue_cents FROM operator_daily_reports WHERE id=?",
                (a["id"],),
            ).fetchone()[0]
            == 100000
        )


def test_reporting_access_and_csrf(reporting):
    c = reporting
    checked(c["a"].put(path(c), json=report_body()))
    assert (
        c["b"]
        .get(
            "/api/reporting/month",
            params={"month": c["month"], "operator_id": c["ids"][0]},
        )
        .status_code
        == 403
    )
    assert c["b"].put(path(c), json=report_body()).status_code == 403
    assert c["a"].post(path(c) + "/recalculate", json={"version": 1}).status_code == 403
    assert c["a"].get("/api/reporting/audit").status_code == 403
    assert c["a"].get("/api/reporting/policies").status_code == 403
    assert (
        c["a"]
        .post(
            "/api/reporting/policies",
            json={"breakeven_roi": "2", "effective_date": str(c["day"])},
        )
        .status_code
        == 403
    )
    assert (
        c["a"]
        .post(
            "/api/reporting/projects",
            json={
                "code": "NO",
                "name": "禁止",
                "start_date": str(c["day"]),
                "version": 0,
            },
        )
        .status_code
        == 403
    )
    assert (
        c["a"]
        .put(path(c), json=report_body(), headers={"X-CSRF-Token": "wrong"})
        .status_code
        == 403
    )
    assert c["outsider"].get("/api/reporting/projects").json()["data"] == []
    assert (
        c["outsider"]
        .get(
            "/api/reporting/month",
            params={"month": c["month"], "project_id": c["p"]["id"]},
        )
        .status_code
        == 403
    )
    assert c["outsider"].put(path(c, 2), json=report_body()).status_code == 403
    ps = checked(c["a"].get("/api/reporting/projects"))
    assert all(m["operator_id"] == c["ids"][0] for p in ps for m in p["members"])


def test_reporting_snapshot_recalculation_and_audit(reporting):
    c = reporting
    rule(c, "2")
    saved = checked(c["a"].put(path(c), json=report_body()))
    rule(c, "4")
    assert monthly(c, "a")["days"][0]["items"][0]["breakeven_roi"] == "2.000000"
    edited = checked(c["a"].put(path(c), json=report_body(version=saved["version"])))
    assert edited["estimated_profit_usd"] == "200.00"
    assert (
        c["admin"]
        .post(path(c) + "/recalculate", json={"version": saved["version"]})
        .status_code
        == 409
    )
    new = checked(
        c["admin"].post(
            path(c) + "/recalculate",
            json={"version": edited["version"], "reason": "明确重算历史"},
        )
    )
    assert (
        new["breakeven_roi"] == "4.000000" and new["estimated_profit_usd"] == "-600.00"
    )
    log = next(
        r
        for r in checked(c["admin"].get("/api/reporting/audit"))["items"]
        if r["action"] == "recalculate"
    )
    assert log["before"]["estimated_profit_usd"] == "200.00"
    assert log["after"]["estimated_profit_usd"] == "-600.00"


def test_reporting_missing_roi_zero_and_rounding(reporting):
    c = reporting
    r = checked(c["a"].put(path(c), json=report_body()))
    assert r["estimated_profit_usd"] is None
    summary = monthly(c)["summary"]
    assert (
        summary["estimated_profit_usd"] is None and summary["profit_missing_count"] == 1
    )
    loss = checked(
        c["b"].put(
            path(c, 1), json=report_body(revenue_usd="0", ad_spend_usd="50", orders=0)
        )
    )
    assert loss["breakeven_roi"] is None and loss["estimated_profit_usd"] == "-50.00"
    assert monthly(c)["summary"]["estimated_profit_known_usd"] == "-50.00"
    rule(c)
    r = checked(
        c["admin"].post(path(c) + "/recalculate", json={"version": r["version"]})
    )
    assert r["estimated_profit_usd"] == "200.00"
    assert monthly(c)["summary"]["estimated_profit_usd"] == "150.00"
    zero = checked(
        c["b"].put(
            path(c, 1),
            json=report_body(
                version=loss["version"], revenue_usd="0", ad_spend_usd="0", orders=0
            ),
        )
    )
    assert (
        zero["roas"] is None
        and zero["aov_usd"] is None
        and zero["estimated_profit_usd"] == "0.00"
    )
    rule(c, "2.5", c["q"]["id"])
    rounded = checked(
        c["a"].put(
            path(c, project="q"),
            json=report_body(revenue_usd="0.01", ad_spend_usd="0.01", orders=1),
        )
    )
    assert rounded["estimated_profit_usd"] == "-0.02"


@pytest.mark.parametrize(
    "field,value",
    [
        ("revenue_usd", "-1"),
        ("revenue_usd", "0.001"),
        ("revenue_usd", "NaN"),
        ("orders", -1),
        ("orders", 1.5),
        ("estimated_profit_usd", "999"),
    ],
)
def test_reporting_rejects_invalid_and_client_profit(reporting, field, value):
    c = reporting
    assert c["a"].put(path(c), json=report_body(**{field: value})).status_code == 422


def test_reporting_skip_delete_and_concurrency(reporting):
    c = reporting
    assert (
        c["a"].post(path(c) + "/skip", json={"version": 0, "reason": " "}).status_code
        == 422
    )
    skipped = checked(
        c["a"].post(path(c) + "/skip", json={"version": 0, "reason": "当日无投放"})
    )
    assert "revenue_usd" not in skipped
    deleted = checked(
        c["a"].post(path(c) + "/delete", json={"version": skipped["version"]})
    )
    assert deleted["version"] == 2
    assert c["a"].put(path(c), json=report_body()).status_code == 409
    checked(c["a"].put(path(c), json=report_body(version=2)))
    assert monthly(c, "a")["summary"]["saved_count"] == 1
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(lambda _: c["b"].put(path(c, 1), json=report_body()), range(2))
        )
    assert sorted(r.status_code for r in responses) == [200, 409]


def test_reporting_projects_inactive_future_and_policy_priority(reporting):
    c = reporting
    rule(c, "2")
    rule(c, "2.5", oid=c["ids"][0])
    rule(c, "4", pid=c["p"]["id"])
    rule(c, "5", pid=c["p"]["id"], oid=c["ids"][0], day=c["today"] + timedelta(days=1))
    row = checked(c["a"].put(path(c), json=report_body()))
    assert row["breakeven_roi"] == "4.000000"
    assert (
        c["a"]
        .put(path(c, day=c["today"] + timedelta(days=1)), json=report_body())
        .status_code
        == 422
    )
    assert (
        c["admin"]
        .post(
            "/api/reporting/projects",
            json={
                "code": "pod",
                "name": "重复",
                "start_date": str(c["day"]),
                "member_ids": [],
                "version": 0,
            },
        )
        .status_code
        == 409
    )
    body = {k: c["p"][k] for k in ["code", "name", "enabled", "start_date", "version"]}
    changed = checked(
        c["admin"].put(
            f"/api/reporting/projects/{c['p']['id']}",
            json={**body, "member_ids": [c["ids"][1]]},
        )
    )
    assert changed["version"] == 2
    assert c["a"].put(path(c), json=report_body(version=1)).status_code == 403
    assert monthly(c, "a", project_id=c["p"]["id"])["summary"]["saved_count"] == 1
    checked(c["admin"].put(path(c), json=report_body(version=1)))
    assert (
        c["admin"]
        .put(f"/api/reporting/projects/{c['p']['id']}", json={**body, "member_ids": []})
        .status_code
        == 409
    )


def test_reporting_earlier_project_can_be_backfilled(reporting):
    c = reporting
    earlier = c["day"] - timedelta(days=1)
    project = checked(
        c["admin"].post(
            "/api/reporting/projects",
            json={
                "code": "EARLY",
                "name": "历史回填项目",
                "enabled": True,
                "start_date": str(earlier),
                "version": 0,
                "member_ids": [c["ids"][0]],
            },
        ),
        201,
    )
    result = checked(
        c["a"].put(
            f"/api/reporting/entries/{project['id']}/{c['ids'][0]}/{earlier}",
            json=report_body(),
        )
    )
    assert result["data_date"] == str(earlier)
    old = monthly(c, "a", project_id=c["p"]["id"])
    assert old["days"][0]["expected_count"] == 1
    assert c["a"].put(path(c, day=earlier), json=report_body()).status_code == 422


def test_reporting_migration_preserves_existing_tables(installation):
    env = installation[0]
    db_path = env["DATABASE_URL"].removeprefix("sqlite:///")
    with sqlite3.connect(db_path) as db:
        users = db.execute("SELECT id,username,password_hash FROM users").fetchall()
        db.execute(
            "INSERT INTO folders (name,parent_id,owner,created_at,updated_at,deleted_at,inherit) VALUES ('填报迁移保留',NULL,?,'2026-12-10','2026-12-10',NULL,1)",
            (users[0][0],),
        )
        folders = db.execute("SELECT id,name FROM folders").fetchall()
        db.execute(
            "INSERT INTO us_trending_topics (source,external_id,data_date,status,payload,created_at,updated_at,keyword,category) VALUES ('fixture','fixture','2026-12-10','observed','{}','2026-12-10','2026-12-10','迁移测试','Unclassified')"
        )
        topics = db.execute("SELECT id,keyword FROM us_trending_topics").fetchall()
        db.commit()
    for target in ["0003", "head"]:
        subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "downgrade" if target == "0003" else "upgrade",
                target,
            ],
            env=env,
            cwd=ROOT,
            check=True,
        )
        with sqlite3.connect(db_path) as db:
            assert (
                db.execute("SELECT id,username,password_hash FROM users").fetchall()
                == users
            )
            assert db.execute("SELECT id,name FROM folders").fetchall() == folders
            assert (
                db.execute("SELECT id,keyword FROM us_trending_topics").fetchall()
                == topics
            )
    subprocess.run(
        [sys.executable, "-m", "alembic", "check"], env=env, cwd=ROOT, check=True
    )
