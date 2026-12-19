"""Standalone desktop window launcher for RootTrace (pywebview + embedded FastAPI server)."""

from __future__ import annotations

import os
import platform
import socket
import sys
import threading
import time
import traceback
import webbrowser
from pathlib import Path

HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"

APP_ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent
LOG_PATH = APP_ROOT / "data" / "roottrace_startup.log"


def _log(msg: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8", errors="replace") as f:
            f.write(f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _show_error(title: str, text: str) -> None:
    _log(f"ERROR DIALOG: {title} | {text}")
    if platform.system() == "Windows":
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, text, title, 0x10)
        except Exception:
            pass


def _fix_stdio_for_windowed() -> None:
    """In PyInstaller --windowed builds sys.stdout and sys.stderr are None, which crashes uvicorn logging."""
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        if sys.stdout is None:
            sys.stdout = open(LOG_PATH, "a", encoding="utf-8", errors="replace")
        if sys.stderr is None:
            sys.stderr = open(LOG_PATH, "a", encoding="utf-8", errors="replace")
    except Exception:
        import io
        if sys.stdout is None:
            sys.stdout = io.StringIO()
        if sys.stderr is None:
            sys.stderr = io.StringIO()


def _wait_for_server(timeout_sec: float = 15.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=0.4):
                return True
        except OSError:
            time.sleep(0.15)
    return False


_server_error: list[str] = []


def _run_server() -> None:
    try:
        import uvicorn
        from app import app

        _log("Starting uvicorn server...")
        uvicorn.run(app, host=HOST, port=PORT, log_level="warning", log_config=None)
    except Exception:
        tb = traceback.format_exc()
        _server_error.append(tb)
        _log("UVICORN CRASH:\n" + tb)


def main() -> None:
    _fix_stdio_for_windowed()
    os.chdir(str(APP_ROOT))
    _log(f"Launching RootTrace v1.0.1 (frozen={getattr(sys, 'frozen', False)}, root={APP_ROOT})")

    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()

    if not _wait_for_server():
        detail = _server_error[0][-600:] if _server_error else f"See log: {LOG_PATH}"
        _show_error("RootTrace — Startup Error", f"Server failed to start on {URL}.\n\n{detail}")
        return

    _log(f"Server is listening on {URL}")
    try:
        import webview  # type: ignore

        webview.create_window(
            title="RootTrace v1.0.1",
            url=URL,
            width=1360,
            height=860,
            min_size=(1024, 680),
        )
        webview.start()
    except Exception as exc:
        _log(f"pywebview unavailable ({exc}); opening default browser at {URL}")
        webbrowser.open(URL)
        try:
            while server_thread.is_alive():
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    try:
        main()
    except Exception:
        tb = traceback.format_exc()
        _show_error("RootTrace — Fatal Error", f"{tb[-700:]}\n\nLog: {LOG_PATH}")
