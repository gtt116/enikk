"""Foreground activation fallbacks."""
from unittest.mock import Mock

import enikk.game.window as window_module


def _service():
    return window_module.WindowService()


def test_force_foreground_taps_alt_when_the_call_is_refused(monkeypatch):
    state = {"alt": False, "fg": 99}
    user32 = Mock()
    user32.SetWindowPos.return_value = 1

    def keybd_event(_vk, _scan, flags, _extra):
        if flags == 0:
            state["alt"] = True

    def set_foreground(hwnd):
        state["fg"] = hwnd if state["alt"] else state["fg"]
        return 1

    user32.keybd_event.side_effect = keybd_event
    user32.SetForegroundWindow.side_effect = set_foreground
    monkeypatch.setattr(window_module, "_user32", user32)
    monkeypatch.setattr(window_module.win32gui, "GetForegroundWindow", lambda: state["fg"])
    monkeypatch.setattr(window_module.win32process, "GetWindowThreadProcessId", lambda _hwnd: (7, 8))
    monkeypatch.setattr(window_module.time, "sleep", lambda _seconds: None)

    assert _service().force_foreground(42) is True
    assert user32.keybd_event.call_count == 2
    assert user32.SetForegroundWindow.call_count == 2


def test_force_foreground_skips_the_alt_tap_when_the_first_call_works(monkeypatch):
    state = {"fg": 99}
    user32 = Mock()
    user32.SetWindowPos.return_value = 1
    user32.SetForegroundWindow.side_effect = lambda hwnd: state.__setitem__("fg", hwnd) or 1
    monkeypatch.setattr(window_module, "_user32", user32)
    monkeypatch.setattr(window_module.win32gui, "GetForegroundWindow", lambda: state["fg"])
    monkeypatch.setattr(window_module.win32process, "GetWindowThreadProcessId", lambda _hwnd: (7, 8))
    monkeypatch.setattr(window_module.time, "sleep", lambda _seconds: None)

    assert _service().force_foreground(42) is True
    user32.keybd_event.assert_not_called()
    assert user32.SetForegroundWindow.call_count == 1
