"""Shared service dashboard with a real local server and simulated desktop results."""
from __future__ import annotations

import base64
import re
from io import BytesIO

import pytest
from PIL import Image

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

pytestmark = pytest.mark.ui

TIMESTAMP = "2026-01-01T14:00:00+00:00"
LARGE_HWND = "9007199254740993"
COMMAND = r"C:\Program Files\Enikk\enikk.exe"


def _status(page, *, calls=(), desktop_available=True):
    page.route("**/api/service", lambda route: route.fulfill(json={"ok": True, "result": {
        "desktop_available": desktop_available, "version": "0.16.1", "language": "en",
        "command": COMMAND, "args": [], "calls": list(calls),
    }}))


def test_service_tabs_match_sidebar_underline_without_repeating_titles(ui_page):
    ui_page.route("**/api/service/windows", lambda route: route.fulfill(
        json={"ok": True, "result": {"windows": []}},
    ))
    chat = ui_page.get_by_role("button", name="Chat", exact=True)
    expect(chat).to_have_attribute("aria-pressed", "true")
    chat.evaluate("el => Promise.all(el.getAnimations().map(animation => animation.finished))")
    accent = chat.evaluate("el => getComputedStyle(el).borderBottomColor")
    ui_page.get_by_test_id("status-service").click()
    frame = ui_page.frame_locator("#main-content iframe")
    for first, second in [
        ("Use Enikk as a Skill", "Recent calls"), ("Recent calls", "Window preview"),
        ("Window preview", "Use Enikk as a Skill"),
    ]:
        active = frame.get_by_role("button", name=first, exact=True)
        other = frame.get_by_role("button", name=second, exact=True)
        expect(frame.get_by_text(first, exact=True)).to_have_count(1)
        expect(active).to_have_css("border-bottom-width", "2px")
        expect(active).to_have_css("border-bottom-color", accent)
        expect(active).to_have_css("border-top-width", "0px")
        expect(active).to_have_css("border-radius", "0px")
        other.click()
        expect(other).to_have_css("border-bottom-color", accent)
        expect(active).to_have_css("border-bottom-color", "rgba(0, 0, 0, 0)")
    expect(frame.get_by_test_id("service-window-preview")).not_to_be_visible()
    expect(frame.get_by_role("heading", name="CLI", exact=True)).to_be_visible()
    expect(frame.get_by_role("heading", name="MCP", exact=True)).to_be_visible()


def test_service_home_shows_cli_and_mcp_setup(browser_page, ui_base_url):
    page = browser_page
    page.add_init_script("""
        Object.defineProperty(navigator, 'clipboard', {
            value: { writeText: async text => { window.copiedText = text; } }
        });
    """)
    page.goto(ui_base_url)
    expect(page.get_by_test_id("service-dashboard")).to_be_visible()
    expect(page.get_by_role("heading", name="Desktop service")).to_be_visible()
    expect(page.get_by_test_id("mode-home")).to_have_count(0)
    calls = page.get_by_role("region", name="Recent calls")
    panel = page.get_by_role("region", name="Use Enikk as a Skill")
    connect = page.get_by_role("button", name="Use Enikk as a Skill", exact=True)
    expect(page.get_by_role("navigation").get_by_role("button")).to_have_text(
        ["Use Enikk as a Skill", "Recent calls", "Window preview"]
    )
    expect(connect).to_have_attribute("aria-pressed", "true")
    expect(calls).not_to_be_visible()
    expect(panel).to_be_visible()
    cli = panel.get_by_role("region", name="CLI", exact=True)
    mcp = panel.get_by_role("region", name="MCP", exact=True)
    expect(cli.locator("code")).to_be_visible()
    expect(mcp.locator("code")).to_be_visible()
    expect(cli.locator("code")).to_contain_text("windows list")
    expect(cli.locator("code")).to_contain_text("--home-dir")
    expect(mcp.locator("code")).to_contain_text('"mcpServers"')
    expect(cli.get_by_role("link")).to_have_attribute("href", re.compile("#set-up-the-enikk-skill-for-an-external-agent$"))
    expect(mcp.get_by_role("link")).to_have_attribute("href", re.compile("#connect-a-local-mcp-host$"))
    cli.get_by_role("button", name="Copy").click()
    expect(page.get_by_role("status")).to_have_text("Copied")
    assert page.evaluate("window.copiedText") == cli.locator("code").text_content()
    mcp.get_by_role("button", name="Copy").click()
    assert page.evaluate("window.copiedText") == mcp.locator("code").text_content()
    copied = page.evaluate("JSON.parse(window.copiedText).mcpServers.enikk")
    assert copied["args"][-1] == "mcp"
    assert copied["command"].endswith("python.exe")
    page.get_by_role("button", name="Recent calls", exact=True).click()
    expect(panel).not_to_be_visible()
    expect(calls).to_be_visible()
    connect.click()
    expect(cli.locator("code")).to_be_visible()
    expect(mcp.locator("code")).to_be_visible()
    expect(page.get_by_test_id("status-bar").get_by_text("OCR", exact=True)).to_be_visible()


def test_service_history_filters_failures_and_reports_locked_desktop(browser_page, ui_base_url):
    page = browser_page
    _status(page, desktop_available=False, calls=[
        {"timestamp": TIMESTAMP, "command": "click", "title": "Viewer", "hwnd": "13",
         "duration_ms": 82, "error_code": "ACTION_UNCERTAIN"},
        {"timestamp": TIMESTAMP, "command": "windows", "title": "", "hwnd": None,
         "duration_ms": 15, "error_code": None},
    ])
    page.goto(ui_base_url)
    page.get_by_role("button", name="Recent calls", exact=True).click()
    expect(page.get_by_role("alert")).to_contain_text("unlock the desktop session")
    table = page.get_by_role("table")
    expect(table.get_by_role("row")).to_have_count(3)
    # A 720px desktop window leaves 464px beside the default sidebar.
    page.set_viewport_size({"width": 464, "height": 800})
    assert table.evaluate("el => el.offsetWidth <= el.parentElement.clientWidth")
    page.get_by_role("checkbox", name="Failures only").check()
    expect(table.get_by_role("row")).to_have_count(2)
    expect(table.get_by_text("Outcome uncertain", exact=True)).to_be_visible()
    expect(table.get_by_text("Take a fresh screenshot", exact=False)).to_be_visible()


def test_offline_status_is_visible_once_on_each_service_tab(browser_page, ui_base_url):
    page = browser_page
    page.route("**/api/service", lambda route: route.abort())
    page.route("**/api/service/windows", lambda route: route.abort())
    page.goto(f"{ui_base_url}?lang=en")
    offline = page.get_by_text("Could not connect to the local Enikk service.", exact=True).filter(visible=True)
    expect(offline).to_have_count(1)
    for method in ("CLI", "MCP"):
        section = page.get_by_role("region", name=method, exact=True)
        expect(section.get_by_role("button", name="Copy")).to_be_disabled()
    page.get_by_role("button", name="Recent calls", exact=True).click()
    expect(offline).to_have_count(1)
    expect(page.get_by_text("No external calls yet.", exact=False)).not_to_be_visible()
    page.get_by_role("button", name="Window preview").click()
    expect(page.get_by_role("button", name="Refresh windows")).to_be_enabled()
    expect(offline).to_have_count(1)


def test_window_preview_filters_captures_and_shows_ocr_boxes(browser_page, ui_base_url):
    page = browser_page
    _status(page)
    page.route("**/api/service/windows", lambda route: route.fulfill(json={"ok": True, "result": {
        "windows": [
            {"title": "Notes", "exe": "notes.exe", "hwnd": LARGE_HWND},
            {"title": "Viewer", "exe": "viewer.exe", "hwnd": "71"},
        ],
    }}))
    buffer = BytesIO()
    Image.new("RGB", (1280, 500), "white").save(buffer, format="JPEG")
    jpeg = base64.b64encode(buffer.getvalue()).decode("ascii")
    page.route(f"**/api/service/windows/{LARGE_HWND}/preview", lambda route: route.fulfill(json={
        "ok": True, "result": {"jpeg": jpeg, "image_width": 1280, "image_height": 500, "timestamp": TIMESTAMP,
                               "ui_elements": [{"text": "Heading", "bbox": [100, 200, 500, 350]}]},
    }))
    page.goto(ui_base_url)
    page.get_by_role("button", name="Window preview").click()
    page.get_by_role("searchbox", name="Filter by window or process").fill("notes.exe")
    expect(page.get_by_role("button", name="Viewer viewer.exe")).to_have_count(0)
    page.get_by_role("button", name="Notes notes.exe").click()
    preview = page.get_by_role("region", name="Window preview")
    expect(preview.get_by_role("heading", name="Notes")).to_be_visible()
    expect(preview.locator("code")).to_contain_text(f"observe --hwnd {LARGE_HWND}")
    expect(preview.get_by_text("Capturing may bring this window to the foreground.")).to_be_visible()
    with page.expect_request(lambda request: request.url.endswith(f"/{LARGE_HWND}/preview")) as request_info:
        page.get_by_role("button", name="Capture frame").click()
    assert request_info.value.method == "POST"
    image = preview.get_by_role("img", name="Screenshot of Notes")
    expect(image).to_be_visible()
    assert image.evaluate("image => image.complete && image.naturalWidth === 1280")
    box = preview.locator(".service-boxes span")
    expect(box).to_have_count(1)
    expect(box).to_be_visible()
    preview.get_by_text("Recognized text (1)", exact=True).click()
    expect(preview.get_by_text("Heading", exact=True)).to_be_visible()
    page.get_by_role("checkbox", name="Show OCR boxes").uncheck()
    expect(box).not_to_be_visible()
    page.set_viewport_size({"width": 360, "height": 860})
    assert page.locator("body").evaluate("body => body.scrollWidth <= body.clientWidth")
