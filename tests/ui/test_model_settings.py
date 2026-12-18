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


def test_provider_reopens_with_saved_region(ui_page, ui_base_url):
    from hermes_cli.auth import PROVIDER_REGISTRY

    url = f"{ui_base_url}/api/config"
    cn = "https://dashscope.aliyuncs.com/compatible-mode/v1"
    intl = "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"
    provider = ui_page.locator('select[x-model="config.model.provider"]')
    base_url = ui_page.locator('input[x-model="config.model.base_url"]')
    original = ui_page.request.get(url).json()["model"]
    try:
        assert ui_page.request.put(url, data={"model": {"provider": "dashscope-cn", "base_url": cn}}).ok
        for current, target, endpoint in [
            ("alibaba-cn", "alibaba", intl),
            ("alibaba", "alibaba-cn", cn),
        ]:
            ui_page.get_by_alt_text("Enikk", exact=True).click()
            ui_page.get_by_role("button", name="Settings", exact=True).click()
            expect(provider).to_have_value(current)
            expect(provider.locator("option:checked")).to_have_text(PROVIDER_REGISTRY[current].name)
            expect(base_url).to_have_value(cn if current == "alibaba-cn" else intl)
            provider.select_option(target)
            expect(base_url).to_have_value(endpoint)
            with ui_page.expect_response("**/api/config") as response:
                ui_page.get_by_role("button", name="Save", exact=True).click()
            assert response.value.ok
            saved = ui_page.request.get(url).json()["model"]
            assert (saved["provider"], saved["base_url"]) == (target, endpoint)
            ui_page.get_by_role("button", name="Cancel", exact=True).click()
    finally:
        assert ui_page.request.put(url, data={"model": original}).ok
