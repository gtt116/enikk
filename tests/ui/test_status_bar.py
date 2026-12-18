"""Bottom status bar: the desktop service (API) indicator lives here."""
from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402  (after importorskip)

pytestmark = pytest.mark.ui

SERVICE_READY_TIP = "Service mode ready: external agents can connect to this Enikk instance"
SERVICE_OFF_TIP = "Service mode disabled: the automation API is unavailable"
GREEN_DOT = re.compile(r"(?:^|\s)bg-green-500(?:\s|$)")
GRAY_DOT = re.compile(r"(?:^|\s)bg-gray-500(?:\s|$)")


def _indicator(ui_page):
    return ui_page.get_by_test_id("status-bar").get_by_test_id("status-service")


def test_service_indicator_sits_in_bottom_status_bar(ui_page):
    status_bar = ui_page.get_by_test_id("status-bar")
    expect(status_bar).to_be_visible()
    indicator = _indicator(ui_page)
    expect(indicator).to_be_visible()
    expect(ui_page.get_by_test_id("status-service-label")).to_have_text("API")


def test_service_indicator_left_of_the_other_status_items(ui_page):
    status_bar = ui_page.get_by_test_id("status-bar")
    api = _indicator(ui_page).bounding_box()
    icon_finder = status_bar.get_by_text("Icon Finder", exact=True).bounding_box()
    assert api is not None and icon_finder is not None
    assert api["x"] < icon_finder["x"]


def test_service_indicator_is_no_longer_in_the_sidebar(ui_page):
    expect(ui_page.locator("#sidebar").get_by_test_id("status-service")).to_have_count(0)


def test_service_indicator_tooltip_explains_service_mode(ui_page):
    _indicator(ui_page).hover()
    expect(ui_page.get_by_text(SERVICE_READY_TIP)).to_be_visible()
    expect(ui_page.get_by_text("Click to open the service dashboard")).to_be_visible()
    expect(ui_page.get_by_test_id("status-service-dot")).to_have_class(GREEN_DOT)


def test_service_indicator_reports_disabled_service(ui_page):
    ui_page.route(
        "**/api/automation/status",
        lambda route: route.fulfill(
            status=200, content_type="application/json", body='{"enabled": false}'
        ),
    )
    ui_page.reload()
    expect(ui_page.get_by_test_id("mode-home")).to_be_visible()

    indicator = _indicator(ui_page)
    expect(indicator).to_be_visible()
    expect(ui_page.get_by_test_id("status-service-label")).to_have_text("API")
    expect(ui_page.get_by_test_id("status-service-dot")).to_have_class(GRAY_DOT)
    expect(indicator).to_be_disabled()
    expect(ui_page.get_by_role("button", name="Open dashboard", exact=True)).not_to_be_visible()

    indicator.hover()
    expect(ui_page.get_by_text(SERVICE_OFF_TIP)).to_be_visible()
    expect(ui_page.get_by_text("Click to open the service dashboard")).not_to_be_visible()
