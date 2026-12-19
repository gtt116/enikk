"""Request models for Enikk desktop automation."""
from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


Hwnd = Annotated[int, Field(ge=1, le=2**64 - 1, strict=True)]
Coord = Annotated[int, Field(ge=0, le=1000)]
HoldMs = Annotated[int, Field(ge=1, le=60000)]


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WindowFilters(_Request):
    title: str = ""
    exe: str = ""


class CaptureRequest(_Request):
    hwnd: Hwnd
    include_image: bool = True


class ObservationRequest(_Request):
    hwnd: Hwnd
    include_image: bool = False


class ClickRequest(_Request):
    hwnd: Hwnd
    x: Coord
    y: Coord
    backend: Literal["pynput", "interception"] = "pynput"
    clicks: int = Field(default=1, ge=1)
    duration_ms: HoldMs | None = None


class PointRequest(_Request):
    hwnd: Hwnd
    x: Coord
    y: Coord


class ScrollRequest(_Request):
    hwnd: Hwnd
    x: Coord
    y: Coord
    clicks: int = Field(ge=-100, le=100)
    direction: Literal["vertical", "horizontal"] = "vertical"

    @field_validator("clicks")
    @classmethod
    def _nonzero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("Scroll count must be nonzero.")
        return value


class SwipeRequest(_Request):
    hwnd: Hwnd
    x1: Coord
    y1: Coord
    x2: Coord
    y2: Coord
    speed: float = Field(default=1.0, ge=0.1, le=10, allow_inf_nan=False)


class KeyRequest(_Request):
    hwnd: Hwnd
    key: str = Field(min_length=1)
    duration_ms: HoldMs = 200


class HotkeyRequest(_Request):
    hwnd: Hwnd
    keys: list[str] = Field(min_length=2)


class TextRequest(_Request):
    hwnd: Hwnd
    text: str

    @field_validator("text")
    @classmethod
    def _safe_text(cls, value: str) -> str:
        if not value or "\x00" in value:
            raise ValueError("Text must be nonempty and contain no NUL.")
        return value


class AutomationErrorDetail(BaseModel):
    code: str
    message: str


class AutomationErrorResponse(BaseModel):
    ok: Literal[False] = False
    error: AutomationErrorDetail


class AutomationSuccessResponse(BaseModel):
    ok: Literal[True] = True
    result: dict[str, Any]
