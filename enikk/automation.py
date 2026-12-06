"""Authenticated desktop automation using Enikk's shared controller."""
from __future__ import annotations

import base64
import hmac
import math
import os
from datetime import datetime, timezone
from threading import Event
from time import monotonic
from typing import TYPE_CHECKING, Annotated, Literal

import cv2
import pyautogui
import win32gui
import win32process
from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from starlette.exceptions import HTTPException as StarletteHTTPException
from pydantic import BaseModel, ConfigDict, Field, field_validator

from .automation_runtime import AutomationError, require_interactive_desktop
from .cli import InvalidArgument
from .game.interception import InterceptionUnavailable
from .game.window import Region
from .version import __version__

if TYPE_CHECKING:
    from .controller import AppController

Hwnd = Annotated[int, Field(ge=1, le=2**64 - 1, strict=True)]
Coord = Annotated[int, Field(ge=0, le=1000)]
HoldMs = Annotated[int, Field(ge=1, le=60000)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WindowFilters(_Request):
    title: str = ""
    exe: str = ""


class CaptureRequest(_Request):
    hwnd: Hwnd
    include_image: bool = True


class ObservationRequest(_Request):
    hwnd: Hwnd
    include_image: bool = False


class ClickRequest(_Request):
    hwnd: Hwnd
    x: Coord
    y: Coord
    backend: Literal["pynput", "interception"] = "pynput"
    clicks: int = Field(default=1, ge=1)
    duration_ms: HoldMs | None = None


class PointRequest(_Request):
    hwnd: Hwnd
    x: Coord
    y: Coord


class ScrollRequest(_Request):
    hwnd: Hwnd
    x: Coord
    y: Coord
    clicks: int = Field(ge=-100, le=100)
    direction: Literal["vertical", "horizontal"] = "vertical"

    @field_validator("clicks")
    @classmethod
    def _nonzero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Scroll count must be nonzero.")
        return value


class SwipeRequest(_Request):
    hwnd: Hwnd
    x1: Coord
    y1: Coord
    x2: Coord
    y2: Coord
    speed: float = Field(default=1.0, ge=0.1, le=10, allow_inf_nan=False)


class KeyRequest(_Request):
    hwnd: Hwnd
    key: str = Field(min_length=1)
    duration_ms: HoldMs = 200


class HotkeyRequest(_Request):
    hwnd: Hwnd
    keys: list[str] = Field(min_length=2)


class TextRequest(_Request):
    hwnd: Hwnd
    text: str

    @field_validator("text")
    @classmethod
    def _safe_text(cls, value: str) -> str:
        if not value or "\x00" in value:
            raise ValueError("Text must be nonempty and contain no NUL.")
        return value


def _point(region: Region, x: int, y: int) -> tuple[int, int]:
    return (region.left + min(region.width - 1, x * region.width // 1000),
            region.top + min(region.height - 1, y * region.height // 1000))


class Automation:
    def __init__(self, controller: AppController):
        self.controller = controller
        self.stopping = Event()

    def stop(self) -> None:
        self.stopping.set()
        if self.controller.input_lock.acquire(timeout=2):
            self.controller.input_lock.release()

    def list_windows(self, filters: WindowFilters) -> dict:
        windows = self.controller.window_picker.enum_visible_windows(include_all=True)
        return {"windows": [
            window for window in windows
            if filters.title.casefold() in window["title"].casefold()
            and (not filters.exe or filters.exe.casefold() == window["exe"].casefold())
        ]}

    def _target(self, hwnd: int, code: str, *, activate: bool = False) -> tuple[Region, tuple[int, int]]:
        require_interactive_desktop()
        window = self.controller.window
        try:
            valid = window.is_valid(hwnd)
        except (OverflowError, TypeError):
            valid = False
        if not valid:
            raise AutomationError("WINDOW_INVALID", "The target window no longer exists.")
        try:
            identity = win32process.GetWindowThreadProcessId(hwnd)
            if activate and win32gui.GetForegroundWindow() != hwnd:
                window.force_foreground(hwnd)
            region = window.get_client_region(hwnd)
            if region is not None and win32gui.GetForegroundWindow() == hwnd:
                return region, identity
        except AutomationError:
            raise
        except Exception:
            if not window.is_valid(hwnd):
                raise AutomationError("WINDOW_INVALID", "The target window no longer exists.") from None
        raise AutomationError(code, "The target window must have a foreground client area.")

    def observe(self, command: str, request: CaptureRequest | ObservationRequest, deadline: float) -> dict:
        if command not in ("capture", "analyze"):
            raise InvalidArgument("Unknown observation command.")
        hwnd = request.hwnd
        with self.controller.input_lock:
            if self.stopping.is_set() or monotonic() >= deadline:
                raise AutomationError("CAPTURE_FAILED", "Capture was cancelled or expired while waiting for the controller.")
            target = self._target(hwnd, "CAPTURE_FAILED", activate=True)
            frame = self.controller.capture.capture(hwnd, activate=False, region=target[0])
            if (frame is None or self._target(hwnd, "CAPTURE_FAILED") != target
                    or frame.shape[:2] != (target[0].height, target[0].width)):
                raise AutomationError("CAPTURE_FAILED", "Capture failed or the target changed during capture.")
            timestamp = datetime.now(timezone.utc).isoformat()

        region, _ = target
        result = {"hwnd": hwnd, "timestamp": timestamp, "width": region.width, "height": region.height,
                  "geometry": {"left": region.left, "top": region.top,
                               "width": region.width, "height": region.height}, "parse_status": "skipped"}
        if command == "analyze":
            try:
                parser = self.controller.ui_parser
                result["ui_elements"] = parser.parse(frame)
                result["parse_status"] = "ocr_yolo" if parser.has_icon_detector else "ocr_only"
            except Exception:
                raise AutomationError("ANALYSIS_FAILED", "Could not analyze the captured frame.") from None

        if request.include_image:
            try:
                max_dim = self.controller.config.workspace.screenshot_max_dim
                if max(region.width, region.height) > max_dim:
                    scale = max_dim / max(region.width, region.height)
                    frame = cv2.resize(frame, (max(1, int(region.width * scale)),
                                               max(1, int(region.height * scale))))
                ok, jpeg = cv2.imencode(".jpeg", frame)
                if not ok:
                    raise ValueError("JPEG encoder failed")
            except Exception:
                raise AutomationError("CAPTURE_FAILED", "Could not encode the captured frame.") from None
            result.update(jpeg=base64.b64encode(jpeg.tobytes()).decode("ascii"),
                          image_width=frame.shape[1], image_height=frame.shape[0])
        return result

    def action(self, command: str, request: BaseModel, deadline: float) -> dict:
        name = command
        text = None
        if name in ("press-key", "hotkey"):
            if name == "press-key":
                keys = [request.key]  # type: ignore[attr-defined]
            else:
                keys = list(request.keys)  # type: ignore[attr-defined]
            keys = [key.lower() if len(key) > 1 else key for key in keys]
            mapping = pyautogui.platformModule.keyboardMapping
            if any(key not in pyautogui.KEYBOARD_KEYS or mapping.get(key) in (None, -1) for key in keys):
                raise InvalidArgument("Unsupported Windows key name.")
            if len({mapping[key] & 0xFF for key in keys}) != len(keys):
                raise InvalidArgument("A hotkey cannot press the same virtual key twice.")
        else:
            keys = []
        if name == "type-text":
            text = request.text  # type: ignore[attr-defined]

        inputs = self.controller.input
        hwnd = request.hwnd  # type: ignore[attr-defined]
        with self.controller.input_lock:
            if self.stopping.is_set() or monotonic() >= deadline:
                raise AutomationError("ACTION_FAILED", "Input expired while waiting for the controller.")
            target = self._target(hwnd, "ACTION_FAILED", activate=True)
            region, _ = target

            def guard() -> None:
                if (self.stopping.is_set() or monotonic() >= deadline
                        or self._target(hwnd, "ACTION_FAILED") != target):
                    raise AutomationError("ACTION_FAILED", "The target changed or the input expired.")

            guard()
            try:
                if name == "click":
                    result = inputs.click_normalized(
                        hwnd, request.x, request.y, activate=False, clicks=request.clicks,  # type: ignore[attr-defined]
                        backend=request.backend, duration_ms=request.duration_ms, guard=guard,  # type: ignore[attr-defined]
                    )
                elif name == "move":
                    inputs.mouse_move_screen(*_point(region, request.x, request.y), guard=guard)  # type: ignore[attr-defined]
                    result = {"success": True}
                elif name == "scroll":
                    result = inputs.scroll(*_point(region, request.x, request.y), request.clicks,  # type: ignore[attr-defined]
                                           request.direction, guard=guard)  # type: ignore[attr-defined]
                elif name == "swipe":
                    inputs.swipe_screen(_point(region, request.x1, request.y1),  # type: ignore[attr-defined]
                                        _point(region, request.x2, request.y2),  # type: ignore[attr-defined]
                                        speed=request.speed, guard=guard)  # type: ignore[attr-defined]
                    result = {"success": True}
                elif name == "press-key":
                    inputs.press_key(keys[0], request.duration_ms / 1000, guard=guard)  # type: ignore[attr-defined]
                    result = {"success": True}
                elif name == "hotkey":
                    inputs.hotkey(*keys, guard=guard)
                    result = {"success": True}
                elif name == "type-text":
                    assert text is not None
                    result = inputs.type_text(text, guard=guard)
                else:
                    raise InvalidArgument("Unknown action command.")
            except AutomationError:
                raise
            except InterceptionUnavailable as exc:
                raise AutomationError("ACTION_FAILED", str(exc)) from None
            except Exception:
                raise AutomationError(
                    "ACTION_UNCERTAIN", "Input was interrupted and may have been partially injected.",
                ) from None
            if not result.get("success"):
                if name == "type-text":
                    raise AutomationError("ACTION_FAILED", "Clipboard setup failed before paste.")
                raise AutomationError("ACTION_UNCERTAIN", "Input may have been partially injected.")
            return {"hwnd": hwnd, "action": name}


class _EnvelopeRoute(APIRoute):
    """Return the CLI's JSON error envelope instead of FastAPI validation payloads."""

    def get_route_handler(self):
        handler = super().get_route_handler()

        async def envelope(request: Request):
            try:
                return await handler(request)
            except AutomationError as exc:
                status = 401 if exc.code == "AUTH_FAILED" else 400
                return JSONResponse(exc.response(), status_code=status)
            except InvalidArgument as exc:
                failure = AutomationError("INVALID_ARGUMENT", str(exc))
                return JSONResponse(failure.response(), status_code=400)
            except RequestValidationError:
                failure = AutomationError("INVALID_ARGUMENT", "Invalid request parameters.")
                return JSONResponse(failure.response(), status_code=400)
            except StarletteHTTPException as exc:
                if exc.status_code != 400:
                    raise
                failure = AutomationError("INVALID_ARGUMENT", "Invalid request parameters.")
                return JSONResponse(failure.response(), status_code=400)

        return envelope


def create_automation_router(automation: Automation, token: str) -> APIRouter:
    router = APIRouter(route_class=_EnvelopeRoute)
    authorization = f"Bearer {token}".encode("ascii")

    def authenticate(
        request: Request,
        x_enikk_version: str = Header(""),
        x_enikk_pid: str = Header(""),
        x_enikk_session: str = Header(""),
        x_enikk_timeout: str = Header("120"),
    ) -> float:
        try:
            supplied = request.headers.get("Authorization", "").encode("latin-1")
        except UnicodeEncodeError:
            supplied = b""
        if not hmac.compare_digest(supplied, authorization):
            raise AutomationError("AUTH_FAILED", "Invalid automation credentials.")
        if x_enikk_version != __version__:
            raise AutomationError("VERSION_MISMATCH", "Restart Enikk with the CLI's version.")
        if x_enikk_pid != str(os.getpid()):
            raise AutomationError("ENIKK_UNAVAILABLE", "The Enikk process has changed.")
        try:
            timeout = float(x_enikk_timeout)
        except ValueError:
            raise AutomationError("INVALID_ARGUMENT", "The request timeout must be a number.") from None
        if not math.isfinite(timeout) or timeout <= 0:
            raise AutomationError("INVALID_ARGUMENT", "The request timeout must be positive and finite.")
        session = require_interactive_desktop()
        try:
            supplied_session = int(x_enikk_session)
        except ValueError:
            supplied_session = -1
        if supplied_session != session:
            raise AutomationError("SESSION_UNAVAILABLE", "The CLI and Enikk must share a Windows session.")
        return monotonic() + timeout

    @router.get("/windows")
    def list_windows(filters: Annotated[WindowFilters, Query()],
                     deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.list_windows(filters)}

    @router.post("/observe/capture")
    def capture(body: CaptureRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.observe("capture", body, deadline)}

    @router.post("/observe/analyze")
    def analyze(body: ObservationRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.observe("analyze", body, deadline)}

    @router.post("/action/click")
    def click(body: ClickRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("click", body, deadline)}

    @router.post("/action/move")
    def move(body: PointRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("move", body, deadline)}

    @router.post("/action/scroll")
    def scroll(body: ScrollRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("scroll", body, deadline)}

    @router.post("/action/swipe")
    def swipe(body: SwipeRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("swipe", body, deadline)}

    @router.post("/action/press-key")
    def press_key(body: KeyRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("press-key", body, deadline)}

    @router.post("/action/hotkey")
    def hotkey(body: HotkeyRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("hotkey", body, deadline)}

    @router.post("/action/type-text")
    def type_text(body: TextRequest, deadline: float = Depends(authenticate)) -> dict:
        return {"ok": True, "result": automation.action("type-text", body, deadline)}

    return router
