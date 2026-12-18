"""Model settings in the built-in agent dashboard."""
from __future__ import annotations

import pytest

pytest.importorskip("playwright.sync_api")
from playwright.sync_api import expect  # noqa: E402

pytestmark = pytest.mark.ui


def test_image_input_setting_round_trip(ui_page):
    def open_settings():
        ui_page.get_by_alt_text("Enikk", exact=True).click()
        ui_page.get_by_role("button", name="Settings", exact=True).click()
        return ui_page.get_by_label("Image input", exact=True)

    ui_page.get_by_role("button", name="Dark mode").click()
    field = open_settings()
    expect(field).to_have_css("color-scheme", "dark")
    expect(field).to_have_value("")
    for value, expected in [("true", True), ("false", False), ("", None)]:
        field.select_option(value)
        with ui_page.expect_response("**/api/config") as response:
            ui_page.get_by_role("button", name="Save", exact=True).click()
        assert response.value.ok
        assert response.value.request.post_data_json["model"]["supports_vision"] is expected
        ui_page.reload()
        field = open_settings()
        expect(field).to_have_value(value)
