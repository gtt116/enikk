"""Deterministic pywebview fixture that Enikk CLI drives during end-to-end tests."""
from __future__ import annotations

import argparse
import json
import os
import threading
from pathlib import Path

import webview

# Absolute percentage layout so tests can compute normalized coordinates
# without depending on OCR for the interactive controls.
HTML = """<!doctype html>
<html><head><meta charset="utf-8">
<style>
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #ffffff; color: #111111;
         margin: 0; position: relative; height: 100vh; overflow: hidden; }
  #status { position: absolute; left: 2%; top: 2%; font-size: 28px; }
  #count { position: absolute; left: 2%; top: 9%; font-size: 22px; }
  #go { position: absolute; left: 5%; top: 16%; width: 30%; height: 12%;
        font-size: 26px; background: #1d4ed8; color: #ffffff; border: 0; border-radius: 10px; }
  #note { position: absolute; left: 5%; top: 35%; width: 60%; height: 12%;
          font-size: 24px; padding: 0 8px; box-sizing: border-box; }
  #scroller { position: absolute; left: 5%; top: 60%; width: 40%; height: 32%;
              overflow: auto; font-size: 20px; background: #f3f4f6; }
  #pad { position: absolute; left: 55%; top: 60%; width: 40%; height: 32%;
         background: #e5e7eb; font-size: 22px; display: flex; align-items: center;
         justify-content: center; user-select: none; }
  #scroller p { margin: 6px 8px; }
</style></head>
<body>
  <div id="status">Idle</div>
  <div id="count">Clicks: 0</div>
  <button id="go">Start Task</button>
  <input id="note" autocomplete="off" />
  <div id="scroller"></div>
  <div id="pad">Drag Pad</div>
  <script>
    const state = { clicks: 0, typed: '', scrolls: 0, drag: 0, focused: false, keys: 0, wheelDoc: 0, lastClick: null, lastDown: null };
    const push = () => {
      if (window.pywebview && window.pywebview.api && window.pywebview.api.sync) {
        try { window.pywebview.api.sync(JSON.stringify(state)); } catch (e) { /* ignore */ }
      }
    };

    document.addEventListener('click', (event) => {
      state.lastClick = [Math.round(event.clientX), Math.round(event.clientY)];
      push();
    });
    document.addEventListener('mousedown', (event) => {
      state.lastDown = [Math.round(event.clientX), Math.round(event.clientY)];
      push();
    });

    const go = document.getElementById('go');
    go.addEventListener('click', () => {
      state.clicks += 1;
      document.getElementById('status').textContent = 'Running';
      document.getElementById('count').textContent = 'Clicks: ' + state.clicks;
      push();
      setTimeout(() => { document.getElementById('status').textContent = 'Complete'; }, 300);
    });

    const note = document.getElementById('note');
    note.addEventListener('input', () => { state.typed = note.value; push(); });
    note.addEventListener('focus', () => { state.focused = true; push(); });
    note.addEventListener('blur', () => { state.focused = false; push(); });
    document.addEventListener('keydown', () => { state.keys += 1; push(); });

    const scroller = document.getElementById('scroller');
    for (let i = 1; i <= 40; i++) {
      const p = document.createElement('p');
      p.textContent = 'Scroll line ' + i;
      scroller.appendChild(p);
    }
    document.addEventListener('wheel', (event) => {
      state.wheelDoc += 1;
      if (event.target === scroller || scroller.contains(event.target)) {
        state.scrolls += event.deltaY > 0 ? 1 : -1;
      }
      push();
    });

    const pad = document.getElementById('pad');
    let dragStart = null;
    pad.addEventListener('mousedown', (event) => { dragStart = [event.clientX, event.clientY]; });
    pad.addEventListener('mouseup', (event) => {
      if (dragStart) {
        state.drag = Math.round(event.clientX - dragStart[0]);
        dragStart = null;
        push();
      }
    });
  </script>
</body></html>
"""


class Api:
    """Bridge that records ground truth independently of what OCR sees."""

    def __init__(self, state_path: Path):
        self._path = state_path
        self._lock = threading.Lock()
        self._state: dict = {}

    def _write(self, **updates: object) -> None:
        with self._lock:
            self._state.update(updates)
            data = {"pid": os.getpid(), "ready": True, **self._state}
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            os.replace(temp, self._path)

    def sync(self, payload: str) -> None:
        self._write(**json.loads(payload))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-file", type=Path, required=True)
    parser.add_argument("--title", default="Enikk E2E Fixture")
    args = parser.parse_args()

    api = Api(args.state_file)
    api._write(pageReady=False, clicks=0, typed="", scrolls=0, drag=0,
               focused=False, keys=0, wheelDoc=0)
    window = webview.create_window(args.title, html=HTML, width=1000, height=700,
                                   x=120, y=120, on_top=True, js_api=api)
    # The JS bridge is injected some time after create_window, so signal page
    # readiness from Python instead of pushing it from the page.
    if window is not None:
        window.events.loaded += lambda: api._write(pageReady=True)
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
