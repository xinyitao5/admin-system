import os
import subprocess
import sys
from pathlib import Path

import httpx
from conftest import ROOT
from playwright.sync_api import expect
from test_auth_users import HEADERS, activate
from test_browser import browser, sign_in  # noqa: F401 — 复用现有 Chromium 夹具


def test_intelligence_desktop_and_mobile(live, installation, browser, tmp_path):  # noqa: F811
    base, setup, password = live
    with httpx.Client(base_url=base, headers=HEADERS) as client:
        activate(client, setup, password)
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/login")
    sign_in(page, "admin", password)
    expect(page.get_by_role("heading", name="用户管理", exact=True)).to_be_visible()
    page.goto(base + "/")
    expect(
        page.get_by_role("heading", name="美国市场每日热点监控中心", exact=True)
    ).to_be_visible()
    expect(page.get_by_text("暂无搜索榜数据。", exact=False)).to_be_visible()
    page.screenshot(
        path=tmp_path / "intelligence-desktop-unconfigured.png", full_page=True
    )
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("aside")).not_to_be_in_viewport()
    expect(
        page.get_by_role("heading", name="美国市场每日热点监控中心", exact=True)
    ).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(
        path=tmp_path / "intelligence-mobile-unconfigured.png", full_page=True
    )
    output = os.getenv("INTELLIGENCE_SCREENSHOT_DIR")
    if output:
        import shutil

        Path(output).mkdir(parents=True, exist_ok=True)
        for file in tmp_path.glob("intelligence-*-unconfigured.png"):
            shutil.copy2(file, Path(output) / file.name)
    page.set_viewport_size({"width": 1440, "height": 1000})
    page.get_by_role("link", name="热点管理", exact=True).click()
    expect(
        page.get_by_role("heading", name="美国市场热点管理", exact=True)
    ).to_be_visible()
    expect(
        page.get_by_role("heading", name="服务器密钥配置", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="立即更新", exact=True).click()
    expect(
        page.locator(".intel-table").filter(
            has=page.get_by_role("cell", name="手动采集", exact=True)
        )
    ).to_be_visible()
    # 独立临时库中的人工夹具；只验证渲染和导航，不充当实时数据。
    subprocess.run(
        [sys.executable, "tests/intelligence_cases.py", "collectors"],
        env=installation[0],
        cwd=ROOT,
        check=True,
    )
    page.goto(base + "/")
    expect(
        page.get_by_role("link", name="Fixture Keyword ↗", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="NBA / NFL 赛事", exact=True).click()
    expect(
        page.get_by_role("heading", name="球队与分区排名", exact=False)
    ).to_be_visible()
    page.get_by_role("button", name="社交媒体", exact=True).click()
    expect(
        page.get_by_role("link", name="测试夹具视频，非真实热门 ↗", exact=True)
    ).to_be_visible()
    page.goto(base + "/intelligence/games/1")
    expect(
        page.get_by_role("heading", name="比赛详情与技术统计", exact=True)
    ).to_be_visible()
    expect(page.get_by_role("cell", name="Fixture Player", exact=True)).to_be_visible()
    page.get_by_label("显示时区").select_option("Asia/Singapore")
    expect(page.locator(".intel-panel").first).to_contain_text("Asia/Singapore")
    assert not errors
    page.close()
