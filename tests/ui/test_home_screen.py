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
    expect(ui_page.get_by_test_id("mode-service-action")).to_have_text("Open setup guide")


def test_home_renders_chinese_labels(ui_page, ui_base_url):
    ui_page.goto(f"{ui_base_url}/static/index.html?lang=zh-CN")
    expect(ui_page.get_by_test_id("mode-agent")).to_contain_text("内置 Agent")
    expect(ui_page.get_by_test_id("mode-agent-action")).to_have_text("开始任务")
    expect(ui_page.get_by_test_id("mode-service")).to_contain_text("桌面服务")
    expect(ui_page.get_by_test_id("mode-service-action")).to_have_text("查看接入指南")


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
