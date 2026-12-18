"""Connection reuse and action uncertainty for the automation client."""
from __future__ import annotations

import http.client
import json
from time import monotonic
from unittest.mock import MagicMock, Mock

import pytest

from enikk import automation_client
from enikk.automation_client import AutomationClient
from enikk.automation_runtime import AutomationError
from enikk.version import __version__


@pytest.fixture
def loopback(monkeypatch):
    runtime = {"port": 51234, "pid": 123, "started": 1.0, "token": "a" * 64, "version": __version__}
    discover = Mock(return_value=runtime)
    connection = Mock(spec_set=http.client.HTTPConnection("127.0.0.1"))
    connection.sock = Mock()
    received = MagicMock()
    received.__enter__.return_value.read.return_value = b'{"ok": true, "result": {}}'
    connection.getresponse.return_value = received
    connect = Mock(return_value=connection)
    poll = Mock(return_value=([], [], []))
    monkeypatch.setattr(automation_client, "discover", discover)
    monkeypatch.setattr(automation_client, "require_interactive_desktop", lambda: 3)
    monkeypatch.setattr(automation_client, "session_id", lambda _: 3)
    monkeypatch.setattr(automation_client.http.client, "HTTPConnection", connect)
    monkeypatch.setattr(automation_client, "select", poll)
    return runtime, discover, connect, connection, poll


def test_reuse_still_checks_runtime_and_reopens_idle_socket(tmp_path, loopback):
    runtime, discover, connect, connection, poll = loopback
    client = AutomationClient(str(tmp_path))
    client.request("windows", "list", {"exe": "app.exe"})
    client.request("action", "click", {"hwnd": 42, "x": 0, "y": 1000, "clicks": 1})

    assert discover.call_count == 2
    connect.assert_called_once_with("127.0.0.1", runtime["port"], timeout=5)
    call = connection.request.call_args
    assert call.args == ("POST", "/api/action/click")
    assert json.loads(call.kwargs["body"])["hwnd"] == 42
    headers = call.kwargs["headers"]
    assert headers["Authorization"] == "Bearer " + runtime["token"]
    assert headers["X-Enikk-Version"] == __version__
    assert headers["X-Enikk-Protocol"] == "1"
    assert headers["X-Enikk-Pid"] == str(runtime["pid"])
    assert headers["X-Enikk-Session"] == "3"
    # deadline - monotonic() can land one ULP above the configured budget.
    assert 0 < float(headers["X-Enikk-Timeout"]) <= 120.5 + 1e-6

    poll.return_value = ([connection.sock], [], [])
    client.request("windows", "list", {})
    assert connect.call_count == 2
    connection.close.assert_called_once()


@pytest.mark.parametrize("version", ["0.15.0", "0.17.0+1.ge8f3b2e"])
def test_legacy_service_requires_its_published_version(tmp_path, loopback, version):
    runtime, _, _, connection, _ = loopback
    runtime["version"] = version
    client = AutomationClient(str(tmp_path))
    assert client.request("windows", "list", {})["ok"]
    connection.request.assert_called_once()
    headers = connection.request.call_args.kwargs["headers"]
    assert headers["X-Enikk-Version"] == version
    assert headers["X-Enikk-Protocol"] == "1"


def test_protocol_overlap_allows_different_releases_without_replaying_input(tmp_path, loopback):
    runtime, _, _, connection, _ = loopback
    runtime.update(version="2.0.0", protocols=[2, 1, 0, "future"])
    client = AutomationClient(str(tmp_path))
    assert client.request("action", "press-key", {"hwnd": 42, "key": "enter"})["ok"]
    connection.request.assert_called_once()
    headers = connection.request.call_args.kwargs["headers"]
    assert headers["X-Enikk-Version"] == __version__
    assert headers["X-Enikk-Protocol"] == "1"


def test_reused_connection_checks_protocol_changes_before_input(tmp_path, loopback):
    runtime, _, _, connection, _ = loopback
    client = AutomationClient(str(tmp_path))
    assert client.request("windows", "list", {})["ok"]
    runtime["protocols"] = [2]
    with pytest.raises(AutomationError, match="No shared automation protocol"):
        client.request("action", "press-key", {"hwnd": 42, "key": "enter"})
    connection.request.assert_called_once()
    runtime["protocols"] = [2, 1]
    assert client.request("windows", "list", {})["ok"]
    assert connection.request.call_count == 2


def test_legacy_metadata_cannot_inject_http_headers(tmp_path, loopback):
    runtime, _, _, connection, _ = loopback
    runtime["version"] = "0.17.0\r\nX-Unexpected: value"
    assert AutomationClient(str(tmp_path)).request("windows", "list", {})["ok"]
    assert connection.request.call_args.kwargs["headers"]["X-Enikk-Version"] == __version__


@pytest.mark.parametrize("protocols", [[2], [], None, [True], ["1"], 1])
def test_incompatible_or_invalid_protocol_fails_before_dispatch(tmp_path, loopback, protocols):
    runtime, _, connect, connection, _ = loopback
    runtime["protocols"] = protocols
    before_send = Mock()
    with pytest.raises(AutomationError, match="protocol") as error:
        AutomationClient(str(tmp_path)).request(
            "action", "type-text", {"hwnd": 42, "text": "private input"}, before_send=before_send,
        )
    assert error.value.code == "VERSION_MISMATCH"
    assert "private input" not in str(error.value) and runtime["token"] not in str(error.value)
    connect.assert_not_called()
    before_send.assert_not_called()
    connection.request.assert_not_called()


@pytest.mark.parametrize(("status", "detail"), [(404, "Not Found"), (405, "Method Not Allowed")])
def test_unsupported_endpoint_identifies_command_without_replaying_input(tmp_path, loopback, status, detail):
    _, _, _, connection, _ = loopback
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = status
    response.read.return_value = json.dumps({"detail": detail}).encode()
    with pytest.raises(AutomationError, match="action type-text") as error:
        AutomationClient(str(tmp_path)).request("action", "type-text", {"hwnd": 42, "text": "private input"})
    assert error.value.code == "VERSION_MISMATCH"
    assert "private input" not in str(error.value)
    connection.request.assert_called_once()


def test_restart_requires_rediscovery_before_handle_use(tmp_path, loopback):
    runtime, _, connect, connection, _ = loopback
    client = AutomationClient(str(tmp_path))
    client.request("windows", "list", {})
    runtime.update(started=2.0, token="b" * 64)
    for _ in range(2):
        with pytest.raises(AutomationError, match="List windows again") as error:
            client.request("action", "press-key", {"hwnd": 42, "key": "enter"})
        assert error.value.code == "ENIKK_UNAVAILABLE"
    connect.assert_called_once()
    connection.request.assert_called_once()

    client.request("windows", "list", {})
    client.request("action", "press-key", {"hwnd": 42, "key": "enter"})
    assert connect.call_count == 2
    assert connection.request.call_count == 3


@pytest.mark.parametrize("response", [None, b'{"ok": true, "result": null}', b'{"ok": false, "error": {}}'])
def test_lost_action_response_closes_connection_without_retry(tmp_path, loopback, response):
    _, _, connect, connection, _ = loopback
    client = AutomationClient(str(tmp_path))
    received = connection.getresponse.return_value
    if response is None:
        connection.getresponse.side_effect = http.client.RemoteDisconnected()
    else:
        received.__enter__.return_value.read.return_value = response

    with pytest.raises(AutomationError) as error:
        client.request("action", "press-key", {"hwnd": 42, "key": "enter"})
    assert error.value.code == "ACTION_UNCERTAIN"
    connection.request.assert_called_once()
    connection.close.assert_called_once()

    connection.getresponse.side_effect = None
    received.__enter__.return_value.read.return_value = b'{"ok": true, "result": {}}'
    client.request("observe", "capture", {"hwnd": 42})
    assert connect.call_count == 2
    assert [item.args[1] for item in connection.request.call_args_list] == [
        "/api/action/press-key", "/api/observe/capture",
    ]


def test_expired_action_never_connects(tmp_path, loopback):
    _, _, connect, _, _ = loopback
    client = AutomationClient(str(tmp_path))
    with pytest.raises(AutomationError) as error:
        client.request("action", "press-key", {"hwnd": 42, "key": "enter"}, started=monotonic() - 121)
    assert error.value.code == "ACTION_FAILED"
    connect.assert_not_called()


def test_cancel_before_send_prevents_input(tmp_path, loopback):
    _, _, _, connection, _ = loopback
    client = AutomationClient(str(tmp_path))
    cancelled = Mock(side_effect=InterruptedError("cancelled before send"))

    with pytest.raises(InterruptedError):
        client.request("action", "press-key", {"hwnd": 42, "key": "enter"}, before_send=cancelled)

    cancelled.assert_called_once()
    connection.request.assert_not_called()
