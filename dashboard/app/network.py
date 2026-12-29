"""Internet and gateway reachability, server traffic, line speed."""
import time

from .influx import first_row, last, points, quote, rates

HISTORY = "time > now() - 3h GROUP BY time(5m) fill(none)"
PROBE_SECONDS = 10


def find_outage(failures, now):
    """Latest outage from failed probe times. One lost probe is not an outage, two in a row is."""
    runs = []
    for t in failures:
        if runs and t - runs[-1][-1] <= PROBE_SECONDS * 2.5:
            runs[-1].append(t)
        else:
            runs.append([t])
    runs = [run for run in runs if len(run) >= 2]
    if not runs:
        return {"start": None}
    run = runs[-1]
    return {"start": run[0], "duration": run[-1] - run[0] + PROBE_SECONDS,
            "ongoing": now - run[-1] < PROBE_SECONDS * 3}


def hourly(rows, now):
    """24 values, oldest first. Hours without data are None."""
    hour = int(now) // 3600 * 3600
    values = {t: v for t, v in rows}
    return [values.get(hour - (23 - i) * 3600) for i in range(24)]


def _mbps(field, nic):
    return f'SELECT non_negative_derivative(mean("{field}"), 1s) * 8 / 1000000 FROM "nics" WHERE "instance"={nic}'


def live(influx, config):
    nic = quote(config["host"]["nic"])
    probe = lambda target: f'FROM "net" WHERE "target"=\'{target}\''
    recent = "time > now() - 3m GROUP BY time(30s) fill(none)"
    data = influx.query({
        "rx": f'{_mbps("receive", nic)} AND {recent}',
        "tx": f'{_mbps("transmit", nic)} AND {recent}',
        "ping": f'SELECT mean("ms") {probe("internet")} AND time > now() - 40s',
        "gateway": f'SELECT mean("ms") {probe("gateway")} AND time > now() - 40s',
        "online": f'SELECT last("ok") {probe("internet")} AND time > now() - 1m',
        "dns_ms": f'SELECT last("response_ms") FROM "kuma" WHERE "name"={quote(config["dns"]["monitor"])} AND time > now() - 3m',
        "h_rx": f'{_mbps("receive", nic)} AND {HISTORY}',
        "h_tx": f'{_mbps("transmit", nic)} AND {HISTORY}',
        "h_ping": f'SELECT mean("ms") {probe("internet")} AND {HISTORY}',
        "h_gateway": f'SELECT mean("ms") {probe("gateway")} AND {HISTORY}',
        "top": 'SELECT non_negative_derivative(last("netin"), 1s) * 8 / 1000000 AS rx, '
               'non_negative_derivative(last("netout"), 1s) * 8 / 1000000 AS tx FROM "system" '
               "WHERE \"object\"='lxc' AND time > now() - 3m GROUP BY time(1m), \"host\" fill(none)",
    })
    out = {name: last(data[name]) for name in ("rx", "tx", "ping", "gateway", "online", "dns_ms")}
    out["history"] = {"rx": rates(data["h_rx"]), "tx": rates(data["h_tx"]),
                      "ping": points(data["h_ping"]), "gateway": points(data["h_gateway"])}
    top = []
    for series in data["top"]:
        name = series["tags"]["host"]
        rows = [r for r in series["values"] if r[1] is not None and r[2] is not None]
        if rows and name not in config["host"]["hidden_containers"]:
            top.append({"name": name, "mbps": rows[-1][1] + rows[-1][2]})
    out["top"] = sorted(top, key=lambda c: -c["mbps"])[:2]
    return out


def daily(influx, config):
    now = time.time()
    midnight = int(time.mktime(time.localtime(now)[:3] + (0, 0, 0, 0, 0, -1)))
    day_start = int(now) // 3600 * 3600 - 23 * 3600
    nic = quote(config["host"]["nic"])
    ok = lambda target: f'SELECT mean("ok")*100 FROM "net" WHERE "target"=\'{target}\''
    total = lambda field: (f'SELECT sum("d") FROM (SELECT non_negative_difference(last("{field}")) AS d FROM "nics" '
                           f'WHERE "instance"={nic} AND time >= {midnight}s GROUP BY time(1m))')
    data = influx.query({
        "day_rx": total("receive"),
        "day_tx": total("transmit"),
        "uptime": f'{ok("internet")} AND time > now() - 24h',
        "ok_1h": f'{ok("internet")} AND time > now() - 1h',
        "hours": f'{ok("internet")} AND time >= {day_start}s GROUP BY time(1h) fill(none)',
        "gateway_hours": f'{ok("gateway")} AND time >= {day_start}s GROUP BY time(1h) fill(none)',
        "failures": 'SELECT "ok" FROM "net" WHERE "target"=\'internet\' AND "ok"=0 AND time > now() - 7d',
        "speed": 'SELECT "down", "up" FROM "speed" WHERE time > now() - 2d ORDER BY time DESC LIMIT 1',
    })
    rows = lambda name: data[name][0]["values"] if data[name] else []
    ok_1h = last(data["ok_1h"])
    return {"day_rx": last(data["day_rx"]), "day_tx": last(data["day_tx"]), "uptime": last(data["uptime"]),
            "loss": None if ok_1h is None else 100 - ok_1h,
            "hours": hourly(rows("hours"), now), "gateway_hours": hourly(rows("gateway_hours"), now),
            "outage": find_outage([r[0] for r in rows("failures")], now),
            "speed": first_row(data["speed"]) or None}
