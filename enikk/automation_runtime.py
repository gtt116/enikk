"""Private runtime discovery and Windows desktop checks for Enikk automation."""
from __future__ import annotations

import json
import os
import secrets
from contextlib import closing
from pathlib import Path

import psutil
import win32api
import win32con
import win32file
import win32security
import win32service
import win32ts


# The original automation endpoints shipped without protocol metadata.
LEGACY_PROTOCOL = 1
SUPPORTED_PROTOCOLS = (LEGACY_PROTOCOL,)


class AutomationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code

    def response(self) -> dict:
        return {"ok": False, "error": {"code": self.code, "message": str(self)}}


def session_id(pid: int | None = None) -> int:
    return win32ts.ProcessIdToSessionId(os.getpid() if pid is None else pid)


def require_interactive_desktop() -> int:
    try:
        session = session_id()
        if not session or win32ts.WTSQuerySessionInformation(
            None, session, win32ts.WTSConnectState,
        ) != win32ts.WTSActive:
            raise ValueError("Inactive session")
        station = win32service.GetProcessWindowStation()
        if win32service.GetUserObjectInformation(station, 2).casefold() != "winsta0":
            raise ValueError("Non-interactive window station")
        desktop = win32service.OpenInputDesktop(0, False, win32con.DESKTOP_READOBJECTS)
        try:
            current = win32service.GetThreadDesktop(win32api.GetCurrentThreadId())
            if any(win32service.GetUserObjectInformation(d, 2).casefold() != "default"
                   for d in (desktop, current)):
                raise ValueError("Input desktop unavailable")
        finally:
            desktop.CloseDesktop()
    except Exception:
        raise AutomationError("SESSION_UNAVAILABLE", "An unlocked interactive Windows desktop is required.") from None
    return session


def _descriptor():
    with closing(win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)) as token:
        sid, _ = win32security.GetTokenInformation(token, win32security.TokenUser)
    user = win32security.ConvertSidToStringSid(sid)
    return win32security.ConvertStringSecurityDescriptorToSecurityDescriptor(
        f"O:{user}D:P(A;;FA;;;{user})(A;;FA;;;SY)", win32security.SDDL_REVISION_1,
    )


def _verify_file(handle, expected) -> None:
    attrs = win32file.GetFileInformationByHandle(handle)[0]
    if attrs & (win32con.FILE_ATTRIBUTE_REPARSE_POINT | win32con.FILE_ATTRIBUTE_DIRECTORY):
        raise ValueError("Runtime file is not a regular file")
    info = win32security.OWNER_SECURITY_INFORMATION | win32security.DACL_SECURITY_INFORMATION
    actual = win32security.GetSecurityInfo(handle, win32security.SE_FILE_OBJECT, info)
    if not actual.GetSecurityDescriptorControl()[0] & win32security.SE_DACL_PROTECTED:
        raise ValueError("Runtime file ACL inherits permissions")
    to_string = win32security.ConvertSecurityDescriptorToStringSecurityDescriptor
    if to_string(actual, 1, info) != to_string(expected, 1, info):
        raise ValueError("Runtime file ACL grants unexpected access")


def publish(path: Path, port: int, token: str, version: str) -> None:
    temp = path.with_name(f".automation-{secrets.token_hex(16)}.tmp")
    descriptor = _descriptor()
    attributes = win32security.SECURITY_ATTRIBUTES()
    attributes.SECURITY_DESCRIPTOR = descriptor
    handle = win32file.CreateFile(
        str(temp), win32con.GENERIC_WRITE | win32con.READ_CONTROL, 0, attributes,
        win32con.CREATE_NEW, win32con.FILE_ATTRIBUTE_NORMAL, None,
    )
    try:
        with closing(handle):
            _verify_file(handle, descriptor)
            process = psutil.Process()
            data = {"pid": process.pid, "started": process.create_time(),
                    "port": port, "token": token, "version": version, "protocols": SUPPORTED_PROTOCOLS}
            win32file.WriteFile(handle, json.dumps(data).encode("utf-8"))
            win32file.FlushFileBuffers(handle)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def live_instance(path: Path) -> dict | None:
    """Return the published runtime only while its process is still alive."""
    try:
        return discover(path)
    except AutomationError:
        return None


def discover(path: Path) -> dict:
    try:
        with closing(win32file.CreateFile(
            str(path), win32con.GENERIC_READ | win32con.READ_CONTROL,
            win32con.FILE_SHARE_READ | win32con.FILE_SHARE_DELETE, None, win32con.OPEN_EXISTING,
            win32file.FILE_FLAG_OPEN_REPARSE_POINT, None,
        )) as handle:
            _verify_file(handle, _descriptor())
            if not 0 < win32file.GetFileSize(handle) <= 4096:
                raise ValueError("Invalid runtime file size")
            _, data = win32file.ReadFile(handle, 4096)
        runtime = json.loads(data)
        if (type(runtime["pid"]) is not int or runtime["pid"] <= 0
                or type(runtime["port"]) is not int or not 1 <= runtime["port"] <= 65535
                or not isinstance(runtime["token"], str) or len(runtime["token"]) != 64
                or not all(c in "0123456789abcdef" for c in runtime["token"])
                or not isinstance(runtime["version"], str)
                or psutil.Process(runtime["pid"]).create_time() != runtime["started"]):
            raise ValueError("Invalid or stale runtime file")
    except Exception:
        raise AutomationError(
            "ENIKK_UNAVAILABLE", "No running Enikk with a valid, private automation runtime was found.",
        ) from None
    return runtime

