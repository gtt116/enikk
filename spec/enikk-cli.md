# Enikk CLI and Agent Skill

**Status:** Proposed.

## Two modes

Enikk supports two modes at the same time inside one resident process. The distinction is who owns the decisions, not a startup switch, a separate binary, or an exclusive state: the desktop agent and the automation API run side by side, sharing the same controller, input lock, capture path, and recognition models.

| | Agent mode | Service mode |
| --- | --- | --- |
| Who decides | Enikk's built-in Hermes agent | The calling agent (Codex, Claude Code, or any script or tool) |
| Enikk's role | Full agent: observe, decide, act, verify | Desktop capability provider: windows, capture, OCR/YOLO, input |
| Surface | In-process tool calls | Resident daemon with a loopback HTTP API and the `enikk` CLI |
| Workflow owner | Enikk | The caller; Enikk never starts, retries, or schedules work on its own |
| Lifetime | Follows one task | Resident and shared across successive clients |
| Failure handling | The model picks a recovery | Structured error codes returned to the caller |

Neither mode depends on the other: Agent mode does not use the HTTP API, and Service mode does not use the built-in agent. This document specifies Service mode.

## Scope

The running Enikk application exposes window discovery, capture, OCR/YOLO, and mouse and keyboard input through a language-independent CLI. A Skill teaches agents to inspect an application and write scripts that own game-specific checks and branching. Scripts can run without an LLM. Automatic recording, workflow generation, semantic locators, and MCP are outside the first release.

## Runtime and connection

The existing Enikk main process hosts the automation service and shares its controller and recognition models with desktop-agent tools. The CLI connects to the running process. It fails if Enikk is unavailable and does not start another instance. Enikk and scheduled scripts run as the same user in the interactive Windows session. A locked, disconnected, non-interactive, or unavailable input desktop fails. After reconnecting, scripts rediscover the window.

For automated validation, `enikk --service-only` starts only this service: no window, tray, built-in agent sessions, IM bridge, cron runner, or telemetry. It still initialises the recognition weights, the shared `AppController`, and the runtime file, and it refuses to start when the same home already published a live runtime file. It deliberately skips the desktop single-instance mutex, so a test service with its own home can run beside the desktop app; only one process should drive a desktop at a time. The service listens on `127.0.0.1` using an OS-assigned port. At startup, Enikk generates a bearer token and atomically writes it with the port and main-process PID to one runtime configuration file under its per-user data directory. The CLI reads this file to connect and authenticate. Enikk removes its file on shutdown and replaces it on restart. A client fails if the file is missing, stale, or the service is unreachable. Enikk's existing single-instance mechanism prevents competing main processes.

Automation endpoints require the bearer token. A Windows ACL limits runtime-file access to the current user and necessary system principals. Enikk and CLI fail if they cannot establish or verify that protection. The token is not logged or placed in command arguments. Validate the ACL under supported installation and scheduled-task configurations before release.

## Compatibility

Use best-effort compatibility. Different release numbers, development builds, or git hashes are expected. Keep existing operations and defaults working across upgrades. Add optional fields when possible. A change that alters the meaning of an input needs a separate protocol revision or an explicit unsupported-operation error.

The service publishes its actual build in `version` and a list of supported positive integer revisions in `protocols`. On every call, the client selects the highest shared revision and sends it in `X-Enikk-Protocol`. Unrecognized entries do not invalidate a shared revision. This negotiation uses the existing runtime file and adds no HTTP round trip.

- The original automation API is protocol 1. When a legacy runtime omits `protocols`, the client uses protocol 1 and echoes the published build in `X-Enikk-Version` as required by older services. For a service that advertises protocols, this header carries the client build.
- The service accepts legacy requests carrying only `X-Enikk-Version` as protocol 1. An explicit protocol takes precedence. Authentication, process and session checks still apply.
- An explicitly incompatible protocol fails with `VERSION_MISMATCH` before input. If the service rejects a route or HTTP method, identify the unsupported command and suggest an update. Preserve other service errors. Never replay an input request to probe compatibility.
- Some older CLI binaries check the build locally before connecting. Upgrade the CLI once in that case. The running service can stay online.

## CLI

Commands extend the existing `enikk` entry point. Without a subcommand it retains desktop launch behavior. Every command writes one JSON object to stdout, including on error. Diagnostics go to stderr. Exit code 0 means success. Responses contain `ok` and either `result` or `error.code` and `error.message`.

| Command | Required arguments | Optional arguments | Result |
| --- | --- | --- | --- |
| `windows list` | | `--title`, `--exe` | Visible windows with `hwnd`, title, executable, PID, and rectangle. |
| `observe` | `--hwnd` | `--image-out`, `--no-analyze` | Returns OCR and available YOLO detections by default. |
| `action click` | `--hwnd --x --y` | `--backend --clicks --duration-ms` | Clicks the left button. |
| `action move` | `--hwnd --x --y` | | Moves the pointer. |
| `action scroll` | `--hwnd --x --y --clicks` | `--direction` | Scrolls at the position. |
| `action swipe` | `--hwnd --x1 --y1 --x2 --y2` | `--speed` | Drags between two points with the left button held. |
| `action press-key` | `--hwnd --key` | `--duration-ms` | Presses and releases a key. |
| `action hotkey` | `--hwnd`, repeated `--key` | | Presses a key combination. |
| `action type-text` | `--hwnd --stdin` | | Pastes UTF-8 stdin into the focused field. |

Older scripts can still use `observe analyze` for the default observation and `observe capture --image-out <path>` for capture without recognition. Both aliases require `--hwnd`, just like `observe`.

Title filters are case-insensitive substrings and executable filters are case-insensitive exact names. Empty filters match all and combined filters both apply. Each capture or input checks that `hwnd` is a valid window. A handle can be reused after a window closes, so scripts rediscover the window after a game restart or interruption.

Coordinates and detection boxes use integers in the window client area's `[0, 1000]` range. Click count defaults to 1 and must be positive. Click `--backend` selects `pynput` (default) or `interception`, reusing the controller's existing behavior. Interception requires its driver and DLL; if unavailable, the command fails without switching backends. Click and key holds are 1–60,000 ms, with a key default of 200 ms. When Interception is selected without a click duration, the hold defaults to 50 ms. Scroll count is a nonzero integer from -100 to 100, positive for up or right. Direction defaults to `vertical` and may be `horizontal`. Swipe speed is finite, from 0.1 to 10, and defaults to 1. Hotkeys require at least two pyautogui key names, pressed in order and released in reverse. Text input uses the clipboard and Ctrl+V, changes the clipboard, and depends on the target accepting paste. Text is excluded from logs. Handled failures and cancellations release pressed keys and buttons.

Before capture or input, the service activates the window and checks its validity, foreground status, geometry, and input desktop. Capture fails if foreground or geometry changes during capture. Scripts check the content because overlays, animation, and manual interaction can change the screen.

The existing input lock serializes individual input operations across CLI and desktop-agent clients. It does not isolate a multi-step workflow. Scripts that require a stable sequence must not run concurrently with another Enikk task. A task can operate multiple windows by passing the appropriate `hwnd` to each command.

## Observations and recovery

`observe` returns the window handle, timestamp, original client-area dimensions, and geometry. By default, it returns `ui_elements` with normalized boxes, centers, available text or labels, and available confidence. Its `parse_status` is `ocr_yolo` or `ocr_only`. `--no-analyze` skips recognition, sets `parse_status` to `skipped`, and requires `--image-out`. Verify the screen state and control readiness before acting on detections.

With `--image-out`, the CLI writes a JPEG of the same captured frame to a temporary file and atomically replaces the destination. The response includes the absolute path and JPEG dimensions. A write failure returns `IMAGE_WRITE_FAILED`. Analysis without an image still returns detections. Recognition uses `workspace.weights_dir` and `workspace.screenshot_max_dim`.

A successful input response confirms injection, not that the application accepted it. On a timeout, lost response, or partial input failure, the outcome is unknown. The CLI and script must not automatically repeat the input. The script stops, observes the current state, and decides how to recover. A new screenshot may not prove whether a non-idempotent action happened.

Stable error codes are `INVALID_ARGUMENT`, `ENIKK_UNAVAILABLE`, `VERSION_MISMATCH`, `AUTH_FAILED`, `SESSION_UNAVAILABLE`, `WINDOW_INVALID`, `CAPTURE_FAILED`, `ANALYSIS_FAILED`, `IMAGE_WRITE_FAILED`, `ACTION_FAILED`, and `ACTION_UNCERTAIN`.

## Skill workflow and verification

The Skill guides agents to discover the window, identify the screen and a unique target, act, and verify the resulting state. Scripts use bounded polling for loading and handle expected alternatives such as already-completed tasks. On ambiguity or an unexpected dialog, they stop and report the last confirmed state, last action, outcome certainty, and screenshot path when available. Currency-consuming actions require explicit authorization and a game-specific verification rule. Agent-generated repairs require live validation before unattended use.

Automated tests cover runtime-file discovery, authentication and file ACLs, unavailable sessions, invalid windows, input validation and cleanup, uncertain outcomes, JSON and same-frame images, OCR-only operation, and workflow branches for loading, completed tasks, ambiguity, unexpected dialogs, and interruption after input. A live game workflow verifies an actionable path without LLM calls and exercises the supported Windows input backends. Document unverified game states, capture modes, and recognition limits.

## Windows package and validation

In a source checkout use `python -m enikk` or the installed Python entry point `enikk`. The Windows ZIP and installer use `enikk.exe` for both the desktop and CLI. The release also ships `enikk-skill.zip` with the agent-facing skill from `skill/enikk/`; unzip it into `%USERPROFILE%\.agents\skills\` so it contains an `enikk/` folder. The skill is not bundled with the desktop agent, so Agent mode does not see or call the CLI. Use its full path from Task Scheduler, select the same Windows account and run only while that user is signed in. The desktop must be unlocked.

Capture samples the visible desktop at the foreground window's client rectangle. Overlays, protected content, and some fullscreen rendering modes can affect the result. Recognition depends on the configured OCR and YOLO weights. Check the actual frame and expected post-action state when validating a game script.

Local interactive validation uses a dedicated Windows test window. `tests/e2e/` ships that window as a pywebview fixture with a status label and a click counter: the test starts `enikk --service-only` with a disposable home directory, drives the CLI against the fixture, then asserts both the OCR-visible state and the fixture's own counter, so the input path and the capture path are verified independently. It exercises window discovery, OCR and YOLO with real models, and a completion transition using both mouse backends. Live game states and scheduled-task behavior remain release validation items.

## HTTP API

The existing FastAPI server registers a desktop `APIRouter` with the `/api` prefix. `GET /api/windows` accepts `title` and `exe` query parameters. The CLI sends `observe` to `POST /api/observe/analyze` by default and `POST /api/observe/capture` with `--no-analyze`. Actions use `POST /api/action/<command>`, where the action names match the CLI commands. Request bodies contain JSON fields matching the command arguments, such as `hwnd`, `x`, `y`, and `duration_ms`. Hotkeys take a `keys` array and text input takes `text`. Observation requests use `include_image` to request a base64 JPEG, enabled by default for capture. CLI image destinations stay local to the client.

Every desktop endpoint requires `Authorization: Bearer <token>`, `X-Enikk-Pid`, `X-Enikk-Session`, and the [protocol headers](#compatibility). PID identifies the running Enikk process. Session is the caller's Windows session ID. Optional `X-Enikk-Timeout` gives a positive, finite request budget in seconds, defaulting to 120. The service computes the deadline on receipt and checks it again after acquiring the input lock. The CLI sets a budget that includes the expected input duration.

HTTP responses use the CLI's JSON success and error envelopes. Invalid credentials return HTTP 401. Invalid parameters and handled operation failures return HTTP 400 with the stable error code. Request models and endpoint paths appear in the application's OpenAPI schema. Validation responses exclude submitted text.

Desktop endpoints use synchronous FastAPI handlers, which run in the framework's worker threads. Closing the HTTP connection does not cancel an accepted operation. The operation continues until completion, its deadline, a target/session failure, or Enikk shutdown. Held inputs are released on handled failures. A client that loses the response treats the result as uncertain and observes before deciding how to recover.
