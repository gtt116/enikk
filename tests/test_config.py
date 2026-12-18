"""Unit tests for enikk.config."""

import os
import tempfile

import pytest
import yaml

from enikk.config import (
    AppConfig,
    Config,
    ModelConfig,
    WorkspaceConfig,
)


def _write_yaml(content: str) -> str:
    """Write a YAML string to a temp file and return the path."""
    fd, path = tempfile.mkstemp(suffix=".yaml")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(content)
    return path


# ── Sub-config defaults ──────────────────────────────────────────────


class TestAppConfig:
    def test_defaults(self):
        ac = AppConfig()
        assert ac.app_path == ""
        assert ac.launcher_path is None
        assert ac.launch_timeout == 120

    def test_app_name(self):
        ac = AppConfig(app_path=r"C:\foo\bar\baz.exe")
        assert ac.app_name == "baz.exe"

    def test_launcher_app_name_none(self):
        ac = AppConfig(launcher_path=None)
        assert ac.launcher_exe_name is None

    def test_launcher_app_name(self):
        ac = AppConfig(launcher_path=r"C:\foo\launcher.exe")
        assert ac.launcher_exe_name == "launcher.exe"


class TestModelConfig:
    def test_defaults(self):
        mc = ModelConfig()
        assert mc.default == ""
        assert mc.provider == ""
        assert mc.base_url == ""
        assert mc.api_key == ""
        assert mc.max_tokens == 65535
        assert mc.context_length == 262144

    def test_context_length(self):
        mc = ModelConfig(context_length=128000)
        assert mc.context_length == 128000

    @pytest.mark.parametrize("enabled", [True, False])
    def test_vision_override_round_trip_and_reset(self, enabled):
        cfg = Config()
        assert "supports_vision" not in cfg.to_dict()["model"]
        cfg.update_from_dict({"model": {"supports_vision": enabled}})
        cfg.save()
        reloaded = Config.from_yaml(str(cfg.config_path))
        assert reloaded.to_dict()["model"]["supports_vision"] is enabled

        reloaded.update_from_dict({"model": {"supports_vision": None}})
        reloaded.save()
        saved = yaml.safe_load(cfg.config_path.read_text(encoding="utf-8"))
        assert "supports_vision" not in saved["model"]


class TestModelConfigEffectiveProvider:
    """Tests for ModelConfig.effective_provider property."""

    def test_empty_provider(self):
        """When provider is empty, effective_provider returns empty string."""
        mc = ModelConfig(provider="")
        assert mc.effective_provider == ""

    def test_no_base_url_or_api_key(self):
        """When base_url and api_key are not configured, return original provider."""
        mc = ModelConfig(provider="openrouter")
        assert mc.effective_provider == "openrouter"

    def test_only_base_url(self):
        """When only base_url is configured, return original provider."""
        mc = ModelConfig(
            provider="alibaba",
            base_url="https://dashscope.aliyuncs.com/v1"
        )
        assert mc.effective_provider == "alibaba"

    def test_only_api_key(self):
        """When only api_key is configured, return original provider."""
        mc = ModelConfig(
            provider="alibaba",
            api_key="sk-test"
        )
        assert mc.effective_provider == "alibaba"

    def test_both_base_url_and_api_key(self):
        """When both base_url and api_key are configured, prefix with 'custom:'."""
        mc = ModelConfig(
            provider="alibaba",
            base_url="https://dashscope.aliyuncs.com/v1",
            api_key="sk-test"
        )
        assert mc.effective_provider == "custom:alibaba"

    def test_already_has_custom_prefix(self):
        """When provider already has 'custom:' prefix, don't add again."""
        mc = ModelConfig(
            provider="custom:myprovider",
            base_url="http://localhost:11434",
            api_key="xxx"
        )
        assert mc.effective_provider == "custom:myprovider"

    def test_provider_is_custom(self):
        """When provider is exactly 'custom', don't add prefix."""
        mc = ModelConfig(
            provider="custom",
            base_url="http://localhost:11434",
            api_key="xxx"
        )
        assert mc.effective_provider == "custom"

    @pytest.mark.parametrize("suffix", ["", "/"])
    def test_alibaba_cn_with_api_key_uses_native_provider(self, suffix):
        url = "https://dashscope.aliyuncs.com/compatible-mode/v1" + suffix
        mc = ModelConfig(provider="alibaba-cn", api_key="sk-test", base_url=url)
        assert mc.effective_provider == "alibaba-cn"
        assert mc.effective_base_url == url

    def test_alibaba_cn_custom_endpoint_keeps_explicit_credentials(self):
        mc = ModelConfig(provider="alibaba-cn", api_key="sk-test", base_url="https://example.org/v1")
        assert mc.effective_provider == "custom:alibaba-cn"
        assert mc.effective_base_url == "https://example.org/v1"

    def test_alibaba_cn_without_api_key_preserved(self):
        """When provider is 'alibaba-cn' without api_key, preserve as-is."""
        mc = ModelConfig(provider="alibaba-cn")
        assert mc.effective_provider == "alibaba-cn"

    def test_dashscope_alias_uses_china_catalog(self):
        mc = ModelConfig(provider="dashscope-cn", api_key="sk-test")
        assert mc.effective_provider == "alibaba-cn"
        assert mc.effective_base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"


class TestModelConfigEffectiveBaseUrl:
    """Tests for ModelConfig.effective_base_url property."""

    def test_explicit_base_url_returned(self):
        """When base_url is set, return it as-is."""
        mc = ModelConfig(
            provider="alibaba-cn",
            base_url="https://my-proxy.com/v1"
        )
        assert mc.effective_base_url == "https://my-proxy.com/v1"

    def test_alibaba_cn_default_base_url(self):
        """When provider is 'alibaba-cn' without base_url, return default China endpoint."""
        mc = ModelConfig(provider="alibaba-cn")
        assert mc.effective_base_url == "https://dashscope.aliyuncs.com/compatible-mode/v1"

    def test_unknown_provider_no_default(self):
        """When provider has no default, return empty string."""
        mc = ModelConfig(provider="unknown-provider")
        assert mc.effective_base_url == ""

    def test_empty_base_url_returns_empty(self):
        """When base_url is empty and provider has no default, return empty."""
        mc = ModelConfig(provider="openrouter", base_url="")
        assert mc.effective_base_url == ""


class TestWorkspaceConfig:
    def test_defaults(self):
        wc = WorkspaceConfig()
        assert "screenshots" in wc.screenshot_dir
        assert "weights" in wc.weights_dir
        assert wc.screenshot_max_dim == 1366


# ── from_yaml ────────────────────────────────────────────────────────


class TestFromYaml:
    def test_preserve_local_hermes_network_settings_on_dashboard_save(self):
        path = Config().config_path
        security = {"fake_ip_ranges": ["198.18.0.0/16"], "allow_private_urls": False}
        path.write_text(yaml.safe_dump({"security": security}), encoding="utf-8")
        cfg = Config.from_yaml(str(path))
        assert "security" not in cfg.to_dict()
        cfg.update_from_dict({"language": "en", "security": {"allow_private_urls": True}})
        cfg.save()
        assert yaml.safe_load(path.read_text(encoding="utf-8"))["security"] == security

    def test_full(self):
        path = _write_yaml("""
model:
  default: "gpt-4"
  provider: "openai"
  base_url: "https://api.openai.com/v1"
  api_key: "sk-test"
  max_tokens: 64000
  context_length: 128000
workspace:
  screenshot_dir: "./ss"
  weights_dir: "./w"
""")
        try:
            cfg = Config.from_yaml(path)
        finally:
            os.unlink(path)

        assert cfg.model.default == "gpt-4"
        assert cfg.model.provider == "openai"
        assert cfg.model.api_key == "sk-test"
        assert cfg.model.max_tokens == 64000
        assert cfg.model.context_length == 128000

    def test_unknown_keys_ignored(self):
        path = _write_yaml("""
model:
  default: "gpt-4"
server:
  host: "127.0.0.1"
  bogus: 42
""")
        try:
            cfg = Config.from_yaml(path)
        finally:
            os.unlink(path)

        assert cfg.model.default == "gpt-4"

    def test_empty_data(self):
        path = _write_yaml("")
        try:
            cfg = Config.from_yaml(path)
        finally:
            os.unlink(path)
        assert cfg.apps == {}


# ── Config defaults ──────────────────────────────────────────────────


def test_config_defaults():
    cfg = Config()
    assert isinstance(cfg.model, ModelConfig)
    assert isinstance(cfg.workspace, WorkspaceConfig)
    assert cfg.apps == {}


def test_apps_access():
    cfg = Config()
    cfg.apps["myapp"] = AppConfig(app_path=r"D:\my.exe")
    assert cfg.apps["myapp"].app_path == r"D:\my.exe"
    assert cfg.apps["myapp"].app_name == "my.exe"


# ── Apps persistence ──────────────────────────────────────────────────


def test_save_and_load_apps(tmp_path, monkeypatch):
    """Apps are persisted to apps.json and can be reloaded."""
    import json
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    cfg.apps["test"] = AppConfig(
        name="test",
        app_path=r"C:\test.exe",
        launcher_path=r"C:\launcher.exe",
        launch_timeout=90,
    )
    cfg._save_apps()

    assert apps_file.exists()
    data = json.loads(apps_file.read_text())
    assert "test" in data
    assert data["test"]["app_path"] == r"C:\test.exe"
    assert data["test"]["launcher_path"] == r"C:\launcher.exe"
    assert data["test"]["launch_timeout"] == 90

    # Load into a new config
    cfg2 = Config()
    cfg2.load_apps()
    assert "test" in cfg2.apps
    assert cfg2.apps["test"].app_path == r"C:\test.exe"
    assert cfg2.apps["test"].launcher_path == r"C:\launcher.exe"
    assert cfg2.apps["test"].launch_timeout == 90


def test_register_app_persists(tmp_path, monkeypatch):
    """register_app() persists to apps.json."""
    import json
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    cfg.register_app("myapp", r"D:\my.exe")

    assert "myapp" in cfg.apps
    assert apps_file.exists()
    data = json.loads(apps_file.read_text())
    assert data["myapp"]["app_path"] == r"D:\my.exe"


def test_delete_app_persists(tmp_path, monkeypatch):
    """delete_app() removes from apps.json."""
    import json
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    cfg.register_app("app1", r"D:\a1.exe")
    cfg.register_app("app2", r"D:\a2.exe")
    assert apps_file.exists()

    cfg.delete_app("app1")
    data = json.loads(apps_file.read_text())
    assert "app1" not in data
    assert "app2" in data
    assert "app1" not in cfg.apps
    assert "app2" in cfg.apps


def test_update_app_persists(tmp_path, monkeypatch):
    """update_app() persists changes to apps.json."""
    import json
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    cfg.register_app("test", r"D:\old.exe")

    cfg.update_app("test", app_path=r"D:\new.exe", launch_timeout=60)
    data = json.loads(apps_file.read_text())
    assert data["test"]["app_path"] == r"D:\new.exe"
    assert data["test"]["launch_timeout"] == 60
    assert cfg.apps["test"].app_path == r"D:\new.exe"


def test_register_app_with_launcher_path(tmp_path, monkeypatch):
    """register_app() persists launcher_path separately from app_path."""
    import json
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    ac = cfg.register_app(
        "myapp",
        r"D:\game\app.exe",
        launcher_path=r"D:\launcher\start.exe",
        launch_timeout=60,
    )

    assert ac.app_path == r"D:\game\app.exe"
    assert ac.launcher_path == r"D:\launcher\start.exe"
    assert ac.launch_timeout == 60

    data = json.loads(apps_file.read_text())
    assert data["myapp"]["app_path"] == r"D:\game\app.exe"
    assert data["myapp"]["launcher_path"] == r"D:\launcher\start.exe"
    assert data["myapp"]["launch_timeout"] == 60


def test_register_app_launcher_path_defaults_none(tmp_path, monkeypatch):
    """register_app() without launcher_path sets it to None, not app_path."""
    import json
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    ac = cfg.register_app("myapp", r"D:\game\app.exe")

    assert ac.launcher_path is None
    assert ac.launcher_path != ac.app_path

    data = json.loads(apps_file.read_text())
    assert data["myapp"]["launcher_path"] is None


def test_register_app_roundtrip_preserves_launcher_path(tmp_path, monkeypatch):
    """Bug regression: register → reload must preserve distinct launcher_path."""
    apps_file = tmp_path / "apps.json"
    monkeypatch.setattr("enikk.config.CUSTOM_APPS_FILE", apps_file)

    cfg = Config()
    cfg.register_app(
        "mygame",
        r"D:\game\app.exe",
        launcher_path=r"D:\launcher\start.exe",
    )

    # Simulate restart: new Config instance loads from disk
    cfg2 = Config()
    cfg2.load_apps()
    ac = cfg2.apps["mygame"]
    assert ac.app_path == r"D:\game\app.exe"
    assert ac.launcher_path == r"D:\launcher\start.exe"
    assert ac.launcher_path != ac.app_path


def test_to_dict_excludes_apps():
    """to_dict() should not include apps (they're stored separately)."""
    cfg = Config()
    cfg.apps["test"] = AppConfig(app_path=r"D:\test.exe")
    d = cfg.to_dict()
    assert "apps" not in d
    assert "model" in d
