"""Local MCP tools backed by Enikk's resident automation service."""
from __future__ import annotations

import json
from contextlib import closing
from functools import partial
from time import monotonic

import anyio
from mcp import MCPError
from mcp.server import Server, ServerRequestContext
from mcp.server.stdio import stdio_server
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ContentBlock,
    ImageContent,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
    ToolAnnotations,
)
from pydantic import BaseModel, ValidationError

from .automation_client import AutomationClient
from .automation_runtime import AutomationError
from .automation_schema import (
    ClickRequest,
    HotkeyRequest,
    KeyRequest,
    ObservationRequest,
    PointRequest,
    ScrollRequest,
    SwipeRequest,
    TextRequest,
    WindowFilters,
)
from .version import __version__


class ObserveToolRequest(ObservationRequest):
    analyze: bool = True
    include_image: bool = True


_TOOLS: dict[str, tuple[type[BaseModel], str]] = {
    "windows_list": (
        WindowFilters,
        "List visible Windows windows. Filter by exact executable name or title substring, ignoring case.",
    ),
    "observe": (
        ObserveToolRequest,
        "Activate and capture a window. Set analyze=false for a screenshot only or include_image=false "
        "for detections only. Coordinates use integers from 0 to 1000 in the client area.",
    ),
    "click": (ClickRequest, "Click a client-area point. The interception backend requires its driver."),
    "move": (PointRequest, "Move the mouse to a client-area point."),
    "scroll": (ScrollRequest, "Scroll at a client-area point. Positive clicks scroll up or right."),
    "swipe": (SwipeRequest, "Drag with the left mouse button between two client-area points."),
    "press_key": (KeyRequest, "Press and release a Windows key in the target window."),
    "hotkey": (HotkeyRequest, "Press a sequence of keys together, then release them in reverse order."),
    "type_text": (TextRequest, "Replace the clipboard and paste text into the target window."),
}


def _tool_result(response: dict, *, include_image: bool = False) -> CallToolResult:
    image = None
    if response["ok"] and (include_image or "jpeg" in response["result"]):
        result = response["result"].copy()
        jpeg = result.pop("jpeg", None)
        if include_image and (not isinstance(jpeg, str) or not jpeg):
            response = AutomationError("CAPTURE_FAILED", "The capture response had no JPEG.").response()
        else:
            response = {**response, "result": result}
            if include_image:
                image = ImageContent(type="image", data=jpeg, mime_type="image/jpeg")
    content: list[ContentBlock] = [TextContent(type="text", text=json.dumps(response, ensure_ascii=False))]
    if image is not None:
        content.append(image)
    return CallToolResult(content=content, structured_content=response, is_error=not response["ok"])


def create_server(client: AutomationClient) -> Server:
    tools = [
        Tool(
            name=name, description=description, input_schema=model.model_json_schema(),
            annotations=ToolAnnotations(
                read_only_hint=name == "windows_list",
                destructive_hint=name not in ("windows_list", "observe", "move"),
                open_world_hint=name != "windows_list",
            ),
        )
        for name, (model, description) in _TOOLS.items()
    ]
    lock = anyio.Lock()

    async def list_tools(ctx: ServerRequestContext, params: PaginatedRequestParams | None) -> ListToolsResult:
        return ListToolsResult(tools=tools)

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        started = monotonic()
        name = params.name
        if name not in _TOOLS:
            raise MCPError(code=INVALID_PARAMS, message="Unknown Enikk tool.")
        model, _ = _TOOLS[name]
        try:
            values = model.model_validate(params.arguments or {}).model_dump()
        except ValidationError:
            return _tool_result(AutomationError("INVALID_ARGUMENT", "Invalid tool arguments.").response())

        include_image = False
        if name == "windows_list":
            group, command = "windows", "list"
        elif name == "observe":
            group = "observe"
            analyze = values.pop("analyze")
            include_image = values["include_image"]
            if not (analyze or include_image):
                return _tool_result(
                    AutomationError("INVALID_ARGUMENT", "Enable analysis or include an image.").response(),
                )
            command = "analyze" if analyze else "capture"
        else:
            group, command = "action", name.replace("_", "-")

        try:
            # Keep the socket exclusively owned until a dispatched exchange finishes.
            # Cancellation while waiting for the lock prevents dispatch.
            async with lock:
                response = await anyio.to_thread.run_sync(
                    partial(client.request, group, command, values, started=started,
                            before_send=anyio.from_thread.check_cancelled),
                )
        except AutomationError as exc:
            response = exc.response()
        return _tool_result(response, include_image=include_image)

    return Server(
        "enikk", version=__version__, on_list_tools=list_tools, on_call_tool=call_tool,
        instructions=(
            "List windows to discover handles, observe the intended window, act, and verify the result. "
            "Rediscover handles after reconnecting. Treat a cancelled or lost input response as uncertain. "
            "Observe the target and determine what happened before issuing another input."
        ),
    )


async def serve(home_dir: str | None = None) -> None:
    with closing(AutomationClient(home_dir)) as client:
        server = create_server(client)
        async with stdio_server() as (read_stream, write_stream):
            await server.run(read_stream, write_stream, server.create_initialization_options())
