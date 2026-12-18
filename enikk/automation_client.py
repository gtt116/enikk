"""Loopback client shared by the CLI and MCP adapter."""
from __future__ import annotations

import http.client
import json
import math
from collections.abc import Callable
from pathlib import Path
from select import select
from time import monotonic
from urllib.parse import urlencode

from .automation_runtime import (
    LEGACY_PROTOCOL, SUPPORTED_PROTOCOLS, AutomationError, discover, require_interactive_desktop, session_id,
)
from .config import enikk_home
from .version import __version__


def _select_protocol(runtime: dict) -> int:
    advertised = runtime.get("protocols", [LEGACY_PROTOCOL])
    # Ignore unknown entries when a usable protocol is also advertised.
    offered = {p for p in advertised if type(p) is int and p > 0} if isinstance(advertised, list) else set()
    if not offered:
        raise AutomationError("VERSION_MISMATCH", "Enikk advertised no valid automation protocols. Update the service.")
    common = offered.intersection(SUPPORTED_PROTOCOLS)
    if not common:
        raise AutomationError(
            "VERSION_MISMATCH",
            f"No shared automation protocol. Client supports {list(SUPPORTED_PROTOCOLS)}, "
            f"service supports {sorted(offered)}. Update the older client or service.",
        )
    return max(common)


def http_request(group: str, command: str, params: dict) -> tuple[str, str, dict | None]:
    if group == "windows":
        return "GET", "/api/windows?" + urlencode(params), None
    return "POST", f"/api/{group}/{command}", params


def request_timeout(command: str, params: dict) -> float:
    if command == "swipe":
        import ctypes

        import win32api
        import win32con

        # Swipe speed uses physical pixels per second in the desktop process.
        ctypes.windll.user32.SetProcessDPIAware()
        desktop_diagonal = math.hypot(win32api.GetSystemMetrics(win32con.SM_CXVIRTUALSCREEN),
                                      win32api.GetSystemMetrics(win32con.SM_CYVIRTUALSCREEN))
        return 120 + 2 * desktop_diagonal / (200 * params["speed"])

    duration = params.get("duration_ms") or 250
    clicks = params["clicks"] if command == "click" else 1
    return 120 + min(clicks, 1000000) * (duration / 1000 + 0.25)


class AutomationClient:
    """A synchronous client for serial, authenticated automation calls."""

    def __init__(self, home_dir: str | None = None) -> None:
        self._runtime_path = (Path(home_dir) if home_dir else enikk_home()) / "automation-runtime.json"
        self._instance: tuple[int, float, int, str] | None = None
        self._needs_window_list = False
        self._connection: http.client.HTTPConnection | None = None

    def close(self) -> None:
        if self._connection is not None:
            self._connection.close()
            self._connection = None

    def _connect(self, port: int, timeout: float) -> http.client.HTTPConnection:
        connection = self._connection
        if connection is not None and connection.sock is not None:
            # Uvicorn can close idle sockets while the host is deciding what to do.
            # A readable idle socket has no pending response that we can reuse.
            try:
                if not select([connection.sock], [], [], 0)[0]:
                    return connection
            except OSError:
                pass
        self.close()
        connection = http.client.HTTPConnection("127.0.0.1", port, timeout=min(5, timeout))
        try:
            connection.connect()
        except OSError:
            connection.close()
            raise AutomationError("ENIKK_UNAVAILABLE", "Could not connect to Enikk.") from None
        self._connection = connection
        return connection

    def request(
        self, group: str, command: str, params: dict, *, started: float | None = None,
        before_send: Callable[[], None] | None = None,
    ) -> dict:
        if started is None:
            started = monotonic()
        deadline = started + request_timeout(command, params)
        runtime = discover(self._runtime_path)
        instance = (runtime["pid"], runtime["started"], runtime["port"], runtime["token"])
        if self._instance != instance:
            self.close()
            self._needs_window_list = self._instance is not None
            self._instance = instance
        protocol = _select_protocol(runtime)
        # Legacy daemons require their own published build identifier in this header.
        version = __version__
        if "protocols" not in runtime:
            legacy_version = runtime["version"]
            if legacy_version.isascii() and legacy_version.isprintable() and legacy_version.strip():
                version = legacy_version
        session = require_interactive_desktop()
        try:
            server_session = session_id(runtime["pid"])
        except Exception:
            raise AutomationError("ENIKK_UNAVAILABLE", "The Enikk process is unavailable.") from None
        if server_session != session:
            raise AutomationError("SESSION_UNAVAILABLE", "The client and Enikk must share a Windows session.")
        if self._needs_window_list and group != "windows":
            raise AutomationError("ENIKK_UNAVAILABLE", "Enikk restarted. List windows again before using a handle.")

        expiry_code = {"action": "ACTION_FAILED", "observe": "CAPTURE_FAILED"}.get(group, "ENIKK_UNAVAILABLE")
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise AutomationError(expiry_code, "The request expired before dispatch.")
        connection = self._connect(runtime["port"], remaining)
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise AutomationError(expiry_code, "The request expired before dispatch.")
        assert connection.sock is not None
        method, endpoint, body = http_request(group, command, params)
        if before_send is not None:
            before_send()
        try:
            connection.sock.settimeout(remaining)
            connection.request(
                method, endpoint, body=json.dumps(body) if body is not None else None,
                headers={"Authorization": f"Bearer {runtime['token']}", "Content-Type": "application/json",
                         "X-Enikk-Version": version, "X-Enikk-Protocol": str(protocol),
                         "X-Enikk-Pid": str(runtime["pid"]),
                         "X-Enikk-Session": str(session), "X-Enikk-Timeout": str(remaining)},
            )
            with connection.getresponse() as received:
                response = json.loads(received.read())
                # FastAPI rejects an unknown route or method before invoking a handler.
                if (received.status == 404 and response == {"detail": "Not Found"}
                        or received.status == 405 and response == {"detail": "Method Not Allowed"}):
                    raise AutomationError(
                        "VERSION_MISMATCH",
                        f"The running Enikk service does not support {group} {command}. Update the service.",
                    )
            if not isinstance(response, dict) or type(response.get("ok")) is not bool:
                raise ValueError("Invalid response envelope")
            if response["ok"]:
                if not isinstance(response.get("result"), dict):
                    raise ValueError("Invalid result envelope")
            else:
                error = response.get("error")
                if not isinstance(error, dict) or not all(isinstance(error.get(key), str)
                                                          for key in ("code", "message")):
                    raise ValueError("Invalid error envelope")
        except (OSError, http.client.HTTPException, ValueError):
            self.close()
            if group == "action":
                raise AutomationError(
                    "ACTION_UNCERTAIN", "Enikk's input response was lost. Observe before recovering.",
                ) from None
            raise AutomationError("ENIKK_UNAVAILABLE", "Could not read Enikk's response.") from None
        if group == "windows" and response["ok"]:
            self._needs_window_list = False
        return response
