#!/bin/bash
# Sends temperatures, power, disk health and backup age from a Proxmox host to InfluxDB. Only reads.
# host-sensors.sh --once prints the data instead of sending it.
# Settings: /etc/homelab-sensors.env

HOST=$(hostname)

sensors() {
  local now=$1 chip_dir chip input base label file name dev temp
  for chip_dir in /sys/class/hwmon/hwmon*; do
    [ -r "$chip_dir/name" ] || continue
    chip=$(<"$chip_dir/name")
    for input in "$chip_dir"/temp*_input; do
      [ -r "$input" ] || continue
      base=${input%_input}
      label=$(cat "${base}_label" 2>/dev/null || basename "$base")
      temp=$(cat "$input" 2>/dev/null) || continue
      echo "sensors,host=$HOST,chip=${chip// /_},feature=${label// /_} temp=$(awk "BEGIN{print $temp/1000}") $now"
    done
  done
  for file in /sys/class/powercap/*/energy_uj; do
    [ -r "$file" ] || continue
    name=$(cat "$(dirname "$file")/name")
    echo "power,host=$HOST,source=rapl,domain=${name// /_} energy_uj=$(<"$file")i $now"
  done
  # -n standby: do not wake a sleeping disk just to read its temperature
  for dev in $DISKS; do
    temp=$(smartctl -n standby -j -A "/dev/$dev" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("temperature", {}).get("current", ""))')
    [ -n "$temp" ] && echo "disk_temp,host=$HOST,dev=$dev temp=${temp}i $now"
  done
  zpool list -H -o name,health,capacity 2>/dev/null | while read -r pool health used; do
    echo "zpool,host=$HOST,pool=$pool health=\"$health\",cap=${used%\%}i $now"
  done
}

smart() {
  local now=$1 dev
  for dev in $DISKS; do
    smartctl -n standby -j -a "/dev/$dev" | python3 -c '
import json, sys
host, dev, now = sys.argv[1:]
data = json.load(sys.stdin)
if "smart_status" not in data:
    sys.exit()  # disk is asleep
fields = {"passed": int(data["smart_status"]["passed"])}
nvme = data.get("nvme_smart_health_information_log")
if nvme:
    fields.update(used=nvme["percentage_used"], spare=nvme["available_spare"], media_err=nvme["media_errors"], crit=nvme["critical_warning"])
else:
    raw = {a["id"]: a["raw"]["value"] for a in data["ata_smart_attributes"]["table"]}
    fields.update(realloc=raw.get(5, 0), pending=raw.get(197, 0), uncorr=raw.get(198, 0))
print(f"smart,host={host},dev={dev} " + ",".join(f"{k}={v}i" for k, v in fields.items()) + f" {now}")
' "$HOST" "$dev" "$now"
  done
}

newest() { find "$VZDUMP_DIR" "$@" -printf '%T@\n' | sort -n | tail -1 | cut -d. -f1; }

backups() {
  local now=$1 id at count dataset created exclude=()
  if [ -n "$VZDUMP_DIR" ]; then
    # containers with their own backup job are reported on their own
    for id in $VZDUMP_SEPARATE; do
      exclude+=(! -name "vzdump-lxc-$id-*")
      at=$(newest -name "vzdump-lxc-$id-*.tar.zst")
      [ -n "$at" ] && echo "backup,layer=container-$id at=${at}i $now"
    done
    at=$(newest -name 'vzdump-lxc-*.tar.zst' "${exclude[@]}")
    count=$(find "$VZDUMP_DIR" -name 'vzdump-lxc-*.tar.zst' "${exclude[@]}" -mmin -1800 -printf '%f\n' | cut -d- -f3 | sort -u | wc -l)
    [ -n "$at" ] && echo "backup,layer=containers at=${at}i,n=${count}i $now"
  fi
  # the dataset that is furthest behind counts
  at=
  for dataset in $SNAPSHOT_DATASETS; do
    created=$(zfs list -Hp -t snapshot -o creation -s creation "$dataset" | tail -1)
    created=${created:-0}
    if [ -z "$at" ] || [ "$created" -lt "$at" ]; then at=$created; fi
  done
  [ -n "$at" ] && echo "backup,layer=snapshots at=${at}i $now"
  if [ -n "$OFFSITE_UNIT" ]; then
    created=$(systemctl show "$OFFSITE_UNIT" -p ExecMainExitTimestamp --value)
    [ -n "$created" ] && echo "backup,layer=offsite at=$(date -d "$created" +%s)i $now"
  fi
}

send() {
  curl -sS -f -m 10 -K - --data-binary "$1" "$INFLUX_URL/write?db=homelab&precision=s" <<<"user = \"writer:$INFLUX_PASSWORD\""
}

if [ "$1" = "--once" ]; then
  now=$(date +%s)
  sensors "$now"; smart "$now"; backups "$now"
  exit
fi

round=0
while true; do
  now=$(date +%s)
  data=$(sensors "$now")
  if [ $((round % 20)) -eq 0 ]; then  # every 10 minutes
    data+=$'\n'$(smart "$now")$'\n'$(backups "$now")
  fi
  send "$data"
  round=$((round + 1))
  sleep 30
done
