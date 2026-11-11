"""Lazy local HTTP server for the self-contained model viewer."""

from __future__ import annotations

import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, _format: str, *args: object) -> None:
        return


class ViewerServer:
    """Serve viewer assets on localhost, starting only after a tool call."""

    def __init__(self, web_root: Path) -> None:
        self._web_root = web_root.resolve()
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def start(self) -> str:
        """Start the viewer server and return its base URL."""
        with self._lock:
            if self._httpd is None:
                if not (self._web_root / "index.html").is_file():
                    msg = f"Viewer assets are missing from {self._web_root}"
                    raise FileNotFoundError(msg)
                handler = partial(_QuietHandler, directory=str(self._web_root))
                self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
                self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
                self._thread.start()
            port = self._httpd.server_address[1]
        return f"http://127.0.0.1:{port}"

    def stop(self) -> None:
        """Stop the viewer server; repeated calls are harmless."""
        with self._lock:
            httpd, thread = self._httpd, self._thread
            self._httpd, self._thread = None, None
        if httpd is not None:
            httpd.shutdown()
            httpd.server_close()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2)
