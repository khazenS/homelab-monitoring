"""Checks a running demo: every section must have data. Usage: check_demo.py [url]"""
import json
import sys
import time
import urllib.error
import urllib.request

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8080"
ALLOWED_EMPTY = {"count"}


def missing(value, path=""):
    if isinstance(value, dict):
        return [m for k, v in value.items() if k not in ALLOWED_EMPTY for m in missing(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [m for i, v in enumerate(value) for m in missing(v, f"{path}[{i}]")] if value else [path]
    return [path] if value is None else []


def check():
    with urllib.request.urlopen(URL + "/api/state", timeout=5) as response:
        state = json.load(response)
    sections = {k: state.get(k) for k in ("host", "containers", "pi", "network", "network_daily", "services", "dns", "logs")}
    # null is a normal value for these
    for disk in (sections["host"] or {}).get("disks", []):
        disk.pop("used")
    for service in sections["services"] or []:
        service = {k: service.pop(k) for k in ("url", "ms") if k in service}
    problems = missing(sections)
    problems += [f"{s['name']} is not up" for s in sections["services"] or [] if s["status"] != 1]
    if sections["network_daily"] and not sections["network_daily"]["outage"]["start"]:
        problems.append("the simulated outage was not detected")
    return problems + check_logs()


def check_logs():
    """Log in like the page does, search, and wait for one live message."""
    try:
        urllib.request.urlopen(URL + "/api/logs", timeout=5).close()
        return ["logs can be read without a password"]
    except urllib.error.HTTPError as error:
        if error.code != 401:
            return [f"logs without a password: {error}"]
    with urllib.request.urlopen(URL + "/api/logs/login", data=b'{"password":"demo"}', timeout=5) as response:
        cookie = {"Cookie": response.headers["Set-Cookie"].split(";")[0]}
    with urllib.request.urlopen(urllib.request.Request(URL + "/api/logs?range=24h&level=error", headers=cookie), timeout=5) as response:
        found = json.load(response)
    if not found["logs"] or any(log["level"] != "error" for log in found["logs"]):
        return ["the search for errors returned nothing or something else"]
    with urllib.request.urlopen(urllib.request.Request(URL + "/api/logs/stream", headers=cookie), timeout=15) as stream:
        for line in stream:
            if line.startswith(b"data: "):
                return []
    return ["no live logs"]


deadline = time.time() + 90
while True:
    try:
        found = check()
    except OSError as error:
        found = [repr(error)]
    if not found:
        print("demo ok")
        break
    if time.time() > deadline:
        sys.exit("demo is incomplete:\n  " + "\n  ".join(found))
    time.sleep(3)
