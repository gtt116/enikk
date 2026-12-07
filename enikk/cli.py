"""Command parser and client for the running Enikk application."""
from __future__ import annotations

import argparse
from contextlib import closing
import http.client
import json
import math
import os
from pathlib import Path
import sys
import tempfile
from typing import NoReturn

from .version import __version__


class InvalidArgument(ValueError):
    pass


class HelpRequested(Exception):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise InvalidArgument(message)

    def print_help(self, file=None) -> None:
        raise HelpRequested(self.format_help())


def _integer(minimum: int, maximum: int | None = None, *, nonzero: bool = False):
    def parse(value: str) -> int:
        number = int(value)
        if number < minimum or (maximum is not None and number > maximum) or (nonzero and not number):
            raise argparse.ArgumentTypeError("integer outside the allowed range")
        return number
    return parse


def _speed(value: str) -> float:
    speed = float(value)
    if not math.isfinite(speed) or not 0.1 <= speed <= 10:
        raise argparse.ArgumentTypeError("speed must be between 0.1 and 10")
    return speed


def parser() -> Parser:
    root = Parser(prog="enikk", allow_abbrev=False)
    root.add_argument("--home-dir", help="Override Enikk home directory")
    root.add_argument("--start-minimized", action="store_true", help="Start minimized to system tray")
    root.add_argument("--service-only", action="store_true",
                      help="Start only the desktop automation service (no UI, agent, IM, or cron)")
    groups = root.add_subparsers(dest="group")
    windows = groups.add_parser("windows").add_subparsers(dest="command", required=True)
    listing = windows.add_parser("list", allow_abbrev=False)
    listing.add_argument("--title", default="")
    listing.add_argument("--exe", default="")
    observe = groups.add_parser("observe", allow_abbrev=False)
    observe.set_defaults(command="analyze")
    observe.add_argument("--hwnd", required=True, type=_integer(1, 2**64 - 1))
    observe.add_argument("--image-out", help="Save the captured frame as a JPEG")
    observe.add_argument("--no-analyze", action="store_const", const="capture", dest="command",
                         help="Skip OCR and icon detection (requires --image-out)")

    actions = groups.add_parser("action").add_subparsers(dest="command", required=True)
    for name in ("click", "move", "scroll", "swipe", "press-key", "hotkey", "type-text"):
        command = actions.add_parser(name, allow_abbrev=False)
        command.add_argument("--hwnd", required=True, type=_integer(1, 2**64 - 1))
        if name in ("click", "move", "scroll", "swipe"):
            axes = ("x1", "y1", "x2", "y2") if name == "swipe" else ("x", "y")
            for axis in axes:
                command.add_argument(f"--{axis}", type=_integer(0, 1000), required=True)
        if name in ("click", "press-key"):
            command.add_argument("--duration-ms", type=_integer(1, 60000),
                                 default=200 if name == "press-key" else None)
        if name == "click":
            command.add_argument("--backend", choices=("pynput", "interception"), default="pynput")
            command.add_argument("--clicks", type=_integer(1), default=1)
        if name == "scroll":
            command.add_argument("--clicks", type=_integer(-100, 100, nonzero=True), required=True)
            command.add_argument("--direction", choices=("vertical", "horizontal"), default="vertical")
        if name == "swipe":
            command.add_argument("--speed", type=_speed, default=1.0)
        if name in ("press-key", "hotkey"):
            command.add_argument("--key", required=True, action="append" if name == "hotkey" else "store")
        if name == "type-text":
            command.add_argument("--stdin", required=True, action="store_true")
    return root


def parse_args(argv: list[str]) -> argparse.Namespace:
    args = parser().parse_args(argv)
    if getattr(args, "command", None) == "hotkey" and len(args.key) < 2:
        raise InvalidArgument("A hotkey requires at least two --key arguments.")
    if args.group == "observe":
        if args.image_out == "":
            raise InvalidArgument("--image-out requires a file path.")
        if args.command == "capture" and args.image_out is None:
            raise InvalidArgument("--no-analyze requires --image-out.")
    return args


def emit(response: dict) -> int:
    print(json.dumps(response), flush=True)
    return 0 if response["ok"] else 1


def error(code: str, message: str) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}}


def _write_image(destination: str, jpeg: bytes) -> str:
    path = Path(destination).absolute()
    handle = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".enikk-", delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(jpeg)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)
    return str(path)


def _request_timeout(args: argparse.Namespace) -> float:
    if args.command == "swipe":
        import ctypes

        import win32api
        import win32con

        # Swipe speed uses physical pixels per second in the desktop process.
        ctypes.windll.user32.SetProcessDPIAware()
        desktop_diagonal = math.hypot(win32api.GetSystemMetrics(win32con.SM_CXVIRTUALSCREEN),
                                      win32api.GetSystemMetrics(win32con.SM_CYVIRTUALSCREEN))
        # Allow for the controller's randomized duration and per-segment easing.
        return 120 + 2 * desktop_diagonal / (200 * args.speed)
    duration = getattr(args, "duration_ms", None) or 250
    clicks = args.clicks if args.command == "click" else 1
    return 120 + min(clicks, 1000000) * (duration / 1000 + 0.25)


def _http_request(args: argparse.Namespace, text: str | None) -> tuple[str, str, dict | None]:
    from urllib.parse import urlencode

    if args.group == "windows":
        return "GET", "/api/windows?" + urlencode({"title": args.title, "exe": args.exe}), None
    params = vars(args).copy()
    for field in ("group", "command", "home_dir", "start_minimized", "service_only", "stdin", "image_out"):
        params.pop(field, None)
    if args.group == "observe":
        params["include_image"] = args.image_out is not None
    if args.command == "type-text":
        params["text"] = text
    if args.command == "hotkey":
        params["keys"] = params.pop("key")
    return "POST", f"/api/{args.group}/{args.command}", params


def run(args: argparse.Namespace) -> int:
    import base64

    from .automation_runtime import AutomationError, discover, require_interactive_desktop, session_id
    from .config import enikk_home

    try:
        text = None
        if args.command == "type-text":
            try:
                text = sys.stdin.buffer.read().decode("utf-8")
            except (OSError, UnicodeError):
                raise AutomationError("INVALID_ARGUMENT", "Expected UTF-8 text on stdin.") from None
            if not text or "\x00" in text:
                raise AutomationError("INVALID_ARGUMENT", "Text must be nonempty and contain no NUL.")
        path = (Path(args.home_dir) if args.home_dir else enikk_home()) / "automation-runtime.json"
        runtime = discover(path)
        if runtime["version"] != __version__:
            raise AutomationError("VERSION_MISMATCH", "Restart Enikk with the CLI's version.")
        session = require_interactive_desktop()
        try:
            server_session = session_id(runtime["pid"])
        except Exception:
            raise AutomationError("ENIKK_UNAVAILABLE", "The Enikk process is unavailable.") from None
        if server_session != session:
            raise AutomationError("SESSION_UNAVAILABLE", "The CLI and Enikk must share a Windows session.")
        with closing(http.client.HTTPConnection("127.0.0.1", runtime["port"], timeout=5)) as connection:
            try:
                connection.connect()
            except OSError:
                raise AutomationError("ENIKK_UNAVAILABLE", "Could not connect to Enikk.") from None
            assert connection.sock is not None
            timeout = _request_timeout(args)
            connection.sock.settimeout(timeout)
            try:
                method, endpoint, params = _http_request(args, text)
                connection.request(
                    method, endpoint, body=json.dumps(params) if params is not None else None,
                    headers={"Authorization": f"Bearer {runtime['token']}", "Content-Type": "application/json",
                             "X-Enikk-Version": __version__, "X-Enikk-Pid": str(runtime["pid"]),
                             "X-Enikk-Session": str(session), "X-Enikk-Timeout": str(timeout)},
                )
                received = connection.getresponse()
                response = json.loads(received.read())
                if (not isinstance(response, dict) or type(response.get("ok")) is not bool
                        or ("result" if response["ok"] else "error") not in response):
                    raise ValueError("Invalid response envelope")
            except (OSError, http.client.HTTPException, ValueError):
                if args.group == "action":
                    raise AutomationError(
                        "ACTION_UNCERTAIN", "Enikk's input response was lost. Observe before recovering.",
                    ) from None
                raise AutomationError("ENIKK_UNAVAILABLE", "Could not read Enikk's response.") from None
        if response["ok"] and getattr(args, "image_out", None) is not None:
            result = response["result"]
            try:
                result["image_path"] = _write_image(args.image_out, base64.b64decode(result.pop("jpeg")))
            except (OSError, ValueError, KeyError):
                raise AutomationError("IMAGE_WRITE_FAILED", "Could not write the requested JPEG.") from None
        return emit(response)
    except AutomationError as exc:
        return emit(exc.response())
    except KeyboardInterrupt:
        code = "ACTION_UNCERTAIN" if args.group == "action" else "ENIKK_UNAVAILABLE"
        return emit(error(code, "Command interrupted. Check the current state before continuing."))
