"""Theme and responsive layout of the empty-state home screen."""
from __future__ import annotations

import re

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402  (after importorskip)

pytestmark = pytest.mark.ui

DARK_CLASS = re.compile(r"(?:^|\s)dark(?:\s|$)")


def test_dark_mode_toggle_persists_across_reload(ui_page):
    expect(ui_page.locator("html")).not_to_have_class(DARK_CLASS)
    ui_page.get_by_role("button", name="Dark mode").click()
    expect(ui_page.locator("html")).to_have_class(DARK_CLASS)
    assert ui_page.evaluate("localStorage.getItem('enikk-dark')") == "1"

    ui_page.reload()
    expect(ui_page.get_by_test_id("mode-home")).to_be_visible()
    expect(ui_page.locator("html")).to_have_class(DARK_CLASS)


def test_cards_are_side_by_side_then_stack(ui_page):
    agent = ui_page.get_by_test_id("mode-agent").bounding_box()
    service = ui_page.get_by_test_id("mode-service").bounding_box()
    assert agent is not None and service is not None
    assert abs(agent["y"] - service["y"]) < 2
    assert agent["x"] < service["x"]

    ui_page.set_viewport_size({"width": 720, "height": 800})
    agent = ui_page.get_by_test_id("mode-agent").bounding_box()
    service = ui_page.get_by_test_id("mode-service").bounding_box()
    assert agent is not None and service is not None
    assert service["y"] >= agent["y"] + agent["height"] - 2