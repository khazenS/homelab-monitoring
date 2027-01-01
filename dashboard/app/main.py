"""Collects every section in the background and serves the page and /api/state."""
import json
import mimetypes
import os
import threading
import time
import urllib.parse
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config as settings
from . import host, network, services
from .influx import Influx
from .logs import BadRequest, Login, Logs
from .pihole import PiHole

STATIC = Path(__file__).resolve().parent.parent / "static"
PAGES = {"/": "index.html", "/logs": "logs.html"}
MAX_STREAMS = 8
state = {}


def keep_fresh(name, collect, every):
    """Refresh one section forever. A failing section becomes null, the others keep working."""
    while True:
        try:
            state[name] = collect()
        except Exception as error:
            print(f"{name}: {error!r}", flush=True)
            state[name] = None
        time.sleep(every)


def layout(config):
    """The part of the config the page needs."""
    return {"disks": [{"dev": d["dev"], "label": d["label"], "warn": d.get("warn", 45), "crit": d.get("crit", 55)}
                      for d in config["host"]["disks"]],
            "host": config["host"]["name"], "pi": config["pi"]["name"], "grafana": settings.GRAFANA_URL,
            "logs": bool(settings.LOGS_PASSWORD)}


class Handler(BaseHTTPRequestHandler):
    layout = {}
    version = ""
    influx = None
    logs = None
    login = None
    streams = threading.BoundedSemaphore(MAX_STREAMS)

    def log_message(self, *args):
        pass

    def reply(self, code, content_type, body, cache="no-store", cookie=None):
        self.send_response(code)
        if cookie:
            self.send_header("Set-Cookie", cookie)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, code, body, cookie=None):
        self.reply(code, "application/json", json.dumps(body).encode(), cookie=cookie)

    def login_token(self):
        """The token from the cookie, or None if it is missing or not valid."""
        try:
            cookie = SimpleCookie(self.headers.get("Cookie", "")).get("logs")
        except CookieError:
            return None
        return cookie.value if cookie and self.login.valid(cookie.value, time.time()) else None

    def login_cookie(self, token):
        return f"logs={token}; Path=/api/logs; Max-Age={self.login.DAYS * 86400}; HttpOnly; SameSite=Strict"

    def do_POST(self):
        if self.path != "/api/logs/login" or not self.login:
            return self.reply(404, "text/plain", b"not found")
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length < 2000:
                raise ValueError
            password = json.loads(self.rfile.read(length))["password"]
            token = self.login.attempt(password, time.time())
        except (ValueError, KeyError, TypeError, AttributeError):
            return self.reply_json(400, {"error": "bad request"})
        except PermissionError:
            return self.reply_json(429, {"error": "Too many tries, wait a minute"})
        if not token:
            return self.reply_json(401, {"error": "Wrong password"})
        self.reply_json(200, {}, self.login_cookie(token))

    def get_logs(self, path):
        if not self.logs:
            return self.reply_json(404, {"error": "Logs are off. Set LOGS_PASSWORD to turn them on."})
        token = self.login_token()
        if not token:
            return self.reply_json(401, {"error": "login needed"})
        params = dict(urllib.parse.parse_qsl(self.path.partition("?")[2]))
        try:
            if path == "/api/logs":
                renewed = self.login.renew(token, time.time())
                return self.reply_json(200, self.logs.search(params, int(time.time())),
                                       self.login_cookie(renewed) if renewed else None)
            if path == "/api/logs/stream":
                return self.stream_logs(params)
        except BadRequest as error:
            return self.reply_json(400, {"error": str(error)})
        except (OSError, ValueError) as error:
            print(f"logs: {error!r}", flush=True)
            return self.reply_json(502, {"error": "The log store does not answer"})
        self.reply(404, "text/plain", b"not found")

    def stream_logs(self, params):
        if not self.streams.acquire(blocking=False):
            return self.reply_json(503, {"error": "Too many open log pages"})
        try:
            batches = self.logs.follow(params)
            batch = next(batches)  # errors here still get a normal error reply
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Accel-Buffering", "no")
            self.end_headers()
            try:
                while True:
                    # The comment line also tells us when the browser is gone.
                    self.wfile.write(f"data: {json.dumps(batch)}\n\n".encode() if batch else b":\n\n")
                    batch = next(batches)
            except (OSError, ValueError):
                self.close_connection = True  # the browser reconnects by itself
        finally:
            self.streams.release()

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/logs" or path.startswith("/api/logs/"):
            return self.get_logs(path)
        if path == "/api/state":
            body = {**state, "layout": self.layout, "version": self.version, "ts": int(time.time())}
            return self.reply(200, "application/json", json.dumps(body).encode())
        if path == "/healthz":
            healthy = time.time() - self.influx.last_ok < 60
            return self.reply(200 if healthy else 503, "text/plain", b"ok" if healthy else b"no data from influxdb")
        file = (STATIC / PAGES.get(path, path.lstrip("/"))).resolve()
        if not file.is_relative_to(STATIC) or not file.is_file():
            return self.reply(404, "text/plain", b"not found")
        cache = "public, max-age=31536000" if file.suffix == ".woff2" else "no-cache"
        self.reply(200, mimetypes.guess_type(file.name)[0] or "application/octet-stream", file.read_bytes(), cache)


def main():
    config = settings.load(settings.CONFIG_FILE)
    influx = Influx(os.environ["INFLUX_URL"], os.environ["INFLUX_DB"],
                    os.environ.get("INFLUX_USER", ""), os.environ.get("INFLUX_PASSWORD", ""))
    sections = [
        ("host", lambda: host.host(influx, config), 5),
        ("containers", lambda: host.containers(influx, config), 5),
        ("pi", lambda: host.pi(influx, config), 5),
        ("network", lambda: network.live(influx, config), 5),
        ("network_daily", lambda: network.daily(influx, config), 60),
        ("services", lambda: services.services(influx, config), 15),
    ]
    if settings.PIHOLE_URL:
        sections.append(("dns", PiHole(settings.PIHOLE_URL, settings.PIHOLE_PASSWORD).summary, 30))
    if settings.LOGS_URL and settings.LOGS_PASSWORD:
        Handler.logs, Handler.login = Logs(settings.LOGS_URL), Login(settings.LOGS_PASSWORD)
        sections.append(("logs", Handler.logs.summary, 30))
    for section in sections:
        threading.Thread(target=keep_fresh, args=section, daemon=True).start()

    Handler.influx = influx
    Handler.layout = layout(config)
    # Open pages reload themselves when this changes.
    Handler.version = f"{config['version']}-{int(time.time())}"
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()


if __name__ == "__main__":
    main()
