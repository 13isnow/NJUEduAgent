"""Loopback-only static viewer with a scoped token endpoint."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import secrets
from threading import Thread

from .config import AvatarError

WEB = Path(__file__).with_name("web")


class ViewerServer:
    def __init__(self, image, config, status, action=None):
        self.key = secrets.token_urlsafe(32)
        owner = self
        assets = {"/": (WEB / "index.html", "text/html; charset=utf-8"),
                  "/viewer.js": (WEB / "viewer.js", "text/javascript; charset=utf-8"),
                  "/styles.css": (WEB / "styles.css", "text/css; charset=utf-8"),
                  "/microphone.js": (WEB / "microphone.js", "text/javascript; charset=utf-8"),
                  "/continuous-microphone.js": (WEB / "continuous-microphone.js", "text/javascript; charset=utf-8"),
                  "/pcm-worklet.js": (WEB / "pcm-worklet.js", "text/javascript; charset=utf-8"),
                  "/portrait": (image, "application/octet-stream"),
                  "/livekit.js": (WEB / "vendor/livekit-client.umd.js", "text/javascript")}

        class Handler(BaseHTTPRequestHandler):
            def authorized(self, private=False):
                host = f"127.0.0.1:{self.server.server_port}"
                if (self.headers.get("Host") != host
                        or self.headers.get("Origin") not in (None, f"http://{host}")
                        or (private and not secrets.compare_digest(
                            self.headers.get("X-Avatar-Viewer", ""), owner.key))):
                    self.send_error(403)
                    return False
                return True

            def do_POST(self):
                if not self.authorized(private=True):
                    return
                if action is None or self.path not in ("/mode", "/text", "/voice/start", "/voice/audio",
                                                       "/voice/stop", "/cancel", "/end"):
                    self.send_error(404)
                    return
                try:
                    self.connection.settimeout(5)
                    size = int(self.headers.get("Content-Length", "0"))
                    if not 0 < size <= 12000 or self.headers.get("Transfer-Encoding"):
                        raise ValueError()
                    body = self.rfile.read(size)
                    if len(body) != size:
                        raise ValueError()
                    if self.path == "/voice/audio":
                        if self.headers.get("Content-Type") != "application/octet-stream":
                            raise ValueError()
                        data = {"pcm": body, "voiceId": self.headers.get("X-Voice-Id"),
                                "sequence": int(self.headers.get("X-Audio-Sequence", "-1"))}
                    else:
                        if self.headers.get("Content-Type") != "application/json":
                            raise ValueError()
                        data = json.loads(body)
                        if not isinstance(data, dict):
                            raise ValueError()
                    result = action(self.path[1:], data)
                    self.respond(json.dumps(result, ensure_ascii=False).encode(), "application/json")
                except AvatarError as error:
                    self.respond(json.dumps({"error": str(error)}, ensure_ascii=False).encode(),
                                 "application/json", 409)
                except (ValueError, OSError):
                    self.send_error(400)

            def do_GET(self):
                if not self.authorized(private=self.path in ("/config", "/status")):
                    return
                if self.path in ("/config", "/status"):
                    try:
                        payload = config() if self.path == "/config" else status()
                        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                        mime = "application/json"
                    except AvatarError:
                        self.send_error(410, "Session ended")
                        return
                elif self.path in assets:
                    path, mime = assets[self.path]
                    body = path.read_bytes()
                    if self.path == "/portrait":
                        mime = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                                ".webp": "image/webp"}.get(path.suffix.lower(), "image/png")
                else:
                    self.send_error(404)
                    return
                self.respond(body, mime)

            def respond(self, body, mime, code=200):
                self.send_response(code)
                self.send_header("Content-Type", mime)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Permissions-Policy", "microphone=(self), camera=()")
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; "
                                 "style-src 'self'; img-src 'self' data:; media-src 'self' blob:; "
                                 "connect-src 'self' wss: https:; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *_):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.thread = Thread(target=self.server.serve_forever, name="avatar-viewer", daemon=True)
        self.url = f"http://127.0.0.1:{self.server.server_port}/#{self.key}"

    def start(self):
        self.thread.start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
