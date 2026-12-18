"""Unit tests for enikk.im_bridge module."""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from enikk.events import (
    EVT_DELTA,
    EVT_ERROR,
    EVT_SESSION,
    EVT_TOOL_CALL,
    EVT_TOOL_RESULT,
)
from enikk.im_bridge import IMBridge
from enikk.controller import extract_image_path


def test_bundled_hermes_adapters_load_without_connecting():
    from gateway.config import Platform, PlatformConfig
    from gateway.platforms.qqbot.adapter import check_qq_requirements
    from plugins.platforms.dingtalk.adapter import dingtalk_deps_present

    assert check_qq_requirements()
    assert dingtalk_deps_present()
    for platform in (Platform.QQBOT, Platform.DINGTALK):
        adapter = IMBridge._create_adapter(platform, PlatformConfig(enabled=True))
        assert adapter.platform == platform


# ── Helpers ─────────────────────────────────────────────────────────────

def _make_config(im_enabled=True, platform="dingtalk"):
    """Create a minimal mock Config with IM settings."""
    cfg = Mock()
    cfg.im = Mock()
    if im_enabled:
        ps = Mock()
        ps.enabled = True
        ps.token = "test-token"
        ps.extra = {}
        cfg.im.active_platform = (platform, ps)
    else:
        cfg.im.active_platform = None
    return cfg


def _make_eternity():
    """Create a minimal mock Eternity."""
    eternity = Mock()
    eternity.create_session = Mock(return_value="session-123")
    eternity.steer_session = Mock(return_value=True)
    eternity.stop_session = Mock(return_value=True)
    eternity.is_running = Mock(return_value=True)
    return eternity


def _make_event(text="", source_chat_id="chat-1", chat_type="dm"):
    """Create a mock message event."""
    source = SimpleNamespace(chat_id=source_chat_id, chat_type=chat_type)
    return SimpleNamespace(text=text, source=source)


@pytest.fixture(autouse=True)
def _mock_state_file(tmp_path):
    """Redirect _STATE_FILE to a temp path for every test."""
    state_file = tmp_path / "im_state.json"
    with patch("enikk.im_bridge._STATE_FILE", state_file):
        yield


# ── Tests: extract_image_path ──────────────────────────────────────────

class TestExtractImagePath:
    """Test extract_image_path() pure function."""

    def test_dict_with_image_path(self):
        result = {"image_path": "/tmp/test.png"}
        assert extract_image_path(result) == "/tmp/test.png"

    def test_dict_with_som_image_path(self):
        result = {"SoM_image_path": "/tmp/som.png"}
        assert extract_image_path(result) == "/tmp/som.png"

    def test_dict_som_takes_precedence(self):
        result = {"SoM_image_path": "/tmp/som.png", "image_path": "/tmp/normal.png"}
        assert extract_image_path(result) == "/tmp/som.png"

    def test_dict_without_image_keys(self):
        result = {"other_key": "value"}
        assert extract_image_path(result) is None

    def test_json_string_with_image_path(self):
        result = json.dumps({"image_path": "/tmp/test.png"})
        assert extract_image_path(result) == "/tmp/test.png"

    def test_json_string_with_som_image_path(self):
        result = json.dumps({"SoM_image_path": "/tmp/som.png"})
        assert extract_image_path(result) == "/tmp/som.png"

    def test_invalid_json_string(self):
        result = "not valid json"
        assert extract_image_path(result) is None

    def test_none_input(self):
        assert extract_image_path(None) is None

    def test_empty_dict(self):
        assert extract_image_path({}) is None

    def test_empty_string(self):
        assert extract_image_path("") is None

    def test_non_dict_non_string(self):
        assert extract_image_path(123) is None
        assert extract_image_path([]) is None


# ── Tests: _get_chat_id ─────────────────────────────────────────────────

class TestGetChatId:
    """Test _get_chat_id() DM-only filtering."""

    def test_dm_message_returns_chat_id(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        event = _make_event(text="hello", source_chat_id="chat-1", chat_type="dm")
        assert bridge._get_chat_id(event) == "chat-1"

    def test_group_message_returns_none(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        event = _make_event(text="hello", source_chat_id="chat-1", chat_type="group")
        assert bridge._get_chat_id(event) is None

    def test_event_without_source(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        event = SimpleNamespace(text="hello")
        assert bridge._get_chat_id(event) is None

    def test_event_with_none_source(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        event = SimpleNamespace(text="hello", source=None)
        assert bridge._get_chat_id(event) is None


# ── Tests: _handle_command ──────────────────────────────────────────────

class TestHandleCommand:
    """Test _handle_command() slash commands."""

    @pytest.fixture
    def bridge(self):
        cfg = _make_config()
        eternity = _make_eternity()
        bridge = IMBridge(cfg, eternity)
        bridge._adapter = AsyncMock()
        bridge._adapter.send = AsyncMock()
        return bridge

    @pytest.mark.asyncio
    async def test_help_command(self, bridge):
        result = await bridge._handle_command("/help", "chat-1")
        assert "/new" in result
        assert "/stop" in result
        assert "/tools" in result
        assert "/images" in result
        assert "/progress" in result

    @pytest.mark.asyncio
    async def test_unknown_command(self, bridge):
        result = await bridge._handle_command("/unknown", "chat-1")
        assert "未知命令" in result
        assert "/unknown" in result

    @pytest.mark.asyncio
    async def test_new_command_creates_session(self, bridge):
        result = await bridge._handle_command("/new test task", "chat-1")
        assert result is None
        bridge.eternity.create_session.assert_called_once()
        call_kwargs = bridge.eternity.create_session.call_args.kwargs
        assert call_kwargs["task"] == "test task"
        assert call_kwargs["source"] == "enikk_im"
        assert call_kwargs["title"].startswith("[DINGTALK] test task #")
        assert bridge._chat_sessions["chat-1"] == "session-123"

    @pytest.mark.asyncio
    async def test_new_command_stops_old_session(self, bridge):
        bridge._chat_sessions["chat-1"] = "old-session"
        result = await bridge._handle_command("/new", "chat-1")
        assert result is None
        bridge.eternity.stop_session.assert_called_once_with("old-session")

    @pytest.mark.asyncio
    async def test_stop_command_stops_session(self, bridge):
        bridge._chat_sessions["chat-1"] = "session-123"
        result = await bridge._handle_command("/stop", "chat-1")
        assert "已停止" in result
        bridge.eternity.stop_session.assert_called_once_with("session-123")

    @pytest.mark.asyncio
    async def test_stop_command_no_session(self, bridge):
        result = await bridge._handle_command("/stop", "chat-1")
        assert "没有运行中的会话" in result

    @pytest.mark.asyncio
    async def test_tools_command_toggles_on(self, bridge):
        bridge._tool_notify["chat-1"] = False
        result = await bridge._handle_command("/tools", "chat-1")
        assert "已开启" in result
        assert bridge._tool_notify["chat-1"] is True

    @pytest.mark.asyncio
    async def test_tools_command_toggles_off(self, bridge):
        bridge._tool_notify["chat-1"] = True
        result = await bridge._handle_command("/tools", "chat-1")
        assert "已关闭" in result
        assert bridge._tool_notify["chat-1"] is False

    @pytest.mark.asyncio
    async def test_images_command_toggles_on(self, bridge):
        bridge._image_notify["chat-1"] = False
        result = await bridge._handle_command("/images", "chat-1")
        assert "已开启" in result
        assert bridge._image_notify["chat-1"] is True

    @pytest.mark.asyncio
    async def test_images_command_toggles_off(self, bridge):
        bridge._image_notify["chat-1"] = True
        result = await bridge._handle_command("/images", "chat-1")
        assert "已关闭" in result
        assert bridge._image_notify["chat-1"] is False

    @pytest.mark.asyncio
    async def test_progress_command_toggles_on(self, bridge):
        bridge._progress_notify["chat-1"] = False
        result = await bridge._handle_command("/progress", "chat-1")
        assert "已开启" in result
        assert bridge._progress_notify["chat-1"] is True

    @pytest.mark.asyncio
    async def test_progress_command_toggles_off(self, bridge):
        bridge._progress_notify["chat-1"] = True
        result = await bridge._handle_command("/progress", "chat-1")
        assert "已关闭" in result
        assert bridge._progress_notify["chat-1"] is False


# ── Tests: State persistence ────────────────────────────────────────────

class TestStatePersistence:
    """Test _load_state() and _save_state() with temporary files."""

    def test_save_and_load_state(self, tmp_path):
        state_file = tmp_path / "im_state.json"
        with patch("enikk.im_bridge._STATE_FILE", state_file):
            cfg = _make_config()
            eternity = _make_eternity()

            bridge1 = IMBridge(cfg, eternity)
            bridge1._chat_sessions = {"chat-1": "session-1", "chat-2": "session-2"}
            bridge1._tool_notify = {"chat-1": True, "chat-2": False}
            bridge1._image_notify = {"chat-1": False, "chat-2": True}
            bridge1._save_state()

            assert state_file.exists()
            data = json.loads(state_file.read_text())
            assert data["chat_sessions"]["chat-1"] == "session-1"
            assert data["tool_notify"]["chat-1"] is True
            assert data["image_notify"]["chat-1"] is False

            bridge2 = IMBridge(cfg, eternity)
            assert bridge2._chat_sessions == {"chat-1": "session-1", "chat-2": "session-2"}
            assert bridge2._tool_notify == {"chat-1": True, "chat-2": False}
            assert bridge2._image_notify == {"chat-1": False, "chat-2": True}

    def test_load_nonexistent_state(self, tmp_path):
        state_file = tmp_path / "nonexistent.json"
        with patch("enikk.im_bridge._STATE_FILE", state_file):
            bridge = IMBridge(_make_config(), _make_eternity())
            assert bridge._chat_sessions == {}
            assert bridge._tool_notify == {}
            assert bridge._image_notify == {}

    def test_load_corrupted_state(self, tmp_path):
        state_file = tmp_path / "corrupted.json"
        state_file.write_text("not valid json {")
        with patch("enikk.im_bridge._STATE_FILE", state_file):
            bridge = IMBridge(_make_config(), _make_eternity())
            assert bridge._chat_sessions == {}
            assert bridge._tool_notify == {}
            assert bridge._image_notify == {}


# ── Tests: _stream_response ─────────────────────────────────────────────

class TestStreamResponse:
    """Test _stream_response() buffer+flush logic."""

    @pytest.fixture
    def bridge(self):
        cfg = _make_config()
        eternity = _make_eternity()
        bridge = IMBridge(cfg, eternity)
        bridge._adapter = AsyncMock()
        bridge._adapter.send = AsyncMock()
        bridge._adapter.send_image = AsyncMock()
        return bridge

    @pytest.mark.asyncio
    async def test_delta_accumulates_and_flushes_on_session_complete(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Hello "}}
            yield {"event": EVT_DELTA, "data": {"text": "world!"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Hello world!")

    @pytest.mark.asyncio
    async def test_flush_on_tool_call(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Analyzing..."}}
            yield {"event": EVT_TOOL_CALL, "data": {"name": "click", "args": {}}}
            yield {"event": EVT_DELTA, "data": {"text": "Done!"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        assert bridge._adapter.send.call_count == 3
        calls = bridge._adapter.send.call_args_list
        assert calls[0].args == ("chat-1", "Analyzing...")
        assert "click" in calls[1].args[1]
        assert calls[2].args == ("chat-1", "Done!")

    @pytest.mark.asyncio
    async def test_flush_on_error(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Working..."}}
            yield {"event": EVT_ERROR, "data": {"message": "Something failed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        assert bridge._adapter.send.call_count == 2
        calls = bridge._adapter.send.call_args_list
        assert calls[0].args == ("chat-1", "Working...")
        assert "Something failed" in calls[1].args[1]

    @pytest.mark.asyncio
    async def test_tool_call_with_args(self, bridge):
        async def mock_stream(session_id):
            yield {
                "event": EVT_TOOL_CALL,
                "data": {"name": "click", "args": {"x": 500, "y": 300}},
            }
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        calls = bridge._adapter.send.call_args_list
        tool_msg = calls[0].args[1]
        assert "click" in tool_msg
        assert "500" in tool_msg or "300" in tool_msg

    @pytest.mark.asyncio
    async def test_tool_notify_disabled(self, bridge):
        bridge._tool_notify["chat-1"] = False

        async def mock_stream(session_id):
            yield {"event": EVT_TOOL_CALL, "data": {"name": "click", "args": {}}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_tool_result_with_image(self, bridge):
        async def mock_stream(session_id):
            yield {
                "event": EVT_TOOL_RESULT,
                "data": {
                    "name": "screenshot",
                    "result": {"image_path": "/tmp/test.png"},
                },
            }
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send_image.assert_called_once_with("chat-1", "/tmp/test.png")

    @pytest.mark.asyncio
    async def test_tool_result_image_notify_disabled(self, bridge):
        bridge._image_notify["chat-1"] = False

        async def mock_stream(session_id):
            yield {
                "event": EVT_TOOL_RESULT,
                "data": {
                    "name": "screenshot",
                    "result": {"image_path": "/tmp/test.png"},
                },
            }
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send_image.assert_not_called()

    @pytest.mark.asyncio
    async def test_empty_buffer_not_sent(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_not_called()

    @pytest.mark.asyncio
    async def test_session_stopped_breaks_loop(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Before stop"}}
            yield {"event": EVT_SESSION, "data": {"status": "stopped"}}
            yield {"event": EVT_DELTA, "data": {"text": "After stop"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Before stop")

    @pytest.mark.asyncio
    async def test_session_completed_with_final_response_after_deltas(self, bridge):
        """When deltas were sent, final_response should NOT be sent again."""
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Working..."}}
            yield {
                "event": EVT_SESSION,
                "data": {"status": "completed", "final_response": "Task completed successfully"},
            }

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        calls = bridge._adapter.send.call_args_list
        assert len(calls) == 1
        assert calls[0].args == ("chat-1", "Working...")


# ── Tests: MEDIA: delivery in _stream_response ──────────────────────────

class TestStreamMediaDelivery:
    """Test MEDIA: tag extraction and native attachment delivery."""

    @pytest.fixture
    def bridge(self):
        cfg = _make_config()
        eternity = _make_eternity()
        bridge = IMBridge(cfg, eternity)
        bridge._adapter = AsyncMock()
        # Plain string platform (should_send_media_as_audio accepts either).
        bridge._adapter.platform = "qqbot"
        return bridge

    @pytest.mark.asyncio
    async def test_media_image_sent_as_photo(self, bridge, tmp_path):
        """MEDIA: image tags are stripped from text and sent as native photos."""
        img = tmp_path / "shot.png"
        img.write_bytes(b"\x89PNG fake")

        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": f"Result MEDIA:{img}"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Result")
        bridge._adapter.send_image_file.assert_awaited_once_with(
            chat_id="chat-1", image_path=str(img)
        )
        bridge._adapter.send_document.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_voice_media_sent_as_voice(self, bridge, tmp_path):
        """[[audio_as_voice]] + audio file routes through send_voice."""
        audio = tmp_path / "note.ogg"
        audio.write_bytes(b"OggS fake")

        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": f"[[audio_as_voice]] MEDIA:{audio}"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send_voice.assert_awaited_once_with(
            chat_id="chat-1", audio_path=str(audio)
        )
        bridge._adapter.send_document.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_as_document_routes_image_to_document(self, bridge, tmp_path):
        """[[as_document]] makes image-extension files skip the photo path."""
        img = tmp_path / "chart.png"
        img.write_bytes(b"\x89PNG fake")

        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": f"[[as_document]] MEDIA:{img}"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send_document.assert_awaited_once_with(
            chat_id="chat-1", file_path=str(img)
        )
        bridge._adapter.send_image_file.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_image_notify_disabled_skips_media(self, bridge, tmp_path):
        """image_notify=False suppresses attachment delivery but not text."""
        bridge._image_notify["chat-1"] = False
        img = tmp_path / "shot.png"
        img.write_bytes(b"\x89PNG fake")

        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": f"Result MEDIA:{img}"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Result")
        bridge._adapter.send_image_file.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_final_response_extracts_media(self, bridge, tmp_path):
        """Without streamed deltas, final_response still extracts MEDIA tags."""
        img = tmp_path / "shot.png"
        img.write_bytes(b"\x89PNG fake")

        async def mock_stream(session_id):
            yield {
                "event": EVT_SESSION,
                "data": {"status": "completed", "final_response": f"Done MEDIA:{img}"},
            }

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Done")
        bridge._adapter.send_image_file.assert_awaited_once_with(
            chat_id="chat-1", image_path=str(img)
        )

    @pytest.mark.asyncio
    async def test_media_only_flush_suppresses_final_response(self, bridge, tmp_path):
        """A flush that delivered media counts as delivered: final_response is not re-sent."""
        img = tmp_path / "shot.png"
        img.write_bytes(b"\x89PNG fake")

        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": f"MEDIA:{img}"}}
            yield {
                "event": EVT_SESSION,
                "data": {"status": "completed", "final_response": f"MEDIA:{img}"},
            }

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        # No plain-text message was ever sent, and the media went out exactly once.
        bridge._adapter.send.assert_not_called()
        bridge._adapter.send_image_file.assert_awaited_once_with(
            chat_id="chat-1", image_path=str(img)
        )

    @pytest.mark.asyncio
    async def test_media_send_failure_does_not_raise(self, bridge, tmp_path):
        """A failing native media send is logged, not propagated."""
        img = tmp_path / "shot.png"
        img.write_bytes(b"\x89PNG fake")
        bridge._adapter.send_image_file = AsyncMock(side_effect=Exception("upload failed"))

        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": f"Result MEDIA:{img}"}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")  # must not raise

        bridge._adapter.send.assert_called_once_with("chat-1", "Result")

    @pytest.mark.asyncio
    async def test_session_completed_with_final_response_no_deltas(self, bridge):
        """When no deltas were sent, final_response SHOULD be sent."""
        async def mock_stream(session_id):
            yield {
                "event": EVT_SESSION,
                "data": {"status": "completed", "final_response": "Task completed successfully"},
            }

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Task completed successfully")

    @pytest.mark.asyncio
    async def test_session_completed_without_final_response(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Working..."}}
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Working...")

    @pytest.mark.asyncio
    async def test_session_stopped_no_final_response(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Before stop"}}
            yield {
                "event": EVT_SESSION,
                "data": {"status": "stopped", "final_response": "Should not send"},
            }

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Before stop")

    @pytest.mark.asyncio
    async def test_session_error_no_final_response(self, bridge):
        async def mock_stream(session_id):
            yield {"event": EVT_DELTA, "data": {"text": "Before error"}}
            yield {
                "event": EVT_SESSION,
                "data": {"status": "error", "final_response": "Should not send"},
            }

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        bridge._adapter.send.assert_called_once_with("chat-1", "Before error")

    @pytest.mark.asyncio
    async def test_tool_call_args_truncated(self, bridge):
        long_args = {"key": "x" * 200}

        async def mock_stream(session_id):
            yield {
                "event": EVT_TOOL_CALL,
                "data": {"name": "test", "args": long_args},
            }
            yield {"event": EVT_SESSION, "data": {"status": "completed"}}

        bridge.eternity.get_session_stream = mock_stream

        await bridge._stream_response("session-123", "chat-1")

        calls = bridge._adapter.send.call_args_list
        tool_msg = calls[0].args[1]
        assert len(tool_msg) <= 200


# ── Tests: _handle_message ──────────────────────────────────────────────

class TestHandleMessage:
    """Test _handle_message() session creation and steering."""

    @pytest.fixture
    def bridge(self):
        cfg = _make_config()
        eternity = _make_eternity()
        bridge = IMBridge(cfg, eternity)
        bridge._adapter = AsyncMock()
        bridge._adapter.send = AsyncMock()
        return bridge

    @pytest.mark.asyncio
    async def test_empty_message_returns_none(self, bridge):
        event = _make_event(text="")
        result = await bridge._handle_message(event)
        assert result is None

    @pytest.mark.asyncio
    async def test_none_event_returns_none(self, bridge):
        result = await bridge._handle_message(None)
        assert result is None

    @pytest.mark.asyncio
    async def test_command_message_routes_to_handle_command(self, bridge):
        event = _make_event(text="/help")
        with patch.object(bridge, "_handle_command", new_callable=AsyncMock) as mock_cmd:
            mock_cmd.return_value = "help text"
            result = await bridge._handle_message(event)
            assert result == "help text"
            mock_cmd.assert_called_once_with("/help", "chat-1")

    @pytest.mark.asyncio
    async def test_new_chat_creates_session(self, bridge):
        event = _make_event(text="hello world")

        with patch.object(bridge, "_stream_response", new_callable=AsyncMock):
            result = await bridge._handle_message(event)
            assert result is None
            bridge.eternity.create_session.assert_called_once()
            call_kwargs = bridge.eternity.create_session.call_args.kwargs
            assert call_kwargs["task"] == "hello world"
            assert call_kwargs["source"] == "enikk_im"
            assert call_kwargs["title"].startswith("[DINGTALK] hello world #")
            assert bridge._chat_sessions["chat-1"] == "session-123"

    @pytest.mark.asyncio
    async def test_existing_session_steers(self, bridge):
        bridge._chat_sessions["chat-1"] = "session-123"
        event = _make_event(text="continue")

        result = await bridge._handle_message(event)
        assert result is None
        bridge.eternity.steer_session.assert_called_once_with("session-123", "continue")

    @pytest.mark.asyncio
    async def test_new_chat_sends_welcome_with_stop_tip(self, bridge):
        event = _make_event(text="hello world")

        with patch.object(bridge, "_stream_response", new_callable=AsyncMock):
            await bridge._handle_message(event)
            bridge._adapter.send.assert_called_once()
            welcome_msg = bridge._adapter.send.call_args.args[1]
            assert "/stop" in welcome_msg
            assert "紧急" in welcome_msg or "停止" in welcome_msg

    @pytest.mark.asyncio
    async def test_new_command_sends_welcome_with_stop_tip(self, bridge):
        with patch.object(bridge, "_stream_response", new_callable=AsyncMock):
            await bridge._handle_command("/new test task", "chat-1")
            bridge._adapter.send.assert_called_once()
            welcome_msg = bridge._adapter.send.call_args.args[1]
            assert "/stop" in welcome_msg
            assert "紧急" in welcome_msg or "停止" in welcome_msg

    @pytest.mark.asyncio
    async def test_steer_fallback_creates_new_session(self, bridge):
        bridge._chat_sessions["chat-1"] = "old-session"
        bridge.eternity.steer_session = Mock(return_value=False)
        event = _make_event(text="new task")

        with patch.object(bridge, "_stream_response", new_callable=AsyncMock):
            result = await bridge._handle_message(event)
            assert result is None
            bridge.eternity.create_session.assert_called_once()
            call_kwargs = bridge.eternity.create_session.call_args.kwargs
            assert call_kwargs["task"] == "new task"
            assert call_kwargs["source"] == "enikk_im"
            assert call_kwargs["title"].startswith("[DINGTALK] new task #")
            assert bridge._chat_sessions["chat-1"] == "session-123"


# ── Tests: start() ──────────────────────────────────────────────────────

class TestStart:
    """Test start() initialization."""

    @pytest.mark.asyncio
    async def test_start_disabled(self):
        cfg = _make_config(im_enabled=False)
        bridge = IMBridge(cfg, _make_eternity())
        await bridge.start()
        assert bridge._adapter is None

    @pytest.mark.asyncio
    async def test_start_creates_adapter(self):
        cfg = _make_config()
        bridge = IMBridge(cfg, _make_eternity())

        mock_adapter = AsyncMock()
        mock_adapter.connect = AsyncMock(return_value=True)
        mock_adapter.set_message_handler = Mock()

        with patch.object(IMBridge, "_create_adapter", return_value=mock_adapter):
            await bridge.start()

        assert bridge._adapter is mock_adapter
        mock_adapter.connect.assert_called_once()
        mock_adapter.set_message_handler.assert_called_once()


# ── Tests: stop() ───────────────────────────────────────────────────────

class TestStop:
    """Test stop() cleanup."""

    @pytest.mark.asyncio
    async def test_stop_disconnects_adapter(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        mock_adapter = AsyncMock()
        mock_adapter.disconnect = AsyncMock()
        bridge._adapter = mock_adapter

        await bridge.stop()

        mock_adapter.disconnect.assert_called_once()

    @pytest.mark.asyncio
    async def test_stop_no_adapter(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge._adapter = None
        await bridge.stop()


class TestLifecycleSupervisor:
    """Tests for IMBridge.run() lifecycle supervision."""

    class FakeAdapter:
        def __init__(self, *, is_connected=True, exit_immediately=False, cancel_on_disconnect=False):
            self.is_connected = is_connected
            self.exit_immediately = exit_immediately
            self.cancel_on_disconnect = cancel_on_disconnect
            self.connect_calls = 0
            self.disconnect_calls = 0
            self.has_fatal_error = False
            self.fatal_error_message = None
            self.fatal_error_retryable = True
            self._running = False
            self._listen_task = None
            self.connected = asyncio.Event()

        def set_message_handler(self, handler):
            self.message_handler = handler

        async def connect(self):
            self.connect_calls += 1
            self._running = True
            self.connected.set()
            if self.exit_immediately:
                self._listen_task = asyncio.create_task(self._exit())
            else:
                self._listen_task = asyncio.create_task(self._run_forever())
            return True

        async def _exit(self):
            return None

        async def _run_forever(self):
            try:
                while True:
                    await asyncio.sleep(60)
            except asyncio.CancelledError:
                raise

        async def disconnect(self):
            self.disconnect_calls += 1
            self._running = False
            if self._listen_task and not self._listen_task.done():
                self._listen_task.cancel()
                try:
                    await self._listen_task
                except asyncio.CancelledError:
                    pass
            if self.cancel_on_disconnect:
                raise asyncio.CancelledError()

    @pytest.mark.asyncio
    async def test_run_does_not_reconnect_on_transient_disconnected_transport(self):
        """Transport-level is_connected=False should be left to the adapter."""
        bridge = IMBridge(_make_config(), _make_eternity())
        adapter = self.FakeAdapter(is_connected=False)

        with patch.object(IMBridge, "_create_adapter", return_value=adapter):
            run_task = asyncio.create_task(bridge.run())
            await asyncio.wait_for(adapter.connected.wait(), timeout=1)
            await asyncio.sleep(0.05)

            assert adapter.connect_calls == 1
            assert adapter.disconnect_calls == 0

            await bridge.stop()
            await asyncio.wait_for(run_task, timeout=1)
            assert adapter.disconnect_calls == 1

    @pytest.mark.asyncio
    async def test_run_rebuilds_adapter_when_lifecycle_task_exits(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        first = self.FakeAdapter(exit_immediately=True)
        second = self.FakeAdapter()

        async def no_sleep(delay):
            await asyncio.sleep(0)

        bridge._sleep_or_stop = no_sleep

        with patch.object(IMBridge, "_create_adapter", side_effect=[first, second]):
            run_task = asyncio.create_task(bridge.run())
            await asyncio.wait_for(second.connected.wait(), timeout=1)

            assert first.disconnect_calls == 1
            assert second.connect_calls == 1

            await bridge.stop()
            await asyncio.wait_for(run_task, timeout=1)
            assert second.disconnect_calls == 1

    @pytest.mark.asyncio
    async def test_run_cancelled_disconnect_cancel_does_not_leave_adapter(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        adapter = self.FakeAdapter(cancel_on_disconnect=True)

        with patch.object(IMBridge, "_create_adapter", return_value=adapter):
            run_task = asyncio.create_task(bridge.run())
            await asyncio.wait_for(adapter.connected.wait(), timeout=1)

            run_task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await run_task

            assert adapter.disconnect_calls == 1
            assert bridge._adapter is None


# ── Tests: Public status API ─────────────────────────────────────────────

class TestPublicStatusAPI:
    """Test is_enabled(), is_connected(), get_platform_name()."""

    def test_is_enabled_without_adapter(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        assert bridge.is_enabled() is False

    def test_is_enabled_with_adapter(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge._adapter = AsyncMock()
        assert bridge.is_enabled() is True

    def test_is_connected_without_adapter(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        assert bridge.is_connected() is False

    def test_is_connected_adapter_connected(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        mock_adapter = AsyncMock()
        mock_adapter.is_connected = True
        bridge._adapter = mock_adapter
        assert bridge.is_connected() is True

    def test_is_connected_adapter_disconnected(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        mock_adapter = AsyncMock()
        mock_adapter.is_connected = False
        bridge._adapter = mock_adapter
        assert bridge.is_connected() is False

    def test_is_connected_adapter_missing_attribute(self):
        bridge = IMBridge(_make_config(), _make_eternity())
        mock_adapter = AsyncMock(spec=[])  # no attributes
        bridge._adapter = mock_adapter
        assert bridge.is_connected() is False

    def test_get_platform_name_with_active_platform(self):
        cfg = _make_config(platform="dingtalk")
        bridge = IMBridge(cfg, _make_eternity())
        assert bridge.get_platform_name() == "dingtalk"

    def test_get_platform_name_without_active_platform(self):
        cfg = _make_config(im_enabled=False)
        bridge = IMBridge(cfg, _make_eternity())
        assert bridge.get_platform_name() is None

    def test_get_platform_name_qqbot(self):
        cfg = _make_config(platform="qqbot")
        bridge = IMBridge(cfg, _make_eternity())
        assert bridge.get_platform_name() == "qqbot"


# ── Tests: test_connection() ─────────────────────────────────────────────

class TestTestConnection:
    """Test test_connection() static method."""

    @pytest.mark.asyncio
    async def test_successful_connection(self):
        mock_adapter = AsyncMock()
        mock_adapter.connect = AsyncMock(return_value=True)
        mock_adapter.disconnect = AsyncMock()

        with patch.object(IMBridge, '_create_adapter', return_value=mock_adapter):
            result = await IMBridge.test_connection('dingtalk', 'test-token')

        assert result['status'] == 'success'
        assert 'Connected to dingtalk' in result['message']
        mock_adapter.connect.assert_called_once()
        mock_adapter.disconnect.assert_called_once()

    @pytest.mark.asyncio
    async def test_failed_connection(self):
        mock_adapter = AsyncMock()
        mock_adapter.connect = AsyncMock(return_value=False)
        mock_adapter._fatal_error_message = 'Auth failed'

        with patch.object(IMBridge, '_create_adapter', return_value=mock_adapter):
            result = await IMBridge.test_connection('dingtalk', 'bad-token')

        assert result['status'] == 'failed'
        assert 'Auth failed' in result['message']
        mock_adapter.disconnect.assert_not_called()

    @pytest.mark.asyncio
    async def test_connection_exception(self):
        mock_adapter = AsyncMock()
        mock_adapter.connect = AsyncMock(side_effect=Exception('Network error'))

        with patch.object(IMBridge, '_create_adapter', return_value=mock_adapter):
            result = await IMBridge.test_connection('dingtalk', 'test-token')

        assert result['status'] == 'error'
        assert 'Network error' in result['message']

    @pytest.mark.asyncio
    async def test_unknown_platform(self):
        result = await IMBridge.test_connection('unknown_platform', 'token')

        assert result['status'] == 'error'
        assert 'Unknown platform' in result['message']

    @pytest.mark.asyncio
    async def test_unsupported_platform(self):
        with patch.object(IMBridge, '_create_adapter', return_value=None):
            result = await IMBridge.test_connection('dingtalk', 'test-token')

        assert result['status'] == 'error'
        assert 'Unsupported platform' in result['message']

    @pytest.mark.asyncio
    async def test_gateway_not_available(self):
        with patch.dict('sys.modules', {'gateway.config': None}):
            with patch('builtins.__import__', side_effect=ImportError):
                result = await IMBridge.test_connection('dingtalk', 'token')

        assert result['status'] == 'error'
        assert 'not available' in result['message']


# ── Tests: session cleanup ──────────────────────────────────────────────

class TestSessionCleanup:
    """Tests for inactive session eviction (threshold: 2 hours)."""

    def test_cleanup_evicts_inactive_session_keeps_binding(self):
        """Chat inactive >2h should have session evicted from memory, binding preserved."""
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge.eternity.evict_session = Mock(return_value=True)
        bridge._chat_sessions = {"chat-1": "session-1"}
        bridge._chat_last_active = {"chat-1": 0}  # epoch = very old

        bridge._cleanup_sessions()

        # Binding preserved (no pop/del)
        assert "chat-1" in bridge._chat_sessions
        assert bridge._chat_sessions["chat-1"] == "session-1"
        # Session evicted from memory
        bridge.eternity.evict_session.assert_called_once_with("session-1")

    def test_cleanup_keeps_active_chat(self):
        """Chat active within 2h should keep its session in memory."""
        import time
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge.eternity.evict_session = Mock(return_value=False)
        bridge._chat_sessions = {"chat-1": "session-1"}
        bridge._chat_last_active = {"chat-1": time.time()}  # just now

        bridge._cleanup_sessions()

        assert "chat-1" in bridge._chat_sessions
        bridge.eternity.evict_session.assert_not_called()

    def test_cleanup_partial(self):
        """Only inactive chats are evicted; active ones stay."""
        import time
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge.eternity.evict_session = Mock(return_value=True)
        bridge._chat_sessions = {"chat-1": "s1", "chat-2": "s2"}
        bridge._chat_last_active = {"chat-1": 0, "chat-2": time.time()}

        bridge._cleanup_sessions()

        # Both bindings preserved
        assert "chat-1" in bridge._chat_sessions
        assert "chat-2" in bridge._chat_sessions
        # Only inactive session evicted
        bridge.eternity.evict_session.assert_called_once_with("s1")

    def test_cleanup_no_op_when_empty(self):
        """No-op when there are no bindings."""
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge.eternity.evict_session = Mock(return_value=False)
        bridge._chat_sessions = {}
        bridge._chat_last_active = {}

        bridge._cleanup_sessions()

        bridge.eternity.evict_session.assert_not_called()

    def test_cleanup_skips_chat_without_timestamp(self):
        """Chat with binding but no last_active entry is not evicted."""
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge.eternity.evict_session = Mock(return_value=False)
        bridge._chat_sessions = {"chat-1": "session-1"}
        bridge._chat_last_active = {}  # no timestamp recorded

        bridge._cleanup_sessions()

        assert "chat-1" in bridge._chat_sessions
        bridge.eternity.evict_session.assert_not_called()

    def test_cleanup_skips_already_evicted_session(self):
        """If evict_session returns False (already evicted), no log emitted."""
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge.eternity.evict_session = Mock(return_value=False)
        bridge._chat_sessions = {"chat-1": "session-1"}
        bridge._chat_last_active = {"chat-1": 0}

        bridge._cleanup_sessions()

        # evict_session was called but returned False
        bridge.eternity.evict_session.assert_called_once_with("session-1")
        # Binding still preserved
        assert "chat-1" in bridge._chat_sessions

    @pytest.mark.asyncio
    async def test_cleanup_loop_starts_and_stops(self):
        """_cleanup_loop task starts with run() and is cancelled on stop."""
        bridge = IMBridge(_make_config(), _make_eternity())
        bridge._stop_event = asyncio.Event()

        task = asyncio.create_task(bridge._cleanup_loop())
        assert not task.done()

        bridge._stop_event.set()
        try:
            await asyncio.wait_for(task, timeout=2)
        except (asyncio.TimeoutError, asyncio.CancelledError):
            task.cancel()

        assert task.done()

    @pytest.mark.asyncio
    async def test_handle_message_updates_last_active(self):
        """_handle_message should update _chat_last_active for the chat."""
        import time
        bridge = IMBridge(_make_config(), _make_eternity())
        event = _make_event(text="hello", source_chat_id="chat-99")

        before = time.time()
        await bridge._handle_message(event)
        after = time.time()

        ts = bridge._chat_last_active.get("chat-99")
        assert ts is not None
        assert before <= ts <= after
