---
name: enikk-cli
description: Use the Enikk CLI to find a Windows window, read its screen, and send mouse and keyboard input from deterministic scripts.
---

# Enikk CLI

Run Enikk in the same unlocked interactive Windows session as the CLI.

Run `enikk-cli.exe <command>`. Use the full path to `enikk-cli.exe` beside `enikk.exe` if it
is outside your `PATH`. Put `--home-dir <path>` before the command for a custom data directory.

Each command prints one JSON object and exits 0 on success. Check `ok` before using `result`.
Diagnostics go to stderr. Use `--help` for command arguments.

- A successful response has the form `{"ok": true, "result": {}}`.
- An error has the form `{"ok": false, "error": {"code": "...", "message": "..."}}`.

## Commands

| Command | Arguments |
| --- | --- |
| `windows list` | `[--title <substring>] [--exe <name>]` |
| `observe` | `--hwnd <hwnd> [--image-out <path>] [--no-analyze]` |
| `action click` | `--hwnd --x --y [--clicks N] [--duration-ms MS] [--backend pynput\|interception]` |
| `action move` | `--hwnd --x --y` |
| `action scroll` | `--hwnd --x --y --clicks N [--direction vertical\|horizontal]` |
| `action swipe` | `--hwnd --x1 --y1 --x2 --y2 [--speed 0.1..10]` |
| `action press-key` | `--hwnd --key <name> [--duration-ms MS]` (default 200) |
| `action hotkey` | `--hwnd --key A --key B [...]` (at least two) |
| `action type-text` | `--hwnd --stdin` (UTF-8 text) |

`--title` matches a case-insensitive substring, `--exe` a case-insensitive exact name.
Coordinates are integers `0..1000` over the window client area. Click counts are positive
and default to 1. Scroll counts are nonzero integers from `-100` to `100`, positive for
up or right. Holds are `1..60000` ms.

## windows list

`result.windows[]` contains `hwnd`, `title`, `exe`, `pid`, `rect` (screen pixels
`[left, top, right, bottom]`). Confirm exactly one window and use its `hwnd` only while it
exists. Rediscover it after a restart or reconnect.

## observe

`observe` returns `hwnd`, `timestamp`, `width`, `height`, `geometry`, and `parse_status`.
`width` and `height` describe the original client area.

By default, `observe` runs OCR and any available icon detector, returns `ui_elements`, and
sets `parse_status` to `ocr_yolo` or `ocr_only`. Each element has a `bbox` `[x1,y1,x2,y2]`
and a `center` `[x,y]` in `0..1000` client-area coordinates, plus `text`, `label`, and
`confidence` when available. Verify that the screen and control are ready before acting on
a detection.

With `--image-out`, the CLI saves a JPEG of the same frame and returns its absolute
`image_path`, `image_width`, and `image_height`. Open `image_path` when inspecting the frame.
Use `--no-analyze --image-out <path>` to save a screenshot with recognition skipped.
In that mode `parse_status` is `skipped`.

## Workflow

1. `windows list` → confirmed `hwnd`.
2. `observe --hwnd <hwnd>` → identify the screen and one target. Check for an already-completed state before acting.
3. One `action ...` → observe again → check the expected transition.
4. Turn observed transitions into branches. Use bounded polling for known loading screens and stop on ambiguity, unexpected dialogs, or an unverified transition.

Input is serialized per command. Run a stateful sequence separately from other Enikk tasks
and verify whether the app accepted each input. `type-text` replaces the clipboard and needs
the target to accept paste. The `interception` backend requires its optional driver and DLL.

## Failures

On `ACTION_UNCERTAIN`, a lost response, or an interrupted input, stop and observe. A new
frame may be insufficient to verify a non-idempotent action. Never retry the input automatically.

Error codes include `INVALID_ARGUMENT`, `ENIKK_UNAVAILABLE`, `VERSION_MISMATCH`, `AUTH_FAILED`,
`SESSION_UNAVAILABLE`, `WINDOW_INVALID`, `CAPTURE_FAILED`, `ANALYSIS_FAILED`,
`IMAGE_WRITE_FAILED`, `ACTION_FAILED`, and `ACTION_UNCERTAIN`.

Spending actions need explicit authorization plus a game-specific verification rule.
Validate agent-written branches live before scheduling them. Report the last confirmed
state, last action, outcome certainty, and screenshot path when available.

Pass `--cli <path to enikk-cli.exe>` when running the [example workflow](scripts/mission.py).
