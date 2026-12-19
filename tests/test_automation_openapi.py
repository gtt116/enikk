"""Contract tests for the agent-facing automation OpenAPI document."""
from __future__ import annotations

import json
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from enikk.automation_openapi import (
    AUTOMATION_SPEC_FILENAME,
    BEARER_SCHEME,
    write_automation_openapi,
)
from enikk.server import create_app


TOKEN = "ab" * 32
AUTOMATION_PATHS = {
    "/api/windows",
    "/api/observe/capture",
    "/api/observe/analyze",
    "/api/action/click",
    "/api/action/move",
    "/api/action/scroll",
    "/api/action/swipe",
    "/api/action/press-key",
    "/api/action/hotkey",
    "/api/action/type-text",
}


@pytest.fixture
def automation_app():
    controller = Mock()
    controller.list_windows.return_value = {"windows": []}
    controller.observe.return_value = {}
    controller.action.return_value = {}
    eternity = Mock()
    eternity.config.language = "en"
    return create_app(eternity, automation=controller, automation_token=TOKEN)


def test_automation_openapi_is_filtered_and_self_describing(automation_app):
    client = TestClient(automation_app, base_url="http://127.0.0.1:8080")
    response = client.get("/api/automation/openapi.json")

    assert response.status_code == 200
    assert TOKEN not in response.text
    spec = response.json()
    assert spec["openapi"].startswith("3.1")
    assert spec["info"]["title"] == "Enikk Automation API"
    assert spec["servers"] == [{"url": "http://127.0.0.1:8080"}]
    assert set(spec["paths"]) == AUTOMATION_PATHS

    operation_ids = {
        method
        for path in spec["paths"].values()
        for operation in path.values()
        for method in [operation["operationId"]]
    }
    assert len(operation_ids) == len(AUTOMATION_PATHS)
    assert all(operation_id.startswith("automation_") for operation_id in operation_ids)

    scheme = spec["components"]["securitySchemes"][BEARER_SCHEME]
    assert scheme["type"] == "http"
    assert scheme["scheme"] == "bearer"
    auth = spec["x-enikk-authentication"]
    assert auth["runtimeFile"].endswith("automation-runtime.json")
    assert set(auth["headers"]) == {
        "Authorization", "X-Enikk-Protocol", "X-Enikk-Pid", "X-Enikk-Session", "X-Enikk-Timeout",
    }

    for path in spec["paths"].values():
        for operation in path.values():
            assert operation["tags"] == ["automation"]
            assert operation["security"] == [{BEARER_SCHEME: []}]
            responses = operation["responses"]
            assert "422" not in responses
            assert {"200", "400", "401"} <= set(responses)
            assert responses["200"]["content"]["application/json"]["schema"]["$ref"] == (
                "#/components/schemas/AutomationSuccessResponse"
            )
            assert responses["400"]["content"]["application/json"]["schema"]["$ref"] == (
                "#/components/schemas/AutomationErrorResponse"
            )
    assert "AutomationSuccessResponse" in spec["components"]["schemas"]
    assert "AutomationErrorResponse" in spec["components"]["schemas"]

    parameters = {
        parameter["name"]: parameter
        for parameter in spec["paths"]["/api/windows"]["get"]["parameters"]
    }
    assert parameters["title"]["in"] == "query"
    assert parameters["exe"]["in"] == "query"
    assert parameters["x-enikk-pid"]["description"] == "PID published in automation-runtime.json."
    assert "x-enikk-session" in parameters


def test_automation_openapi_is_unavailable_without_automation():
    client = TestClient(create_app(Mock()), base_url="http://127.0.0.1:8080")
    assert client.get("/api/automation/openapi.json").status_code == 404


def test_write_automation_openapi_snapshot_has_no_secret_and_no_temp_file(tmp_path, automation_app):
    destination = tmp_path / "spec" / AUTOMATION_SPEC_FILENAME
    destination.parent.mkdir()
    destination.write_text("old", encoding="utf-8")
    spec = write_automation_openapi(
        destination,
        automation_app,
        server_url="http://127.0.0.1:4321/",
        runtime_path=tmp_path / "automation-runtime.json",
    )

    assert json.loads(destination.read_text(encoding="utf-8")) == spec
    assert spec["servers"] == [{"url": "http://127.0.0.1:4321"}]
    assert TOKEN not in destination.read_text(encoding="utf-8")
    assert [path.name for path in destination.parent.iterdir()] == [AUTOMATION_SPEC_FILENAME]
