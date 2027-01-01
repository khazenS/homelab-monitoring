import {$, $$, HourRings, NumberView, Rings, Sparkline, carousel, escapeHtml, format} from "/ui.js";
import {icon} from "/icons.js";
import {logCard} from "/logcard.js";

const BLUE = "#86a8d4", STEEL = "#6985ae", SLATE = "#516a8a", GREEN = "#8fb39f", GREY = "#a6aebb";
const GOOD = "var(--green)", WARN = "var(--orange)", BAD = "var(--red)";
const LIMITS = {cpu: [60, 85], mem: [70, 90], disk: [70, 90], pool: [70, 90], temp: [65, 80], boardTemp: [60, 75], ping: [60, 105], loss: [1, 5]};

const alarm = (value, [warn, crit]) => value == null || value < warn ? "" : value < crit ? WARN : BAD;
const ago = s => s < 3600 ? `${Math.max(1, Math.round(s / 60))} min ago` : s < 86400 ? `${Math.round(s / 3600)} h ago` : `${Math.round(s / 86400)} d ago`;
const span = s => s < 90 ? `${Math.round(s)} s` : s < 5400 ? `${Math.round(s / 60)} min` : `${format(s / 3600, 1)} h`;
const size = bytes => bytes == null ? [null, "GB"] : bytes >= 1e9 ? [bytes / 1e9, "GB"] : [bytes / 1e6, "MB"];
const rate = mbps => mbps == null ? [null, "Mbps", 1] : mbps < 1 ? [mbps * 1000, "kbps", 0] : [mbps, "Mbps", mbps >= 10 ? 0 : 1];
const text = (id, value, color = "") => { const e = $("#" + id); e.textContent = value; e.style.color = color; };
const dot = color => `<i style="background:${color}"></i>`;

const metric = (id, color, title, note, unit = "", chart = true) => `<div class="m"><i class="dot" style="background:${color}"></i>
  <div class="t"><b>${title}</b><span id="${id}-note">${note}</span></div><div class="v"><span id="${id}">–</span><span class="unit" id="${id}-unit">${unit}</span></div>
  <div class="sp" ${chart ? `id="${id}-chart"` : ""}></div></div>`;
const card = (id, title, unit = "", words = false) => `<div class="d"><span class="cap">${title}<em id="${id}-extra"></em></span>
  <b class="${words ? "nm" : ""} ${words === "small" ? "sm" : ""}"><span id="${id}">–</span><span class="unit" id="${id}-unit">${unit}</span></b><div class="h" id="${id}-note"></div></div>`;
const page = (id, unit, caption, rows, cards) => `<div class="pg"><div class="top"><div class="rings" id="${id}-rings">
  <div class="c"><b><span id="${id}">–</span><sup>${unit}</sup></b><span id="${id}-caption">${caption}</span></div></div>
  <div class="rows">${rows.join("")}</div></div><div class="disks">${cards.join("")}</div></div>`;
const tile = s => { const tag = s.url ? "a" : "div", href = s.url ? `href="${escapeHtml(s.url)}" target="_blank" rel="noopener"` : "";
  return `<${tag} class="tile" ${href}><div class="ic">${icon(s.icon)}</div><div class="tx"><b>${escapeHtml(s.name)}</b><span></span></div><i class="sd"></i></${tag}>`; };

let numbers, charts, rings, tiles = [], rows = {}, version, structure, lastUpdate = Date.now();

function build(s) {
  const {layout} = s, services = s.services || [], groups = Map.groupBy(services, x => x.group);
  const half = Math.ceil((s.containers || []).length / 2);
  const server = page("temp", "°C", "CPU", [metric("cpu", BLUE, "CPU", "last 3 hours", "%"), metric("mem", STEEL, "Memory", "", "%"),
    metric("pool", SLATE, "Storage", "ZFS pool", "%", false), metric("power", GREY, "Power", "CPU package", "W")],
  [...layout.disks.map(d => card(d.dev, escapeHtml(d.label), "°C")), card("uptime", "Uptime", "", true)]);
  const pages = [...(layout.logs ? ["Server"] : []), "Network", "DNS"];
  $("#stage").innerHTML = `<div class="light"></div>
<div class="head"><div class="title">Homelab</div><div class="clock"><b id="time"></b><span id="date"></span></div></div>
<div class="row2"><div class="glass card"><div class="hd"><b>${escapeHtml(layout.pi)}</b><span class="badge" id="voltage"></span></div>
  <div class="q4">${[["temp", "Temperature", "°C"], ["cpu", "CPU", "%"], ["mem", "Memory", "%"], ["disk", "Disk", "%"]].map(([id, title, unit]) =>
    `<div><span class="cap">${title}</span><b><span id="pi-${id}">–</span><span class="unit">${unit}</span></b></div>`).join("")}</div></div>
<div class="glass card"><div class="hd"><b>UPS</b><span class="upst" id="ups-state"></span></div>
  <div class="q2"><div><span class="cap">Mains line</span><b><span id="mains">–</span><span class="unit">V</span></b></div><div><span class="cap">Battery</span><b><span id="battery">–</span><span class="unit">V</span></b></div></div></div></div>
${layout.logs ? "" : `<div class="glass host">${server}</div>`}
<div class="glass hero ${layout.logs ? "all" : ""}"><div class="car"><div class="trk">${layout.logs ? server : ""}
${page("online", "%", "online, 24 h", [metric("ping", BLUE, "Internet", "latency", "ms"), metric("gateway", STEEL, "Gateway", "local latency", "ms"),
    metric("rx", GREEN, "Traffic ↓", "received", "Mbps"), metric("tx", GREY, "Traffic ↑", "sent", "Mbps")],
  [card("today", "Received today", "GB"), card("busiest", "Busiest container", "", "small"), card("speed", "Line speed ↓", "Mbps"), card("outage", "Last outage", "", true)])}
${page("blocked-pct", "%", "blocked, 24 h", [metric("blocked", BLUE, "Blocked", "ads and trackers"), metric("cached", STEEL, "From cache", "", "%", false),
    metric("queries", GREEN, "All queries", "last 24 h"), metric("clients", GREY, "Clients", "using Pi-hole", "", false)],
  [card("top-domain", "Most blocked", "", "small"), card("top-client", "Busiest client", "", true), card("list", "Blocklist"), card("dns-ms", "DNS response", "ms")])}
</div></div><div class="dots">${pages.map(name => `<button aria-label="${name}"></button>`).join("")}</div></div>
${layout.logs ? `<div class="glass card lc"><div class="hd"><b>Logs</b><a class="logl" href="/logs"><i></i><span id="logs-text"></span></a><a class="more" href="/logs">More ›</a></div>
<div class="lf">${["group", "level", "range"].map(name => `<div class="seg" data-filter="${name}"></div>`).join("")}</div><div class="lb"><div class="ll"></div></div></div>` : ""}
<div class="sgs"><div class="pill" id="summary"><i></i><span class="cnt"></span><span id="summary-text"></span></div>
${[...groups].map(([name, list]) => `<section class="sg" style="--n:${Math.min(4, list.length)}"><h2 class="sgh">${escapeHtml(name)}</h2><div class="tiles">${list.map(tile).join("")}</div></section>`).join("")}</div>
<div class="glass ct"><div class="hd"><b>Containers</b></div><div class="cg">${[0, half].map(from => `<div><div class="cr h"><span></span><span>CPU</span><span>Memory</span><span>Disk</span></div>
${(s.containers || []).slice(from, from + half).map(c => `<div class="cr" data-name="${escapeHtml(c.name)}"><b>${escapeHtml(c.name)}</b>${"<span class=\"v\"><em>–</em><u>%</u></span>".repeat(3)}</div>`).join("")}${from && s.containers.length % 2 ? `<div class="cr"></div>` : ""}</div>`).join("")}</div></div>
<div class="foot"><span id="updated"></span>${layout.grafana ? `<a href="${escapeHtml(layout.grafana)}" target="_blank" rel="noopener">Detailed graphs in Grafana</a>` : ""}</div>`;

  const oneDigit = ["power", "online", "gateway", "rx", "tx", "today", "blocked-pct", "list", "mains", "battery"];
  const ids = ["temp", "cpu", "mem", "pool", "power", ...layout.disks.map(d => d.dev), "online", "ping", "gateway", "rx", "tx", "today", "speed",
    "blocked-pct", "blocked", "cached", "queries", "clients", "list", "dns-ms", "pi-temp", "pi-cpu", "pi-mem", "pi-disk", "mains", "battery"];
  numbers = Object.fromEntries(ids.map(id => [id, new NumberView($("#" + id), oneDigit.includes(id) ? 1 : 0)]));
  charts = Object.fromEntries([["cpu", BLUE], ["mem", STEEL], ["power", GREY], ["ping", BLUE], ["gateway", STEEL], ["rx", GREEN], ["tx", GREY], ["blocked", BLUE], ["queries", GREEN]]
    .map(([id, color]) => [id, new Sparkline($(`#${id}-chart`), color)]));
  rings = {host: new Rings($("#temp-rings"), [BLUE, STEEL, SLATE]), network: new HourRings($("#online-rings"), [BLUE, STEEL]), dns: new Rings($("#blocked-pct-rings"), [BLUE, STEEL])};
  tiles = $$(".tile");
  rows = Object.fromEntries($$(".cr[data-name]").map(row => [row.dataset.name, $$("em", row).map(e => new NumberView(e))]));
  carousel($(".hero"));
  if (layout.logs) logCard($(".lc"));
}

function set(id, value, limits) {
  numbers[id].set(value);
  $("#" + id).parentElement.style.color = limits ? alarm(value, limits) : "";
}

function renderHost(s) {
  const h = s.host || {}, history = h.history || {}, pool = h.pool || {};
  set("temp", h.temp, LIMITS.temp);
  set("cpu", h.cpu); set("mem", h.mem); set("pool", pool.used); set("power", h.power);
  rings.host.set([h.cpu, h.mem, pool.used], [alarm(h.cpu, LIMITS.cpu), alarm(h.mem, LIMITS.mem), alarm(pool.used, LIMITS.pool)]);
  for (const id of ["cpu", "mem", "power"]) charts[id].set(history[id]);
  text("mem-note", h.mem_total ? `${Math.round(h.mem_total / 2 ** 30)} GB` : "");
  text("pool-note", pool.health ? `ZFS, ${pool.health.toLowerCase()}` : "no data", pool.health && pool.health !== "ONLINE" ? BAD : "");
  for (const disk of s.layout.disks) {
    const d = (h.disks || []).find(x => x.dev === disk.dev) || {};
    const [color, label] = {ok: [GOOD, "Healthy"], warn: [WARN, "Watch"], bad: [BAD, "Failing"]}[d.state] || [WARN, "No SMART data"];
    set(disk.dev, d.temp, [disk.warn, disk.crit]);
    text(`${disk.dev}-extra`, d.used == null ? "" : `${Math.round(d.used)}% full`);
    $(`#${disk.dev}-note`).innerHTML = `${dot(color)}<strong style="color:${color}">${label}</strong><span>${escapeHtml(d.detail)}</span>`;
  }
  text("uptime", h.uptime == null ? "–" : h.uptime >= 86400 ? `${Math.floor(h.uptime / 86400)} d ${Math.floor(h.uptime % 86400 / 3600)} h` : `${Math.floor(h.uptime / 3600)} h`);
}

function renderNetwork(s) {
  const n = s.network || {}, day = s.network_daily || {}, history = n.history || {}, down = n.online === 0;
  numbers.online.digits = day.uptime >= 99.95 ? 0 : 1;
  set("online", day.uptime);
  $("#online").parentElement.style.color = down || day.uptime < 98 ? BAD : day.uptime < 99.5 ? WARN : "";
  text("online-caption", down ? "offline now" : "online, 24 h", down ? BAD : "");
  rings.network.set([day.hours, day.gateway_hours]);
  set("ping", down ? null : n.ping, LIMITS.ping);
  text("ping-note", day.loss > .05 ? `${format(day.loss, 1)}% loss in the last hour` : "latency, 3 hours", alarm(day.loss, LIMITS.loss));
  set("gateway", n.gateway);
  for (const id of ["rx", "tx"]) {
    const [value, unit, digits] = rate(n[id]);
    numbers[id].digits = digits;
    set(id, value);
    text(`${id}-unit`, unit);
  }
  for (const id of ["ping", "gateway", "rx", "tx"]) charts[id].set(history[id]);
  const [received, unit] = size(day.day_rx), [sent, sentUnit] = size(day.day_tx);
  set("today", received);
  text("today-unit", unit);
  text("today-note", sent == null ? "" : `↑ ${format(sent, 1)} ${sentUnit} sent`);
  const busiest = n.top?.[0];
  text("busiest", busiest?.name ?? "–");
  text("busiest-note", busiest ? (([v, u, d]) => `${format(v, d)} ${u}`)(rate(busiest.mbps)) : "");
  set("speed", day.speed?.down);
  text("speed-note", day.speed ? `↑ ${format(day.speed.up)}, ${ago(s.ts - day.speed.time)}` : "speed test is off");
  const outage = day.outage;
  text("outage", !outage ? "–" : outage.ongoing ? "Now" : outage.start ? ago(s.ts - outage.start) : "None", outage?.ongoing ? BAD : "");
  text("outage-note", !outage ? "" : outage.start ? `lasted ${span(outage.duration)}` : "in the last 7 days");
}

function renderDns(s) {
  const d = s.dns || {}, cached = d.total ? d.cached / d.total * 100 : null;
  set("blocked-pct", d.blocked_pct);
  text("blocked-pct-caption", !s.dns ? "no Pi-hole data" : d.blocking ? "blocked, 24 h" : "blocking is off", s.dns && !d.blocking ? WARN : "");
  rings.dns.set([d.blocked_pct, cached]);
  set("blocked", d.blocked); set("cached", cached); set("queries", d.total); set("clients", d.clients);
  text("cached-note", d.forwarded == null ? "" : `${format(d.forwarded)} upstream`);
  text("queries-note", d.unique == null ? "" : `${format(d.unique)} domains`);
  text("clients-note", d.clients_total == null ? "" : `active now, ${d.clients_total} known`);
  charts.blocked.set(d.history?.blocked); charts.queries.set(d.history?.total);
  text("top-domain", d.top_domain?.name ?? "–");
  text("top-domain-note", d.top_domain ? `${format(d.top_domain.count)} times` : "");
  text("top-client", d.top_client?.name ?? "–");
  text("top-client-note", d.top_client ? `${format(d.top_client.count)} queries` : "");
  const millions = d.list_size >= 1e6;
  set("list", d.list_size == null ? null : d.list_size / (millions ? 1e6 : 1e3));
  text("list-unit", d.list_size == null ? "" : millions ? "million" : "thousand");
  text("list-note", d.list_updated ? `updated ${ago(s.ts - d.list_updated)}` : "");
  set("dns-ms", s.network?.dns_ms);
}

function renderPi(s) {
  const {board = {}, ups = {}} = s.pi || {}, badge = $("#voltage");
  set("pi-temp", board.temp, LIMITS.boardTemp); set("pi-cpu", board.cpu, LIMITS.cpu); set("pi-mem", board.mem, LIMITS.mem); set("pi-disk", board.disk, LIMITS.disk);
  const lowNow = board.throttled & 1;
  badge.className = `badge ${lowNow ? "on bad" : board.uv24 ? "on" : ""}`;
  badge.textContent = lowNow ? "Low voltage now" : `${board.uv24} low voltage event${board.uv24 === 1 ? "" : "s"} in 24 h`;
  set("mains", ups.mains); set("battery", ups.battery);
  text("ups-state", ups.mains == null ? "no data" : ups.on_mains ? "On mains" : "On battery", ups.mains == null ? WARN : ups.on_mains ? GOOD : BAD);
}

function backupText(s) {
  if (!s.at) return s.schedule;
  const at = new Date(s.at * 1000), today = at.toDateString() === new Date().toDateString();
  const day = today ? "Today" : at.toLocaleDateString("en-GB", {day: "numeric", month: "short"});
  return `${day} ${at.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"})}${s.count ? `, ${s.count} CTs` : ""}`;
}

function renderServices(s) {
  const services = s.services || [];
  tiles.forEach((element, i) => {
    const x = services[i] || {status: null};
    element.classList.toggle("bad", x.status === 0);
    element.classList.toggle("unk", x.status == null);
    $(".tx span", element).textContent = x.status === 0 ? (x.kind === "backup" ? "Failed" : "Down") : x.status == null ? "No data"
      : x.kind === "backup" ? backupText(x) : x.ms ? `${Math.round(x.ms)} ms` : "Up";
  });
}

function problems(s) {
  if (!s.host && !s.services) return ["bad", "No data from InfluxDB"];
  if (s.network?.online === 0) return ["bad", "No internet connection"];
  const names = list => list.map(x => x.name).join(", "), services = s.services || [], disks = s.host?.disks || [];
  const down = services.filter(x => x.status === 0), unknown = services.filter(x => x.status == null);
  const label = state => disks.filter(d => d.state === state).map(d => s.layout.disks.find(x => x.dev === d.dev).label).join(", ");
  if (down.length) return ["bad", `${names(down)}: ${down.every(x => x.kind === "backup") ? "backup failed" : "down"}`];
  if (label("bad")) return ["bad", `${label("bad")}: disk failing`];
  if (s.host?.pool && s.host.pool.health !== "ONLINE") return ["bad", `ZFS pool ${s.host.pool.health.toLowerCase()}`];
  if (s.pi?.ups?.on_mains === false) return ["warn", "Running on battery"];
  if (label("warn")) return ["warn", `${label("warn")}: check disk`];
  if (unknown.length) return ["warn", `${names(unknown)}: no data`];
  return ["", "All good"];
}

function renderLogs(s) {
  const link = $(".logl");
  if (!link) return;
  const errors = s.logs?.errors;
  link.classList.toggle("bad", errors > 0);
  link.classList.toggle("unk", !s.logs);
  link.href = errors ? "/logs?group=&level=error" : "/logs";
  text("logs-text", !s.logs ? "no data" : errors ? `${format(errors)} error${errors === 1 ? "" : "s"} in the last hour` : "no errors in the last hour");
}

function setFavicon(level) {
  const color = {bad: "#c8695f", warn: "#c9a35c"}[level] || "#6ba88a";
  $("#favicon").href = "data:image/svg+xml," + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><rect width="64" height="64" rx="15" fill="#1c1c1e"/><circle cx="32" cy="32" r="15" fill="${color}"/></svg>`);
  document.title = level === "bad" ? "! homelab" : "homelab";
}

function render(s) {
  renderHost(s); renderNetwork(s); renderDns(s); renderPi(s); renderServices(s); renderLogs(s);
  for (const c of s.containers || []) ["cpu", "mem", "disk"].forEach((key, i) => {
    const view = rows[c.name][i];
    view.set(c[key]);
    view.element.parentElement.style.color = alarm(c[key], LIMITS[key]);
  });
  const [level, message] = problems(s), services = s.services || [];
  $("#summary").className = `pill ${level}`;
  $("#summary .cnt").textContent = `${services.filter(x => x.status === 1).length}/${services.length}`;
  $("#summary-text").textContent = message;
  text("updated", `Updated ${new Date(s.ts * 1000).toLocaleTimeString("en-GB")}`);
  setFavicon(level);
}

async function load() {
  try {
    const response = await fetch("/api/state", {cache: "no-store"});
    if (!response.ok) return;
    const s = await response.json();
    if (version && s.version !== version) return location.reload();
    version = s.version;
    const shape = JSON.stringify([s.services?.map(x => x.name), s.containers?.map(x => x.name)]);
    if (shape !== structure) { build(s); structure = shape; clock(); }
    render(s);
    lastUpdate = Date.now();
  } catch (error) { console.error(error); }
}

function clock() {
  if (!$("#time")) return;
  const now = new Date();
  text("time", now.toLocaleTimeString("en-GB", {hour: "2-digit", minute: "2-digit"}));
  text("date", now.toLocaleDateString("en-GB", {weekday: "long", day: "numeric", month: "long"}));
  if (Date.now() - lastUpdate > 45000) text("updated", "Stale: cannot reach the server", BAD);
}

// A tall portrait screen shows the fixed 1080x1920 page, scaled to fit. Any other screen gets the fluid layout.
const kiosk = matchMedia("(min-width: 700px) and (max-aspect-ratio: 13/20)");
function fit() {
  document.documentElement.classList.toggle("kiosk", kiosk.matches);
  $("#stage").style.transform = kiosk.matches ? `translateX(-50%) scale(${Math.min(innerWidth / 1080, innerHeight / 1920)})` : "";
}

addEventListener("resize", fit);
kiosk.addEventListener("change", fit);
fit();
load();
setInterval(load, 10000);
setInterval(clock, 1000);
