"""Startup behavior of ``python -m enikk`` (see enikk/__main__.py)."""
from __future__ import annotations

import json
import os
import subprocess
import sys

import pytest

from enikk import __main__ as enikk_main

# `\q` is not a valid escape inside a YAML double-quoted scalar, so loading
# config.yaml fails before the automation server starts.
BAD_CONFIG = 'workspace:\n  weights_dir: "C:\\q"\n'


def _json_line(output: str) -> dict:
    for line in reversed(output.splitlines()):
        try:
            payload = json.loads(line)
        except ValueError:
            continue
        if isinstance(payload, dict) and "ok" in payload:
            return payload
    raise AssertionError(f"No JSON response in output:\n{output}")


def test_service_only_reports_config_errors_as_json(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.yaml").write_text(BAD_CONFIG, encoding="utf-8")

    result = subprocess.run(
        [sys.executable, "-m", "enikk", "--service-only", "--home-dir", str(home)],
        capture_output=True, text=True, timeout=60, check=False,
    )

    assert result.returncode == 1
    payload = _json_line(result.stdout)
    assert payload["ok"] is False
    assert payload["error"]["code"] == "STARTUP_FAILED"
    assert "Failed to load config" in payload["error"]["message"]
    assert not (home / "automation-runtime.json").exists()


@pytest.mark.parametrize("flag", ["--start-minimized", "--service-only"])
def test_frozen_desktop_relaunches_as_admin(monkeypatch, flag):
    exe = r"C:\Program Files\Enikk\enikk.exe"
    home = r"C:\Enikk Test Home"
    monkeypatch.setattr(sys, "executable", exe)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", [exe, "--home-dir", home, flag])
    monkeypatch.setattr(enikk_main.ctypes.windll.shell32, "IsUserAnAdmin", lambda: 0)
    calls = []
    monkeypatch.setattr(os, "startfile", lambda *args: calls.append(args))

    assert enikk_main.main() == 0
    assert calls == [(exe, "runas", f'--home-dir "{home}" {flag}')]


def test_frozen_cli_uses_stdout_without_elevation(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "argv", ["enikk.exe", "--home-dir", str(tmp_path), "windows", "list"])
    monkeypatch.setattr(enikk_main.ctypes.windll.shell32, "IsUserAnAdmin", lambda: pytest.fail("CLI requested elevation"))

    assert enikk_main.main() == 1
    assert json.loads(capsys.readouterr().out)["error"]["code"] == "ENIKK_UNAVAILABLE"
