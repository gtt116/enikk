"""Smoke tests for the source and packaged Enikk CLI entry points."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from mcp import Client, MCPError, StdioServerParameters
from mcp.types import INVALID_PARAMS, TextContent

from enikk.automation_runtime import publish


@pytest.fixture
def cli_command() -> list[str]:
    executable = os.getenv("ENIKK_CLI")
    if executable:
        return [str(Path(executable).resolve())]
    return [sys.executable, "-m", "enikk"]


def test_cli_help(cli_command):
    result = subprocess.run([*cli_command, "--help"], capture_output=True, check=True, timeout=15)
    assert json.loads(result.stdout)["ok"] is True


def test_hermes_transports(cli_command):
    """Hermes discovers transports dynamically, outside PyInstaller's import graph."""
    from agent.transports import get_transport, registered_api_modes

    modes = registered_api_modes()
    assert {"anthropic_messages", "bedrock_converse", "chat_completions", "codex_responses"} <= modes
    if os.getenv("ENIKK_CLI"):
        from PyInstaller.archive.readers import CArchiveReader

        archive = CArchiveReader(cli_command[0]).open_embedded_archive("PYZ.pyz")
        modules = {type(get_transport(mode)).__module__ for mode in modes}
        assert not modules.difference(archive.toc)


def test_cli_discovers_protected_runtime(cli_command, tmp_path):
    path = tmp_path / "automation-runtime.json"
    publish(path, 1, "a" * 64, "0.17.0+1.ge8f3b2e")
    runtime = json.loads(path.read_text())
    runtime["protocols"] = [999]
    path.write_text(json.dumps(runtime))
    result = subprocess.run([*cli_command, "--home-dir", str(tmp_path), "windows", "list"],
                            capture_output=True, check=False, timeout=15)
    assert result.returncode == 1
    error = json.loads(result.stdout)["error"]
    assert error["code"] == "VERSION_MISMATCH"
    assert "999" in error["message"] and "protocol" in error["message"]
    assert runtime["token"].encode() not in result.stdout + result.stderr


@pytest.mark.parametrize(("args", "code"), [
    (["action", "scroll", "--hwnd", "42", "--x", "0", "--y", "0", "--clicks", "0"], "INVALID_ARGUMENT"),
    (["action", "swipe", "--hwnd", "42", "--x1", "0", "--y1", "0", "--x2", "1", "--y2", "1",
      "--speed", "nan"], "INVALID_ARGUMENT"),
    (["action", "hotkey", "--hwnd", "42", "--key", "enter"], "INVALID_ARGUMENT"),
    (["observe", "--hwnd", "42", "--no-analyze"], "INVALID_ARGUMENT"),
    (["observe", "capture", "--hwnd", "42"], "INVALID_ARGUMENT"),
    (["observe", "analyze", "--hwnd", "42", "--no-analyze", "--image-out", "shot.jpg"], "INVALID_ARGUMENT"),
    (["windows", "list"], "ENIKK_UNAVAILABLE"),
])
def test_entry_returns_one_json_error(cli_command, args, code, tmp_path):
    result = subprocess.run([*cli_command, "--home-dir", str(tmp_path), *args],
                            capture_output=True, text=True, check=False, timeout=15)
    assert result.returncode != 0
    assert len(result.stdout.splitlines()) == 1
    assert json.loads(result.stdout)["error"]["code"] == code


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["legacy", "2026-07-28"])
async def test_stdio_tools_with_daemon_unavailable(cli_command, tmp_path, mode):
    command, *args = cli_command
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
