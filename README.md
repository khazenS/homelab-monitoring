# homelab-monitoring

[![CI](https://github.com/khazenS/homelab-monitoring/actions/workflows/ci.yml/badge.svg)](https://github.com/khazenS/homelab-monitoring/actions/workflows/ci.yml)

Monitoring for my home server: a Proxmox host with its containers, a Raspberry Pi, a [self-built UPS](https://github.com/khazenS/homelab-dc-ups), the network, DNS and backups. It runs all day on a portrait screen next to my desk, and the same page works on a laptop and a phone.

![Dashboard on a desktop screen](docs/desktop.png)

<p>
<img src="docs/portrait.png" height="520" alt="Dashboard on a portrait screen">
<img src="docs/phone.png" height="520" alt="Dashboard on a phone">
</p>

*The screenshots show demo data.*

## Try it

You only need Docker. The demo fills the real stack with made-up data.

```bash
make demo        # http://localhost:8080, Grafana on http://localhost:3000
make demo-down   # removes everything again
```

Without `make` (Windows):

```bash
docker compose --env-file demo/demo.env -f compose.yaml -f compose.demo.yaml up -d --build --wait
```

## How it works

```mermaid
flowchart LR
  subgraph sources[Sources]
    PVE[Proxmox metric server]
    HOST[Proxmox host agent]
    PI[Raspberry Pi agent]
    KUMA[Uptime Kuma]
    NET[Internet and router]
  end
  PVE -- UDP --> DB[(InfluxDB)]
  HOST -- HTTP --> DB
  PI -- HTTP --> DB
  KUMA --> C[Collector] --> DB
  NET --> C
  DB --> D[Dashboard]
  PIHOLE[Pi-hole API] --> D
  LOGS[Log agents] -- HTTP --> GW[Gateway] --> VL[(VictoriaLogs)] --> D
  DB --> G[Grafana]
```

| Part | Job |
|---|---|
| `agents/` | Bash scripts on the servers. They read temperatures, power, SMART, ZFS, backup age and UPS voltage. |
| `collector/` | Reads Uptime Kuma, measures latency to the internet and the router, runs an optional speed test. |
| `dashboard/` | Python API and a plain JavaScript page. No packages to install, no build step. |
| `agents/logs/` | [Vector](https://vector.dev) setup that sends Docker, journal and file logs from each machine. |
| `logs/` | Gateway in front of the log store: agents can add logs but not read them. |
| `grafana/` | One dashboard for looking further back in time. |
| `demo/` | Simulator that writes a day of fake data. CI uses it to test the whole stack. |

Alerts come from Uptime Kuma, not from this project.

## Logs

![Logs page](docs/logs.png)

The main page shows the newest lines live, with quick filters for group, level and time. The logs page has the rest: you can filter by app, level and time, search in the text, and click a bar in the chart to see that moment. In the demo the password is `demo`.

Apps send everything they print. System services are noisy, so only their warnings and errors are kept.

## Decisions

- **One lost probe is not an outage.** Two in a row are. The internet counts as up if either of two targets answers.
- **Sleeping disks stay asleep.** SMART is read with `-n standby`, so monitoring does not wake the hard drives.
- **"The backup job ran" is not enough.** Backup cards also show when the newest copy was made.
- **Backup results stay valid for 30 hours.** Uptime Kuma forgets daily push results when it restarts, and that looked like missing backups.
- **Reading and writing use different accounts.** The dashboard cannot change data and the agents cannot read it. One gap is left: Proxmox sends its metrics over UDP, which has no password, so port 8089 must stay inside the local network.
- **Logs have a password, the rest does not.** Logs can contain names and addresses. Until you log in, the main page only shows how many errors there were. A login lasts 30 days and is extended while a page is open.
- **Secrets are removed before they travel.** The agent hides passwords, tokens and keys on the machine that wrote them. It works with patterns, so it can miss an unusual format.
- **Logs have two limits.** They are deleted after 14 days or when they reach 1 GB, whichever comes first.
- **The main page has no login.** It is read-only and made for the home network. Do not expose it to the internet without a proxy that asks for one.
- **One page, two layouts.** A tall portrait screen gets a fixed page that is scaled to fit without scrolling. Every other screen gets a fluid layout, where each card adapts to its own width with CSS container queries.

## Deployment

```mermaid
flowchart LR
  P[git push] --> T[CI: tests, secret scan, full demo] --> L[branch: live]
  H[Homelab timer, every 3 min] -- git fetch --> L
  H --> U[Build and start] --> Q{Healthy?}
  Q -- yes --> R[Done]
  Q -- no --> B[Back to the previous version]
```

The homelab pulls, nothing pushes into it. If a download fails, it tries again on the next run. There is no open port and no server password in GitHub. I did not use a self-hosted runner, because in a public repository a pull request could run code on my network.

## Problems I ran into

**The disk grew by 0.6% a day.** InfluxDB logged every query of the dashboard and Docker had no log limit. After seven weeks one log file had 6.9 million lines and 2.1 GB. I turned query logging off and limited the logs of every container. Disk use went from 81% to 49%.

**The Proxmox page sometimes returned 502, but only sometimes.** The name had two routes: a local one through the reverse proxy and one through a Cloudflare tunnel. Pi-hole answered the A record with the local address, but passed HTTPS (type 65) queries on to Cloudflare. Firefox uses that record, so it sometimes took the tunnel. The tunnel was broken twice over: it pointed to a server I had retired, and after fixing that, it rejected the self-signed certificate of Proxmox.

## Install

1. Copy `.env.example` to `.env` and `config.example.toml` to `config.toml`, then fill them in. `.env` holds passwords and addresses, `config.toml` holds what the page shows. Git ignores both.
2. Start it with `docker compose up -d --build`.
3. In Proxmox, add an InfluxDB metric server: UDP, port 8089.
4. On the Proxmox host, create `/etc/homelab-sensors.env` from the example in `agents/proxmox` and run `install.sh`.
5. On the Raspberry Pi, create `pi-metrics.env` next to `pi-metrics.sh` and run the script every minute from cron.
6. For automatic updates, clone the `live` branch to `/opt/homelab-monitoring`, copy the two files from `deploy/` that start with `homelab-update` to `/etc/systemd/system` and enable the timer.

### Logs (optional)

1. Set `COMPOSE_PROFILES=logs`, `LOGS_PASSWORD` and `LOGS_WRITE_PASSWORD` in `.env`, then run `docker compose up -d --build`.
2. Copy `agents/logs` to every machine that should send logs. Create `/etc/log-agent.env` from the example: it sets the group and the name to show. Then run `install.sh` as root. `install.sh remove` undoes it.

The agent runs as root, because it reads the Docker socket. Logs travel over plain HTTP, so keep port 9428 inside the local network.

## Tests

`make test` checks the rules (outages, disk health, backup age). `make test-agent` checks how the log agent finds levels and hides secrets. CI also starts the full demo and fails if any section has no data, if logs open without a password, or if no live log arrives.

## License

MIT. The Inter font has its own [license](dashboard/static/fonts/OFL.txt).
