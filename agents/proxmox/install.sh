#!/bin/bash
# Run as root on the Proxmox host, after creating /etc/homelab-sensors.env.
set -euo pipefail
cd "$(dirname "$0")"

[ -f /etc/homelab-sensors.env ] || { echo "Create /etc/homelab-sensors.env first, see homelab-sensors.env.example"; exit 1; }
chmod 600 /etc/homelab-sensors.env
install -m 755 host-sensors.sh /usr/local/bin/host-sensors.sh
install -m 644 host-sensors.service /etc/systemd/system/host-sensors.service
systemctl daemon-reload
systemctl enable host-sensors.service
systemctl restart host-sensors.service
systemctl --no-pager status host-sensors.service
