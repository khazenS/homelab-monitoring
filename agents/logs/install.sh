#!/bin/bash
# Run as root on every machine that should send logs, after creating /etc/log-agent.env.
# "install.sh remove" takes everything away again.
set -euo pipefail
cd "$(dirname "$0")"

VERSION=0.64.0
case "$(uname -m)" in
  x86_64)  ARCH=x86_64;  SHA256=1f686cb0a3765cf1603e6520805b8101760307a21d0fe5acc503777e8fda57a3 ;;
  aarch64) ARCH=aarch64; SHA256=3be6f8185d735d74013403620b11c8abc1af2fa7c7ebf0da4081dc2438922982 ;;
  *) echo "Unsupported processor: $(uname -m)"; exit 1 ;;
esac

if [ "${1:-}" = remove ]; then
  systemctl disable --now log-agent.service || true
  rm -rf /etc/systemd/system/log-agent.service /etc/log-agent /etc/log-agent.env /var/lib/log-agent /usr/local/bin/vector
  systemctl daemon-reload
  echo "Removed"
  exit 0
fi

[ -f /etc/log-agent.env ] || { echo "Create /etc/log-agent.env first, see log-agent.env.example"; exit 1; }
chmod 600 /etc/log-agent.env
# shellcheck source=/dev/null
. /etc/log-agent.env
[ -n "${LOG_SERVER:-}" ] && [ -n "${LOG_PASSWORD:-}" ] || { echo "Set LOG_SERVER and LOG_PASSWORD in /etc/log-agent.env"; exit 1; }

# A wrong address or password should fail here, not silently later.
code=$(curl -s -o /dev/null -w '%{http_code}' -m 10 -K - -X POST "$LOG_SERVER/insert/jsonline" <<< "user = \"writer:$LOG_PASSWORD\"" || true)
case "$code" in
  2*) ;;
  401) echo "The server does not accept this LOG_PASSWORD"; exit 1 ;;
  *) echo "Cannot reach $LOG_SERVER (answer: $code)"; exit 1 ;;
esac

if [ "$(/usr/local/bin/vector --version 2>/dev/null | cut -d' ' -f2)" != "$VERSION" ]; then
  tmp=$(mktemp -d)
  trap 'rm -rf "$tmp"' EXIT
  name="vector-$VERSION-$ARCH-unknown-linux-musl"
  echo "Downloading Vector $VERSION"
  curl -fsSL -o "$tmp/vector.tar.gz" "https://github.com/vectordotdev/vector/releases/download/v$VERSION/$name.tar.gz"
  echo "$SHA256  $tmp/vector.tar.gz" | sha256sum --check --quiet
  tar -xzf "$tmp/vector.tar.gz" -C "$tmp" --no-same-owner
  install -m 755 "$(find "$tmp" -type f -name vector -path '*/bin/*')" /usr/local/bin/vector
fi

rm -rf /etc/log-agent
mkdir -p /etc/log-agent
install -m 644 vector.yaml journal.yaml /etc/log-agent/
if [ -S /var/run/docker.sock ]; then install -m 644 docker.yaml /etc/log-agent/; fi
if [ -n "${LOG_FILE:-}" ]; then install -m 644 file.yaml /etc/log-agent/; fi
install -m 644 log-agent.service /etc/systemd/system/log-agent.service
systemctl daemon-reload
systemctl enable --quiet log-agent.service
systemctl restart log-agent.service
sleep 3
systemctl is-active --quiet log-agent.service || { journalctl -u log-agent.service -n 20 --no-pager; exit 1; }
echo "Sending logs from: $(find /etc/log-agent -name '*.yaml' ! -name vector.yaml -printf '%f ' | sed 's/\.yaml//g')"
