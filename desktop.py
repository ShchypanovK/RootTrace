"""Standalone desktop window launcher for RootTrace (pywebview + embedded FastAPI server)."""

from __future__ import annotations

import os
import platform
import re
import socket
import sys
import threading
import time
import traceback
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any, Dict

from updater import APP_VERSION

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


class DesktopApi:
    """Exposed to JS as window.pywebview.api for native Save As dialogs."""

    def __init__(self) -> None:
        self._window = None

    def set_window(self, win: Any) -> None:
        self._window = win

    def _ask_save_path(self, suggested_name: str, file_type: str) -> str:
        import webview  # type: ignore

        if not self._window:
            return ""
        safe_name = re.sub(r'[\\/:*?"<>|]+', "_", (suggested_name or "report").strip())
        ft = (file_type or "pdf").lower().lstrip(".")
        if not safe_name.lower().endswith(f".{ft}"):
            safe_name = f"{safe_name}.{ft}"
        if ft == "docx":
            file_types = ("Microsoft Word (*.docx)", "All files (*.*)")
        elif ft == "pdf":
            file_types = ("PDF Document (*.pdf)", "All files (*.*)")
        else:
            file_types = ("All files (*.*)",)

        save_mode = getattr(webview, "SAVE_DIALOG", None)
        if save_mode is None and hasattr(webview, "FileDialog"):
            save_mode = webview.FileDialog.SAVE

        result = self._window.create_file_dialog(
            save_mode,
            directory=str(Path.home() / "Downloads"),
            save_filename=safe_name,
            file_types=file_types,
        )
        if not result:
            return ""
        if isinstance(result, (list, tuple)):
            return str(result[0] or "")
        return str(result)

    def save_file_from_url(self, rel_or_abs_url: str, suggested_name: str = "report.pdf", file_type: str = "pdf") -> Dict[str, Any]:
        try:
            dest_str = self._ask_save_path(suggested_name, file_type)
            if not dest_str:
                return {"ok": False, "cancelled": True}
            target_url = rel_or_abs_url if rel_or_abs_url.startswith("http") else f"{URL}{rel_or_abs_url}"
            if not target_url.startswith(f"http://{HOST}:{PORT}/"):
                return {"ok": False, "error": "Invalid local URL"}
            with urllib.request.urlopen(target_url, timeout=60.0) as resp:
                data = resp.read()
            dest = Path(dest_str)
            ft = (file_type or "pdf").lower().lstrip(".")
            if dest.suffix.lower() != f".{ft}":
                dest = dest.with_suffix(f".{ft}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return {"ok": True, "path": str(dest), "filename": dest.name}
        except Exception as exc:
            _log(f"save_file_from_url error: {exc}")
            return {"ok": False, "error": str(exc)}

    def save_docx(self, title: str, content: str, suggested_name: str = "letter.docx") -> Dict[str, Any]:
        try:
            from report_export import text_to_docx_bytes

            dest_str = self._ask_save_path(suggested_name, "docx")
            if not dest_str:
                return {"ok": False, "cancelled": True}
            data = text_to_docx_bytes(title, content)
            dest = Path(dest_str)
            if dest.suffix.lower() != ".docx":
                dest = dest.with_suffix(".docx")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
            return {"ok": True, "path": str(dest), "filename": dest.name}
        except Exception as exc:
            _log(f"save_docx error: {exc}")
            return {"ok": False, "error": str(exc)}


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
    _log(f"Launching RootTrace v{APP_VERSION} (frozen={getattr(sys, 'frozen', False)}, root={APP_ROOT})")

    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()

    if not _wait_for_server():
        detail = _server_error[0][-600:] if _server_error else f"See log: {LOG_PATH}"
        _show_error("RootTrace — Startup Error", f"Server failed to start on {URL}.\n\n{detail}")
        return

    _log(f"Server is listening on {URL}")
    try:
        import webview  # type: ignore

        api = DesktopApi()
        win = webview.create_window(
            title=f"RootTrace v{APP_VERSION}",
            url=URL,
            width=1360,
            height=860,
            min_size=(1024, 680),
            js_api=api,
        )
        api.set_window(win)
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
