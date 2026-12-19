"""Enikk daemon entry point."""
import asyncio
from argparse import Namespace
from contextlib import ExitStack
import copy
import ctypes
from dataclasses import dataclass
import faulthandler
import json
import logging
import logging.handlers
import os
import signal
import subprocess
import sys
import threading
import traceback
from pathlib import Path

from .version import __version__, __description__


logger = logging.getLogger(__name__)


class _ColoredFormatter(logging.Formatter):
    """Formatter that colors the level name by severity using ANSI codes."""

    _COLORS = {
        logging.DEBUG: "\033[36m",     # cyan
        logging.INFO: "\033[32m",      # green
        logging.WARNING: "\033[33m",   # yellow
        logging.ERROR: "\033[31m",     # red
        logging.CRITICAL: "\033[35m",  # magenta
    }
    _RESET = "\033[0m"

    def format(self, record: logging.LogRecord) -> str:
        color = self._COLORS.get(record.levelno, "")
        if color:
            record = copy.copy(record)
            record.levelname = f"{color}{record.levelname}{self._RESET}"
        return super().format(record)


def _setup_logging(log_dir: Path) -> None:
    """Initialize logging with colored console output and plain file output."""
    # Console handler: colored output
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(_ColoredFormatter(
        "%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    root_logger = logging.getLogger()
    root_logger.handlers.clear()
    root_logger.addHandler(console_handler)
    root_logger.setLevel(logging.INFO)

    # File handler: plain output (no color codes)
    log_dir.mkdir(parents=True, exist_ok=True)
    file_handler = logging.handlers.RotatingFileHandler(
        log_dir / "enikk.log",
        maxBytes=10 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setFormatter(logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    ))
    root_logger.addHandler(file_handler)


async def _run_im_bridge(im_bridge) -> None:
    """Run IM bridge lifecycle supervisor."""
    await im_bridge.run()


# ── Single instance guard ──────────────────────────────────────────────

_MUTEX_NAME = "Global\\Enikk_Single_Instance"


@dataclass(frozen=True)
class Integrations:
    """Optional subsystems this process starts."""

    ui: bool
    im: bool
    cron: bool
    telemetry: bool
    updates: bool


def resolve_integrations(cfg, *, service_only: bool) -> Integrations:
    """Decide which optional subsystems run; service-only keeps the automation API alone."""
    if service_only:
        return Integrations(ui=False, im=False, cron=False, telemetry=False, updates=False)
    return Integrations(
        ui=True,
        im=bool(cfg.im and cfg.im.active_platform),
        cron=bool(cfg.cron.enabled),
        telemetry=bool(cfg.telemetry_enabled),
        updates=True,
    )
_mutex_handle = None


def _ensure_single_instance(*, service_only: bool = False) -> None:
    """Prevent multiple Enikk instances.

    Creates a named mutex. If it already exists, activates the existing
    window and exits the current process.
    """
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32

    if service_only:
        # Service-only owns its own home and guards duplicates with the runtime
        # file, so it deliberately skips the desktop mutex. Only one process
        # should drive a desktop at a time, but a test service with its own home
        # is allowed to coexist with the desktop app.
        return

    global _mutex_handle
    _mutex_handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)

    if kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        # Activate the existing window
        hwnd = user32.FindWindowW(None, "Enikk Dashboard")
        if hwnd:
            user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            user32.SetForegroundWindow(hwnd)
        else:
            # Mutex exists but no window found — stale mutex
            MB_OK = 0x0
            MB_ICONWARNING = 0x30
            user32.MessageBoxW(
                0,
                "检测到 Enikk 已在运行，但未找到窗口。\n\n"
                "请在任务管理器中结束残留的 Enikk 进程后重试。",
                "Enikk — 已在运行",
                MB_OK | MB_ICONWARNING,
            )
        sys.exit(0)


def _show_error(message: str) -> None:
    """Show a startup error to the user (release-build friendly).

    Uses a Windows MessageBox (no tkinter / no background thread) so startup
    failures are still visible when the console is hidden. Also dumps
    the message to a log file next to the executable.
    """
    logger.error("Startup error: %s", message)
    try:
        MB_OK = 0x0
        MB_ICONERROR = 0x10
        ctypes.windll.user32.MessageBoxW(
            0, message[:500], "Enikk — 启动失败", MB_OK | MB_ICONERROR,
        )
    except Exception:
        logger.exception("Failed to show error MessageBox")
    try:
        exe_dir = os.path.dirname(sys.executable)
        log_path = os.path.join(exe_dir, "enikk_error.log")
        with open(log_path, "w", encoding="utf-8") as f:
            f.write(message)
    except Exception:
        pass


# Loading page shown by webview while the backend warms up. The HTML/CSS lives
# in enikk/static/loading.html (collected by the spec as a data dir, so it is
# bundled in frozen builds too). `enikkSetStatus(text)` updates the status line
# from the worker thread via window.evaluate_js().
def _loading_html() -> str:
    p = Path(__file__).parent / "static" / "loading.html"
    return p.read_text(encoding="utf-8").replace("__VERSION__", __version__)


def main() -> int:
    from .cli import HelpRequested, InvalidArgument, emit, error, parse_args, run

    argv = sys.argv[1:]
    try:
        args = parse_args(argv)
    except HelpRequested as exc:
        return emit({"ok": True, "result": {"help": str(exc)}})
    except InvalidArgument as exc:
        return emit(error("INVALID_ARGUMENT", str(exc)))
    if args.group == "mcp":
        try:
            from .mcp_server import serve

            asyncio.run(serve(args.home_dir))
        except KeyboardInterrupt:
            return 130
        except Exception:
            print("Enikk MCP server stopped unexpectedly.", file=sys.stderr)
            return 1
        return 0
    if args.group is not None:
        try:
            return run(args)
        except Exception:
            if not getattr(sys, "frozen", False):
                raise
            traceback.print_exc(file=sys.stderr)
            return emit(error("ENIKK_UNAVAILABLE", "Could not initialize the Enikk CLI."))
    if not getattr(sys, "frozen", False):
        _desktop_main(args.home_dir, args.start_minimized, service_only=args.service_only)
        return 0
    try:
        return _launch_frozen_desktop(args, argv)
    except Exception:
        _show_error(f"Failed to start Enikk.\n\n{traceback.format_exc()}")
        return 1


def _launch_frozen_desktop(args: Namespace, argv: list[str]) -> int:
    """Request elevation only for the process that controls the desktop."""
    if not ctypes.windll.shell32.IsUserAnAdmin():
        try:
            os.startfile(sys.executable, "runas", subprocess.list2cmdline(argv))
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1223:  # ERROR_CANCELLED
                raise
            return 1
        return 0

    with ExitStack() as stack:
        try:
            path = Path(sys.executable).with_name("enikk_crash.log")
            log_file = stack.enter_context(path.open("w", encoding="utf-8"))
        except OSError:
            faulthandler.enable()
        else:
            faulthandler.enable(file=log_file)
        stack.callback(faulthandler.disable)
        _desktop_main(args.home_dir, args.start_minimized, service_only=args.service_only)
    return 0


def _desktop_main(home_dir: str | None, start_minimized: bool, *, service_only: bool = False) -> None:
    """Start the Enikk desktop process."""
    if home_dir:
        os.environ["ENIKK_HOME"] = home_dir
    from .config import enikk_home

    _enikk_home_path = enikk_home()
    _enikk_home_path.mkdir(parents=True, exist_ok=True)
    os.environ["HERMES_HOME"] = str(_enikk_home_path)
    os.environ["HERMES_BUNDLED_SKILLS"] = str(Path(__file__).parent / "skills")
    # The desktop app ships its own dependencies, including in frozen builds.
    os.environ["HERMES_DISABLE_LAZY_INSTALLS"] = "1"

    import time as _time
    _start_time = _time.time()

    runtime_path = _enikk_home_path / "automation-runtime.json"
    if service_only:
        from .automation_runtime import live_instance

        existing = live_instance(runtime_path)
        if existing is not None:
            print(json.dumps({"ok": False, "error": {
                "code": "ENIKK_UNAVAILABLE",
                "message": f"An Enikk automation service is already running (pid {existing['pid']}).",
            }}), flush=True)
            sys.exit(2)

    _ensure_single_instance(service_only=service_only)

    # ── DPI awareness (must be set before any window creation) ──────────
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)  # type: ignore[attr-defined]
    except Exception:
        pass

    # ── Logging (configured early so startup timing is captured) ──────────
    _setup_logging(_enikk_home_path / "logs")
    logger.info("Home directory: %s", _enikk_home_path)

    # ── Startup timing helper ───────────────────────────────────────────
    _phase_start = _time.time()

    def _phase(name: str) -> None:
        nonlocal _phase_start
        elapsed = _time.time() - _phase_start
        logger.info("Startup %s: %.2fs", name, elapsed)
        _phase_start = _time.time()

    _phase("init")

    # ── Cleanup targets (initialized early so _shutdown is safe on any error path) ─
    tray = None
    im_bridge = None
    im_loop = None
    im_thread = None
    cron_runner = None
    eternity = None
    automation = None
    timeout = 2
    runtime_lock = threading.Lock()
    shutting_down = False

    def _shutdown(exit_code: int = 0) -> None:
        """Gracefully stop all background services, then exit with exit_code."""
        nonlocal shutting_down
        with runtime_lock:
            if shutting_down:
                return
            shutting_down = True
            try:
                runtime_path.unlink(missing_ok=True)
            except OSError:
                logger.warning("Could not remove the automation runtime file")
        if automation is not None:
            automation.stop()
        logger.info("Shutting down...")
        telemetry.track_exit(__version__, round((_time.time() - _start_time) / 3600, 2))
        if tray:
            tray.stop()
        if im_bridge and im_loop:
            logger.info("Stopping IM bridge...")
            future = asyncio.run_coroutine_threadsafe(im_bridge.stop(), im_loop)
            try:
                future.result(timeout=3.0)
            except Exception:
                logger.warning("IM bridge stop timed out")
            im_loop.call_soon_threadsafe(im_loop.stop)
            if im_thread:
                im_thread.join(timeout=3.0)
            im_loop.close()
            logger.info("IM bridge stopped")
        if cron_runner:
            logger.info("Stopping cron runner...")
            cron_runner.stop(timeout=timeout)
            logger.info("Cron runner stopped")
        if eternity:
            eternity.shutdown(timeout=timeout)
        os._exit(exit_code)

    # ── Main-thread imports (lightweight; heavy deps deferred to the worker) ──
    from .config import Config
    from . import telemetry
    from .tray import TrayManager
    from .updater import check_for_update, UpdateInfo
    from .webview_api import start_webview, WebviewAPI
    import webview as _wv

    logo = (r"""
  _____   _   _  _____  _  __  _  __
 |  ___| | \ | ||_   _|| |/ / | |/ /
 | |__   |  \| |  | |  | ' /  | ' /
 |  __|  | . ` |  | |  |  <   |  <
 | |___  | |\  | _| |_ | . \  | . \
 |_____| |_| \_||_____||_|\_\ |_|\_\

 Enikk v""" + __version__ + r""" - """ + __description__.replace("Enikk: ", "") + """
""")
    print(logo, flush=True)

    # Load config from {home_dir}/config.yaml
    config_path = _enikk_home_path / "config.yaml"
    try:
        if config_path.exists():
            cfg = Config.from_yaml(str(config_path))
            # Adjust log level from config
            log_level = getattr(logging, cfg.log_level.upper(), logging.INFO)
            logging.getLogger().setLevel(log_level)
        else:
            cfg = Config()
            logger.info("No config.yaml found at %s, using defaults", config_path)
    except Exception as e:
        logger.exception("Failed to load config")
        if service_only:
            telemetry.enabled = False
            print(json.dumps({"ok": False, "error": {
                "code": "STARTUP_FAILED",
                "message": f"Failed to load config: {e}",
            }}), flush=True)
            _shutdown(1)
        else:
            _show_error(f"配置文件读取失败: {e}")
            _shutdown()

    _phase("config")

    integrations = resolve_integrations(cfg, service_only=service_only)

    # Set telemetry enabled from config
    telemetry.enabled = integrations.telemetry

    # Ensure workspace directories exist
    Path(cfg.workspace.screenshot_dir).mkdir(parents=True, exist_ok=True)
    Path(cfg.workspace.weights_dir).mkdir(parents=True, exist_ok=True)

    server_host = "127.0.0.1"

    # Background update check (non-blocking; stays on main for tray wiring)
    _update_state: list[UpdateInfo | None] = [None]
    _update_done = threading.Event()

    def _check_update():
        try:
            _update_state[0] = check_for_update(__version__)
        finally:
            _update_done.set()

    def get_update_info() -> UpdateInfo | None:
        return _update_state[0]

    update_thread = threading.Thread(target=_check_update, daemon=True, name="update-check")
    if integrations.updates:
        update_thread.start()

    # ── Worker: heavy backend init on a background thread ────────────────
    # The webview window is already up (showing LOADING_HTML) by the time this
    # runs; it reports progress via window.enikkSetStatus() and navigates to
    # the app once the server is ready. evaluate_js()/load_url() are dispatched
    # by pywebview onto the UI thread, so they never block the main loop.
    _window_ref: list = [None]

    def _set_status(text: str) -> None:
        win = _window_ref[0]
        if win is None:
            return
        try:
            win.evaluate_js(f"enikkSetStatus({json.dumps(text)})")
        except Exception:
            pass

    def _startup_worker() -> None:
        nonlocal eternity, im_bridge, im_loop, im_thread, cron_runner, automation
        try:
            import secrets

            from .automation import Automation
            from .automation_openapi import AUTOMATION_SPEC_FILENAME, write_automation_openapi
            from .automation_runtime import publish
            from .eternity import Eternity
            from .mem_track import mem_tag
            from .server import create_app, start_server
            from .weights import ensure_weights_ready

            _phase("imports")
            mem_tag("after imports")

            _set_status("Preparing models…")
            ensure_weights_ready(Path(cfg.workspace.weights_dir))
            _phase("weights")

            for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
                logging.getLogger(name).handlers.clear()

            _set_status("Initializing…")
            eternity = Eternity(cfg)
            eternity.setup()
            mem_tag("after eternity.setup")
            _phase("eternity")

            active = None
            if integrations.im:
                active = cfg.im.active_platform
            if active:
                from .im_bridge import IMBridge
                im_loop = asyncio.new_event_loop()
                im_bridge = IMBridge(cfg, eternity)

                def _run_im():
                    asyncio.set_event_loop(im_loop)
                    im_loop.create_task(_run_im_bridge(im_bridge))
                    im_loop.run_forever()

                im_thread = threading.Thread(target=_run_im, daemon=True, name="im-bridge")
                im_thread.start()
                platform_name, _ = active
                logger.info("IM bridge started (%s)", platform_name)
                telemetry.track_im_connected(__version__, platform_name)

            # Start cron runner if enabled
            if integrations.cron:
                from .cron import CronRunner
                cron_runner = CronRunner(cfg, eternity, im_bridge, im_loop=im_loop)
                cron_runner.start()
                logger.info("Cron runner started (interval=%ds)", cfg.cron.tick_interval)

            logger.info("Starting API server on %s (random port)", server_host)
            _set_status("Starting server…")
            token = secrets.token_hex(32)
            controller = eternity.controller
            if controller is None:
                raise RuntimeError("The shared controller is unavailable.")
            automation = Automation(controller)
            app = create_app(
                eternity, im_bridge=im_bridge, get_update_info=get_update_info, cron_runner=cron_runner,
                automation=automation, automation_token=token, service_only=service_only,
            )
            _, actual_port = start_server(
                app,
                host=server_host,
                timeout_graceful_shutdown=timeout,
            )
            with runtime_lock:
                if shutting_down:
                    return
                try:
                    write_automation_openapi(
                        runtime_path.with_name(AUTOMATION_SPEC_FILENAME),
                        app,
                        server_url=f"http://{server_host}:{actual_port}",
                        runtime_path=runtime_path,
                    )
                except Exception:
                    logger.warning("Could not write automation OpenAPI spec", exc_info=True)
                publish(runtime_path, actual_port, token, __version__)
            logger.info("API server started on http://%s:%s/", server_host, actual_port)
            mem_tag("after server start")
            _phase("server")

            # Track app start
            _features = []
            if active:
                _features.append("im_bridge")
            if cfg.cron.enabled:
                _features.append("cron")
            if cfg.memory.memory_enabled:
                _features.append("memory")

            _skill_count = None
            _cron_count = None
            try:
                _skills_dir = enikk_home() / "skills"
                if _skills_dir.is_dir():
                    _skill_count = sum(1 for d in _skills_dir.iterdir() if d.is_dir())
            except Exception:
                pass
            try:
                from .cron import list_jobs as _list_jobs
                _cron_count = len(_list_jobs(include_disabled=False))
            except Exception:
                pass

            telemetry.track_start(__version__, _features,
                                  skill_count=_skill_count, cron_count=_cron_count,
                                  model_provider=cfg.model.provider or None,
                                  model_name=cfg.model.default or None)

            if not integrations.ui:
                logger.info(
                    "Service-only mode ready: http://%s:%s/ "
                    "(desktop window, IM, cron runner, telemetry, updates disabled)",
                    server_host, actual_port)
            else:
                _set_status("Ready")
                _window_ref[0].load_url(f"http://{server_host}:{actual_port}?lang={cfg.language}")
            logger.info("Startup total: %.2fs", _time.time() - _start_time)
        except Exception as e:
            logger.exception("Startup worker failed")
            if not integrations.ui:
                print(json.dumps({"ok": False, "error": {"code": "STARTUP_FAILED", "message": str(e)}}),
                      flush=True)
                _shutdown(1)
            _show_error(f"启动失败: {e}")
            _shutdown()

    def _on_closing() -> bool:
        """Handle window close: ask, minimize to tray, or close."""
        # Force exit (user clicked "Exit" in the tray or web UI) bypasses the prompt.
        if (tray is not None and tray.force_exit) or WebviewAPI._force_exit:
            return True
        behavior = cfg.close_behavior
        if behavior == "close":
            return True
        if behavior == "minimize":
            try:
                _wv.windows[0].hide()
            except Exception:
                logger.exception("Failed to hide window")
            return False
        # behavior == "ask": show native dialog
        import ctypes
        if cfg.language.startswith("zh"):
            msg = "关闭程序还是最小化到托盘？\n\n点击「是」关闭程序\n点击「否」最小化到托盘"
        else:
            msg = "Close the app or minimize to tray?\n\nClick Yes to close\nClick No to minimize to tray"
        MB_YESNO = 0x4
        MB_ICONQUESTION = 0x20
        IDYES = 6
        result = ctypes.windll.user32.MessageBoxW(
            0, msg, "Enikk", MB_YESNO | MB_ICONQUESTION,
        )
        if result == IDYES:
            return True
        try:
            _wv.windows[0].hide()
        except Exception:
            logger.exception("Failed to hide window")
        return False

    def _on_ready(window) -> None:
        """Window created: stash it, start tray, then launch the backend worker."""
        nonlocal tray
        _window_ref[0] = window
        try:
            tray = TrayManager(window, _icon, update_thread=_update_done, get_update_info=get_update_info)
            tray.start()
        except Exception:
            logger.exception("Failed to start system tray icon")
        threading.Thread(target=_startup_worker, daemon=True, name="startup-worker").start()

    if not integrations.ui:
        logger.info("Service-only mode; press Ctrl+C to stop")
        stop = threading.Event()

        def _request_stop(*_args: object) -> None:
            stop.set()

        signal.signal(signal.SIGINT, _request_stop)
        if hasattr(signal, "SIGBREAK"):
            signal.signal(signal.SIGBREAK, _request_stop)  # type: ignore[attr-defined]
        threading.Thread(target=_startup_worker, daemon=True, name="startup-worker").start()
        try:
            stop.wait()
        finally:
            _shutdown()
        return

    # Open webview on the main thread — shows the loading page immediately while
    # the worker thread initialises the backend, then navigates to the app.
    try:
        _icon = Path(__file__).parent / "static" / "enikk-logo.ico"
        start_webview(
            html=_loading_html(),
            icon_path=_icon,
            debug=True,
            minimized=start_minimized,
            on_closing=_on_closing,
            on_ready=_on_ready,
        )
    except KeyboardInterrupt:
        logger.info("KeyboardInterrupt received")
    except Exception as e:
        logger.exception("Webview failed")
        _show_error(f"启动失败: {e}")
    finally:
        _shutdown()


if __name__ == "__main__":
    sys.exit(main())
