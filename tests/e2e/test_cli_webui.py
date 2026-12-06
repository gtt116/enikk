r"""End-to-end coverage: drive a real web UI through enikk-cli.

The test starts its own Enikk automation service with a disposable home
directory under the pytest temp tree, so it never touches the real user home
or an already-running desktop instance. Real mouse input is injected, so the
suite is opt-in and needs an unlocked interactive desktop:

    $env:ENIKK_E2E = "1"
    $env:ENIKK_CLI = "C:\path\to\enikk-cli.exe"   # optional; defaults to python -m enikk
    .venv\Scripts\python.exe -m pytest tests\e2e -q
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).with_name("stub_app.py")
REPO_ROOT = Path(__file__).resolve().parents[2]
TITLE = "Enikk E2E Fixture"
ENABLED = os.environ.get("ENIKK_E2E") == "1" and sys.platform == "win32"

pytestmark = [
    pytest.mark.e2e,
    pytest.mark.skipif(not ENABLED, reason="set ENIKK_E2E=1 on an unlocked interactive Windows desktop"),
]


def cli_command() -> list[str]:
    exe = os.environ.get("ENIKK_CLI")
    return [exe] if exe else [sys.executable, "-m", "enikk"]


def cli(home: Path, *args: object, timeout: float = 60) -> dict:
    """Run the CLI against the disposable home and assert the envelope matches the exit code."""
    env = {key: value for key, value in os.environ.items() if key != "ENIKK_HOME"}
    proc = subprocess.run([*cli_command(), "--home-dir", str(home), *(str(arg) for arg in args)],
                          capture_output=True, text=True, timeout=timeout, check=False, env=env)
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


@pytest.fixture(scope="session")
def enikk_home(tmp_path_factory):
    """Start service-only Enikk with a fresh home so tests never share user state."""
    home = tmp_path_factory.mktemp("enikk-e2e-home")
    runtime = home / "automation-runtime.json"
    # Never use a pipe here: the daemon logs enough to fill the buffer and would
    # block before it publishes the runtime file. A file keeps the child draining.
    log_path = home / "service.log"
    log_file = open(log_path, "wb")
    proc = subprocess.Popen(
        [sys.executable, "-m", "enikk", "--service-only", "--home-dir", str(home)],
        cwd=str(REPO_ROOT), stdout=log_file, stderr=subprocess.STDOUT,
    )
    try:
        wait_for(runtime.exists, timeout=180, interval=1)
    except AssertionError:
        proc.terminate()
        proc.wait(timeout=15)
        output = log_path.read_text(encoding="utf-8", errors="replace")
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
        wait_for(lambda: state.exists() and read_state(state).get("ready"), timeout=30)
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
    response = cli(home, "observe", "analyze", "--hwnd", hwnd, "--image-out", image)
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


def test_windows_list_filters_by_title(enikk_home, fixture_app):
    assert len(cli(enikk_home, "windows", "list", "--title", "enikk e2e")["result"]["windows"]) == 1
    assert cli(enikk_home, "windows", "list", "--title", "no such window 6f3a")["result"]["windows"] == []


def test_cli_reports_invalid_window(enikk_home, fixture_app):
    response = cli(enikk_home, "action", "move", "--hwnd", 999999999, "--x", 1, "--y", 1)
    assert response["error"]["code"] == "WINDOW_INVALID"
