"""Input helpers operating on explicit window handles."""
from __future__ import annotations

import ctypes
from collections.abc import Callable
from contextlib import ExitStack
import math
import random
import time

import numpy as np
import pyautogui
import win32clipboard
import win32con
import win32gui
from pynput._util.win32 import INPUT, INPUT_union, KEYBDINPUT, MOUSEINPUT, SendInput
from pynput.mouse import Button, Controller

from . import interception, window
from .input_errors import InputNotSent


def hold(seconds: float, guard: Callable[[], None] | None) -> None:
    """Wait for a held input while checking for cancellation or target changes."""
    if guard is None:
        time.sleep(seconds)
        return
    end = time.monotonic() + seconds
    while (remaining := end - time.monotonic()) > 0:
        time.sleep(min(0.1, remaining))
        guard()


def _inject(event: INPUT) -> None:
    if SendInput(1, ctypes.byref(event), ctypes.sizeof(event)) != 1:
        raise OSError("Windows rejected the input event")


def _key_event(vk: int, *, up: bool = False) -> None:
    # The high byte identifies extended scan codes such as arrows and Home.
    scan = ctypes.windll.user32.MapVirtualKeyW(vk, 4)  # MAPVK_VK_TO_VSC_EX
    flags = KEYBDINPUT.EXTENDEDKEY if scan >> 8 == 0xE0 else 0
    if up:
        flags |= KEYBDINPUT.KEYUP
    _inject(INPUT(type=INPUT.KEYBOARD, value=INPUT_union(ki=KEYBDINPUT(
        wVk=vk, wScan=scan & 0xFF, dwFlags=flags,
    ))))


def _key_down(key: str, pressed: ExitStack, active: set[int]) -> None:
    modifiers, vk = divmod(pyautogui.platformModule.keyboardMapping[key], 256)
    if vk in active:
        raise ValueError("A hotkey cannot press the same virtual key twice")
    with ExitStack() as temporary:
        for bit, modifier in ((4, win32con.VK_MENU), (2, win32con.VK_CONTROL), (1, win32con.VK_SHIFT)):
            if modifiers & bit and modifier not in active:
                _key_event(modifier)
                temporary.callback(_key_event, modifier, up=True)
        _key_event(vk)
        pressed.callback(_key_event, vk, up=True)
        active.add(vk)


class InputService:
    """Stateless mouse and keyboard input service."""

    def __init__(self, window_service: window.WindowService | None = None):
        self.window = window_service or window.WindowService()
        self.mouse = Controller()

    def _left_button(self, *, down: bool, checked: bool) -> None:
        if checked:
            flag = MOUSEINPUT.LEFTDOWN if down else MOUSEINPUT.LEFTUP
            _inject(INPUT(type=INPUT.MOUSE, value=INPUT_union(mi=MOUSEINPUT(dwFlags=flag))))
        elif down:
            self.mouse.press(Button.left)
        else:
            self.mouse.release(Button.left)

    def _position_for_click(self, x: int, y: int, *, clicks_sent: int) -> None:
        self.mouse.position = (x, y)
        if self.mouse.position != (x, y):
            if clicks_sent:
                raise OSError("Could not reach the requested point between clicks.")
            raise InputNotSent("Could not reach the requested click point.")

    def click_screen(self, x: int, y: int, clicks: int = 1, *,
                     guard: Callable[[], None] | None = None) -> dict:
        """Click at absolute screen coordinates with human-like movement and timing."""
        self.mouse_move_screen(x, y, guard=guard)

        for i in range(clicks):
            if i > 0:
                time.sleep(random.uniform(0.10, 0.25))
            time.sleep(random.uniform(0.05, 0.15))
            if guard is not None:
                guard()
                self._position_for_click(x, y, clicks_sent=i)
            try:
                self._left_button(down=True, checked=guard is not None)
                hold(random.uniform(0.04, 0.10), guard)
            finally:
                self._left_button(down=False, checked=guard is not None)

        return {"success": True, "x": x, "y": y, "clicks": clicks}

    def _human_move_to(self, x: int, y: int, *, guard: Callable[[], None] | None = None) -> None:
        """Move mouse to (x, y) along a natural Bezier curve with jitter."""
        target = np.array([x, y], dtype=float)
        cur = np.array(self.mouse.position, dtype=float)
        distance = float(np.linalg.norm(target - cur))
        if distance < 1:
            return

        # Cubic Bezier control points for a slightly curved arc
        arc = distance * random.uniform(0.1, 0.25)
        perp = np.array([-(target[1] - cur[1]), target[0] - cur[0]])
        perp_len = np.linalg.norm(perp)
        if perp_len > 0:
            perp = perp / perp_len
        cp1 = cur + (target - cur) * random.uniform(0.2, 0.4) + perp * random.uniform(-arc, arc)
        cp2 = cur + (target - cur) * random.uniform(0.6, 0.8) + perp * random.uniform(-arc, arc)

        segments = max(int(distance / 15), 8)
        duration = min(max(distance / 800, 0.2), 0.7)

        for i in range(1, segments + 1):
            if guard is not None:
                guard()
            t = i / segments
            eased = t * t * (3 - 2 * t)
            pos = (1 - eased)**3 * cur + \
                  3 * (1 - eased)**2 * eased * cp1 + \
                  3 * (1 - eased) * eased**2 * cp2 + \
                  eased**3 * target
            jitter = np.array([random.uniform(-1.5, 1.5), random.uniform(-1.5, 1.5)])
            self.mouse.position = tuple(int(v) for v in pos + jitter)
            delay_factor = 1.0 + 0.5 * (1 - math.sin(math.pi * eased))
            time.sleep(max(0.001, (duration / segments) * delay_factor))

        # Settle on exact target
        self.mouse.position = (x, y)

        # ~30% chance of overshoot and micro-correction
        if random.random() < 0.3 and distance > 30:
            ox = x + random.randint(-4, 4)
            oy = y + random.randint(-4, 4)
            self.mouse.position = (ox, oy)
            time.sleep(random.uniform(0.02, 0.06))
            self.mouse.position = (x, y)

    def click_window(self, hwnd: int, x: int, y: int, *, activate: bool = True, clicks: int = 1) -> dict:
        """Click at client-area coordinates relative to a window."""
        region = self.window.get_client_region(hwnd)
        if region is None:
            return {"success": False, "error": "Window client region not available"}

        abs_x = region.left + x
        abs_y = region.top + y
        if activate:
            self.window.force_foreground(hwnd)
            time.sleep(0.2)
        return self.click_screen(abs_x, abs_y, clicks=clicks)

    def click_normalized(
        self, hwnd: int, x: int, y: int, *, activate: bool = True, clicks: int = 1,
        backend: str = "pynput", duration_ms: int | None = None,
        guard: Callable[[], None] | None = None,
    ) -> dict:
        """Click at normalized [0, 1000] coordinates within a window client area."""
        if not self.window.is_valid(hwnd):
            return {"success": False, "error": "Invalid window handle"}

        if backend != "pynput" or duration_ms is not None:
            return self._click_with_backend(
                hwnd, x, y, activate=activate, clicks=clicks, backend=backend,
                duration_ms=50 if duration_ms is None else duration_ms, guard=guard,
            )

        region = self.window.get_client_region(hwnd)
        if region is None:
            return {"success": False, "error": "Window client region not available"}

        abs_x = region.left + min(region.width - 1, x * region.width // 1000)
        abs_y = region.top + min(region.height - 1, y * region.height // 1000)
        if activate:
            self.window.force_foreground(hwnd)
            time.sleep(0.2)
        return self.click_screen(abs_x, abs_y, clicks=clicks, guard=guard)

    def _click_with_backend(
        self, hwnd: int, x: int, y: int, *, activate: bool, backend: str, clicks: int, duration_ms: int,
        guard: Callable[[], None] | None = None,
    ) -> dict:
        """Perform timed left clicks at a normalized client-area point."""
        if backend not in ("pynput", "interception"):
            return {"success": False, "error": "Backend must be 'pynput' or 'interception'."}
        if not (0 <= x <= 1000 and 0 <= y <= 1000 and clicks > 0 and 1 <= duration_ms <= 60000):
            return {"success": False, "error": "Expected x/y in 0–1000, positive clicks and 1–60000 ms."}
        if activate and not self.window.force_foreground(hwnd):
            return {"success": False, "error": "Could not bring the target window to the foreground."}
        region = self.window.get_client_region(hwnd)
        if region is None:
            return {"success": False, "error": "Window client region not available."}
        screen_x = region.left + min(region.width - 1, x * region.width // 1000)
        screen_y = region.top + min(region.height - 1, y * region.height // 1000)

        try:
            if backend == "interception":
                interception.click(
                    screen_x, screen_y, hwnd=hwnd, clicks=clicks, duration_ms=duration_ms, guard=guard,
                )
            else:
                self.mouse_move_screen(screen_x, screen_y, guard=guard)
                for index in range(clicks):
                    if index:
                        time.sleep(0.10)
                    if win32gui.GetForegroundWindow() != hwnd:
                        if index:
                            raise OSError("Target window lost focus between clicks.")
                        raise InputNotSent("Target window lost focus before mouse press.")
                    if guard is not None:
                        guard()
                        self._position_for_click(screen_x, screen_y, clicks_sent=index)
                    try:
                        self._left_button(down=True, checked=guard is not None)
                        hold(duration_ms / 1000, guard)
                    finally:
                        self._left_button(down=False, checked=guard is not None)
        except OSError as exc:
            if guard is not None:
                raise
            return {"success": False, "error": str(exc)}
        return {"success": True, "x": screen_x, "y": screen_y, "clicks": clicks, "hold_ms": duration_ms}

    def mouse_down_window(self, hwnd: int, x: int, y: int, *, activate: bool = True) -> dict:
        """Press mouse button at client-area coordinates."""
        region = self.window.get_client_region(hwnd)
        if region is None:
            return {"success": False, "error": "Window client region not available"}

        if activate:
            self.window.force_foreground(hwnd)
            time.sleep(0.2)
        pyautogui.mouseDown(region.left + x, region.top + y)
        return {"success": True, "x": region.left + x, "y": region.top + y}

    def mouse_up(self):
        pyautogui.mouseUp()

    def mouse_move_screen(self, x: int, y: int, *, guard: Callable[[], None] | None = None):
        """Move mouse with human-like curved path and jitter."""
        if guard is not None:
            guard()
        self._human_move_to(x, y, guard=guard)
        if guard is not None and self.mouse.position != (x, y):
            raise InputNotSent("Could not move to the requested point")

    def press_key(self, key: str, wait_time: float = 0.2, *, guard: Callable[[], None] | None = None):
        if guard is not None:
            with ExitStack() as pressed:
                guard()
                _key_down(key, pressed, set())
                hold(wait_time, guard)
        else:
            pyautogui.keyDown(key)
            try:
                time.sleep(wait_time)
            finally:
                # The public keyUp runs the failsafe before releasing the key.
                pyautogui.platformModule._keyUp(key)

    def hotkey(self, *keys: str, guard: Callable[[], None] | None = None):
        """Press a combination of keys simultaneously (e.g. hotkey('alt', 'left'))."""
        if guard is None:
            pyautogui.hotkey(*keys)
            return
        active: set[int] = set()
        with ExitStack() as pressed:
            for key in keys:
                guard()
                _key_down(key, pressed, active)

    def scroll(self, x: int, y: int, clicks: int, direction: str = "vertical", *,
               guard: Callable[[], None] | None = None) -> dict:
        """Scroll mouse wheel at specified screen coordinates with human-like movement.

        Args:
            x, y: Absolute screen coordinates
            clicks: Scroll amount (positive=up/right, negative=down/left)
            direction: "vertical" or "horizontal"
        """
        self.mouse_move_screen(x, y, guard=guard)
        time.sleep(random.uniform(0.05, 0.15))

        # Scroll in small chunks with random delays between them
        abs_clicks = abs(clicks)
        sign = 1 if clicks >= 0 else -1
        remaining = abs_clicks

        while remaining > 0:
            # Humans typically scroll 2-6 clicks at a time
            chunk = min(random.randint(2, 6), remaining)
            if guard is not None:
                guard()
                self.mouse.position = (x, y)
                flag = win32con.MOUSEEVENTF_HWHEEL if direction == "horizontal" else win32con.MOUSEEVENTF_WHEEL
                event = INPUT(type=INPUT.MOUSE, value=INPUT_union(mi=MOUSEINPUT(
                    mouseData=sign * chunk * win32con.WHEEL_DELTA, dwFlags=flag,
                )))
                _inject(event)
            elif direction == "horizontal":
                pyautogui.hscroll(sign * chunk)
            else:
                pyautogui.scroll(sign * chunk)
            remaining -= chunk
            if remaining > 0:
                time.sleep(random.uniform(0.02, 0.08))

        return {"success": True, "x": x, "y": y, "clicks": clicks}

    def type_text(self, text: str, *, guard: Callable[[], None] | None = None) -> dict:
        """Type Unicode text via clipboard paste."""
        if not text:
            return {"success": False, "error": "Empty text"}

        owner = win32gui.CreateWindowEx(0, "STATIC", "", 0, 0, 0, 0, 0, 0, 0, 0, None)
        try:
            try:
                win32clipboard.OpenClipboard(owner)
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardText(text, win32con.CF_UNICODETEXT)
                finally:
                    win32clipboard.CloseClipboard()
            except win32clipboard.error:
                return {"success": False, "error": "Could not set clipboard text"}
        finally:
            win32gui.DestroyWindow(owner)

        self.hotkey("ctrl", "v", guard=guard)
        time.sleep(0.1)
        return {"success": True, "length": len(text)}

    def swipe_screen(self, p1, p2, speed: float = 1.0, *,
                     guard: Callable[[], None] | None = None):
        """Natural swipe using cubic Bezier curve with easing and random jitter."""
        p1 = np.array(p1, dtype=float)
        p2 = np.array(p2, dtype=float)
        distance = float(np.linalg.norm(p2 - p1))

        # Generate slightly curved path via cubic Bezier with random control points
        offset = distance * 0.2
        perp = np.array([-(p2[1] - p1[1]), p2[0] - p1[0]])
        perp_len = np.linalg.norm(perp)
        if perp_len > 0:
            perp = perp / perp_len
        cp1 = p1 + (p2 - p1) * random.uniform(0.2, 0.4) + perp * random.uniform(-offset, offset)
        cp2 = p1 + (p2 - p1) * random.uniform(0.6, 0.8) + perp * random.uniform(-offset, offset)

        # Number of segments scales with distance
        segments = max(int(distance / 15), 8)
        # Base time with speed factor, capped
        base_time = distance / (200 * speed)
        total_time = random.uniform(max(0.08, base_time * 0.8), base_time * 1.2)

        start = (int(p1[0]), int(p1[1]))
        end = (int(p2[0]), int(p2[1]))
        self.mouse.position = start
        time.sleep(random.uniform(0.01, 0.03))
        if guard is not None:
            guard()
            if self.mouse.position != start:
                raise InputNotSent("Could not reach the requested swipe start.")
        self._left_button(down=True, checked=guard is not None)
        try:

            for i in range(1, segments + 1):
                if guard is not None:
                    guard()
                # Ease-in-out: slow at start/end, faster in middle
                t = i / segments
                eased = t * t * (3 - 2 * t)

                # Cubic Bezier interpolation
                b = (1 - eased)**3 * p1 + \
                    3 * (1 - eased)**2 * eased * cp1 + \
                    3 * (1 - eased) * eased**2 * cp2 + \
                    eased**3 * p2

                # Add small random jitter (±1-2 pixels)
                jitter = np.array([random.uniform(-1.5, 1.5), random.uniform(-1.5, 1.5)])
                pos = b + jitter

                if guard is not None and i == segments:
                    self.mouse.position = end
                else:
                    self.mouse.position = (int(pos[0]), int(pos[1]))

                # Variable delay: longer at start/end, shorter in middle
                delay_factor = 1.0 + 0.5 * (1 - math.sin(math.pi * eased))
                step_delay = (total_time / segments) * delay_factor
                time.sleep(max(0.001, step_delay))
            if guard is not None:
                guard()
                if self.mouse.position != end:
                    raise OSError("Could not reach the requested swipe end.")
        finally:
            self._left_button(down=False, checked=guard is not None)


Input = InputService
