import os
from pathlib import Path

import httpx
from playwright.sync_api import expect
from test_auth_users import HEADERS, activate, create
from test_browser import browser, sign_in  # noqa: F401


def test_reporting_ui_workflow_and_mobile(live, browser, tmp_path):  # noqa: F811
    base, setup, password = live
    with httpx.Client(base_url=base, headers=HEADERS) as client:
        activate(client, setup, password)
        a = create(client, "report-a", password).json()["data"]
        create(client, "report-b", password)
    page = browser.new_page(viewport={"width": 1440, "height": 1000})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/login")
    sign_in(page, "admin", password)
    expect(page).to_have_url(base + "/users")
    page.goto(base + "/reporting")
    expect(page.get_by_role("heading", name="运营数据填报", exact=True)).to_be_visible()
    expect(page.get_by_text("还没有项目", exact=False)).to_be_visible()
    page.get_by_role("button", name="项目管理", exact=True).click()
    page.get_by_role("button", name="新建项目", exact=True).click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("项目编号", exact=True).fill("POD")
    dialog.get_by_label("项目名称", exact=True).fill("浏览器测试项目")
    dialog.get_by_label("分配 report-a", exact=True).check()
    dialog.get_by_label("分配 report-b", exact=True).check()
    dialog.get_by_role("button", name="保存项目", exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(
        page.get_by_role("cell", name="POD · 浏览器测试项目", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="保本 ROI 设置", exact=True).last.click()
    page.get_by_label("保本ROI", exact=True).fill("2")
    page.get_by_role("button", name="保存 ROI 规则", exact=True).click()
    expect(page.get_by_text("全部项目 · 全部运营", exact=True)).to_be_visible()
    page.get_by_role("button", name="每日填报", exact=True).click()
    page.get_by_role("button", name="填报数据", exact=True).click()
    dialog.get_by_label("填报运营", exact=True).select_option(str(a["id"]))
    dialog.get_by_label("营业额USD", exact=True).fill("1000")
    dialog.get_by_label("广告消耗USD", exact=True).fill("400")
    dialog.get_by_label("成功订单数", exact=True).fill("20")
    expect(dialog.locator(".rp-preview strong")).to_have_text("100.00")
    dialog.get_by_role("button", name="保存填报", exact=True).click()
    expect(dialog).not_to_be_visible()
    expect(page.locator(".rp-card.rp-profit .rp-stat-value")).to_have_text("100.00")
    page.get_by_role("button", name="运营汇总", exact=True).click()
    expect(page.get_by_role("heading", name="运营月度汇总", exact=True)).to_be_visible()
    expect(page.locator(".rp-table tbody tr")).to_have_count(2)
    page.get_by_role("button", name="每日填报", exact=True).click()
    output = Path(os.getenv("REPORTING_SCREENSHOT_DIR", str(tmp_path)))
    output.mkdir(parents=True, exist_ok=True)
    expect(page.locator(".el-message")).to_have_count(0, timeout=10000)
    page.screenshot(path=output / "reporting-desktop-test-data.png", full_page=True)
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator("aside")).not_to_be_in_viewport()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.screenshot(path=output / "reporting-mobile-test-data.png", full_page=True)
    page.close()
    # 使用独立上下文，不能共用管理员 Cookie。
    context = browser.new_context()
    operator = context.new_page()
    operator.goto(base + "/login")
    sign_in(operator, "report-a", password)
    expect(operator).to_have_url(base + "/profile")
    operator.goto(base + "/reporting")
    expect(operator.get_by_text("运营视角 · 仅本人数据", exact=True)).to_be_visible()
    expect(operator.get_by_role("button", name="项目管理", exact=True)).to_have_count(0)
    expect(operator.get_by_role("button", name="修改日志", exact=True)).to_have_count(0)
    expect(operator.locator(".rp-card.rp-profit .rp-stat-value")).to_have_text("100.00")
    operator.goto(base + "/reporting/admin")
    expect(operator).to_have_url(base + "/profile")
    context.close()
    assert not errors
