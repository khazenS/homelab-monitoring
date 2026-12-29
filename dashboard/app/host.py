"""Proxmox host, containers, Raspberry Pi and UPS."""
from .influx import first_row, last, points, quote, rates

HISTORY = "time > now() - 3h GROUP BY time(5m) fill(none)"
WATTS = 'non_negative_derivative(mean("energy_uj"), 1s) / 1000000'
SMART_FIELDS = ("passed", "used", "spare", "media_err", "crit", "realloc", "pending", "uncorr")


def disk_health(smart):
    """Turn a SMART summary into ok, warn or bad."""
    value = lambda key, default=0: default if smart.get(key) is None else smart[key]
    if smart.get("used") is not None:  # NVMe
        bad = value("crit") > 0 or value("media_err") > 0 or value("spare", 100) < 10
        warn = value("used") >= 80 or value("spare", 100) < 30
        detail = f"{value('used')}% worn"
    else:
        bad = value("pending") > 0 or value("uncorr") > 0
        warn = value("realloc") > 0
        errors = value("realloc") + value("pending") + value("uncorr")
        detail = f"{errors} errors"
    bad = bad or smart.get("passed") == 0
    return {"state": "bad" if bad else "warn" if warn else "ok", "detail": detail}


def host(influx, config):
    conf = config["host"]
    node = "\"object\"='nodes'"
    sensor = f'"chip"={quote(conf["cpu_chip"])} AND "feature"={quote(conf["cpu_feature"])}'
    rapl = "\"source\"='rapl' AND \"domain\"='package-0'"
    storages = " OR ".join(f'"host"={quote(s)}' for s in conf["system_storages"])
    queries = {
        "cpu": f'SELECT mean("cpu")*100 FROM "cpustat" WHERE {node} AND time > now() - 2m',
        "mem": f'SELECT mean("memused")/mean("memtotal")*100 FROM "memory" WHERE {node} AND time > now() - 2m',
        "mem_total": f'SELECT last("memtotal") FROM "memory" WHERE {node} AND time > now() - 5m',
        "temp": f'SELECT mean("temp") FROM "sensors" WHERE {sensor} AND time > now() - 2m',
        "power": f'SELECT {WATTS} FROM "power" WHERE {rapl} AND time > now() - 3m GROUP BY time(1m) fill(none)',
        "uptime": f'SELECT last("uptime") FROM "system" WHERE {node} AND time > now() - 5m',
        "pool": 'SELECT last("health") AS health, last("cap") AS used FROM "zpool" WHERE time > now() - 5m',
        "h_cpu": f'SELECT mean("cpu")*100 FROM "cpustat" WHERE {node} AND {HISTORY}',
        "h_mem": f'SELECT mean("memused")/mean("memtotal")*100 FROM "memory" WHERE {node} AND {HISTORY}',
        "h_power": f'SELECT {WATTS} FROM "power" WHERE {rapl} AND {HISTORY}',
        "disk_temps": 'SELECT mean("temp") FROM "disk_temp" WHERE time > now() - 3m GROUP BY "dev"',
        "smart": "SELECT " + ", ".join(f'last("{f}") AS {f}' for f in SMART_FIELDS)
                 + ' FROM "smart" WHERE time > now() - 3d GROUP BY "dev"',
        "storage": f'SELECT last("used") AS used, last("total") AS total FROM "system" '
                   f"WHERE \"object\"='storages' AND ({storages}) AND time > now() - 5m GROUP BY \"host\"",
    }
    data = influx.query(queries)
    out = {name: last(data[name]) for name in ("cpu", "mem", "mem_total", "temp", "power", "uptime")}
    out["history"] = {"cpu": points(data["h_cpu"]), "mem": points(data["h_mem"]), "power": rates(data["h_power"])}
    pool = first_row(data["pool"])
    out["pool"] = {"health": pool["health"], "used": pool["used"]} if pool else None

    temps = {s["tags"]["dev"]: s["values"][0][1] for s in data["disk_temps"]}
    smart = {s["tags"]["dev"]: dict(zip(s["columns"], s["values"][0])) for s in data["smart"]}
    rows = [dict(zip(s["columns"], s["values"][0])) for s in data["storage"]]
    total = sum(r["total"] for r in rows)
    system_used = sum(r["used"] for r in rows) / total * 100 if total else None
    out["disks"] = []
    for disk in conf["disks"]:
        dev = disk["dev"]
        health = disk_health(smart[dev]) if dev in smart else {"state": None, "detail": ""}
        out["disks"].append({"dev": dev, "temp": temps.get(dev),
                             "used": system_used if disk.get("system") else None, **health})
    return out


def containers(influx, config):
    lxc = "\"object\"='lxc'"
    data = influx.query({
        "cpu": f'SELECT mean("cpu")*100 FROM "system" WHERE {lxc} AND time > now() - 1m GROUP BY "host"',
        "mem": f'SELECT last("mem")/last("maxmem")*100 FROM "system" WHERE {lxc} AND time > now() - 5m GROUP BY "host"',
        "disk": f'SELECT last("disk")/last("maxdisk")*100 FROM "system" WHERE {lxc} AND time > now() - 5m GROUP BY "host"',
    })
    values = {name: {s["tags"]["host"]: s["values"][0][1] for s in series} for name, series in data.items()}
    hidden = config["host"]["hidden_containers"]
    return [{"name": name, "cpu": values["cpu"][name], "mem": values["mem"].get(name), "disk": values["disk"].get(name)}
            for name in sorted(values["cpu"]) if name not in hidden]


def pi(influx, config):
    fields = ("temp", "cpu", "mem", "disk", "throttled", "uv24")
    select = ", ".join(f'last("{f}") AS {f}' for f in fields)
    data = influx.query({
        "pi": f'SELECT {select} FROM "pi" WHERE time > now() - 5m',
        "ups": 'SELECT last("mains") AS mains, last("battery") AS battery, last("age") AS age '
               'FROM "ups" WHERE time > now() - 30m',
    })
    board, ups = first_row(data["pi"]), first_row(data["ups"])
    board.pop("time", None)
    ups.pop("time", None)
    if ups.get("mains") is not None:
        ups["on_mains"] = ups["mains"] > config["ups"]["mains_min_volts"]
    return {"board": board, "ups": ups}
