"""Secrets and addresses come from the environment, the layout comes from config.toml."""
import hashlib
import os
import tomllib


def load(path):
    with open(path, "rb") as f:
        raw = f.read()
    config = tomllib.loads(raw.decode())
    host = config.setdefault("host", {})
    host.setdefault("name", "Server")
    host.setdefault("nic", "nic0")
    host.setdefault("cpu_chip", "k10temp")
    host.setdefault("cpu_feature", "Tctl")
    host.setdefault("system_storages", ["local", "local-lvm"])
    host.setdefault("hidden_containers", [])
    host.setdefault("disks", [])
    config.setdefault("pi", {}).setdefault("name", "Raspberry Pi")
    config.setdefault("ups", {}).setdefault("mains_min_volts", 20)
    config.setdefault("dns", {}).setdefault("monitor", "")
    config.setdefault("groups", [])
    config.setdefault("backups", [])
    config["version"] = hashlib.sha256(raw).hexdigest()[:12]
    return config


CONFIG_FILE = os.environ.get("CONFIG_FILE", "/config/config.toml")
PIHOLE_URL = os.environ.get("PIHOLE_URL", "").rstrip("/")
PIHOLE_PASSWORD = os.environ.get("PIHOLE_PASSWORD", "")
GRAFANA_URL = os.environ.get("GRAFANA_URL", "")
LOGS_URL = os.environ.get("LOGS_URL", "")
LOGS_PASSWORD = os.environ.get("LOGS_PASSWORD", "")
