"""End-to-end inventory of the tools an enikk agent session actually gets.

Replicates the tool wiring of Eternity.setup() + create_session(): registers
the AppController and cron tools into the real hermes registry, then builds a
real run_agent.AIAgent with eternity.ENABLED_TOOLSETS and asserts the exact
tool list the agent would offer the LLM (agent.valid_tool_names). Building
the agent is offline — no LLM call is made.

Complements tests/test_hermes_tools.py, which covers the frozen-build
registration path: this one checks the final agent schema end to end.

Skipped when hermes-agent is not really installed (conftest mocks missing
modules in minimal environments).
"""
from __future__ import annotations

import base64
import json
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

import run_agent

pytestmark = pytest.mark.skipif(
    not isinstance(getattr(run_agent, "AIAgent", None), type),
    reason="hermes-agent not installed (run_agent is mocked)",
)

# Tool names registered by enikk itself (toolsets "app_controller" and
# "enikk_cron"). Keep in sync with @tool-decorated methods in controller.py
# and the schemas in cron/tools.py.
APP_CONTROLLER_TOOLS = frozenset({
    "analyze", "capture_desktop", "click", "close_window", "swipe_screen",
    "find_files", "find_window", "hotkey", "launch",
    "list_apps", "list_windows", "move_mouse", "press_key", "read_file",
    "read_image", "register_app", "run_powershell", "scroll", "type_text",
    "unregister_app", "write_file",
})

CRON_TOOLS = frozenset({
    "cron_create", "cron_delete", "cron_get", "cron_list",
    "cron_pause", "cron_resume", "cron_trigger", "cron_update",
})


@pytest.fixture(scope="module")
def agent():
    """A real AIAgent built the same way Eternity.create_session() builds it."""
    from enikk.controller import AppController
    from enikk.cron import register_cron_tools
    from enikk.eternity import ENABLED_TOOLSETS

    with patch("enikk.controller.capture"), \
         patch("enikk.controller.input_mod"), \
         patch("enikk.controller.window"), \
         patch("enikk.controller.UIParser"):
        config = MagicMock()
        config.workspace.weights_dir = None
        config.workspace.screenshot_max_dim = 1366
        config.workspace.screenshot_dir = "/tmp/screenshots"
        config.apps = {}
        controller = AppController(config)
        controller.register_tools()
    register_cron_tools()

    return run_agent.AIAgent(
        base_url="http://127.0.0.1:9/v1",
        api_key="sk-test",
        provider="openai",
        model="test-model",
        enabled_toolsets=list(ENABLED_TOOLSETS),
        quiet_mode=True,
        save_trajectories=False,
        skip_memory=True,
    )


def _expected_inventory() -> set[str]:
    """Full expected tool list for ENABLED_TOOLSETS in this environment."""
    from enikk.hermes_tools import REQUIRED_TOOLS
    from hermes_state import DEFAULT_DB_PATH

    expected = set(APP_CONTROLLER_TOOLS) | set(CRON_TOOLS) | set(REQUIRED_TOOLS)
    # session_search's check_fn requires the hermes state dir to exist;
    # without it the tool is registered but filtered out of the schema.
    if not DEFAULT_DB_PATH.parent.exists():
        expected.discard("session_search")
    return expected


class TestAgentToolInventory:
    def test_app_controller_tools_present(self, agent):
        missing = APP_CONTROLLER_TOOLS - agent.valid_tool_names
        assert not missing, f"app_controller tools missing: {sorted(missing)}"

    def test_cron_tools_present(self, agent):
        missing = CRON_TOOLS - agent.valid_tool_names
        assert not missing, f"enikk_cron tools missing: {sorted(missing)}"

    def test_hermes_tools_present(self, agent):
        from enikk.hermes_tools import REQUIRED_TOOLS
        from hermes_state import DEFAULT_DB_PATH

        expected = set(REQUIRED_TOOLS)
        if not DEFAULT_DB_PATH.parent.exists():
            expected.discard("session_search")
        missing = expected - agent.valid_tool_names
        assert not missing, f"hermes tools missing: {sorted(missing)}"

    def test_no_tools_outside_enabled_toolsets(self, agent):
        """enabled_toolsets filtering must keep unenabled tools (terminal,
        browser, ...) out of the agent schema."""
        from tools.registry import registry
        from enikk.eternity import ENABLED_TOOLSETS

        for name in sorted(agent.valid_tool_names):
            toolset = registry.get_toolset_for_tool(name)
            assert toolset in ENABLED_TOOLSETS, (
                f"tool {name!r} from toolset {toolset!r} is not in "
                f"ENABLED_TOOLSETS {ENABLED_TOOLSETS}"
            )

    def test_exact_inventory(self, agent):
        """Pin the complete tool list so any change is a conscious update."""
        assert agent.valid_tool_names == _expected_inventory()


@pytest.fixture
def session_agent(tmp_path, monkeypatch):
    """Initialize a real Enikk session without starting a conversation."""
    from enikk.config import Config, ModelConfig
    from enikk.eternity import Eternity

    monkeypatch.setenv("HERMES_HOME", str(tmp_path))
    monkeypatch.setenv("ENIKK_HOME", str(tmp_path))
    monkeypatch.setattr("agent.models_dev.fetch_models_dev", lambda **kw: {})
    monkeypatch.setattr("hermes_cli.models.fetch_github_model_catalog", lambda **kw: [])

    def create(provider, model, *, memory_enabled=True, model_override=None):
        config = Config(model=ModelConfig(provider=provider, default=model, api_key="test-key"))
        config.memory.memory_enabled = memory_enabled
        config.memory.memory_char_limit = 3456
        config.memory.user_char_limit = 2345
        config.memory.nudge_interval = 7
        config.save()
        eternity = Eternity(config)
        eternity._session_db = MagicMock(db_path=tmp_path / "state.db")
        with patch.object(eternity, "_run_agent"):
            session_id = eternity.create_session("test", model=model_override)
            handle = eternity._sessions[session_id]
            handle.thread.join()
            assert config.model.default == model
            return handle.agent

    return create


@pytest.mark.parametrize("enabled", [False, True])
def test_session_memory_switch_covers_existing_user_profile(session_agent, tmp_path, enabled):
    from agent.system_prompt import build_system_prompt

    memories = tmp_path / "memories"
    memories.mkdir()
    (memories / "USER.md").write_text("test-profile-314", encoding="utf-8")
    (memories / "MEMORY.md").write_text("test-memory-271", encoding="utf-8")
    agent = session_agent("alibaba-cn", "qwen-plus", memory_enabled=enabled)
    prompt = build_system_prompt(agent)
    assert ("test-profile-314" in prompt) is enabled
    assert ("test-memory-271" in prompt) is enabled
    assert ("memory" in agent.valid_tool_names) is enabled
    assert (agent._memory_store is not None) is enabled
    assert agent._user_profile_enabled is enabled
    if enabled:
        assert agent._memory_store.memory_char_limit == 3456
        assert agent._memory_store.user_char_limit == 2345
        assert agent._memory_nudge_interval == 7


@pytest.mark.parametrize(("provider", "mode"), [
    ("commandcode-anthropic", "anthropic_messages"),
    ("commandcode", "chat_completions"),
])
def test_session_uses_commandcode_profile(session_agent, provider, mode):
    agent = session_agent(provider, "claude-sonnet-4-6")
    assert agent.api_mode == mode
    assert agent._get_transport() is not None


@pytest.mark.parametrize(("default", "override", "mode"), [
    ("gpt-5.4", None, "codex_responses"),
    ("gpt-5-mini", "gpt-5.4", "codex_responses"),
    ("gpt-5.4", "gpt-5-mini", "chat_completions"),
])
def test_copilot_uses_session_model_for_protocol(session_agent, default, override, mode):
    agent = session_agent("copilot", default, model_override=override)
    assert agent.model == (override or default)
    assert agent.api_mode == mode
    assert agent._get_transport() is not None


def test_read_image_reaches_hermes_as_image_parts(agent, tmp_path, monkeypatch):
    """Exercise the registered handler and the real Hermes tool-message router."""
    from model_tools import handle_function_call
    from enikk.config import Config

    path = tmp_path / "sample.png"
    Image.new("RGB", (2, 2), "blue").save(path)
    result = handle_function_call("read_image", {"path": str(path)})
    assert isinstance(result, dict)
    assert result["_multimodal"] is True
    assert "duration_ms" in result

    config = Config()
    monkeypatch.setenv("HERMES_HOME", str(config.config_path.parent))
    monkeypatch.setattr(agent, "provider", "custom")
    config.update_from_dict({"model": {
        "provider": "custom", "default": agent.model, "supports_vision": True,
    }})
    config.save()
    with patch("agent.models_dev.get_model_capabilities", return_value=None) as catalog:
        content = agent._tool_result_content_for_active_model("read_image", result)
        assert isinstance(content, list)
        assert [part["type"] for part in content] == ["text", "image_url"]
        url = content[1]["image_url"]["url"]
        assert url == "data:image/png;base64," + base64.b64encode(path.read_bytes()).decode()

        # An explicit opt-out wins even for a known vision model.
        catalog.return_value = MagicMock(supports_vision=True)
        config.update_from_dict({"model": {"supports_vision": False}})
        config.save()
        assert agent._tool_result_content_for_active_model("read_image", result) == str(path)

        config.update_from_dict({"model": {"supports_vision": None}})
        config.save()
        assert agent._tool_result_content_for_active_model("read_image", result) == content


@pytest.mark.parametrize("enabled,expected", [(None, True), (False, False)])
def test_dashscope_cn_uses_its_own_vision_catalog(agent, monkeypatch, enabled, expected):
    from enikk.config import Config, ModelConfig

    config = Config(model=ModelConfig(
        provider="alibaba-cn", api_key="sk-test", default="regional-model", supports_vision=enabled,
    ))
    monkeypatch.setenv("HERMES_HOME", str(config.config_path.parent))
    config.save()
    monkeypatch.setattr(agent, "provider", config.model.effective_provider)
    monkeypatch.setattr(agent, "model", config.model.default)
    catalog = {
        "alibaba": {"models": {agent.model: {"modalities": {"input": ["text"]}}}},
        "alibaba-cn": {"models": {agent.model: {"modalities": {"input": ["text", "image"]}}}},
    }
    parts = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AAAA"}}]
    result = {"_multimodal": True, "content": parts, "text_summary": "screen.png"}
    with patch("agent.models_dev.fetch_models_dev", return_value=catalog):
        content = agent._tool_result_content_for_active_model("read_image", result)
    assert content == (parts if expected else "screen.png")


def test_read_image_error_remains_json(agent, tmp_path):
    from tools.registry import registry

    missing = str(tmp_path / "missing.png")
    result = registry.dispatch("read_image", {"path": missing})
    assert isinstance(result, str)
    assert json.loads(result)["error"] == f"File not found: {missing}"
