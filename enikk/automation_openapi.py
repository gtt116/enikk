"""Agent-facing OpenAPI document for Enikk's local automation HTTP API."""
from __future__ import annotations

import copy
import json
import os
import secrets
from pathlib import Path
from typing import Any

from fastapi import FastAPI


AUTOMATION_TAG = "automation"
AUTOMATION_SPEC_FILENAME = "automation-openapi.json"
BEARER_SCHEME = "enikkBearerAuth"

def _references(value: Any, result: set[tuple[str, str]]) -> None:
    """Collect local components references from one JSON value."""
    if isinstance(value, dict):
        ref = value.get("$ref")
        if isinstance(ref, str):
            parts = ref.split("/")
            if len(parts) == 4 and parts[0] == "#" and parts[1] == "components":
                result.add((parts[2], parts[3]))
        for child in value.values():
            _references(child, result)
    elif isinstance(value, list):
        for child in value:
            _references(child, result)


def _prune_components(spec: dict[str, Any]) -> None:
    """Keep only components reachable from the selected automation paths."""
    components = spec.get("components")
    if not isinstance(components, dict):
        return

    pending: set[tuple[str, str]] = set()
    _references(spec.get("paths", {}), pending)
    used: dict[str, set[str]] = {}
    seen: set[tuple[str, str]] = set()
    while pending:
        section, name = pending.pop()
        if (section, name) in seen:
            continue
        seen.add((section, name))
        entries = components.get(section)
        if not isinstance(entries, dict) or name not in entries:
            continue
        used.setdefault(section, set()).add(name)
        _references(entries[name], pending)

    pruned: dict[str, Any] = {}
    for section, entries in components.items():
        if not isinstance(entries, dict):
            continue
        kept = {name: entries[name] for name in entries if name in used.get(section, set())}
        if kept:
            pruned[section] = kept
    spec["components"] = pruned


def build_automation_openapi(
    app: FastAPI,
    *,
    server_url: str | None = None,
    runtime_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Build the agent-facing subset of FastAPI's generated OpenAPI document."""
    spec = copy.deepcopy(app.openapi())

    paths: dict[str, Any] = {}
    for route_path, item in spec.get("paths", {}).items():
        operations = {
            method: operation
            for method, operation in item.items()
            if isinstance(operation, dict) and AUTOMATION_TAG in operation.get("tags", [])
        }
        if operations:
            paths[route_path] = operations
    spec["paths"] = paths
    _prune_components(spec)

    info = spec.setdefault("info", {})
    info["title"] = "Enikk Automation API"
    spec["components"].setdefault("securitySchemes", {})[BEARER_SCHEME] = {
        "type": "http",
        "scheme": "bearer",
        "description": "Token from automation-runtime.json. Never place the literal token in this document or logs.",
    }

    for item in paths.values():
        for operation in item.values():
            operation["security"] = [{BEARER_SCHEME: []}]
            # EnvelopeRoute turns request validation into the ordinary 400 error envelope,
            # so FastAPI's generated 422 response does not describe this API.
            operation.get("responses", {}).pop("422", None)

    if server_url is not None:
        spec["servers"] = [{"url": server_url.rstrip("/")}]
    else:
        spec.pop("servers", None)

    runtime = os.fspath(runtime_path) if runtime_path is not None else "automation-runtime.json"
    spec["x-enikk-authentication"] = {
        "runtimeFile": runtime,
        "description": "Read port, token, pid, and protocols from the runtime file. The token is a secret.",
        "headers": {
            "Authorization": "Bearer <runtime.token>",
            "X-Enikk-Protocol": "<runtime.protocols[0]>",
            "X-Enikk-Pid": "<runtime.pid>",
            "X-Enikk-Session": "<Windows session id of the calling process>",
            "X-Enikk-Timeout": "Optional request timeout in seconds (default 120)",
        },
        "legacyHeader": "X-Enikk-Version may replace X-Enikk-Protocol for legacy clients.",
    }
    return spec


def write_automation_openapi(
    path: str | os.PathLike[str],
    app: FastAPI,
    *,
    server_url: str,
    runtime_path: str | os.PathLike[str] | None = None,
) -> dict[str, Any]:
    """Atomically write the filtered automation OpenAPI document to disk."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    spec = build_automation_openapi(app, server_url=server_url, runtime_path=runtime_path)
    temporary = destination.with_name(
        f".{destination.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp",
    )
    try:
        with temporary.open("x", encoding="utf-8", newline="\n") as handle:
            json.dump(spec, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return spec
