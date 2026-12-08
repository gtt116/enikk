"""MCP tools, structured results, and Windows stdio startup."""
from __future__ import annotations

import json
import os
from pathlib import Path
import sys
from unittest.mock import Mock

from mcp import Client, MCPError, StdioServerParameters
from mcp.types import INVALID_PARAMS, ImageContent, TextContent
import pytest

from enikk.automation_client import AutomationClient
from enikk.mcp_server import create_server


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
async def test_stdio_tools_with_daemon_unavailable(tmp_path, mode):
    packaged = os.getenv("ENIKK_MCP_EXE")
    command = str(Path(packaged).resolve()) if packaged else sys.executable
    args = [] if packaged else ["-m", "enikk"]
    process = StdioServerParameters(command=command, args=[*args, "--home-dir", str(tmp_path), "mcp"])
    async with Client(process, mode=mode, read_timeout_seconds=15) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        assert tools.keys() == {
            "windows_list", "observe", "click", "move", "scroll", "swipe", "press_key", "hotkey", "type_text",
        }
        assert tools["click"].input_schema["properties"]["x"]["maximum"] == 1000
        assert tools["observe"].input_schema["properties"]["include_image"]["default"] is True
        assert tools["windows_list"].annotations and tools["windows_list"].annotations.read_only_hint
        assert tools["observe"].annotations and not tools["observe"].annotations.read_only_hint

        result = await client.call_tool("windows_list")
        assert result.is_error
        assert result.structured_content is not None
        assert result.structured_content["error"]["code"] == "ENIKK_UNAVAILABLE"
        assert isinstance(result.content[0], TextContent)
        assert json.loads(result.content[0].text) == result.structured_content

        with pytest.raises(MCPError) as error:
            await client.call_tool("missing")
        assert error.value.code == INVALID_PARAMS


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("flags", "command", "has_image"),
    [({}, "analyze", True), ({"analyze": False}, "capture", True), ({"include_image": False}, "analyze", False)],
)
async def test_observe_maps_mode_and_delivers_image_separately(tmp_path, monkeypatch, flags, command, has_image):
    result = {"hwnd": 42, "width": 20, "parse_status": "skipped" if command == "capture" else "ocr_only"}
    if has_image:
        result.update(jpeg="/9j/2Q==", image_width=20, image_height=10)
    if command == "analyze":
        result["ui_elements"] = [{"text": "Ready"}]
    backend = AutomationClient(str(tmp_path))
    request = Mock(return_value={"ok": True, "result": result})
    monkeypatch.setattr(backend, "request", request)

    async with Client(create_server(backend)) as client:
        response = await client.call_tool("observe", {"hwnd": 42, **flags})
    assert request.call_args.args == ("observe", command, {"hwnd": 42, "include_image": has_image})
    assert not response.is_error and response.structured_content is not None
    expected = {key: value for key, value in result.items() if key != "jpeg"}
    assert response.structured_content == {"ok": True, "result": expected}
    text, *images = response.content
    assert isinstance(text, TextContent) and json.loads(text.text) == response.structured_content
    if has_image:
        assert len(images) == 1 and isinstance(images[0], ImageContent)
        assert images[0].data == result["jpeg"] and images[0].mime_type == "image/jpeg"
    else:
        assert images == []


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "arguments"), [
    ("observe", {"hwnd": 42, "analyze": False, "include_image": False}),
    ("click", {"hwnd": 42, "x": -1, "y": 0}),
    ("type_text", {"hwnd": 42, "text": "bad\x00value"}),
])
async def test_tool_validation_stops_before_dispatch(tmp_path, monkeypatch, name, arguments):
    backend = AutomationClient(str(tmp_path))
    request = Mock()
    monkeypatch.setattr(backend, "request", request)
    async with Client(create_server(backend)) as client:
        result = await client.call_tool(name, arguments)
    assert result.is_error and result.structured_content is not None
    assert result.structured_content["error"]["code"] == "INVALID_ARGUMENT"
    request.assert_not_called()


@pytest.mark.asyncio
async def test_action_maps_service_error(tmp_path, monkeypatch):
    backend = AutomationClient(str(tmp_path))
    failure = {"ok": False, "error": {"code": "ACTION_UNCERTAIN", "message": "Input response was lost."}}
    request = Mock(return_value=failure)
    monkeypatch.setattr(backend, "request", request)
    async with Client(create_server(backend)) as client:
        result = await client.call_tool("press_key", {"hwnd": 42, "key": "enter"})
    request.assert_called_once()
    assert request.call_args.args == ("action", "press-key", {"hwnd": 42, "key": "enter", "duration_ms": 200})
    assert result.is_error and result.structured_content == failure
