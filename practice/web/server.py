"""The app's own web server: the screen, live updates and the actions. This PC only."""

from __future__ import annotations

import json
import logging
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

from ..core import Practice, Refused
from ..lessons import FORMAT, Bad
from ..music import PADS, chord

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
TYPES = {".html": "text/html", ".js": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml"}
HEADER = "X-Practice"  # a page on another site can't send this, so it can't press our buttons


def reads(app: Practice, q: dict[str, str]) -> dict[str, Any]:
    return {
        "state": app.snapshot,
        "clock": lambda: {"t": time.perf_counter()},
        "run": app.run_view,
        "home": app.home,
        "progress": app.progress_view,
        "lessons": app.lessons_view,
        "lesson": lambda: app.lesson_view(q["id"]),
        "chord": lambda: chord(q["name"], int(q.get("inversion", 0))),
        "history": lambda: app.recent(float(q.get("days", 14)), int(q.get("limit", 100))),
        "format": lambda: {"format": FORMAT, "pads": PADS},
    }


def _played(app: Practice, b: dict[str, Any]) -> None:
    """The computer's own keys, when there is no kit or keyboard plugged in."""
    if app.gear.has(str(b["role"])) and not app.pretend:
        raise Refused("Use the real one: it's plugged in.")
    app.hear(str(b["role"]), int(b["note"]), int(b["vel"]), time.perf_counter() - min(1.0, max(0.0, float(b.get("ago", 0)))))


def actions(app: Practice) -> dict[str, Any]:
    def by(b: dict[str, Any]) -> str:
        return "Claude" if b.get("by") == "Claude" else "you"

    return {
        "prepare": lambda b: app.prepare(**{k: b[k] for k in ("lesson", "step", "bpm", "bar", "only", "mode", "chords", "hear", "part", "to", "riff") if k in b}),
        "lineup": lambda b: app.lineup(str(b["instrument"])),
        "go": lambda b: app.go(int(b["run"]), float(b["t0"])),
        "stop": lambda b: app.stop(),
        "play": lambda b: _played(app, b),
        "role": lambda b: app.set_role(str(b["name"]), str(b["role"])),
        "look": lambda b: app.gear.again(),
        "learn_pad": lambda b: app.set_learn(b["pad"]),
        "forget_pads": lambda b: app.forget_pads(),
        "learn_button": lambda b: app.set_learn_button(b["name"]),
        "forget_button": lambda b: app.forget_button(str(b["name"])),
        "end": lambda b: app.end(),
        "passing": lambda b: app.set_passing(int(b["percent"]), int(b["seconds"])),
        "next_seconds": lambda b: app.set_next_seconds(int(b["seconds"])),
        "leeway": lambda b: app.set_leeway(str(b["how"])),
        "switch": lambda b: app.switch(str(b["name"]), bool(b["on"])),
        "save_lesson": lambda b: app.save_lesson(b["lesson"], by(b), str(b.get("why", ""))),
        "undo_lesson": lambda b: app.undo_lesson(str(b["id"]), by(b)),
        "delete_lesson": lambda b: app.delete_lesson(str(b["id"]), by(b), str(b.get("why", ""))),
        "order": lambda b: app.set_order(str(b["instrument"]), [str(i) for i in b["ids"]], by(b)),
        "update_check": lambda b: app.updater.check(),
        "update": lambda b: app.updater.install(),
    }


class Handler(BaseHTTPRequestHandler):
    app: Practice
    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: Any) -> None:
        log.debug(format, *args)

    def setup(self) -> None:
        super().setup()
        self.connection.setsockopt(6, 1, 1)  # TCP_NODELAY: small answers go straight away

    def _local(self) -> bool:
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0]
        if host in ("127.0.0.1", "localhost"):
            return True
        self._send(403, b"This app only answers on this PC.", "text/plain")
        return False

    def _send(self, code: int, body: bytes, kind: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", f"{kind}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, code: int, obj: Any) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_GET(self) -> None:
        if not self._local():
            return
        url = urlsplit(self.path)
        if url.path == "/api/events":
            return self._stream()
        if url.path.startswith("/api/"):
            read = reads(self.app, {k: v[0] for k, v in parse_qs(url.query).items()}).get(url.path[5:])
            if read is None:
                return self._json(404, {"error": "No such thing."})
            try:
                return self._json(200, read())
            except (Refused, Bad) as e:
                return self._json(409, {"error": str(e)})
            except (KeyError, TypeError, ValueError) as e:
                return self._json(400, {"error": f"Bad request: {e}"})
        file = (STATIC / ("index.html" if url.path == "/" else url.path.lstrip("/"))).resolve()
        if not file.is_relative_to(STATIC.resolve()) or not file.is_file():
            return self._send(404, b"Not found", "text/plain")
        self._send(200, file.read_bytes(), TYPES.get(file.suffix, "application/octet-stream"))

    def _stream(self) -> None:
        """The state, as soon as anything changes."""
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        seen = -1
        try:
            while True:
                with self.app.changed:
                    if self.app.rev == seen:
                        self.app.changed.wait(2.0)
                    seen = self.app.rev
                    body = json.dumps(self.app.snapshot()).encode()
                self.wfile.write(b"data: " + body + b"\n\n")
                self.wfile.flush()
        except OSError:
            pass

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(min(length, 1_000_000))
        if not self._local():
            return
        if self.headers.get(HEADER) != "1":
            return self._json(403, {"error": "Not from the app's own screen."})
        act = actions(self.app).get(self.path.removeprefix("/api/do/"))
        if act is None:
            return self._json(404, {"error": "No such action."})
        try:
            said = act(json.loads(raw or b"{}"))
        except (Refused, Bad) as e:
            return self._json(409, {"error": str(e)})
        except (KeyError, TypeError, ValueError) as e:
            return self._json(400, {"error": f"Bad request: {e}"})
        except OSError as e:
            return self._json(409, {"error": f"Couldn't be saved: {e}"})
        self._json(200, self.app.snapshot() | {"said": said if isinstance(said, str) else ""})


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"  # on Windows, reuse would let two copies share the port


def serve(app: Practice, port: int) -> ThreadingHTTPServer:
    srv = Server(("127.0.0.1", port), type("AppHandler", (Handler,), {"app": app}))
    threading.Thread(target=srv.serve_forever, name="web", daemon=True).start()
    return srv
