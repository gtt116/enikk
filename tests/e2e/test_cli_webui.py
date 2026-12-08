r"""End-to-end coverage: drive a real web UI through enikk-cli.

The test starts its own Enikk automation service with a disposable home
directory under the pytest temp tree, so it never touches the real user home
or an already-running desktop instance. Real mouse and keyboard input is
injected, so the suite is opt-in and needs an unlocked interactive desktop:

    $env:ENIKK_E2E = "1"
    $env:ENIKK_CLI = "C:\path\to\enikk-cli.exe"   # optional; defaults to python -m enikk
    $env:ENIKK_E2E_INTERCEPTION = "1"             # optional; requires the driver
    .venv\Scripts\python.exe -m pytest tests\e2e -q
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

from mcp import Client, StdioServerParameters
from mcp.types import ImageContent
import pytest

APP = Path(__file__).with_name("stub_app.py")
REPO_ROOT = Path(__file__).resolve().parents[2]
TITLE = "Enikk E2E Fixture"
ENABLED = os.environ.get("ENIKK_E2E") == "1" and sys.platform == "win32"

# Normalized client-area coordinates of the fixture controls. The fixture HTML
# uses an absolute percentage layout, so these match every window size.
BUTTON = (200, 160)
NOTE = (350, 410)
SCROLLER = (250, 760)
PAD_START = (600, 760)
PAD_END = (900, 760)

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not ENABLED, reason="set ENIKK_E2E=1 on an unlocked interactive Windows desktop"),
]


def cli_command() -> list[str]:
    exe = os.environ.get("ENIKK_CLI")
    return [exe] if exe else [sys.executable, "-m", "enikk"]


def cli(home: Path, *args: object, timeout: float = 60, stdin: str | None = None) -> dict:
    """Run the CLI against the disposable home and assert the envelope matches the exit code."""
    env = {key: value for key, value in os.environ.items() if key != "ENIKK_HOME"}
    proc = subprocess.run([*cli_command(), "--home-dir", str(home), *(str(arg) for arg in args)],
                          capture_output=True, text=True, timeout=timeout, check=False, env=env,
                          input=stdin)
    payload = json.loads(proc.stdout)
    assert (proc.returncode == 0) == payload["ok"], (proc.returncode, proc.stdout, proc.stderr)
    return payload


def read_state(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def wait_for(predicate, *, timeout: float = 20, interval: float = 0.5):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"condition not met within {timeout}s (last={last!r})")


def start_service(home: Path, log_name: str = "service.log"):
    """Start service-only Enikk in its own home; returns (proc, log_path)."""
    # Never use a pipe here: the daemon logs enough to fill the buffer and would
    # block before it publishes the runtime file. A file keeps the child draining.
    log_path = home.parent / log_name
    log_file = open(log_path, "wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "enikk", "--service-only", "--home-dir", str(home)],
        cwd=str(REPO_ROOT), stdout=log_file, stderr=subprocess.STDOUT,
    )
    return proc, log_path, log_file


@pytest.fixture(scope="session")
def enikk_home(tmp_path_factory):
    """Start service-only Enikk with a fresh home so tests never share user state."""
    home = tmp_path_factory.mktemp("enikk-e2e-home")
    proc, _log_path, log_file = start_service(home)
    runtime = home / "automation-runtime.json"
    try:
        wait_for(runtime.exists, timeout=180, interval=1)
    except AssertionError:
        proc.terminate()
        proc.wait(timeout=15)
        output = (home.parent / "service.log").read_text(encoding="utf-8", errors="replace")
        log_file.close()
        pytest.fail(f"Enikk service did not start with home {home}:\n{output[-4000:]}")
    try:
        yield home
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
        log_file.close()


@pytest.fixture
def fixture_app(enikk_home, tmp_path):
    state = tmp_path / "state.json"
    proc = subprocess.Popen([sys.executable, str(APP), "--state-file", str(state), "--title", TITLE])
    try:
        wait_for(lambda: state.exists() and read_state(state).get("pageReady"), timeout=30)
        # The bridge writes the state file before the window is mapped, so wait
        # until the window is actually enumerable by the service.
        wait_for(lambda: len(cli(enikk_home, "windows", "list", "--title", TITLE)["result"]["windows"]) == 1,
                 timeout=30, interval=0.2)
        yield state
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()


def find_window(home: Path) -> dict:
    response = cli(home, "windows", "list", "--title", TITLE)
    windows = response["result"]["windows"]
    assert len(windows) == 1, windows
    return windows[0]


def find_text(home: Path, hwnd: int, needle: str, image: Path) -> dict | None:
    response = cli(home, "observe", "--hwnd", hwnd, "--image-out", image)
    assert response["ok"], response
    assert image.is_file() and image.stat().st_size > 0
    for element in response["result"]["ui_elements"]:
        if needle.casefold() in (element.get("text") or "").casefold():
            return element
    return None


def test_cli_clicks_the_webui_and_verifies_the_result(enikk_home, fixture_app, tmp_path):
    window = find_window(enikk_home)
    hwnd = window["hwnd"]

    target = wait_for(lambda: find_text(enikk_home, hwnd, "start", tmp_path / "analyze.jpeg"))
    x, y = target["center"]

    response = cli(enikk_home, "action", "click", "--hwnd", hwnd, "--x", x, "--y", y)
    assert response["result"] == {"hwnd": hwnd, "action": "click"}

    # Ground truth from the fixture bridge, independent of OCR.
    wait_for(lambda: read_state(fixture_app)["clicks"] == 1)

    # The same state must be visible through capture + OCR.
    wait_for(lambda: find_text(enikk_home, hwnd, "complete", tmp_path / "after.jpeg"))


@pytest.mark.asyncio
async def test_mcp_clicks_the_webui_and_verifies_the_result(enikk_home, fixture_app):
    command, *base_args = cli_command()
    process = StdioServerParameters(command=command, args=[*base_args, "--home-dir", str(enikk_home), "mcp"])
    async with Client(process, read_timeout_seconds=120) as client:
        listing = await client.call_tool("windows_list", {"title": TITLE})
        assert not listing.is_error and listing.structured_content is not None
        windows = listing.structured_content["result"]["windows"]
        assert len(windows) == 1
        hwnd = windows[0]["hwnd"]

        observation = await client.call_tool("observe", {"hwnd": hwnd})
        assert not observation.is_error and observation.structured_content is not None
        assert any(isinstance(item, ImageContent) and item.mime_type == "image/jpeg"
                   for item in observation.content)
        elements = observation.structured_content["result"]["ui_elements"]
        (target,) = [item for item in elements if "start" in (item.get("text") or "").casefold()]
        x, y = target["center"]

        click = await client.call_tool("click", {"hwnd": hwnd, "x": x, "y": y})
        assert not click.is_error and click.structured_content is not None
        assert click.structured_content["result"] == {"hwnd": hwnd, "action": "click"}
        await asyncio.to_thread(wait_for, lambda: read_state(fixture_app)["clicks"] == 1)

        async with asyncio.timeout(20):
            while True:
                observed = await client.call_tool("observe", {"hwnd": hwnd, "include_image": False})
                assert not observed.is_error and observed.structured_content is not None
                assert all(not isinstance(item, ImageContent) for item in observed.content)
                elements = observed.structured_content["result"]["ui_elements"]
                if any("complete" in (item.get("text") or "").casefold() for item in elements):
                    break
                await asyncio.sleep(0.2)


def focus_note(home: Path, hwnd: int, state_path: Path) -> None:
    """Click the input until it reports focus; desktop overlays can swallow a click."""
    responses = []
    for _ in range(3):
        response = cli(home, "action", "click", "--hwnd", hwnd, "--x", NOTE[0], "--y", NOTE[1])
        responses.append(response)
        try:
            wait_for(lambda: read_state(state_path)["focused"], timeout=3, interval=0.2)
            return
        except AssertionError:
            continue
    pytest.fail(f"the fixture input never received focus: {responses}")


def retry(action, *, attempts: int = 3):
    for index in range(attempts):
        try:
            wait_for(action, timeout=5, interval=0.2)
            return
        except AssertionError:
            if index == attempts - 1:
                raise


def test_cli_press_key_into_the_input(enikk_home, fixture_app):
    hwnd = find_window(enikk_home)["hwnd"]

    focus_note(enikk_home, hwnd, fixture_app)
    cli(enikk_home, "action", "press-key", "--hwnd", hwnd, "--key", "k", "--duration-ms", "100")

    wait_for(lambda: read_state(fixture_app)["typed"] == "k")


def test_cli_types_unicode_text(enikk_home, fixture_app):
    hwnd = find_window(enikk_home)["hwnd"]
    text = "Enikk 妮姬"

    focus_note(enikk_home, hwnd, fixture_app)
    cli(enikk_home, "action", "type-text", "--hwnd", hwnd, "--stdin", stdin=text)

    wait_for(lambda: read_state(fixture_app)["typed"] == text)


def test_cli_hotkey_selects_all_before_backspace(enikk_home, fixture_app):
    hwnd = find_window(enikk_home)["hwnd"]

    focus_note(enikk_home, hwnd, fixture_app)
    cli(enikk_home, "action", "type-text", "--hwnd", hwnd, "--stdin", stdin="ab")
    wait_for(lambda: read_state(fixture_app)["typed"] == "ab")

    cli(enikk_home, "action", "hotkey", "--hwnd", hwnd, "--key", "ctrl", "--key", "a")
    cli(enikk_home, "action", "press-key", "--hwnd", hwnd, "--key", "backspace", "--duration-ms", "100")

    wait_for(lambda: read_state(fixture_app)["typed"] == "")


def test_cli_scrolls_the_wheel(enikk_home, fixture_app):
    hwnd = find_window(enikk_home)["hwnd"]

    for _ in range(3):
        cli(enikk_home, "action", "scroll", "--hwnd", hwnd,
            "--x", SCROLLER[0], "--y", SCROLLER[1], "--clicks", "3")
        try:
            wait_for(lambda: abs(read_state(fixture_app)["scrolls"]) >= 1, timeout=5, interval=0.2)
            break
        except AssertionError:
            continue
    else:
        pytest.fail("the fixture never received a wheel event")


def test_cli_swipes_the_drag_pad(enikk_home, fixture_app):
    hwnd = find_window(enikk_home)["hwnd"]

    for _ in range(3):
        cli(enikk_home, "action", "swipe", "--hwnd", hwnd,
            "--x1", PAD_START[0], "--y1", PAD_START[1],
            "--x2", PAD_END[0], "--y2", PAD_END[1], "--speed", "2")
        try:
            wait_for(lambda: read_state(fixture_app)["drag"] >= 50, timeout=5, interval=0.2)
            break
        except AssertionError:
            continue
    else:
        pytest.fail("the fixture never received a drag")


def test_cli_capture_returns_frame_without_analysis(enikk_home, fixture_app, tmp_path):
    hwnd = find_window(enikk_home)["hwnd"]
    image = tmp_path / "capture.jpeg"

    response = cli(enikk_home, "observe", "--hwnd", hwnd, "--no-analyze", "--image-out", image)
    result = response["result"]

    assert result["parse_status"] == "skipped"
    assert "ui_elements" not in result
    assert result["width"] > 0 and result["height"] > 0
    assert result["image_width"] > 0 and result["image_height"] > 0
    assert image.is_file() and image.stat().st_size > 0


def test_windows_list_filters_by_title_and_exe(enikk_home, fixture_app):
    assert len(cli(enikk_home, "windows", "list", "--title", "enikk e2e")["result"]["windows"]) == 1
    assert cli(enikk_home, "windows", "list", "--title", "no such window 6f3a")["result"]["windows"] == []
    assert len(cli(enikk_home, "windows", "list", "--title", TITLE, "--exe", "python.exe")
               ["result"]["windows"]) == 1
    assert cli(enikk_home, "windows", "list", "--title", TITLE, "--exe", "nope.exe")["result"]["windows"] == []


def test_cli_reports_invalid_window(enikk_home, fixture_app):
    response = cli(enikk_home, "action", "move", "--hwnd", 999999999, "--x", 1, "--y", 1)
    assert response["error"]["code"] == "WINDOW_INVALID"


def test_cli_reports_unavailable_when_the_service_stops(tmp_path):
    home = tmp_path / "home"
    proc, _log_path, log_file = start_service(home, log_name="stale-service.log")
    try:
        wait_for((home / "automation-runtime.json").exists, timeout=180, interval=1)
    except AssertionError:
        proc.terminate()
        proc.wait(timeout=15)
        log_file.close()
        pytest.fail("service under test did not start")
    proc.kill()
    proc.wait(timeout=15)
    log_file.close()

    response = cli(home, "windows", "list")
    assert response["error"]["code"] == "ENIKK_UNAVAILABLE"


@pytest.mark.skipif(os.environ.get("ENIKK_E2E_INTERCEPTION") != "1",
                    reason="set ENIKK_E2E_INTERCEPTION=1 with the Interception driver installed")
def test_cli_clicks_with_interception_backend(enikk_home, fixture_app):
    hwnd = find_window(enikk_home)["hwnd"]

    response = cli(enikk_home, "action", "click", "--hwnd", hwnd,
                   "--x", BUTTON[0], "--y", BUTTON[1], "--backend", "interception")
    assert response["ok"], response

    wait_for(lambda: read_state(fixture_app)["clicks"] >= 1)
