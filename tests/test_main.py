"""Startup behavior of ``python -m enikk`` (see enikk/__main__.py)."""
from __future__ import annotations

import json
import subprocess
import sys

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