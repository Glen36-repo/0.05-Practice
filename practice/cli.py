"""Start the app: `practice`, `practice --sim` (pretend kit and keyboard) or `practice mcp` (for Claude)."""

from __future__ import annotations

import argparse
import json
import logging
import logging.handlers
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

from . import __version__
from .settings import data_dir
from .update import Updater, run_installer

DEFAULT_PORT = 8775


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="practice", description="0.05 PRACTICE")
    ap.add_argument("what", nargs="?", choices=["app", "mcp", "claude-setup", "claude-remove"], default="app")
    ap.add_argument("--sim", action="store_true", help="a pretend kit and keyboard; its progress is kept apart from the real one")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT, help="port for the app's own screen")
    ap.add_argument("--data", type=Path, help="folder for lessons, progress and logs")
    ap.add_argument("--no-window", action="store_true", help="don't open a window or browser")
    ap.add_argument("--smoke-test", type=float, metavar="SECONDS", help="open, check the screen works, close")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args(argv)
    if a.what == "mcp":
        from .mcp_server import main as mcp_main

        mcp_main(a.port)
        return 0
    if a.what.startswith("claude-"):
        from . import claude_setup

        return claude_setup.run(remove=a.what == "claude-remove")
    return run_app(a)


def run_app(a: argparse.Namespace) -> int:
    from .core import Practice
    from .web.server import serve

    folder = a.data or (data_dir() / "sim" if a.sim else data_dir())
    folder.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = [logging.handlers.RotatingFileHandler(folder / "practice.log", maxBytes=1_000_000, backupCount=3, encoding="utf8")]
    if sys.stderr:  # the windowed app has none
        handlers.append(logging.StreamHandler())
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=handlers)
    url = f"http://127.0.0.1:{a.port}/"
    title = "0.05 PRACTICE" + (" (pretend kit)" if a.sim else "")
    if _already_open(url):
        logging.info("already running: opening another window on it")
        return _window(title, url, None)
    app = Practice(folder, pretend=a.sim)
    try:
        srv = serve(app, a.port)
    except OSError as e:
        logging.error("can't use port %s: %s", a.port, e)
        return 1
    app.start()
    stay_awake()
    logging.info("%s %s at %s", title, __version__, url)
    try:
        if not a.no_window:
            return _window(title, url, a.smoke_test, None if a.sim else app.updater)
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        return 0
    finally:
        srv.shutdown()
        app.stop_app()


def stay_awake() -> None:
    """Keep Windows from sleeping while the app is open: nobody touches the mouse while drumming. Ends with the app."""
    if sys.platform == "win32":
        import ctypes

        continuous, system, display = 0x80000000, 0x1, 0x2
        if not ctypes.windll.kernel32.SetThreadExecutionState(continuous | system | display):
            logging.warning("couldn't ask Windows to stay awake")


def _already_open(url: str) -> bool:
    try:
        with urllib.request.urlopen(url + "api/state", timeout=1) as r:
            return "learn_pad" in json.load(r)
    except (OSError, ValueError):
        return False


def _window(title: str, url: str, smoke: float | None, updater: Updater | None = None) -> int:
    try:
        import webview
    except ImportError:
        if smoke:
            logging.error("smoke test: no window toolkit")
            return 1
        webbrowser.open(url)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            return 0
    result = [0]
    win = webview.create_window(title, url, width=1440, height=940, background_color="#0e0f12")

    if updater and sys.platform == "win32" and getattr(sys, "frozen", False):  # the installed app, not the pretend one
        def update(setup: Path) -> bool:
            if not run_installer(setup):
                return False
            logging.info("closing for the update")
            win.destroy()
            return True

        updater.hook = update
        updater.check_later()

    def smoke_test() -> None:
        time.sleep(smoke or 0)
        try:
            seen = win.evaluate_js("[document.querySelectorAll('.today').length, document.querySelector('#gear').textContent, "
                                   "typeof AudioContext].join()")
        except Exception as e:
            seen = repr(e)
        logging.info("smoke test saw: %s", seen)
        result[0] = 0 if str(seen).startswith("2,") and "TD-17" in str(seen) and "function" in str(seen) else 1
        win.destroy()

    if smoke:
        webview.start(smoke_test)
    else:
        webview.start()
    return result[0]
