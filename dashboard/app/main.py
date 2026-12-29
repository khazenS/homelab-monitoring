"""Collects every section in the background and serves the page and /api/state."""
import json
import mimetypes
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import config as settings
from . import host, network, services
from .influx import Influx
from .pihole import PiHole

STATIC = Path(__file__).resolve().parent.parent / "static"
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
            "host": config["host"]["name"], "pi": config["pi"]["name"], "grafana": settings.GRAFANA_URL}


class Handler(BaseHTTPRequestHandler):
    layout = {}
    version = ""
    influx = None

    def log_message(self, *args):
        pass

    def reply(self, code, content_type, body, cache="no-store"):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", cache)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/api/state":
            body = {**state, "layout": self.layout, "version": self.version, "ts": int(time.time())}
            return self.reply(200, "application/json", json.dumps(body).encode())
        if path == "/healthz":
            healthy = time.time() - self.influx.last_ok < 60
            return self.reply(200 if healthy else 503, "text/plain", b"ok" if healthy else b"no data from influxdb")
        file = (STATIC / ("index.html" if path == "/" else path.lstrip("/"))).resolve()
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
    for section in sections:
        threading.Thread(target=keep_fresh, args=section, daemon=True).start()

    Handler.influx = influx
    Handler.layout = layout(config)
    # Open pages reload themselves when this changes.
    Handler.version = f"{config['version']}-{int(time.time())}"
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()


if __name__ == "__main__":
    main()
