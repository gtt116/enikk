"""Browser UI tests against a disposable service-only Enikk.

Run with ``ENIKK_UI=1`` (or ``scripts/test_ui.ps1``). The suite needs
Playwright (dev extra), the real RapidOCR/YOLO weights (``git lfs pull``) and
Microsoft Edge, which Playwright drives through its ``msedge`` channel. No
desktop window, tray or mouse/keyboard input is involved.
"""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from playwright.sync_api import Browser, Page

REPO_ROOT = Path(__file__).resolve().parents[2]
WEIGHTS_DIR = REPO_ROOT / "weights"
OCR_DET_MODEL = WEIGHTS_DIR / "rapidocr" / "ch_PP-OCRv4_det_infer.onnx"
ENABLED = os.environ.get("ENIKK_UI") == "1" and sys.platform == "win32"
HAS_PLAYWRIGHT = importlib.util.find_spec("playwright") is not None


def _wait_for(predicate: Callable[[], bool], *, timeout: float, what: str) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.25)
    raise AssertionError(f"timed out after {timeout:.0f}s waiting for {what}")


@pytest.fixture(scope="session")
def ui_base_url(tmp_path_factory: pytest.TempPathFactory) -> Iterator[str]:
    if not ENABLED:
        pytest.skip("set ENIKK_UI=1 on Windows to run browser UI tests")
    if not HAS_PLAYWRIGHT:
        pytest.skip("Playwright is missing; install the dev extra")
    if not OCR_DET_MODEL.is_file() or OCR_DET_MODEL.stat().st_size < 1_000_000:
        pytest.skip("RapidOCR weights are missing; run `git lfs pull`")

    # A dedicated home keeps skills, sessions and config away from the real
    # user profile. Pointing weights_dir at the checkout avoids copying ~96 MB
    # into the temp home on every run.
    home = tmp_path_factory.mktemp("enikk-ui-home")
    (home / "config.yaml").write_text(
        "language: en\n"
        f"workspace:\n  weights_dir: {json.dumps(str(WEIGHTS_DIR))}\n",
        encoding="utf-8",
    )
    log_path = home.parent / "enikk-ui-service.log"
    with log_path.open("wb") as log:
        proc = subprocess.Popen(
            [sys.executable, "-m", "enikk", "--service-only", "--home-dir", str(home)],
            cwd=str(REPO_ROOT),
            stdout=log,
            stderr=subprocess.STDOUT,
        )
        try:
            runtime_path = home / "automation-runtime.json"
            try:
                _wait_for(runtime_path.is_file, timeout=180, what="automation-runtime.json")
            except AssertionError:
                output = log_path.read_text(encoding="utf-8", errors="replace")
                pytest.fail(f"Enikk did not start:\n{output[-4000:]}")
            port = json.loads(runtime_path.read_text(encoding="utf-8"))["port"]
            yield f"http://127.0.0.1:{port}"
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=10)


@pytest.fixture(scope="session")
def ui_browser(ui_base_url: str) -> Iterator[Browser]:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge", headless=True)
        try:
            yield browser
        finally:
            browser.close()


@pytest.fixture
def browser_page(ui_browser: Browser) -> Iterator[Page]:
    context = ui_browser.new_context(viewport={"width": 1280, "height": 800}, locale="en-US")
    page = context.new_page()
    errors: list[str] = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        yield page
    finally:
        context.close()
    assert not errors, f"uncaught page errors: {errors}"


@pytest.fixture
def ui_page(browser_page: Page, ui_base_url: str) -> Page:
    browser_page.goto(f"{ui_base_url}/static/index.html?lang=en")
    browser_page.wait_for_selector('[data-testid="mode-home"]')
    return browser_page
