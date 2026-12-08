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
    assert headers["X-Enikk-Pid"] == str(runtime["pid"])
    assert headers["X-Enikk-Session"] == "3"
    # deadline - monotonic() can land one ULP above the configured budget.
    assert 0 < float(headers["X-Enikk-Timeout"]) <= 120.5 + 1e-6

    poll.return_value = ([connection.sock], [], [])
    client.request("windows", "list", {})
    assert connect.call_count == 2
    connection.close.assert_called_once()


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
