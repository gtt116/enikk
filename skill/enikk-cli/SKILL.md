---
name: enikk-cli
description: Use the Enikk CLI to find a Windows window, read its screen, and send mouse and keyboard input from deterministic scripts.
---

# Enikk CLI

Requirements: Enikk is running in the same unlocked interactive Windows session.

Invoke `enikk <command>` (pip install), `python -m enikk <command>` (source checkout), or
`enikk-cli.exe <command>` (desktop build). Put `--home-dir <path>` before the command for a
custom data directory.

Every command prints one JSON object and exits 0 on success:

```json
{"ok": true, "result": {...}}
{"ok": false, "error": {"code": "...", "message": "..."}}
```

Check `ok` before using `result`. Diagnostics go to stderr.

## Commands

| Command | Arguments |
| --- | --- |
| `windows list` | `[--title <substring>] [--exe <name>]` |
| `observe` | `--hwnd <hwnd>` |
| `action click` | `--hwnd --x --y [--clicks N] [--duration-ms MS] [--backend pynput\|interception]` |
| `action move` | `--hwnd --x --y` |
| `action scroll` | `--hwnd --x --y --clicks <±1..100> [--direction vertical\|horizontal]` |
| `action swipe` | `--hwnd --x1 --y1 --x2 --y2 [--speed 0.1..10]` |
| `action press-key` | `--hwnd --key <name> [--duration-ms MS]` (default 200) |
| `action hotkey` | `--hwnd --key A --key B [...]` (at least two) |
| `action type-text` | `--hwnd --stdin` (UTF-8 text) |

`--title` matches a case-insensitive substring, `--exe` a case-insensitive exact name.
Coordinates are integers `0..1000` over the window client area; clicks default to 1; holds
are `1..60000` ms.

## windows list

`result.windows[]` contains `hwnd`, `title`, `exe`, `pid`, `rect` (screen pixels
`[left, top, right, bottom]`). Confirm exactly one window and use its `hwnd` only while it
exists; rediscover after a restart.

## observe

Returns `hwnd`, `timestamp`, `width`, `height`, `geometry`, `parse_status`, `ui_elements`,
and the same frame as base64 `jpeg` with `image_width` and `image_height`.

Each `ui_elements[]` entry has `bbox` `[x1,y1,x2,y2]` and `center` `[x,y]` in `0..1000`
client-area coordinates, plus `text`, `label`, and `confidence` when available.
`parse_status` is `ocr_yolo` or `ocr_only`.

A detection is a candidate: it does not prove the control is clickable or the screen is
ready. Decode `result.jpeg` yourself only when you need a file.

## Workflow

1. `windows list` → confirmed `hwnd`.
2. `observe` → identify the screen and one target.
3. One `action ...` → `observe` → check the expected transition.
4. Turn observed transitions into branches; poll with a bound for known loading screens.

Input is serialized per command, so do not run a stateful sequence alongside another Enikk
task. A successful action confirms that input was sent, not that the app accepted it.
`type-text` goes through the clipboard and needs the target to accept paste; the
`interception` backend needs its optional driver and DLL and fails rather than falling back.

## Failures

On `ACTION_UNCERTAIN`, a lost response, or an interrupted input, stop and observe. Never
retry automatically: a new frame may not reveal whether a non-idempotent action happened.

Codes: `INVALID_ARGUMENT`, `ENIKK_UNAVAILABLE`, `VERSION_MISMATCH`, `AUTH_FAILED`,
`SESSION_UNAVAILABLE`, `WINDOW_INVALID`, `CAPTURE_FAILED`, `ANALYSIS_FAILED`,
`ACTION_FAILED`, `ACTION_UNCERTAIN`.

Spending actions need explicit authorization plus a game-specific verification rule.
Validate agent-written branches live before scheduling them. Report the last confirmed
state, last action, outcome certainty, and screenshot path.

[Example workflow](scripts/mission.py)
