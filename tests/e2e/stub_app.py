"""Deterministic pywebview fixture that Enikk CLI drives during end-to-end tests."""
from __future__ import annotations

import argparse
import json
import os
import threading
from pathlib import Path

import webview

HTML = """<!doctype html>
<html><head><meta charset="utf-8">
<style>
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #ffffff; color: #111111; margin: 24px; }
  h1 { font-size: 30px; margin: 0 0 18px; }
  button { font-size: 26px; padding: 16px 30px; background: #1d4ed8; color: #ffffff; border: 0; border-radius: 10px; }
  p { font-size: 24px; margin: 18px 0 0; }
</style></head>
<body>
  <h1>Enikk E2E</h1>
  <button id="go">Start Task</button>
  <p id="status">Idle</p>
  <p id="count">Clicks: 0</p>
  <script>
    let clicks = 0;
    const go = document.getElementById('go');
    go.addEventListener('click', () => {
      clicks += 1;
      document.getElementById('status').textContent = 'Running';
      document.getElementById('count').textContent = 'Clicks: ' + clicks;
      if (window.pywebview && window.pywebview.api) { window.pywebview.api.clicked(); }
      setTimeout(() => { document.getElementById('status').textContent = 'Complete'; }, 300);
    });
  </script>
</body></html>
"""


class Api:
    """Bridge that records ground truth independently of what OCR sees."""

    def __init__(self, state_path: Path):
        self._path = state_path
        self._lock = threading.Lock()
        self._clicks = 0

    def _write(self, **extra: object) -> None:
        payload = {"pid": os.getpid(), "ready": True, "clicks": self._clicks, **extra}
        temp = self._path.with_suffix(".tmp")
        temp.write_text(json.dumps(payload), encoding="utf-8")
        os.replace(temp, self._path)

    def clicked(self) -> None:
        with self._lock:
            self._clicks += 1
            self._write()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-file", type=Path, required=True)
    parser.add_argument("--title", default="Enikk E2E Fixture")
    args = parser.parse_args()

    api = Api(args.state_file)
    api._write()
    webview.create_window(args.title, html=HTML, width=520, height=380, on_top=True, js_api=api)
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
