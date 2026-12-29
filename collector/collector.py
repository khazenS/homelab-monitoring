"""Writes Uptime Kuma status, internet latency and line speed to InfluxDB."""
import base64
import os
import re
import socket
import threading
import time
import urllib.request

INFLUX = f"{os.environ['INFLUX_URL']}/write?db={os.environ['INFLUX_DB']}&precision=s"
INFLUX_AUTH = f"{os.environ.get('INFLUX_USER', '')}:{os.environ.get('INFLUX_PASSWORD', '')}"
KUMA_URL = os.environ.get("KUMA_URL", "").rstrip("/")
KUMA_API_KEY = os.environ.get("KUMA_API_KEY", "")
GATEWAY = os.environ.get("GATEWAY", "")
SPEEDTEST_HOURS = {int(h) for h in os.environ.get("SPEEDTEST_HOURS", "").split(",") if h.strip()}

INTERNET = [("1.1.1.1", 443), ("8.8.8.8", 443)]
SPEEDTEST = "https://speed.cloudflare.com/"
METRIC = re.compile(r"^(monitor_status|monitor_response_time)\{(.*)\}\s+(\S+)$")
LABEL = re.compile(r'(\w+)="((?:[^"\\]|\\.)*)"')


def basic(credentials):
    return {"Authorization": "Basic " + base64.b64encode(credentials.encode()).decode()}


def escape(tag):
    return str(tag).replace("\\", "\\\\").replace(" ", "\\ ").replace(",", "\\,").replace("=", "\\=")


def write(lines):
    if lines:
        request = urllib.request.Request(INFLUX, data="\n".join(lines).encode(), headers=basic(INFLUX_AUTH))
        urllib.request.urlopen(request, timeout=10).close()


def parse_kuma(text, now):
    """Prometheus text from Uptime Kuma to InfluxDB lines."""
    monitors = {}
    for line in text.splitlines():
        match = METRIC.match(line)
        if not match:
            continue
        metric, labels, value = match.groups()
        name = dict(LABEL.findall(labels))["monitor_name"]
        field = "status" if metric == "monitor_status" else "response_ms"
        monitors.setdefault(name, {})[field] = float(value)
    lines = []
    for name, fields in monitors.items():
        if "status" in fields:
            values = ",".join(f"{k}={int(v) if k == 'status' else v}" for k, v in fields.items())
            lines.append(f"kuma,name={escape(name)} {values} {now}")
    return lines


def kuma():
    request = urllib.request.Request(KUMA_URL + "/metrics", headers=basic(":" + KUMA_API_KEY))
    with urllib.request.urlopen(request, timeout=10) as response:
        write(parse_kuma(response.read().decode(), int(time.time())))


def tcp_ms(address):
    """TCP connect time. Works without the raw socket permission that ping needs."""
    start = time.perf_counter()
    try:
        socket.create_connection(address, timeout=2).close()
        return (time.perf_counter() - start) * 1000
    except OSError:
        return None


def probe():
    """The internet is up if either target answers."""
    now = int(time.time())
    replies = [ms for ms in map(tcp_ms, INTERNET) if ms is not None]
    results = {"internet": min(replies, default=None)}
    if GATEWAY:
        address, _, port = GATEWAY.partition(":")
        results["gateway"] = tcp_ms((address, int(port or 80)))
    write([f"net,target={target} ok=0i {now}" if ms is None else f"net,target={target} ok=1i,ms={ms:.2f} {now}"
           for target, ms in results.items()])


def transfer_mbps(path, size, data=None):
    start = time.perf_counter()
    request = urllib.request.Request(SPEEDTEST + path, data=data, headers={"User-Agent": "homelab-monitoring"})
    with urllib.request.urlopen(request, timeout=30) as response:
        response.read()
    return size * 8 / (time.perf_counter() - start) / 1e6


def speedtest():
    if time.localtime().tm_hour not in SPEEDTEST_HOURS:
        return
    down = transfer_mbps("__down?bytes=50000000", 50_000_000)
    up = transfer_mbps("__up", 20_000_000, b"0" * 20_000_000)
    write([f"speed down={down:.2f},up={up:.2f} {int(time.time())}"])


def loop(task, wait):
    while True:
        time.sleep(wait())
        try:
            task()
        except Exception as error:
            print(f"{task.__name__}: {error!r}", flush=True)


def main():
    tasks = [(probe, lambda: 10)]
    if KUMA_URL:
        tasks.append((kuma, lambda: 30))
    if SPEEDTEST_HOURS:
        tasks.append((speedtest, lambda: 3600 - time.time() % 3600))
    threads = [threading.Thread(target=loop, args=task) for task in tasks]
    for thread in threads:
        thread.start()


if __name__ == "__main__":
    main()
