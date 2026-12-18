"""Empty-state home screen: agent and desktop service modes."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402  (after importorskip)

pytestmark = pytest.mark.ui

GUIDE_HREF = (
    "https://github.com/gtt116/enikk"
    "#set-up-the-enikk-skill-for-an-external-agent"
)
COMPOSER = 'textarea[x-ref="inputRef"]'


def test_home_shows_both_modes(ui_page):
    expect(ui_page.get_by_test_id("mode-home")).to_be_visible()
    expect(ui_page.get_by_test_id("mode-agent")).to_contain_text("Built-in agent")
    expect(ui_page.get_by_test_id("mode-agent")).to_contain_text("inspect the window")
    expect(ui_page.get_by_test_id("mode-agent-action")).to_have_text("Start a task")
    expect(ui_page.get_by_test_id("mode-service")).to_contain_text("Desktop service")
    expect(ui_page.get_by_test_id("mode-service")).to_contain_text("Keep Enikk running")
    expect(ui_page.get_by_role("button", name="Open dashboard", exact=True)).to_be_visible()
    expect(ui_page.get_by_test_id("mode-service-action")).to_have_text("Open setup guide")


def test_home_renders_chinese_labels(ui_page, ui_base_url):
    ui_page.goto(f"{ui_base_url}/static/index.html?lang=zh-CN")
    expect(ui_page.get_by_test_id("mode-agent")).to_contain_text("内置 Agent")
    expect(ui_page.get_by_test_id("mode-agent-action")).to_have_text("开始任务")
    expect(ui_page.get_by_test_id("mode-service")).to_contain_text("桌面服务")
    expect(ui_page.get_by_test_id("mode-service-action")).to_have_text("查看接入指南")
    ui_page.get_by_role("button", name="打开服务面板", exact=True).click()
    expect(ui_page.get_by_role("dialog")).to_have_count(0)
    service = ui_page.locator("#main-content").get_by_role("region", name="桌面服务")
    frame = service.frame_locator("iframe")
    expect(frame.get_by_role("navigation").get_by_role("button")).to_have_text(
        ["将 Enikk 用作 Skill", "最近调用", "窗口预览"]
    )
    expect(frame.get_by_role("region", name="将 Enikk 用作 Skill")).to_be_visible()
    expect(frame.get_by_text("将 Enikk 用作 Skill", exact=True)).to_have_count(1)
    service.get_by_role("button", name="返回").click()
    expect(ui_page.get_by_test_id("mode-home")).to_be_visible()


def test_service_dashboard_uses_main_view_and_preserves_draft(ui_page):
    composer = ui_page.locator(COMPOSER)
    composer.fill("unfinished draft")
    ui_page.get_by_role("button", name="Dark mode").click()
    history_length = ui_page.evaluate("history.length")
    ui_page.get_by_role("button", name="Open dashboard", exact=True).click()
    expect(ui_page.get_by_role("dialog")).to_have_count(0)
    expect(composer).not_to_be_visible()
    service = ui_page.locator("#main-content").get_by_role("region", name="Desktop service")
    frame = service.frame_locator("iframe")
    expect(frame.get_by_role("region", name="Use Enikk as a Skill")).to_be_visible()
    expect(frame.get_by_test_id("status-bar")).not_to_be_visible()
    expect(frame.locator("html")).to_have_class("dark")
    cli = frame.get_by_role("region", name="CLI", exact=True)
    mcp = frame.get_by_role("region", name="MCP", exact=True)
    expect(cli.locator("code")).to_contain_text("windows list")
    expect(mcp.locator("code")).to_contain_text("mcpServers")
    ui_page.get_by_role("button", name="Light mode").click()
    expect(frame.locator("html")).not_to_have_class("dark")
    expect(mcp.locator("code")).to_be_visible()
    mcp.get_by_role("button", name="Copy").focus()
    ui_page.keyboard.press("Escape")
    expect(service).not_to_be_visible()
    expect(ui_page.get_by_role("button", name="Open dashboard", exact=True)).to_be_focused()
    expect(composer).to_have_value("unfinished draft")
    expect(ui_page.locator("#main-content iframe")).to_have_count(0)

    indicator = ui_page.get_by_test_id("status-service")
    indicator.click()
    expect(cli.locator("code")).to_be_visible()
    expect(mcp.locator("code")).to_be_visible()
    service.get_by_role("button", name="Back").click()
    expect(ui_page.locator("#main-content iframe")).to_have_count(0)
    expect(indicator).to_be_focused()
    expect(composer).to_have_value("unfinished draft")
    assert ui_page.evaluate("history.length") == history_length


@pytest.mark.parametrize("tab", ["IM", "Cron"])
def test_first_background_session_keeps_service_preview_open(ui_page, tab):
    ui_page.route("**/api/service/windows", lambda route: route.fulfill(json={"ok": True, "result": {
        "windows": [{"title": "Notes", "exe": "notes.exe", "hwnd": "42"}],
    }}))
    sidebar = ui_page.locator("#sidebar")
    sidebar.get_by_role("button", name=tab, exact=True).click()
    ui_page.get_by_role("button", name="Open dashboard", exact=True).click()
    frame = ui_page.frame_locator("#main-content iframe")
    frame.get_by_role("button", name="Window preview").click()
    search = frame.get_by_role("searchbox")
    search.fill("notes.exe")
    frame.get_by_role("button", name="Notes notes.exe").click()

    # Let the next session poll populate the sidebar while the preview is in use.
    session_id = "im-first" if tab == "IM" else "cron_first_1"
    ui_page.route("**/api/sessions?*", lambda route: route.fulfill(json=[{
        "id": session_id, "title": "Background task", "started_at": 1700000000,
        "is_im": tab == "IM", "is_cron": tab == "Cron",
    }]))
    session = sidebar.get_by_text("Background task", exact=True)
    expect(session).to_be_visible()
    expect(search).to_have_value("notes.exe")
    expect(frame.get_by_role("heading", name="Notes")).to_be_visible()

    session.click()
    expect(ui_page.locator("#main-content iframe")).to_have_count(0)
    assert ui_page.url.endswith(f"?session={session_id}")


def test_service_view_returns_to_previous_page_and_keeps_sidebar_usable(ui_page):
    sidebar = ui_page.locator("#sidebar")
    main = ui_page.locator("#main-content")
    api = ui_page.get_by_test_id("status-service")
    sidebar.get_by_role("button", name="Cron Jobs").click()
    expect(main.get_by_role("heading", name="Cron Jobs")).to_be_visible()
    api.click()
    expect(main.get_by_role("heading", name="Desktop service")).to_be_visible()
    main.get_by_role("button", name="Back").click()
    expect(main.get_by_role("heading", name="Cron Jobs")).to_be_visible()
    api.click()
    sidebar.get_by_role("button", name="Skills").click()
    expect(main.get_by_role("heading", name="Skills")).to_be_visible()
    expect(main.locator("iframe")).to_have_count(0)


def test_start_task_focuses_composer(ui_page):
    composer = ui_page.locator(COMPOSER)
    composer.evaluate("el => el.blur()")
    expect(composer).not_to_be_focused()
    ui_page.get_by_test_id("mode-agent-action").click()
    expect(composer).to_be_focused()


def test_service_guide_link_opens_new_tab(ui_page):
    link = ui_page.get_by_test_id("mode-service-action")
    expect(link).to_have_attribute("href", GUIDE_HREF)
    expect(link).to_have_attribute("target", "_blank")
    rel = (link.get_attribute("rel") or "").split()
    assert "noopener" in rel
    assert "noreferrer" in rel
