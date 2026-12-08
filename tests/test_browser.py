import os
import secrets
import shutil

import pytest
from playwright.sync_api import expect, sync_playwright


@pytest.fixture
def browser():
    with sync_playwright() as p:
        binary = os.getenv("CHROMIUM_PATH") or shutil.which("chromium")
        browser = p.chromium.launch(executable_path=binary)
        yield browser
        browser.close()


def sign_in(page, username, password):
    page.get_by_placeholder("请输入登录账号").fill(username)
    page.get_by_placeholder("请输入登录密码").fill(password)
    page.get_by_role("button", name="登录", exact=True).click()


def test_desktop_workflow(live, browser, tmp_path):
    base, setup, password = live
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    page.set_default_timeout(7000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(base + "/users")
    expect(page).to_have_url(base + "/login")
    expect(page.get_by_text("服务在线")).to_be_visible()
    page.screenshot(path=tmp_path / "login.png")
    sign_in(page, "admin", secrets.token_urlsafe())
    expect(page.get_by_role("alert")).to_contain_text("账号或密码错误")
    page.get_by_role("button", name="显示密码").click()
    expect(page.get_by_placeholder("请输入登录密码")).to_have_attribute("type", "text")
    page.goto(base + setup)
    password = password[:6]
    page.get_by_placeholder("请输入 6–128 位密码").fill(password)
    page.get_by_placeholder("请再次输入密码").fill(password)
    page.get_by_role("button", name="设置密码并进入后台").click()
    expect(page.get_by_role("heading", name="用户管理")).to_be_visible()
    page.get_by_role("button", name="切换导航栏").click()
    expect(page.locator(".shell")).to_have_class("shell compact")
    page.get_by_role("button", name="切换导航栏").click()
    page.get_by_role("button", name="新增用户").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_placeholder("3–48 位字母、数字、点、下划线或横线").fill("operator")
    dialog.get_by_placeholder("请输入用户昵称").fill("运营同事")
    second_password = secrets.token_hex(3)
    dialog.get_by_placeholder("请输入 6–128 位密码").fill(second_password)
    dialog.get_by_role("button", name="保存").click()
    expect(page.get_by_role("cell", name="运营同事 operator")).to_be_visible()
    search = page.get_by_placeholder("搜索账号、昵称或邮箱")
    search.fill("operator")
    expect(page.locator("tbody tr")).to_have_count(1)
    page.get_by_role("button", name="编辑 operator").click()
    dialog.get_by_placeholder("请输入用户昵称").fill("值班同事")
    dialog.get_by_role("button", name="保存").click()
    expect(page.get_by_text("值班同事", exact=True)).to_be_visible()
    page.get_by_role("button", name="禁用 operator").click()
    page.get_by_role("button", name="确认禁用").click()
    expect(page.locator("tbody")).to_contain_text("已禁用")
    page.get_by_role("button", name="启用 operator").click()
    page.get_by_role("button", name="确认启用").click()
    expect(page.locator("tbody")).to_contain_text("已启用")
    page.get_by_role("button", name="重置密码 operator").click()
    second_password = secrets.token_hex(3)
    dialog.get_by_placeholder("请输入 6–128 位密码").fill(second_password)
    dialog.get_by_role("button", name="确认重置").click()
    expect(dialog).not_to_be_visible()
    search.fill("")
    expect(page.locator("tbody tr")).to_have_count(2)
    page.screenshot(path=tmp_path / "users.png")
    page.get_by_role("button", name="退出登录").click()
    sign_in(page, "operator", second_password)
    expect(page.get_by_role("heading", name="个人中心")).to_be_visible()
    page.goto(base + "/users")
    expect(page).to_have_url(base + "/profile")
    page.get_by_role("button", name="修改密码").click()
    dialog.get_by_label("当前密码", exact=True).fill(second_password)
    newer = secrets.token_hex(3)
    dialog.get_by_label("新密码", exact=True).fill(newer)
    dialog.get_by_label("确认新密码", exact=True).fill(newer)
    dialog.get_by_role("button", name="保存密码").click()
    expect(page).to_have_url(base + "/login")
    sign_in(page, "operator", newer)
    expect(page).to_have_url(base + "/profile")
    assert not errors
    page.close()


def test_mobile(live, browser, tmp_path):
    base, setup, password = live
    page = browser.new_page(
        viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True
    )
    page.goto(base + setup)
    page.get_by_placeholder("请输入 6–128 位密码").fill(password)
    page.get_by_placeholder("请再次输入密码").fill(password)
    page.get_by_role("button", name="设置密码并进入后台").click()
    expect(page.get_by_role("heading", name="用户管理")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.get_by_role("button", name="切换导航栏").click()
    page.get_by_role("link", name="个人中心").click()
    expect(page.get_by_role("heading", name="个人中心")).to_be_visible()
    page.get_by_role("main").get_by_role("button", name="退出登录").click()
    expect(page.get_by_role("heading", name="登录后台")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.screenshot(path=tmp_path / "mobile-login.png")
    page.close()


def test_invite_recovery_after_refresh(live, browser):
    base, setup, password = live
    page = browser.new_page()
    page.goto(base + setup)
    expect(page.get_by_placeholder("请输入 6–128 位密码")).to_be_visible()
    expect(page).to_have_url(base + "/activate")
    page.reload()
    link = page.get_by_placeholder("请粘贴完整链接或邀请码")
    expect(link).to_be_visible()
    page.get_by_placeholder("请输入 6–128 位密码").fill(password)
    page.get_by_placeholder("请再次输入密码").fill(password)
    link.fill(base + "/activate")
    page.get_by_role("button", name="设置密码并进入后台").click()
    expect(page.get_by_role("alert")).to_contain_text("请粘贴完整的初始化链接")
    link.fill(base + setup)
    page.get_by_role("button", name="设置密码并进入后台").click()
    expect(page.get_by_role("heading", name="用户管理")).to_be_visible()
    page.close()


def test_shared_drive_ui(live, browser, tmp_path):
    base, setup, password = live
    page = browser.new_page(viewport={"width": 1280, "height": 850})
    page.goto(base + setup)
    page.get_by_placeholder("请输入 6–128 位密码").fill(password)
    page.get_by_placeholder("请再次输入密码").fill(password)
    page.get_by_role("button", name="设置密码并进入后台").click()
    page.get_by_role("link", name="全部文件").click()
    page.get_by_role("button", name="新建文件夹").click()
    box = page.get_by_role("dialog")
    box.get_by_role("textbox").fill("产品资料")
    box.get_by_role("button", name="确定").click()
    page.get_by_role("button", name="产品资料", exact=True).click()
    upload = page.locator("input[type=file]:not([webkitdirectory])")
    item = {
        "name": "工作说明.txt",
        "mimeType": "text/plain",
        "buffer": "云盘验收".encode(),
    }
    upload.set_input_files(item)
    expect(page.get_by_role("link", name="下载", exact=True)).to_be_visible()
    upload.set_input_files(item)
    page.get_by_role("button", name="保留两个").click()
    expect(
        page.get_by_role("button", name="工作说明 (2).txt", exact=True)
    ).to_be_visible()
    page.get_by_role("button", name="切换视图").click()
    expect(page.locator(".drive-grid")).to_be_visible()
    for path, title in [
        ("groups", "用户组管理"),
        ("permissions", "文件夹权限"),
        ("storage", "存储管理"),
        ("logs", "操作日志"),
        ("recent", "最近访问"),
        ("trash", "回收站"),
    ]:
        page.get_by_role("link", name=title, exact=True).click()
        expect(page.get_by_role("heading", name=title, exact=True)).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(base + "/files")
    expect(page.get_by_role("button", name="产品资料", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()
