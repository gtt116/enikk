"""Service-only dashboard with a real local server and simulated desktop results."""
from __future__ import annotations

import base64
from io import BytesIO

import pytest
from PIL import Image

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

pytestmark = pytest.mark.ui

TIMESTAMP = "2026-01-01T14:00:00+00:00"
LARGE_HWND = "9007199254740993"
COMMAND = r"C:\Program Files\Enikk\enikk-cli.exe"


def _status(page, *, calls=(), desktop_available=True):
    page.route("**/api/service", lambda route: route.fulfill(json={"ok": True, "result": {
        "desktop_available": desktop_available, "version": "0.16.1", "language": "en",
        "command": COMMAND, "args": [], "calls": list(calls),
    }}))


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
    panel = page.get_by_role("complementary", name="Connect to Enikk")
    expect(panel.locator("code")).to_contain_text("windows list")
    expect(panel.locator("code")).to_contain_text("--home-dir")
    page.get_by_role("button", name="MCP", exact=True).click()
    expect(panel.locator("code")).to_contain_text('"mcpServers"')
    panel.get_by_role("button", name="Copy").click()
    expect(page.get_by_role("status")).to_have_text("Copied")
    copied = page.evaluate("JSON.parse(window.copiedText).mcpServers.enikk")
    assert copied["args"][-1] == "mcp"
    assert copied["command"].endswith("python.exe")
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
    expect(page.get_by_test_id("service-desktop")).to_contain_text("unlock the desktop session")
    table = page.get_by_role("table")
    expect(table.get_by_role("row")).to_have_count(3)
    page.get_by_role("checkbox", name="Failures only").check()
    expect(table.get_by_role("row")).to_have_count(2)
    expect(table.get_by_text("Outcome uncertain", exact=True)).to_be_visible()
    expect(table.get_by_text("Take a fresh screenshot", exact=False)).to_be_visible()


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
    preview = page.get_by_test_id("service-window-preview")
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
