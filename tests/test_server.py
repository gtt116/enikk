"""Unit tests for enikk.server module."""
from __future__ import annotations

import json
from unittest.mock import AsyncMock, Mock, patch

import httpx
import pytest
from fastapi.testclient import TestClient

from enikk.server import create_app


# ── Helpers ─────────────────────────────────────────────────────────────

def _make_eternity():
    """Create a minimal mock Eternity."""
    eternity = Mock()
    eternity.list_sessions = Mock(return_value=[])
    eternity.create_session = Mock(return_value="session-123")
    eternity.steer_session = Mock(return_value=True)
    eternity.stop_session = Mock(return_value=True)
    eternity.delete_session = Mock(return_value=True)
    eternity.rename_session = Mock(return_value=True)
    eternity.get_session_messages = Mock(return_value={"messages": [], "has_more": False})
    eternity.get_session_stream = AsyncMock(return_value=iter([]))
    eternity.config = Mock()
    eternity.config.workspace = Mock()
    eternity.config.workspace.screenshot_dir = "/tmp/screenshots"
    eternity.config.model = Mock()
    eternity.config.model.default = ""
    eternity.config.model.provider = ""
    eternity.config.model.context_length = 0
    return eternity


@pytest.fixture
def client():
    """Create a test client with mocked Eternity."""
    eternity = _make_eternity()
    app = create_app(eternity)
    return TestClient(app), eternity


# ── Tests: Health endpoint ──────────────────────────────────────────────

class TestHealth:
    """Test /health endpoint."""

    def test_health_check(self, client):
        c, _ = client
        response = c.get("/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}


@pytest.mark.parametrize(("provider", "url", "model", "path"), [
    ("commandcode-anthropic", "https://api.commandcode.ai/provider/v1", "test-model", "/provider/v1/messages"),
    ("commandcode-claude", "", "test-model", "/provider/v1/messages"),
    ("commandcode", "", "test-model", "/provider/v1/chat/completions"),
    ("commandcode-anthropic", "https://example.test/v1", "test-model", "/v1/chat/completions"),
    ("copilot", "", "gpt-5.4", "/responses"),
    ("copilot", "https://api.githubcopilot.com", "gpt-5-mini", "/chat/completions"),
    ("copilot", "https://example.test/v1", "gpt-5.4", "/v1/chat/completions"),
    ("custom", "https://example.test/anthropic", "test-model", "/anthropic/v1/messages"),
    ("custom", "https://example.test/v1", "test-model", "/v1/chat/completions"),
    ("custom", "https://api.openai.com/v1", "test-model", "/v1/responses"),
])
def test_model_connection_uses_provider_protocol(client, monkeypatch, provider, url, model, path):
    http, _ = client
    requests = []

    def respond(self, request):
        requests.append(request)
        return httpx.Response(200, json={})

    async def respond_async(self, request):
        return respond(self, request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", respond)
    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", respond_async)
    response = http.post("/api/model/test", json={
        "provider": provider, "base_url": url, "api_key": "test-key", "default": model,
    })
    assert response.status_code == 200
    assert response.json()["status"] == "success"
    request, = requests
    assert request.method == "POST"
    assert request.url.path == path
    assert json.loads(request.content)["model"] == model
    if path.startswith("/provider/"):
        assert request.url.host == "api.commandcode.ai"
        assert request.headers["authorization"] == "Bearer test-key"
        assert "x-api-key" not in request.headers


def test_model_connection_requires_credentials_and_model(client):
    http, _ = client
    assert http.get("/api/model/test").status_code == 405
    for data in ({"default": "test-model"}, {"api_key": "test-key"}):
        result = http.post("/api/model/test", json=data).json()
        assert result["status"] == "failed"
        assert "required" in result["message"]


def test_providers_list_canonical_dashscope_regions_once(client):
    from hermes_cli.auth import PROVIDER_REGISTRY

    http, eternity = client
    eternity.config.model.provider = "dashscope-cn"
    response = http.get("/api/providers")
    assert response.status_code == 200
    providers = response.json()["providers"]
    names = [row["name"] for row in providers]
    assert len(names) == len(set(names))
    assert "dashscope-cn" not in names and "alibaba-cloud-cn" not in names
    assert names[-1] == "custom"
    for row in providers[:-1]:
        cfg = PROVIDER_REGISTRY[row["name"]]
        assert row["name"] == cfg.id
        assert row["display_name"] == cfg.name
        assert cfg.auth_type == "api_key"
    for name, host in [("alibaba", "dashscope-intl"), ("alibaba-cn", "dashscope")]:
        row = providers[names.index(name)]
        assert row["builtin"] is True
        assert row["base_url"] == f"https://{host}.aliyuncs.com/compatible-mode/v1"
    assert http.post("/api/providers").status_code == 405
    paths = http.get("/openapi.json").json()["paths"]
    assert "get" in paths["/api/providers"]
    assert "post" in paths["/api/model/test"]


def test_dashboard_resolves_saved_provider_alias_without_changing_config(client):
    from enikk.config import Config

    http, eternity = client
    eternity.config = Config()
    eternity.config.model.provider = "dashscope-cn"
    assert http.get("/api/config").json()["model"]["provider"] == "alibaba-cn"
    assert eternity.config.model.provider == "dashscope-cn"


# ── Tests: Sessions list ────────────────────────────────────────────────

class TestListSessions:
    """Test GET /api/sessions endpoint."""

    def test_list_sessions_empty(self, client):
        c, eternity = client
        response = c.get("/api/sessions")
        assert response.status_code == 200
        assert response.json() == []
        eternity.list_sessions.assert_called_once_with(limit=20, offset=0)

    def test_list_sessions_with_pagination(self, client):
        c, eternity = client
        eternity.list_sessions.return_value = [
            {"id": "s1", "task": "test1"},
            {"id": "s2", "task": "test2"},
        ]
        response = c.get("/api/sessions?limit=10&offset=5")
        assert response.status_code == 200
        assert len(response.json()) == 2
        eternity.list_sessions.assert_called_once_with(limit=10, offset=5)

    def test_list_sessions_invalid_limit(self, client):
        c, _ = client
        response = c.get("/api/sessions?limit=0")
        assert response.status_code == 422  # Validation error

    def test_list_sessions_limit_too_high(self, client):
        c, _ = client
        response = c.get("/api/sessions?limit=200")
        assert response.status_code == 422


# ── Tests: Session stats ────────────────────────────────────────────────

class TestSessionStats:
    """Test GET /api/sessions/{id}/stats endpoint."""

    def test_stats_returns_snapshot(self, client):
        c, eternity = client
        eternity.get_session_stats = Mock(return_value={"api_calls": 2, "llm_ms": 1500})
        response = c.get("/api/sessions/s1/stats")
        assert response.status_code == 200
        assert response.json() == {"api_calls": 2, "llm_ms": 1500}
        eternity.get_session_stats.assert_called_once_with("s1")

    def test_stats_404_when_unknown(self, client):
        c, eternity = client
        eternity.get_session_stats = Mock(return_value=None)
        response = c.get("/api/sessions/nope/stats")
        assert response.status_code == 404


# ── Tests: Create session ───────────────────────────────────────────────

class TestCreateSession:
    """Test POST /api/sessions endpoint."""

    def test_create_session(self, client):
        c, eternity = client
        response = c.post("/api/sessions", json={"task": "test task"})
        assert response.status_code == 200
        assert response.json() == {"session_id": "session-123"}
        eternity.create_session.assert_called_once_with(task="test task")

    def test_create_session_missing_task(self, client):
        c, _ = client
        response = c.post("/api/sessions", json={})
        assert response.status_code == 422

    def test_create_session_empty_task(self, client):
        c, eternity = client
        response = c.post("/api/sessions", json={"task": ""})
        assert response.status_code == 200
        eternity.create_session.assert_called_once_with(task="")


# ── Tests: Steer session ────────────────────────────────────────────────

class TestSteerSession:
    """Test POST /api/sessions/{id}/steer endpoint."""

    def test_steer_session_success(self, client):
        c, eternity = client
        response = c.post("/api/sessions/session-123/steer", json={"message": "continue"})
        assert response.status_code == 200
        assert response.json() == {"status": "steered"}
        eternity.steer_session.assert_called_once_with("session-123", "continue")

    def test_steer_session_not_found(self, client):
        c, eternity = client
        eternity.steer_session.return_value = False
        response = c.post("/api/sessions/unknown/steer", json={"message": "test"})
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_steer_session_missing_message(self, client):
        c, _ = client
        response = c.post("/api/sessions/session-123/steer", json={})
        assert response.status_code == 422


# ── Tests: Stop session ─────────────────────────────────────────────────

class TestStopSession:
    """Test POST /api/sessions/{id}/stop endpoint."""

    def test_stop_session_success(self, client):
        c, eternity = client
        response = c.post("/api/sessions/session-123/stop")
        assert response.status_code == 200
        assert response.json() == {"status": "stopped"}
        eternity.stop_session.assert_called_once_with("session-123")

    def test_stop_session_not_found(self, client):
        c, eternity = client
        eternity.stop_session.return_value = False
        response = c.post("/api/sessions/unknown/stop")
        assert response.status_code == 404


# ── Tests: Delete session ───────────────────────────────────────────────

class TestDeleteSession:
    """Test DELETE /api/sessions/{id} endpoint."""

    def test_delete_session_success(self, client):
        c, eternity = client
        response = c.delete("/api/sessions/session-123")
        assert response.status_code == 200
        assert response.json() == {"status": "deleted"}
        eternity.delete_session.assert_called_once_with("session-123")

    def test_delete_session_not_found(self, client):
        c, eternity = client
        eternity.delete_session.return_value = False
        response = c.delete("/api/sessions/unknown")
        assert response.status_code == 404


# ── Tests: Rename session ───────────────────────────────────────────────

class TestRenameSession:
    """Test PATCH /api/sessions/{id} endpoint."""

    def test_rename_session_success(self, client):
        c, eternity = client
        response = c.patch("/api/sessions/session-123", json={"title": "New Title"})
        assert response.status_code == 200
        assert response.json() == {"status": "renamed"}
        eternity.rename_session.assert_called_once_with("session-123", "New Title")

    def test_rename_session_not_found(self, client):
        c, eternity = client
        eternity.rename_session.return_value = False
        response = c.patch("/api/sessions/unknown", json={"title": "New Title"})
        assert response.status_code == 404
        assert "not found" in response.json()["detail"].lower()

    def test_rename_session_duplicate_title(self, client):
        c, eternity = client
        eternity.rename_session.side_effect = ValueError("Title 'Foo' is already in use by session abc")
        response = c.patch("/api/sessions/session-123", json={"title": "Foo"})
        assert response.status_code == 400
        assert "already in use" in response.json()["detail"]

    def test_rename_session_title_too_long(self, client):
        c, _ = client
        long_title = "A" * 101
        response = c.patch("/api/sessions/session-123", json={"title": long_title})
        assert response.status_code == 422

    def test_rename_session_empty_title(self, client):
        c, _ = client
        response = c.patch("/api/sessions/session-123", json={"title": ""})
        assert response.status_code == 422

    def test_rename_session_whitespace_title(self, client):
        c, _ = client
        response = c.patch("/api/sessions/session-123", json={"title": "   "})
        assert response.status_code == 422

    def test_rename_session_missing_title(self, client):
        c, _ = client
        response = c.patch("/api/sessions/session-123", json={})
        assert response.status_code == 422


# ── Tests: Get session messages ─────────────────────────────────────────

class TestGetSessionMessages:
    """Test GET /api/sessions/{id}/messages endpoint."""

    def test_get_messages_empty(self, client):
        c, eternity = client
        response = c.get("/api/sessions/session-123/messages")
        assert response.status_code == 200
        assert response.json() == {"messages": [], "has_more": False}
        eternity.get_session_messages.assert_called_once_with(
            "session-123", limit=100, before_id=None
        )

    def test_get_messages_with_pagination(self, client):
        c, eternity = client
        eternity.get_session_messages.return_value = {
            "messages": [{"id": 1, "content": "test"}],
            "has_more": True,
        }
        response = c.get("/api/sessions/session-123/messages?limit=50&before_id=10")
        assert response.status_code == 200
        data = response.json()
        assert len(data["messages"]) == 1
        assert data["has_more"] is True
        eternity.get_session_messages.assert_called_once_with(
            "session-123", limit=50, before_id="10"
        )

    def test_get_messages_invalid_limit(self, client):
        c, _ = client
        response = c.get("/api/sessions/session-123/messages?limit=0")
        assert response.status_code == 422

    def test_get_messages_limit_too_high(self, client):
        c, _ = client
        response = c.get("/api/sessions/session-123/messages?limit=600")
        assert response.status_code == 422


# ── Tests: Stream session ───────────────────────────────────────────────

class TestStreamSession:
    """Test GET /api/sessions/{id}/stream endpoint."""

    def test_stream_session_empty(self, client):
        c, eternity = client

        async def empty_stream(session_id):
            return
            yield  # Make it an async generator

        eternity.get_session_stream = empty_stream

        with c.stream("GET", "/api/sessions/session-123/stream") as response:
            assert response.status_code == 200
            assert response.headers["content-type"] == "text/event-stream; charset=utf-8"
            # Read all chunks
            chunks = list(response.iter_lines())
            assert len(chunks) == 0

    def test_stream_session_with_events(self, client):
        c, eternity = client

        async def mock_stream(session_id):
            yield {"event": "delta", "data": {"text": "hello"}}
            yield {"event": "session", "data": {"status": "completed"}}

        eternity.get_session_stream = mock_stream

        with c.stream("GET", "/api/sessions/session-123/stream") as response:
            assert response.status_code == 200
            chunks = list(response.iter_lines())
            assert len(chunks) >= 2
            # Parse first event
            first_line = chunks[0]
            assert first_line.startswith("data: ")
            event = json.loads(first_line[6:])
            assert event["event"] == "delta"
            assert event["data"]["text"] == "hello"

    def test_stream_session_error_handling(self, client):
        c, eternity = client

        async def error_stream(session_id):
            raise RuntimeError("Test error")
            yield  # Never reached

        eternity.get_session_stream = error_stream

        with c.stream("GET", "/api/sessions/session-123/stream") as response:
            assert response.status_code == 200
            chunks = list(response.iter_lines())
            # Should have error event
            assert len(chunks) >= 1
            error_line = chunks[0]
            assert error_line.startswith("data: ")
            event = json.loads(error_line[6:])
            assert event["event"] == "error"
            assert "Test error" in event["data"]["message"]


# ── Tests: Serve images ─────────────────────────────────────────────────

class TestServeImages:
    """Test GET /api/images endpoint."""

    def test_serve_image_success(self, client, tmp_path):
        c, eternity = client
        # Create a test image
        img_path = tmp_path / "test.png"
        img_path.write_bytes(b"fake image data")

        # Update screenshot_dir to tmp_path
        eternity.config.workspace.screenshot_dir = str(tmp_path)

        response = c.get(f"/api/images?path={img_path}")
        assert response.status_code == 200
        assert response.content == b"fake image data"

    def test_serve_image_path_traversal_blocked(self, client):
        c, _ = client
        # Try to access file outside screenshot_dir
        response = c.get("/api/images?path=/etc/passwd")
        assert response.status_code == 403
        assert "access denied" in response.json()["detail"].lower()

    def test_serve_image_not_found(self, client, tmp_path):
        c, eternity = client
        eternity.config.workspace.screenshot_dir = str(tmp_path)

        response = c.get(f"/api/images?path={tmp_path}/nonexistent.png")
        assert response.status_code == 404

    def test_serve_image_missing_path(self, client):
        c, _ = client
        response = c.get("/api/images")
        assert response.status_code == 422


# ── Tests: Open directory ───────────────────────────────────────────────

class TestOpenDir:
    """Test GET /api/open_dir endpoint."""

    def test_open_home_dir(self, client, tmp_path):
        c, _ = client
        with patch("enikk.server.enikk_home", return_value=tmp_path):
            with patch("platform.system", return_value="Linux"):
                with patch("subprocess.run") as mock_run:
                    response = c.get("/api/open_dir?name=home")
                    assert response.status_code == 200
                    assert response.json()["status"] == "opened"
                    assert response.json()["path"] == str(tmp_path)
                    mock_run.assert_called_once()

    def test_open_logs_dir(self, client, tmp_path):
        c, _ = client
        logs_dir = tmp_path / "logs"
        with patch("enikk.server.enikk_home", return_value=tmp_path):
            with patch("platform.system", return_value="Linux"):
                with patch("subprocess.run") as mock_run:
                    response = c.get("/api/open_dir?name=logs")
                    assert response.status_code == 200
                    assert response.json()["path"] == str(logs_dir)
                    assert logs_dir.exists()
                    mock_run.assert_called_once()

    def test_open_dir_windows(self, client, tmp_path):
        c, _ = client
        with patch("enikk.server.enikk_home", return_value=tmp_path):
            with patch("platform.system", return_value="Windows"):
                with patch("os.startfile") as mock_start:
                    response = c.get("/api/open_dir?name=home")
                    assert response.status_code == 200
                    mock_start.assert_called_once_with(str(tmp_path))

    def test_open_dir_unknown_name(self, client):
        c, _ = client
        response = c.get("/api/open_dir?name=unknown")
        assert response.status_code == 400
        assert "unknown directory" in response.json()["detail"].lower()

    def test_open_dir_missing_name(self, client):
        c, _ = client
        response = c.get("/api/open_dir")
        assert response.status_code == 400


# ── Tests: Static files ─────────────────────────────────────────────────

class TestStaticFiles:
    """Test static file serving."""

    def test_index_serves_frontend(self, client):
        c, _ = client
        response = c.get("/")
        assert response.status_code == 200
        assert "t('chat.agent_mode')" in response.text
        assert "t('chat.service_mode')" in response.text
        assert '#set-up-the-enikk-skill-for-an-external-agent' in response.text

    def test_static_mount(self, client):
        c, _ = client
        # Try to access a static file (may 404 if file doesn't exist)
        response = c.get("/static/nonexistent.js")
        assert response.status_code in (200, 404)


# ── Tests: Apps API ──────────────────────────────────────────────────


class TestApps:
    """Test /api/apps endpoints."""

    def test_register_app_with_launcher_path(self, client):
        """POST /api/apps passes launcher_path to register_app, not app_path."""
        c, eternity = client
        from enikk.config import AppConfig

        def fake_register(name, exe_path, launcher_path=None, launch_timeout=120):
            ac = AppConfig(
                name=name, app_path=exe_path,
                launcher_path=launcher_path, launch_timeout=launch_timeout,
            )
            eternity.config.apps[name] = ac
            return ac

        eternity.config.register_app = fake_register
        eternity.config.apps = {}

        response = c.post("/api/apps", json={
            "name": "mygame",
            "app_path": r"D:\game\app.exe",
            "launcher_path": r"D:\launcher\start.exe",
            "launch_timeout": 60,
        })
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "registered"
        assert data["app"]["app_path"] == r"D:\game\app.exe"
        assert data["app"]["launcher_path"] == r"D:\launcher\start.exe"
        assert data["app"]["launch_timeout"] == 60

    def test_register_app_launcher_path_null_by_default(self, client):
        """POST /api/apps without launcher_path sets it to null, not app_path."""
        c, eternity = client
        from enikk.config import AppConfig

        def fake_register(name, exe_path, launcher_path=None, launch_timeout=120):
            ac = AppConfig(
                name=name, app_path=exe_path,
                launcher_path=launcher_path, launch_timeout=launch_timeout,
            )
            eternity.config.apps[name] = ac
            return ac

        eternity.config.register_app = fake_register
        eternity.config.apps = {}

        response = c.post("/api/apps", json={
            "name": "mygame",
            "app_path": r"D:\game\app.exe",
        })
        assert response.status_code == 200
        assert response.json()["app"]["launcher_path"] is None

    def test_update_app(self, client):
        """PUT /api/apps/{name} updates launcher_path."""
        c, eternity = client
        from enikk.config import AppConfig

        ac = AppConfig(name="mygame", app_path=r"D:\old.exe", launcher_path=r"D:\old_launcher.exe")
        eternity.config.apps = {"mygame": ac}

        def fake_update(name, **kwargs):
            for k, v in kwargs.items():
                if hasattr(eternity.config.apps[name], k):
                    setattr(eternity.config.apps[name], k, v)
            return eternity.config.apps[name]

        eternity.config.update_app = fake_update

        response = c.put("/api/apps/mygame", json={
            "app_path": r"D:\new.exe",
            "launcher_path": r"D:\new_launcher.exe",
        })
        assert response.status_code == 200
        data = response.json()
        assert data["app"]["app_path"] == r"D:\new.exe"
        assert data["app"]["launcher_path"] == r"D:\new_launcher.exe"

    def test_list_apps(self, client):
        """GET /api/apps returns all registered apps with correct fields."""
        c, eternity = client
        from enikk.config import AppConfig

        eternity.config.apps = {
            "game1": AppConfig(name="game1", app_path=r"D:\a.exe", launcher_path=r"D:\l.exe"),
            "game2": AppConfig(name="game2", app_path=r"D:\b.exe"),
        }

        response = c.get("/api/apps")
        assert response.status_code == 200
        apps = {a["name"]: a for a in response.json()["apps"]}
        assert apps["game1"]["launcher_path"] == r"D:\l.exe"
        assert apps["game2"]["launcher_path"] is None


# ── Tests: Status endpoint ──────────────────────────────────────────────

class TestStatus:
    """Test /api/status endpoint."""

    def test_status_includes_cron_enabled_with_jobs(self, client):
        """Status returns cron job count when enabled."""
        c, eternity = client
        eternity.config.cron = Mock()
        eternity.config.cron.enabled = True
        eternity.get_icon_finder_available = Mock(return_value=False)
        eternity.get_icon_finder_dml_enabled = Mock(return_value=False)
        eternity.get_ocr_available = Mock(return_value=False)
        eternity.get_ocr_dml_enabled = Mock(return_value=False)

        from enikk.cron.store import CronJob
        mock_jobs = [
            CronJob(id="a", name="Job 1", prompt="test", schedule={}, schedule_display="",
                    repeat={}, enabled=True, state="scheduled", deliver="im",
                    created_at="", next_run_at=None, last_run_at=None,
                    last_status=None, last_error=None),
            CronJob(id="b", name="Job 2", prompt="test", schedule={}, schedule_display="",
                    repeat={}, enabled=True, state="scheduled", deliver="im",
                    created_at="", next_run_at=None, last_run_at=None,
                    last_status=None, last_error=None),
        ]

        with patch("enikk.server.cron_list", return_value=mock_jobs):
            response = c.get("/api/status")

        assert response.status_code == 200
        cron = response.json()["cron"]
        assert cron["enabled"] is True
        assert cron["job_count"] == 2
        assert "2 active job(s)" in cron["message"]

    def test_status_cron_disabled(self, client):
        """Status shows cron disabled when config says so."""
        c, eternity = client
        eternity.config.cron = Mock()
        eternity.config.cron.enabled = False
        eternity.get_icon_finder_available = Mock(return_value=False)
        eternity.get_icon_finder_dml_enabled = Mock(return_value=False)
        eternity.get_ocr_available = Mock(return_value=False)
        eternity.get_ocr_dml_enabled = Mock(return_value=False)

        with patch("enikk.server.cron_list", return_value=[]):
            response = c.get("/api/status")

        assert response.status_code == 200
        cron = response.json()["cron"]
        assert cron["enabled"] is False
        assert cron["job_count"] == 0
        assert "disabled" in cron["message"].lower()

    def test_status_cron_no_jobs(self, client):
        """Status shows 0 jobs when enabled but empty."""
        c, eternity = client
        eternity.config.cron = Mock()
        eternity.config.cron.enabled = True
        eternity.get_icon_finder_available = Mock(return_value=False)
        eternity.get_icon_finder_dml_enabled = Mock(return_value=False)
        eternity.get_ocr_available = Mock(return_value=False)
        eternity.get_ocr_dml_enabled = Mock(return_value=False)

        with patch("enikk.server.cron_list", return_value=[]):
            response = c.get("/api/status")

        assert response.status_code == 200
        cron = response.json()["cron"]
        assert cron["enabled"] is True
        assert cron["job_count"] == 0

