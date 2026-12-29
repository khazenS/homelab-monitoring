#!/bin/bash
# Sends Raspberry Pi health and UPS voltage to InfluxDB. Only reads. Run every minute from cron.
# Settings: pi-metrics.env next to this script.

# shellcheck source=/dev/null
. "$(dirname "$0")/pi-metrics.env"
now=$(date +%s)

cpu_times() { awk '/^cpu /{print $2+$3+$4+$5+$6+$7+$8, $5+$6}' /proc/stat; }
read -r total1 idle1 < <(cpu_times); sleep 1; read -r total2 idle2 < <(cpu_times)
cpu=$(awk "BEGIN{printf \"%.1f\", (1 - ($idle2 - $idle1) / ($total2 - $total1)) * 100}")
temp=$(awk '{printf "%.1f", $1/1000}' /sys/class/thermal/thermal_zone0/temp)
mem=$(awk '/MemTotal/{t=$2} /MemAvailable/{a=$2} END{printf "%.1f", (1-a/t)*100}' /proc/meminfo)
disk=$(df --output=pcent / | tail -1 | tr -dc 0-9)
throttled=$(($(vcgencmd get_throttled | cut -d= -f2)))
# The throttled flag stays set until reboot, so recent low voltage events are counted from the kernel log.
low_voltage=$(dmesg --time-format iso | grep -i "undervoltage detected" | cut -d' ' -f1 | date -f - +%s | awk -v since=$((now - 86400)) '$1 >= since' | wc -l)
data="pi,host=$(hostname) temp=$temp,cpu=$cpu,mem=$mem,disk=${disk}i,throttled=${throttled}i,uv24=${low_voltage}i $now"

# The UPS monitor keeps its latest reading in a JSON file. Old readings are ignored.
if [ -r "$UPS_FILE" ]; then
  data+=$'\n'$(python3 - "$UPS_FILE" "$now" "$UPS_KEYS" "$(hostname)" <<'PY'
import json, sys
path, now, keys = sys.argv[1], int(sys.argv[2]), sys.argv[3].split()
with open(path) as f:
    reading = json.load(f)
taken, mains, battery = (reading[key] for key in keys)
age = int(now - taken)
if age < 120:
    print(f"ups,host={sys.argv[4]} mains={mains},battery={battery},age={age}i {now}")
PY
)
fi

curl -sS -f -m 5 -K - --data-binary "$data" "$INFLUX_URL/write?db=homelab&precision=s" <<<"user = \"writer:$INFLUX_PASSWORD\""
