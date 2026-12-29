"""Feeds InfluxDB with made-up homelab data and imitates the Pi-hole API, so the demo needs no hardware."""
import base64
import json
import math
import os
import random
import threading
import time
import tomllib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

URL = f"{os.environ['INFLUX_URL']}/write?db={os.environ['INFLUX_DB']}&precision=s"
AUTH = base64.b64encode(f"{os.environ['INFLUX_USER']}:{os.environ['INFLUX_PASSWORD']}".encode()).decode()
CONTAINERS = {"pihole": 2, "cloudflared": 1, "monitoring": 6, "nextcloud": 9, "immich": 14, "vaultwarden": 1, "proxy": 2, "website": 3}
GB = 2 ** 30
STEP = 10


def wave(t, base, swing, period=3600):
    """Several slow waves plus noise, so graphs look like real load. Each metric gets its own shape."""
    phase = base * 1000 % 7
    slow = sum(math.sin(2 * math.pi * t / (period * k) + phase * k) / n for n, k in enumerate((5.3, 1.7, .61, .23), 1))
    return max(base * .1, base + swing * (slow * .6 + random.uniform(-.3, .3)))


def escape(name):
    return name.replace(" ", "\\ ")


class Counters:
    """Totals that only go up, as real energy and traffic counters do."""

    def __init__(self):
        self.values = {}

    def add(self, name, amount):
        self.values[name] = self.values.get(name, 10 ** 9) + int(amount)
        return self.values[name]


def sample(t, counters, monitors, start):
    outage = start - 7200 <= t < start - 7200 + 90  # one short outage two hours before the demo started
    lines = [
        f"cpustat,object=nodes,host=pve cpu={wave(t, .18, .08):.4f}",
        f"memory,object=nodes,host=pve memused={wave(t, 19, 1.5, 9000) * GB:.0f},memtotal={32 * GB}",
        f"system,object=nodes,host=pve uptime={3_300_000 + t - start}i",
        f"system,object=storages,host=local used={38 * GB},total={94 * GB}",
        f"system,object=storages,host=local-lvm used={120 * GB},total={340 * GB}",
        f"sensors,host=pve,chip=k10temp,feature=Tctl temp={wave(t, 47, 4):.1f}",
        f"power,host=pve,source=rapl,domain=package-0 energy_uj={counters.add('energy', wave(t, 24, 7) * 1e6 * STEP)}i",
        'zpool,host=pve,pool=tank health="ONLINE",cap=41i',
        f"nics,object=nodes,instance=nic0 receive={counters.add('rx', wave(t, 6, 5) * 125000 * STEP)},transmit={counters.add('tx', wave(t, 3, 2.5) * 125000 * STEP)}",
        f"pi,host=raspberrypi temp={wave(t, 51, 2):.1f},cpu={wave(t, 9, 4):.1f},mem={wave(t, 38, 2):.1f},disk=22i,throttled=0i,uv24=0i",
        f"ups,host=raspberrypi mains={wave(t, 24.1, .05):.2f},battery={wave(t, 27.2, .05):.2f},age=4i",
        "net,target=internet ok=0i" if outage else f"net,target=internet ok=1i,ms={wave(t, 14, 3):.2f}",
        f"net,target=gateway ok=1i,ms={wave(t, .7, .2):.2f}",
    ]
    lines += [f"disk_temp,host=pve,dev={dev} temp={round(wave(t, temp, 1))}i" for dev, temp in (("nvme0", 44), ("sda", 36), ("sdb", 37))]
    for name, load in CONTAINERS.items():
        traffic = wave(t, load / 8, load / 10) * 125000 * STEP
        lines.append(f"system,object=lxc,host={name} cpu={wave(t, load / 100, load / 300):.4f},mem={wave(t, 30 + load * 2, 3) * GB / 25:.0f},maxmem={4 * GB},"
                     f"disk={(4 + load) * GB},maxdisk={32 * GB},netin={counters.add(name + 'in', traffic)},netout={counters.add(name + 'out', traffic / 2)}")
    lines += [f"kuma,name={escape(m)} status=1,response_ms={wave(t, 45, 25):.0f}" for m in monitors]
    return [f"{line} {t}" for line in lines]


def slow_sample(t):
    """SMART, backups and speed test: written rarely in real life too."""
    today = t - (t % 86400)
    return [f"{line} {t}" for line in (
        "smart,host=pve,dev=nvme0 passed=1i,used=4i,spare=100i,media_err=0i,crit=0i",
        "smart,host=pve,dev=sda passed=1i,realloc=0i,pending=0i,uncorr=0i",
        "smart,host=pve,dev=sdb passed=1i,realloc=0i,pending=0i,uncorr=0i",
        f"backup,layer=containers at={today}i,n={len(CONTAINERS)}i",
        f"backup,layer=container-103 at={today + 600}i",
        f"backup,layer=snapshots at={t - t % 3600}i",
        f"backup,layer=offsite at={today + 1800}i",
        "speed down=94.2,up=18.7",
    )]


def write(lines):
    request = urllib.request.Request(URL, data="\n".join(lines).encode(), headers={"Authorization": "Basic " + AUTH})
    urllib.request.urlopen(request, timeout=30).close()


class PiHole(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def answer(self, body, code=200):
        self.send_response(code)
        self.end_headers()
        self.wfile.write(json.dumps(body).encode())

    def do_POST(self):
        self.answer({"session": {"sid": "demo"}})

    def do_GET(self):
        if self.headers.get("sid") != "demo":
            return self.answer({}, 401)
        now = int(time.time())
        history = [{"total": round(wave(i, 320, 180, 72)), "blocked": round(wave(i, 60, 30, 72))} for i in range(144)]
        total, blocked = sum(h["total"] for h in history), sum(h["blocked"] for h in history)
        self.answer({
            "/api/stats/summary": {
                "queries": {"total": total, "blocked": blocked, "percent_blocked": blocked / total * 100,
                            "cached": round(total * .46), "forwarded": round(total * .35), "unique_domains": 3120},
                "clients": {"active": 11, "total": 17},
                "gravity": {"domains_being_blocked": 1_240_000, "last_update": now - 2 * 86400}},
            "/api/history": {"history": history},
            "/api/stats/top_domains": {"domains": [{"domain": "ads.example.net", "count": 1840}]},
            "/api/stats/top_clients": {"clients": [{"ip": "192.0.2.24", "count": 9120}]},
            "/api/dns/blocking": {"blocking": "enabled"},
        }[self.path.split("?")[0]])


def main():
    threading.Thread(target=ThreadingHTTPServer(("0.0.0.0", 8081), PiHole).serve_forever, daemon=True).start()
    with open("config.example.toml", "rb") as f:
        config = tomllib.load(f)
    items = [s for g in config["groups"] for s in g["services"]] + config["backups"]
    monitors = [item["monitor"] for item in items if item.get("monitor")]

    start = int(time.time()) // STEP * STEP
    counters, batch = Counters(), []
    for t in range(start - 86400, start, STEP):
        batch += sample(t, counters, monitors, start)
        if len(batch) > 20000:
            write(batch)
            batch = []
    write(batch + slow_sample(start - 60))
    print("24 hours of history written", flush=True)
    while True:
        now = int(time.time())
        try:
            write(sample(now, counters, monitors, start) + slow_sample(now))
        except urllib.error.URLError as error:
            print(f"write failed: {error!r}", flush=True)
        time.sleep(STEP)


if __name__ == "__main__":
    main()
