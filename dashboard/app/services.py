"""Service and backup status, as reported by Uptime Kuma and the Proxmox agent."""
import time

from .influx import first_row, last, quote


def backup_status(monitor_status, last_copy, max_age_hours, now):
    """Uptime Kuma decides when the backup has a monitor, otherwise the age of the last copy does."""
    if monitor_status is not None:
        return int(monitor_status)
    if max_age_hours and last_copy:
        return 1 if now - last_copy < max_age_hours * 3600 else 0
    return None


def services(influx, config):
    items = [(group["name"], s) for group in config["groups"] for s in group.get("services", [])]
    queries = {"heartbeat": 'SELECT count("status") FROM "kuma" WHERE time > now() - 2m'}
    for i, (_, s) in enumerate(items):
        if s.get("monitor"):
            queries[f"s{i}"] = ('SELECT last("status") AS status, last("response_ms") AS ms FROM "kuma" '
                                f'WHERE "name"={quote(s["monitor"])} AND time > now() - 3m')
    for i, b in enumerate(config["backups"]):
        # Uptime Kuma forgets push monitors when it restarts, so a daily result stays valid for 30 hours.
        if b.get("monitor"):
            queries[f"b{i}"] = f'SELECT last("status") FROM "kuma" WHERE "name"={quote(b["monitor"])} AND time > now() - 30h'
        queries[f"c{i}"] = ('SELECT last("at") AS at, last("n") AS n FROM "backup" '
                            f'WHERE "layer"={quote(b.get("layer", ""))} AND time > now() - 1h')
    data = influx.query(queries)

    out = []
    for i, (group, s) in enumerate(items):
        if s.get("monitor"):
            row = first_row(data[f"s{i}"])
            status = row.get("status")
            ms = row.get("ms")
        else:  # the monitoring system itself
            status, ms = 1 if last(data["heartbeat"]) else 0, None
        out.append({"group": group, "name": s["name"], "url": s.get("url"), "icon": s.get("icon"), "kind": "service",
                    "status": None if status is None else int(status), "ms": ms if ms and ms > 0 else None})
    for i, b in enumerate(config["backups"]):
        copy = first_row(data[f"c{i}"])
        status = backup_status(last(data.get(f"b{i}")), copy.get("at"), b.get("max_age_hours"), time.time())
        out.append({"group": "Backups", "name": b["name"], "url": None, "icon": b.get("icon", "archive"), "kind": "backup",
                    "status": status, "at": copy.get("at"), "count": copy.get("n"), "schedule": b.get("schedule", "")})
    return out
