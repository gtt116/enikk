from __future__ import annotations

import os
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from enikk import automation, service_ui
from enikk.automation_runtime import AutomationError
from enikk.automation_schema import ObservationRequest
from enikk.server import create_app
from enikk.version import __version__

WEB_HEADERS = {"X-Enikk-WebUI": "1", "Sec-Fetch-Site": "same-origin"}
TOKEN = "ab" * 32
AUTOMATION_HEADERS = {
    "Authorization": f"Bearer {TOKEN}", "X-Enikk-Version": __version__,
    "X-Enikk-Pid": str(os.getpid()), "X-Enikk-Session": "7",
}
LARGE_HWND = 2**53 + 1


@pytest.fixture(params=[False, True], ids=["desktop", "service-only"])
def service_only(request):
    return request.param


@pytest.fixture
def service(monkeypatch, tmp_path, service_only):
    monkeypatch.setattr(automation, "require_interactive_desktop", lambda: 7)
    monkeypatch.setattr(service_ui, "require_interactive_desktop", lambda: 7)
    monkeypatch.setenv("ENIKK_HOME", str(tmp_path))
    controller = Mock(spec=automation.Automation)
    controller.list_windows.return_value = {"windows": [
        {"hwnd": LARGE_HWND, "title": "Notes", "exe": "notes.exe", "pid": 123},
    ]}
    controller.observe.return_value = {"jpeg": "encoded-frame", "ui_elements": [{"text": "private OCR"}]}
    controller.action.return_value = {"action": "type-text"}
    eternity = Mock()
    eternity.config.language = "en"
    app = create_app(eternity, automation=controller, automation_token=TOKEN, service_only=service_only)
    return TestClient(app, base_url="http://127.0.0.1:8080"), controller


def test_startup_mode_selects_dashboard(service, service_only):
    client, _ = service
    home = client.get("/")
    assert home.status_code == 200
    marker = "service-dashboard" if service_only else "mode-home"
    assert f'data-testid="{marker}"' in home.text
    page = client.get("/static/service/index.html")
    assert page.status_code == 200
    assert 'data-testid="service-dashboard"' in page.text
    assert TOKEN not in page.text
    for asset in ("service.css", "service.js"):
        path = f"/static/service/{asset}"
        assert path in page.text
        assert client.get(path).status_code == 200


def test_desktop_without_automation_has_no_service_api():
    desktop = TestClient(create_app(Mock()))
    assert 'data-testid="mode-home"' in desktop.get("/").text
    assert desktop.get("/api/service", headers=WEB_HEADERS).status_code == 404


def test_dashboard_returns_local_setup_info_and_requires_same_origin(service, tmp_path):
    client, _ = service
    response = client.get("/api/service", headers=WEB_HEADERS)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    envelope = response.json()
    assert envelope["ok"] is True
    assert envelope["result"]["desktop_available"] is True
    assert envelope["result"]["version"] == __version__
    assert envelope["result"]["language"] == "en"
    assert envelope["result"]["args"][-2:] == ["--home-dir", str(tmp_path)]
    assert envelope["result"]["calls"] == []
    assert TOKEN not in response.text

    for headers in ({}, {**WEB_HEADERS, "Sec-Fetch-Site": "cross-site"}):
        denied = client.get("/api/service", headers=headers)
        assert denied.status_code == 401
        assert denied.json()["error"]["code"] == "AUTH_FAILED"
    assert client.get("/api/service", headers={**WEB_HEADERS, "Host": "foreign.example"}).status_code == 400


def test_packaged_dashboard_uses_the_unified_executable(service, service_only, monkeypatch, tmp_path):
    _, controller = service
    executable = str(tmp_path / "Program Files" / "Enikk" / "enikk.exe")
    monkeypatch.setattr(service_ui.sys, "frozen", True, raising=False)
    monkeypatch.setattr(service_ui.sys, "executable", executable)
    eternity = Mock()
    eternity.config.language = "en"
    app = create_app(eternity, automation=controller, automation_token=TOKEN, service_only=service_only)
    client = TestClient(app, base_url="http://127.0.0.1:8080")

    config = client.get("/api/service", headers=WEB_HEADERS).json()["result"]
    assert config["command"] == executable
    assert config["args"] == ["--home-dir", str(tmp_path)]


def test_preview_uses_the_shared_capture_path_and_validates_handles(service):
    client, controller = service
    response = client.get("/api/service/windows", headers=WEB_HEADERS)
    assert response.json() == {"ok": True, "result": {"windows": [
        {"hwnd": str(LARGE_HWND), "title": "Notes", "exe": "notes.exe"},
    ]}}
    paths = client.get("/openapi.json").json()["paths"]
    assert "get" in paths["/api/service"]
    assert "get" in paths["/api/service/windows"]
    assert "post" in paths["/api/service/windows/{hwnd}/preview"]

    for hwnd in ("0", "-1", "xyz", str(2**64)):
        invalid = client.post(f"/api/service/windows/{hwnd}/preview", headers=WEB_HEADERS)
        assert invalid.status_code == 400
        assert invalid.json()["error"]["code"] == "INVALID_ARGUMENT"
    preview_path = f"/api/service/windows/{LARGE_HWND}/preview"
    assert client.get(preview_path, headers=WEB_HEADERS).status_code == 405
    assert client.post(preview_path).status_code == 401
    controller.observe.assert_not_called()

    preview = client.post(preview_path, headers=WEB_HEADERS)
    assert preview.status_code == 200
    assert preview.json() == {"ok": True, "result": controller.observe.return_value}
    command, request, _ = controller.observe.call_args.args
    assert command == "analyze"
    assert request == ObservationRequest(hwnd=LARGE_HWND, include_image=True)
    assert client.get("/api/service", headers=WEB_HEADERS).json()["result"]["calls"] == []


def test_locked_desktop_blocks_preview_and_window_listing(service, monkeypatch):
    client, controller = service

    def locked() -> int:
        raise AutomationError("SESSION_UNAVAILABLE", "Desktop locked.")

    monkeypatch.setattr(service_ui, "require_interactive_desktop", locked)
    assert client.get("/api/service", headers=WEB_HEADERS).json()["result"]["desktop_available"] is False
    for method, path in (("GET", "/api/service/windows"), ("POST", "/api/service/windows/42/preview")):
        response = client.request(method, path, headers=WEB_HEADERS)
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "SESSION_UNAVAILABLE"
    controller.list_windows.assert_not_called()
    controller.observe.assert_not_called()


def test_history_records_authenticated_automation_calls_and_caps_retention(service, monkeypatch):
    client, controller = service
    monkeypatch.setattr(automation.win32gui, "GetWindowText", lambda hwnd: f"Window {hwnd}")
    assert client.get("/api/windows", headers=AUTOMATION_HEADERS).status_code == 200
    for hwnd in range(1, 100):
        response = client.post("/api/action/type-text", headers=AUTOMATION_HEADERS,
                               json={"hwnd": hwnd, "text": "private input"})
        assert response.status_code == 200
    controller.action.side_effect = AutomationError("ACTION_UNCERTAIN", "private error detail")
    failed = client.post("/api/action/type-text", headers=AUTOMATION_HEADERS,
                         json={"hwnd": LARGE_HWND, "text": "private input"})
    assert failed.status_code == 400
    denied = client.post("/api/action/type-text", json={"hwnd": 125, "text": "invalid auth"})
    assert denied.status_code == 401

    history = client.get("/api/service", headers=WEB_HEADERS)
    assert "private" not in history.text
    calls = history.json()["result"]["calls"]
    assert len(calls) == 100
    assert calls[-1]["hwnd"] == "1"
    latest = calls[0]
    assert latest == {
        "timestamp": latest["timestamp"], "command": "type-text", "hwnd": str(LARGE_HWND),
        "title": f"Window {LARGE_HWND}", "duration_ms": latest["duration_ms"], "error_code": "ACTION_UNCERTAIN",
    }
    assert latest["duration_ms"] >= 0
