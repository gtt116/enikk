"""Browser endpoints for Enikk's service-only dashboard."""
from __future__ import annotations

import os
import sys
from pathlib import Path
from time import monotonic
from typing import Annotated

from fastapi import APIRouter, Depends, Header, Path as PathParameter, Request, Response

from .automation import Automation, CallHistory, EnvelopeRoute
from .automation_runtime import AutomationError, require_interactive_desktop
from .automation_schema import ObservationRequest, WindowFilters
from .config import enikk_home
from .version import __version__


def _require_local_browser(request: Request, response: Response, x_enikk_webui: str = Header("")) -> None:
    # The service-only app also constrains the Host header. A foreign site cannot
    # add this header without a CORS preflight, which the app does not allow.
    if x_enikk_webui != "1" or request.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin":
        raise AutomationError("AUTH_FAILED", "Open the local Enikk dashboard to use this endpoint.")
    response.headers["Cache-Control"] = "no-store"


def create_service_ui_router(automation: Automation, history: CallHistory, language: str) -> APIRouter:
    router = APIRouter(route_class=EnvelopeRoute, dependencies=[Depends(_require_local_browser)])
    executable = Path(sys.executable)
    args = []
    if getattr(sys, "frozen", False):
        executable = executable.with_name("enikk-cli.exe")
    else:
        args.extend(["-m", "enikk"])
    if "ENIKK_HOME" in os.environ:
        args.extend(["--home-dir", str(enikk_home().resolve())])

    @router.get("")
    def service_status() -> dict:
        try:
            require_interactive_desktop()
        except AutomationError:
            desktop_available = False
        else:
            desktop_available = True
        return {"ok": True, "result": {
            "desktop_available": desktop_available,
            "version": __version__, "language": language,
            "command": str(executable), "args": args, "calls": history.snapshot(),
        }}

    @router.get("/windows")
    def list_windows() -> dict:
        require_interactive_desktop()
        windows = automation.list_windows(WindowFilters())["windows"]
        return {"ok": True, "result": {"windows": [
            {"hwnd": str(window["hwnd"]), "title": window["title"], "exe": window["exe"]}
            for window in windows
        ]}}

    @router.post("/windows/{hwnd}/preview")
    def preview_window(hwnd: Annotated[int, PathParameter(ge=1, le=2**64 - 1)]) -> dict:
        require_interactive_desktop()
        result = automation.observe("analyze", ObservationRequest(hwnd=hwnd, include_image=True), monotonic() + 120)
        return {"ok": True, "result": result}

    return router
