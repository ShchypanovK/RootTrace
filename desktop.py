"""Standalone desktop window launcher for RootTrace (pywebview + embedded FastAPI server)."""

from __future__ import annotations

import socket
import threading
import time
import webbrowser

import uvicorn

from app import app


HOST = "127.0.0.1"
PORT = 8765
URL = f"http://{HOST}:{PORT}"


def _wait_for_server(timeout_sec: float = 12.0) -> bool:
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        try:
            with socket.create_connection((HOST, PORT), timeout=0.4):
                return True
        except OSError:
            time.sleep(0.15)
    return False


def _run_server() -> None:
    uvicorn.run(app, host=HOST, port=PORT, log_level="warning")


def main() -> None:
    server_thread = threading.Thread(target=_run_server, daemon=True)
    server_thread.start()

    if not _wait_for_server():
        print("[ERROR] RootTrace server failed to start on", URL)
        return

    try:
        import webview  # type: ignore

        webview.create_window(
            title="RootTrace v1.0.0",
            url=URL,
            width=1360,
            height=860,
            min_size=(1024, 680),
        )
        webview.start()
    except Exception as exc:
        print(f"[INFO] pywebview unavailable ({exc}); opening default browser at {URL}")
        webbrowser.open(URL)
        try:
            while server_thread.is_alive():
                time.sleep(1.0)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
