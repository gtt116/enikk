---
name: enikk-cli
description: Inspect a Windows app or game with Enikk CLI and write deterministic scripts that discover the window, verify screen state, and perform desktop input without an LLM at runtime.
---

# Automate an app with Enikk CLI

This skill covers Enikk's Service mode: Enikk runs as a resident desktop service and the commands below call it. Enikk never decides, retries, or schedules anything on its own; the workflow belongs to the calling agent or script.

Start Enikk in the unlocked interactive Windows session where the script will run. Use `enikk` in a Python installation, `python -m enikk` in a source checkout, or the full path to `enikk-cli.exe` beside the Windows desktop launcher. For a custom Enikk data directory, place `--home-dir <path>` before the command. Every invocation returns one JSON object. Check the exit code and `ok` before using `result`. Use subcommand `--help` for argument details.

1. Discover the target with `windows list --exe Game.exe --title "Game title"`. Executable names match exactly, titles match substrings, and both are case-insensitive. Require one confirmed window and keep its handle only while the app remains open. Rediscover after a restart, reconnect, or interruption.
2. Inspect with `observe --hwnd <hwnd>`. One command returns both the parsed state (`ui_elements` OCR and available YOLO detections) and the same captured frame as an inline base64 `jpeg` with `image_width` and `image_height`. Use the detections and the image to identify the screen and one eligible target; decode `result.jpeg` yourself only if a file is needed. Boxes and centers use integer client-area coordinates from 0 to 1000. An OCR match alone gives no assurance that the control is ready.
3. Perform one confirmed action, for example `action click --hwnd <hwnd> --x <x> --y <y>`. Observe again and verify the expected transition. If the game supports a completed state, check for it before issuing input. Currency-consuming actions require explicit authorization and a game-specific rule that verifies the result.
4. Turn the observed state transitions into script branches. Use bounded polling for known loading screens and transient capture failures. Stop on ambiguity, unexpected dialogs, or an unverified transition. Report the last confirmed state, last attempted action, outcome certainty, and screenshot path if available.

Input is serialized per command. Run a workflow that depends on uninterrupted state separately from other Enikk tasks. `type-text --hwnd <hwnd> --stdin` takes UTF-8 and replaces the clipboard. Interception clicks require the optional driver and DLL.

On `ACTION_UNCERTAIN`, a lost input response, or interruption during input, stop the sequence and inspect the current state. Never retry the input automatically. A new frame may be insufficient to determine whether a purchase, submission, or other non-idempotent action occurred. Validate each intended branch and any agent-generated repair live before scheduling it. Schedule in the same signed-in interactive session and document any game states, capture modes, or recognition limits that still need verification.

[Example mission script](scripts/mission.py) shows this control flow for a fixture with the OCR labels `Loading Screen`, `Mission Ready`, `Finish Mission`, and `Mission Complete`. Replace the fixture's labels and verification rules with the live game's confirmed states before using it.
