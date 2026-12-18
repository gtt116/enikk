# Enikk MCP

**Status** — Proposed. Implementation baseline is the Service mode on `main` at `9bb7e27`.

## Architecture

Add `mcp` as a subcommand of `enikk.exe`. The local MCP host launches one stdio adapter for its connection and reuses it for successive tool calls. The adapter discovers the resident Enikk service and calls the same authenticated loopback HTTP API as the CLI. Enikk owns window activation, capture, OCR/YOLO, input, and the shared controller lock. The caller owns workflow decisions. [Enikk CLI specification](enikk-cli.md) · [MCP stdio transport](https://modelcontextprotocol.io/specification/2025-11-25/basic/transports#stdio)

```text
MCP host or script ── stdio ── enikk.exe mcp ──┐
CLI command ─────────────────────────────────────┴── loopback API ── resident Enikk
```

Start Enikk in the interactive Windows session before using desktop tools. The adapter follows the host connection lifetime. The Enikk service follows its own startup and shutdown lifecycle. The host can initialize and discover tools while Enikk is stopped. A call that needs the service reports `ENIKK_UNAVAILABLE` until Enikk publishes a valid runtime file. The adapter exits when its stdin closes. Its stdout carries MCP messages and its stderr carries diagnostics.

## Launch

Example for a host that uses an `mcpServers` configuration object. Set `command` to the absolute path on the Windows machine where the host starts subprocesses.

```json
{
  "mcpServers": {
    "enikk": {
      "command": "C:\\Program Files\\Enikk\\enikk.exe",
      "args": ["mcp"]
    }
  }
}
```

Source launch is `python -m enikk mcp` using the project environment. For a custom instance, pass `--home-dir <path>` before `mcp`, as with the CLI. The adapter takes its port and bearer token from `<home>/automation-runtime.json`. Host configuration needs only the executable and arguments.

## Tools

Register the server as `enikk`. Use names that match the existing operations in MCP-compatible form. Each tool has a typed input schema. `hwnd` comes from `windows_list`. Point coordinates are integers in the window client area's `[0, 1000]` range. Use the service's existing validation and defaults for input operations.

| Tool | Required arguments | Optional arguments | Enikk API |
| --- | --- | --- | --- |
| `windows_list` | | `title`, `exe` | `GET /api/windows` |
| `observe` | `hwnd` | `analyze=true`, `include_image=true` | `POST /api/observe/analyze` or `POST /api/observe/capture` |
| `click` | `hwnd`, `x`, `y` | `backend=pynput`, `clicks=1`, `duration_ms` | `POST /api/action/click` |
| `move` | `hwnd`, `x`, `y` | | `POST /api/action/move` |
| `scroll` | `hwnd`, `x`, `y`, `clicks` | `direction=vertical` | `POST /api/action/scroll` |
| `swipe` | `hwnd`, `x1`, `y1`, `x2`, `y2` | `speed=1.0` | `POST /api/action/swipe` |
| `press_key` | `hwnd`, `key` | `duration_ms=200` | `POST /api/action/press-key` |
| `hotkey` | `hwnd`, `keys` | | `POST /api/action/hotkey` |
| `type_text` | `hwnd`, `text` | | `POST /api/action/type-text` |

`observe` defaults to recognition with an image for interactive use. Set `analyze=false` for screenshot only or `include_image=false` for detections only. Both flags `false` give `INVALID_ARGUMENT`. The image and detections come from the same frame. `observe` can activate a window. Input tools can affect the target application, and `type_text` also replaces the clipboard. Describe these side effects in tool metadata and leave user approval to the MCP host.

### Results

- Set `structuredContent` to the existing Enikk response envelope and provide a JSON `TextContent` block for hosts that consume text. Keep fields such as `timestamp`, `geometry`, `parse_status`, and `ui_elements` for observation results.
- For image responses, move the daemon's base64 `jpeg` field into MCP `ImageContent` with MIME type `image/jpeg`. The JSON keeps the image dimensions. The adapter can use the daemon's base64 directly. Image delivery works through the MCP result with no temporary file required.
- Map Enikk errors to `isError: true` with `ok: false` and `error.code` and `error.message`. Use JSON-RPC errors for malformed protocol requests and unknown tool names. A successful input call confirms injection. Observe the application to verify the effect. [MCP tool results and errors](https://modelcontextprotocol.io/specification/2025-11-25/server/tools)

## Connection and failure handling

- Extract runtime discovery, session and version checks, HTTP headers, timeout calculation, and response decoding from the CLI into `enikk/automation_client.py`. Keep CLI argument parsing, JSON stdout, and `--image-out` in `cli.py`. Move the Pydantic request models out of `automation.py` into a module that can be imported without loading capture, input, or recognition code. Use them for MCP tool schemas and service validation. The MCP observation model translates its two flags to the existing API requests.
- Check the runtime-file ACL, PID and process start time, and Windows session on each call. Use the [CLI's protocol negotiation](enikk-cli.md#compatibility) even on a reused connection. Send the existing `Authorization` and `X-Enikk-*` headers to `127.0.0.1`. Exclude tokens, screenshots, and pasted text from adapter diagnostics.
- Keep one HTTP connection per MCP adapter and reuse it when the checked runtime identity is the same and the socket is reusable. Serialize calls on that connection and run blocking I/O outside the MCP event loop. Close the connection on transport failure or a runtime change. On a detected restart, handle-based calls report `ENIKK_UNAVAILABLE` with instructions to run `windows_list` again. A successful listing against the new instance clears that condition.
- Keep the existing daemon deadlines and input lock. Include local queue time in the adapter's timeout budget. A single tool call has the service's per-operation serialization. Separate calls in an observe–act–verify sequence can be interleaved with other clients. Use one desktop driver for a workflow that depends on uninterrupted screen state.
- Cancellation before dispatch drops the call. After dispatch, the daemon may already be injecting input and continues under its existing deadline and cleanup rules. The adapter releases the connection after the in-flight exchange finishes or times out. On a lost or malformed input response after dispatch, report `ACTION_UNCERTAIN` when the MCP connection can still deliver a result. If the host cancels the call or disconnects, it should treat an in-flight input as uncertain. Recovery starts with a fresh observation. Input is never replayed by the adapter. [MCP cancellation](https://modelcontextprotocol.io/specification/2025-11-25/basic/utilities/cancellation)

## Latency and scripts

Use one initialized MCP session for a script's action loop. The script can run fixed sequences and make state-dependent decisions using detections, without a model turn between calls. For tighter latency targets, benchmark a script using the same loopback API with a persistent connection. Use image-free observations when structured detections suffice, or screenshot-only observations when the caller does its own recognition. Agent-driven MCP calls still include model inference between dependent actions.

The initial MCP tool set exposes atomic operations. Scripts compose them into batches and stop on errors or unverified state transitions. A service-side batch is a separate design decision if measurements show that per-call transport dominates a real workload.

## Implementation and verification

1. Extract the shared client and request models on top of the mainline Service mode. Run the existing automation and CLI tests for JSON output, saved images, validation, version and session checks, and input failure semantics.
2. Add `enikk/mcp_server.py` for tool registration, request routing, and MCP result conversion. Use the official Python SDK for stdio and lifecycle negotiation. Lock the SDK release after resolving it against the existing dependencies on Python 3.11 and 3.12. Load the SDK only on the `mcp` command path. [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)
3. Include the SDK in the existing PyInstaller build and verify that the installer and ZIP can start `enikk.exe mcp` with piped stdio. Add a smoke test that launches the packaged binary with an MCP client, initializes it, lists tools, and exercises a call with the daemon unavailable. Document host setup and run an end-to-end tool call from a local MCP host.
4. Run an interactive fixture through list, observe, click, and verify. Cover same-frame image delivery, recognition-only results, invalid handles, locked desktop, daemon restart, and a response disconnect after an input is accepted. Verify that reconnecting results in one fresh observation and zero automatic action resends.
5. Measure cold MCP startup separately from warm requests. On the same Windows fixture and with the same payloads, compare one subprocess per CLI command, one reused MCP session, and direct loopback HTTP with a reused connection. Report p50 and p95 for window enumeration, capture-only, analysis-only, and capture-to-input. Record screenshot transfer and the first recognition call separately. Timestamp the first input event in the fixture so press duration and action response time can be measured separately. Use the results to quantify the startup savings and the remaining latency of each path.
