"""Windows CLI protocol, capture and input regression coverage."""
from __future__ import annotations

import base64
import ctypes
from urllib.parse import parse_qs, urlsplit
import json
import os
from contextlib import contextmanager
from threading import Lock
from time import monotonic
from types import SimpleNamespace
from unittest.mock import Mock, PropertyMock

import cv2
import numpy as np
import pytest
import win32api
import win32con
from fastapi import FastAPI
from fastapi.testclient import TestClient

from enikk import automation
from enikk.automation_client import http_request, request_timeout
from enikk.automation_runtime import AutomationError, discover, live_instance, publish
from enikk.cli import _command_params, _write_image, parse_args
from enikk.game import input as input_module
from enikk.game.window import Region
from enikk.version import __version__


TOKEN = "1" * 64


@pytest.fixture
def service(monkeypatch):
    monkeypatch.setattr(automation, "require_interactive_desktop", lambda: 3)
    monkeypatch.setattr(automation.win32gui, "GetForegroundWindow", lambda: 42)
    monkeypatch.setattr(automation.win32process, "GetWindowThreadProcessId", lambda hwnd: (8, 9))
    controller = Mock()
    controller.input_lock = Lock()
    controller.window.get_client_region.return_value = Region(5, 6, 40, 30)
    controller.config.workspace.screenshot_max_dim = 20
    controller.ui_parser.has_icon_detector = False
    controller.ui_parser.parse.return_value = [{"text": "Done", "bbox": [1, 2, 3, 4], "center": [2, 3]}]
    controller.capture.capture.return_value = np.full((30, 40, 3), 127, dtype=np.uint8)
    return automation.Automation(controller)


def payload(*argv):
    args = parse_args(list(argv))
    method, endpoint, body = http_request(args.group, args.command, _command_params(args, None))
    model = {
        "capture": automation.CaptureRequest, "analyze": automation.ObservationRequest,
        "click": automation.ClickRequest, "move": automation.PointRequest,
        "scroll": automation.ScrollRequest, "swipe": automation.SwipeRequest,
        "press-key": automation.KeyRequest, "hotkey": automation.HotkeyRequest,
        "type-text": automation.TextRequest, "list": automation.WindowFilters,
    }[args.command]
    if method == "GET":
        body = {key: value[0] for key, value in parse_qs(urlsplit(endpoint).query).items()}
    return {"group": args.group, "command": args.command, "args": model.model_validate(body),
            "deadline": monotonic() + 5}


def execute(service, request):
    if request["group"] == "windows":
        return service.list_windows(request["args"])
    operation = service.observe if request["group"] == "observe" else service.action
    return operation(request["command"], request["args"], request["deadline"])


def headers(**overrides):
    return {"Authorization": f"Bearer {TOKEN}", "X-Enikk-Version": __version__,
            "X-Enikk-Pid": str(os.getpid()), "X-Enikk-Session": "3", **overrides}


def test_runtime_round_trip_and_rejects_unprotected_copy(tmp_path):
    path = tmp_path / "automation-runtime.json"
    publish(path, 12345, TOKEN, __version__)
    runtime = discover(path)
    assert (runtime["pid"], runtime["port"], runtime["token"]) == (os.getpid(), 12345, TOKEN)
    assert runtime["version"] == __version__
    assert runtime["protocols"] == [1]

    unprotected = tmp_path / "unprotected.json"
    unprotected.write_bytes(path.read_bytes())
    with pytest.raises(AutomationError, match="private automation runtime"):
        discover(unprotected)


def test_discovery_rejects_stale_pid(tmp_path):
    path = tmp_path / "automation-runtime.json"
    publish(path, 12345, TOKEN, __version__)
    runtime = discover(path)
    runtime["started"] -= 1
    path.write_text(json.dumps(runtime))
    with pytest.raises(AutomationError, match="private automation runtime"):
        discover(path)


@pytest.mark.parametrize("extra", [
    {"X-Enikk-Version": "0.15.0"},
    {"X-Enikk-Version": "0.17.0+3.gabcdef0", "X-Enikk-Protocol": "1"},
    {"X-Enikk-Version": "", "X-Enikk-Protocol": "1"},
])
def test_endpoint_accepts_legacy_and_negotiated_clients_from_other_builds(service, extra):
    app = FastAPI()
    app.include_router(automation.create_automation_router(service, TOKEN), prefix="/api")
    response = TestClient(app).post(
        "/api/action/press-key", json={"hwnd": 42, "key": "enter"},
        headers=headers(**extra),
    )
    assert response.json() == {"ok": True, "result": {"hwnd": 42, "action": "press-key"}}
    service.controller.input.press_key.assert_called_once()


def test_endpoint_checks_auth_protocol_and_session_before_input(service):
    app = FastAPI()
    app.include_router(automation.create_automation_router(service, TOKEN), prefix="/api")
    client = TestClient(app)
    params = {"hwnd": 42, "key": "enter"}

    response = client.post("/api/action/press-key", json=params)
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "AUTH_FAILED"

    for bad, code in [({"X-Enikk-Protocol": "2"}, "VERSION_MISMATCH"),
                      ({"X-Enikk-Protocol": ""}, "VERSION_MISMATCH"),
                      ({"X-Enikk-Protocol": "wrong"}, "VERSION_MISMATCH"),
                      ({"X-Enikk-Version": ""}, "VERSION_MISMATCH"),
                      ({"X-Enikk-Pid": "0"}, "ENIKK_UNAVAILABLE"),
                      ({"X-Enikk-Session": "0"}, "SESSION_UNAVAILABLE")]:
        response = client.post("/api/action/press-key", json=params, headers=headers(**bad))
        assert response.status_code == 400
        assert response.json()["error"]["code"] == code
    service.controller.input.press_key.assert_not_called()


def test_window_filters_apply_together(service):
    windows = [
        {"hwnd": 1, "title": "Main GAME Window", "exe": "game.exe"},
        {"hwnd": 2, "title": "Game", "exe": "other-game.exe"},
        {"hwnd": 3, "title": "Settings", "exe": "game.exe"},
    ]
    service.controller.window_picker.enum_visible_windows.return_value = windows
    result = execute(service, payload("windows", "list", "--title", "game", "--exe", "GAME.EXE"))
    assert result == {"windows": windows[:1]}
    assert execute(service, payload("windows", "list")) == {"windows": windows}


@pytest.mark.parametrize(("legacy", "flags"), [("analyze", []), ("capture", ["--no-analyze"])])
def test_legacy_observe_syntax_maps_to_the_current_request(legacy, flags):
    options = ["--hwnd", "42", "--image-out", "shot.jpeg"]
    assert parse_args(["observe", legacy, *options]) == parse_args(["observe", *flags, *options])


def test_observe_analyzes_the_saved_frame_by_default_and_can_skip_recognition(service, tmp_path):
    controller = service.controller
    path = tmp_path / "shot.jpeg"
    result = execute(service, payload("observe", "--hwnd", "42", "--image-out", str(path)))
    controller.ui_parser.parse.assert_called_once()
    assert controller.ui_parser.parse.call_args.args[0] is controller.capture.capture.return_value
    assert result["parse_status"] == "ocr_only"
    assert (result["width"], result["height"]) == (40, 30)
    assert (result["image_width"], result["image_height"]) == (20, 15)
    assert result["ui_elements"][0]["text"] == "Done"
    path.write_bytes(b"old")
    _write_image(str(path), base64.b64decode(result["jpeg"]))
    image = cv2.imread(str(path))
    assert image.shape == (15, 20, 3) and (image == 127).all()

    controller.ui_parser.parse.reset_mock()
    result = execute(service, payload("observe", "--hwnd", "42", "--no-analyze", "--image-out", str(path)))
    assert result["parse_status"] == "skipped"
    assert "ui_elements" not in result
    assert "jpeg" in result
    controller.ui_parser.parse.assert_not_called()


def test_capture_rejects_geometry_change_and_invalid_handle(service):
    controller = service.controller
    args = payload("observe", "--hwnd", "42")
    controller.window.get_client_region.side_effect = [Region(5, 6, 40, 30), Region(6, 6, 40, 30)]
    with pytest.raises(AutomationError) as exc:
        execute(service, args)
    assert exc.value.code == "CAPTURE_FAILED"
    controller.ui_parser.parse.assert_not_called()

    controller.window.is_valid.return_value = False
    with pytest.raises(AutomationError) as exc:
        execute(service, args)
    assert exc.value.code == "WINDOW_INVALID"


def test_action_reports_failed_when_nothing_was_sent(service):
    from enikk.game.input_errors import InputNotSent

    service.controller.input.click_normalized.side_effect = InputNotSent("No client area")
    request = payload("action", "click", "--hwnd", "42", "--x", "1", "--y", "2")
    with pytest.raises(AutomationError) as exc:
        execute(service, request)
    assert exc.value.code == "ACTION_FAILED"


def test_action_reports_uncertain_after_partial_input(service):
    service.controller.input.click_normalized.side_effect = OSError("cancelled mid hold")
    request = payload("action", "click", "--hwnd", "42", "--x", "1", "--y", "2")
    with pytest.raises(AutomationError) as exc:
        execute(service, request)
    assert exc.value.code == "ACTION_UNCERTAIN"


@pytest.mark.parametrize("duration_ms", [None, 50])
@pytest.mark.parametrize(("clicks_before_clamp", "expected_code"), [
    (0, "ACTION_FAILED"),
    (1, "ACTION_UNCERTAIN"),
    (2, None),
])
def test_click_checks_actual_cursor_position_before_each_press(
    service, monkeypatch, duration_ms, clicks_before_clamp, expected_code,
):
    point = (25, 21)  # Center of the service fixture's client region.

    class Cursor:
        def __init__(self):
            self.actual_position = point
            self.moves = 0

        @property
        def position(self):
            return self.actual_position

        @position.setter
        def position(self, target):
            # The initial move check passes. Windows then clamps repositioning.
            self.moves += 1
            self.actual_position = target if self.moves <= clicks_before_clamp else (5, 6)

    controller = service.controller
    inputs = input_module.InputService.__new__(input_module.InputService)
    inputs.window = controller.window
    inputs.mouse = Cursor()
    controller.input = inputs
    button = Mock()
    monkeypatch.setattr(inputs, "_left_button", button)
    monkeypatch.setattr(input_module.time, "sleep", Mock())
    monkeypatch.setattr(input_module, "hold", Mock())
    app = FastAPI()
    app.include_router(automation.create_automation_router(service, TOKEN), prefix="/api")
    client = TestClient(app)

    response = client.post("/api/action/click", headers=headers(), json={
        "hwnd": 42, "x": 500, "y": 500, "clicks": 2, "duration_ms": duration_ms,
    })

    events = [call.kwargs for call in button.call_args_list]
    assert events == [{"down": True, "checked": True}, {"down": False, "checked": True}] * clicks_before_clamp
    if expected_code is None:
        assert response.status_code == 200
        assert response.json() == {"ok": True, "result": {"hwnd": 42, "action": "click"}}
    else:
        assert response.status_code == 400
        assert response.json()["error"]["code"] == expected_code


def test_action_reports_failed_when_the_move_never_reaches_the_target(service):
    from enikk.game.input_errors import InputNotSent

    service.controller.input.mouse_move_screen.side_effect = InputNotSent("Could not move")
    request = payload("action", "move", "--hwnd", "42", "--x", "1", "--y", "2")
    with pytest.raises(AutomationError) as exc:
        execute(service, request)
    assert exc.value.code == "ACTION_FAILED"


def test_shutdown_and_partial_input(service):
    args = payload("action", "click", "--hwnd", "42", "--x", "1000", "--y", "1000")
    service.stopping.set()
    with pytest.raises(AutomationError) as exc:
        execute(service, args)
    assert exc.value.code == "ACTION_FAILED"
    service.controller.input.click_normalized.assert_not_called()

    service.stopping.clear()
    service.controller.input.click_normalized.side_effect = OSError
    with pytest.raises(AutomationError) as exc:
        execute(service, args)
    assert exc.value.code == "ACTION_UNCERTAIN"
    assert service.controller.input.click_normalized.call_count == 1


def test_pressed_keys_released_on_cancel_in_reverse_order(monkeypatch):
    event = Mock()
    monkeypatch.setattr(input_module, "_key_event", event)
    inputs = input_module.InputService.__new__(input_module.InputService)
    guard = Mock(side_effect=[None, None, OSError("cancelled")])
    with pytest.raises(OSError):
        inputs.hotkey("ctrl", "alt", "enter", guard=guard)
    calls = [(call.args[0], call.kwargs.get("up", False)) for call in event.call_args_list]
    assert calls == [(17, False), (18, False), (18, True), (17, True)]


def test_swipe_releases_button_when_target_changes(monkeypatch):
    event = Mock()
    monkeypatch.setattr(input_module, "_inject", event)
    monkeypatch.setattr(input_module.time, "sleep", lambda _: None)
    inputs = input_module.InputService.__new__(input_module.InputService)
    inputs.mouse = SimpleNamespace(position=(0, 0))
    guard = Mock(side_effect=[None, OSError("target changed")])
    with pytest.raises(OSError):
        inputs.swipe_screen((0, 0), (10, 10), guard=guard)
    assert [call.args[0].value.mi.dwFlags for call in event.call_args_list] == [2, 4]

def test_type_text_sets_unicode_clipboard_and_pastes(monkeypatch):
    clipboard = Mock()
    monkeypatch.setattr(input_module, "win32clipboard", clipboard)
    create = Mock(return_value=17)
    destroy = Mock()
    monkeypatch.setattr(input_module.win32gui, "CreateWindowEx", create)
    monkeypatch.setattr(input_module.win32gui, "DestroyWindow", destroy)
    monkeypatch.setattr(input_module.time, "sleep", lambda _: None)
    inputs = input_module.InputService.__new__(input_module.InputService)
    paste = Mock()
    monkeypatch.setattr(inputs, "hotkey", paste)
    guard = Mock()
    assert inputs.type_text("Enikk 妮姬", guard=guard) == {"success": True, "length": 8}
    clipboard.OpenClipboard.assert_called_once_with(17)
    clipboard.SetClipboardText.assert_called_once_with("Enikk 妮姬", input_module.win32con.CF_UNICODETEXT)
    clipboard.CloseClipboard.assert_called_once()
    destroy.assert_called_once_with(17)
    paste.assert_called_once_with("ctrl", "v", guard=guard)

@pytest.mark.parametrize("failure", ["shutdown", "deadline"])
def test_queued_capture_checks_request_before_activating(service, monkeypatch, failure):
    deadline = monotonic() + 5
    request = payload("observe", "--hwnd", "42") | {"deadline": deadline}
    target = Mock(wraps=service._target)
    monkeypatch.setattr(service, "_target", target)

    @contextmanager
    def waiting_for_input():
        if failure == "shutdown":
            service.stopping.set()
        else:
            monkeypatch.setattr(automation, "monotonic", lambda: deadline)
        yield

    service.controller.input_lock = waiting_for_input()
    with pytest.raises(AutomationError) as exc:
        execute(service, request)
    assert exc.value.code == "CAPTURE_FAILED"
    target.assert_not_called()
    service.controller.capture.capture.assert_not_called()


def test_swipe_does_not_press_when_start_is_unreachable(monkeypatch):
    inputs = input_module.InputService.__new__(input_module.InputService)
    inputs.mouse = Mock()
    type(inputs.mouse).position = PropertyMock(
        return_value=(0, 10),
    )
    button = Mock()
    monkeypatch.setattr(inputs, "_left_button", button)
    monkeypatch.setattr(input_module.time, "sleep", lambda _: None)
    with pytest.raises(OSError, match="swipe start"):
        inputs.swipe_screen((-5, 10), (20, 20), guard=lambda: None)
    button.assert_not_called()


def test_swipe_releases_at_exact_end_even_with_jitter(monkeypatch):
    inputs = input_module.InputService.__new__(input_module.InputService)
    inputs.mouse = SimpleNamespace(position=(0, 0))
    button_positions = []
    monkeypatch.setattr(inputs, "_left_button",
                        lambda *, down, checked: button_positions.append((down, inputs.mouse.position)))
    monkeypatch.setattr(input_module.time, "sleep", lambda _: None)
    monkeypatch.setattr(input_module.random, "uniform", lambda a, b: b)

    inputs.swipe_screen((10, 10), (20, 20), guard=lambda: None)

    assert button_positions == [(True, (10, 10)), (False, (20, 20))]


def test_slow_swipe_timeout_covers_4k_display(monkeypatch):
    metrics = {win32con.SM_CXVIRTUALSCREEN: 3840, win32con.SM_CYVIRTUALSCREEN: 2160}
    monkeypatch.setattr(win32api, "GetSystemMetrics", metrics.__getitem__)
    monkeypatch.setattr(ctypes.windll.user32, "SetProcessDPIAware", Mock())
    args = parse_args(["action", "swipe", "--hwnd", "42", "--x1", "0", "--y1", "0",
                       "--x2", "1000", "--y2", "1000", "--speed", "0.1"])
    maximum_motion_time = (3840**2 + 2160**2)**0.5 / (200 * 0.1) * 1.2 * 1.5
    assert request_timeout(args.command, _command_params(args, None)) >= maximum_motion_time + 120

@pytest.mark.parametrize("argv", [
    ["windows", "list", "--title", "A & B 妮姬", "--exe", "Game.exe"],
    ["observe", "--hwnd", "42", "--no-analyze", "--image-out", "shot.jpeg"],
    ["observe", "--hwnd", "42"],
    ["observe", "--hwnd", "42", "--image-out", "shot.jpeg"],
    ["action", "click", "--hwnd", "42", "--x", "1000", "--y", "0", "--backend", "interception"],
    ["action", "move", "--hwnd", "42", "--x", "0", "--y", "1000"],
    ["action", "scroll", "--hwnd", "42", "--x", "0", "--y", "0", "--clicks", "-3"],
    ["action", "swipe", "--hwnd", "42", "--x1", "0", "--y1", "0", "--x2", "1000", "--y2", "1000",
     "--speed", "0.1"],
    ["action", "press-key", "--hwnd", "42", "--key", "enter"],
    ["action", "hotkey", "--hwnd", "42", "--key", "ctrl", "--key", "v"],
    ["action", "type-text", "--hwnd", "42", "--stdin"],
])
def test_cli_maps_each_command_to_a_typed_public_endpoint(service, monkeypatch, argv):
    app = FastAPI()
    app.include_router(automation.create_automation_router(service, TOKEN), prefix="/api")
    client = TestClient(app)
    executed = Mock(return_value={"injected": True})
    monkeypatch.setattr(service, "list_windows", executed)
    monkeypatch.setattr(service, "observe", executed)
    monkeypatch.setattr(service, "action", executed)
    args = parse_args(argv)
    method, endpoint, body = http_request(args.group, args.command, _command_params(args, "测试"))
    response = client.request(method, endpoint, json=body, headers=headers())
    assert response.status_code == 200, response.text
    assert response.json() == {"ok": True, "result": {"injected": True}}
    if args.group == "windows":
        (params,) = executed.call_args.args
    else:
        command, params, _ = executed.call_args.args
        assert command == args.command
    command = args.command
    group = args.group
    if command == "hotkey":
        assert params.keys == ["ctrl", "v"]
    if command == "type-text":
        assert params.text == "测试"
    if group == "windows":
        assert params.title == "A & B 妮姬"
    if group == "observe":
        expected_mode = "capture" if "--no-analyze" in argv else "analyze"
        assert endpoint == f"/api/observe/{expected_mode}"
        assert params.include_image == ("--image-out" in argv)
    path = urlsplit(endpoint).path
    schema = client.get("/openapi.json").json()
    assert method.lower() in schema["paths"][path]
    if method == "POST":
        assert "requestBody" in schema["paths"][path]["post"]


@pytest.mark.parametrize(("endpoint", "body"), [
    ("/action/click", {"hwnd": 42, "x": 1001, "y": 0}),
    ("/action/click", {"hwnd": True, "x": 0, "y": 0}),
    ("/action/scroll", {"hwnd": 42, "x": 0, "y": 0, "clicks": 0}),
    ("/action/hotkey", {"hwnd": 42, "keys": ["enter"]}),
    ("/action/type-text", {"hwnd": 42, "text": "secret\u0000value"}),
    ("/observe/analyze", {"hwnd": 42, "include_image": True, "image_path": "shot.jpeg"}),
])
def test_public_api_validation_returns_stable_errors_without_injecting(service, monkeypatch, endpoint, body):
    app = FastAPI()
    app.include_router(automation.create_automation_router(service, TOKEN), prefix="/api")
    client = TestClient(app)
    executed = Mock()
    monkeypatch.setattr(service, "observe", executed)
    monkeypatch.setattr(service, "action", executed)
    response = client.post("/api" + endpoint, json=body, headers=headers())
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_ARGUMENT"
    assert "secret" not in response.text
    executed.assert_not_called()


@pytest.mark.parametrize("can_activate", [False, True])
def test_capture_attempts_activation_and_requires_a_foreground_client_area(service, monkeypatch, can_activate):
    from enikk.server import create_app

    controller = service.controller
    foreground = Mock(return_value=17)
    monkeypatch.setattr(automation.win32gui, "GetForegroundWindow", foreground)

    def activate(hwnd):
        if can_activate:
            foreground.return_value = hwnd
        return can_activate

    controller.window.force_foreground.side_effect = activate
    app = create_app(Mock(), automation=service, automation_token=TOKEN)
    client = TestClient(app, base_url="http://127.0.0.1")
    response = client.post("/api/observe/capture", json={"hwnd": 42}, headers=headers())
    controller.window.force_foreground.assert_called_once_with(42)
    controller.ui_parser.parse.assert_not_called()

    if not can_activate:
        assert response.status_code == 400
        assert response.json()["error"] == {
            "code": "CAPTURE_FAILED", "message": "The target window must have a foreground client area.",
        }
        controller.capture.capture.assert_not_called()
        return

    assert response.status_code == 200
    result = response.json()["result"]
    image = cv2.imdecode(np.frombuffer(base64.b64decode(result["jpeg"]), dtype=np.uint8), cv2.IMREAD_COLOR)
    assert (result["width"], result["height"]) == (40, 30)
    assert (result["image_width"], result["image_height"]) == (20, 15)
    assert image.shape == (15, 20, 3)
    assert (image == 127).all()
    assert result["parse_status"] == "skipped"

def test_resolve_integrations_matrix():
    import enikk.__main__ as enikk_main

    def config(*, im=True, cron=True, telemetry=True):
        return SimpleNamespace(
            im=SimpleNamespace(active_platform=("qq", {})) if im else None,
            cron=SimpleNamespace(enabled=cron),
            telemetry_enabled=telemetry,
        )

    full = enikk_main.resolve_integrations(config(), service_only=False)
    assert (full.ui, full.im, full.cron, full.telemetry, full.updates) == (True, True, True, True, True)

    service = enikk_main.resolve_integrations(config(), service_only=True)
    assert not any((service.ui, service.im, service.cron, service.telemetry, service.updates))

    mixed = enikk_main.resolve_integrations(config(im=False, cron=False), service_only=False)
    assert (mixed.ui, mixed.im, mixed.cron) == (True, False, False)


def test_live_instance_requires_a_live_owner(tmp_path):
    path = tmp_path / "automation-runtime.json"
    assert live_instance(path) is None

    publish(path, 12345, "a" * 64, __version__)
    assert live_instance(path)["port"] == 12345

    import json as _json

    stale = _json.loads(path.read_text(encoding="utf-8"))
    stale["started"] -= 1
    path.write_text(_json.dumps(stale), encoding="utf-8")
    assert live_instance(path) is None


def test_service_only_flag_parses_without_starting_a_command():
    args = parse_args(["--service-only"])
    assert args.service_only is True
    assert args.group is None
    assert args.home_dir is None

    desktop = parse_args([])
    assert desktop.service_only is False

    combined = parse_args(["--service-only", "--home-dir", "C:/tmp/home"])
    assert (combined.service_only, combined.home_dir) == (True, "C:/tmp/home")


def test_automation_status_reports_enabled_and_disabled(service):
    from enikk.server import create_app

    enabled = TestClient(create_app(Mock(), automation=service, automation_token=TOKEN), base_url="http://localhost")
    assert enabled.get("/api/automation/status").json() == {"enabled": True}

    disabled = TestClient(create_app(Mock()))
    assert disabled.get("/api/automation/status").json() == {"enabled": False}

@pytest.mark.parametrize("content", [b"{", b"\xff"])
def test_malformed_http_body_uses_json_error_envelope(service, content):
    app = FastAPI()
    app.include_router(automation.create_automation_router(service, TOKEN), prefix="/api")
    response = TestClient(app).post("/api/action/click", content=content, headers={
        **headers(), "Content-Type": "application/json",
    })
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_ARGUMENT"
    service.controller.input.click_normalized.assert_not_called()

@pytest.mark.parametrize("operation", ["image", "runtime"])
def test_atomic_write_failure_preserves_destination_and_removes_temp(tmp_path, monkeypatch, operation):
    from enikk import cli

    path = tmp_path / "destination"
    path.write_bytes(b"original")
    original_paths = set(tmp_path.iterdir())

    def fail_replace(*args):
        raise OSError("Destination unavailable")

    monkeypatch.setattr(cli.os, "replace", fail_replace)
    with pytest.raises(OSError, match="Destination unavailable"):
        if operation == "image":
            _write_image(str(path), b"replacement")
        else:
            publish(path, 12345, TOKEN, __version__)
    assert path.read_bytes() == b"original"
    assert set(tmp_path.iterdir()) == original_paths
