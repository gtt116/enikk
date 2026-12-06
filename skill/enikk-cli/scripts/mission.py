"""Example OCR workflow for a game screen with an explicit completion state."""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
from pathlib import Path
from time import sleep


def mission(call, hwnd: int, image: Path, *, attempts: int = 8, pause: float = 0.5) -> dict:
    state = "unknown"
    action = None
    certainty = "no_input"
    screenshot = None

    def report(ok: bool, reason: str) -> dict:
        return {"ok": ok, "reason": reason, "last_confirmed_state": state,
                "last_action": action, "outcome_certainty": certainty, "screenshot_path": screenshot}

    def observe():
        nonlocal screenshot
        response = call("observe", "--hwnd", str(hwnd))
        if not response["ok"]:
            return None
        result = response["result"]
        try:
            image.write_bytes(base64.b64decode(result["jpeg"]))
            screenshot = str(image)
        except (KeyError, ValueError, OSError):
            screenshot = None
        return result["ui_elements"]

    for _ in range(attempts):
        elements = observe()
        if elements is None:
            return report(False, "observation_failed")
        texts = [(element.get("text") or "").strip().casefold() for element in elements]
        if "unexpected dialog" in texts:
            return report(False, "unexpected_dialog")
        if "mission complete" in texts:
            state = "completed"
            certainty = "verified" if action else certainty
            return report(True, "complete")
        if "loading screen" in texts or (action and "mission ready" in texts):
            if not action:
                state = "loading"
            sleep(pause)
            continue
        if action:
            return report(False, "unverified_transition")
        candidates = [element for text, element in zip(texts, elements) if text == "finish mission"]
        if "mission ready" not in texts or len(candidates) != 1:
            return report(False, "ambiguous_screen_or_target")

        state = "ready"
        x, y = candidates[0]["center"]
        action = {"command": "click", "center": [x, y]}
        certainty = "unknown"
        response = call("action", "click", "--hwnd", str(hwnd), "--x", str(x), "--y", str(y))
        if not response["ok"]:
            if response["error"]["code"] == "ACTION_UNCERTAIN":
                observe()
            return report(False, response["error"]["code"])
        certainty = "injected"
    return report(False, "observation_budget_exhausted")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", default="enikk", help="Path to enikk or enikk-cli.exe")
    parser.add_argument("--home-dir")
    parser.add_argument("--exe", required=True)
    parser.add_argument("--title", required=True)
    parser.add_argument("--image-out", type=Path, required=True)
    args = parser.parse_args()
    command = [args.cli]
    if args.home_dir:
        command.extend(["--home-dir", args.home_dir])

    def call(*argv):
        try:
            completed = subprocess.run([*command, *argv], capture_output=True, check=False, timeout=150)
            response = json.loads(completed.stdout)
            if (completed.returncode == 0) != response["ok"]:
                raise ValueError("Unexpected exit status")
            return response
        except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError):
            code = "ACTION_UNCERTAIN" if argv[0] == "action" else "ENIKK_UNAVAILABLE"
            return {"ok": False, "error": {"code": code}}

    listing = call("windows", "list", "--exe", args.exe, "--title", args.title)
    windows = listing["result"]["windows"] if listing["ok"] else []
    if len(windows) == 1:
        result = mission(call, windows[0]["hwnd"], args.image_out)
    else:
        reason = "ambiguous_window" if listing["ok"] else listing["error"]["code"]
        result = {"ok": False, "reason": reason, "last_confirmed_state": "unknown",
                  "last_action": None, "outcome_certainty": "no_input", "screenshot_path": None}
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
