import {$, $$, escapeHtml, format, logKey as keyOf, logLevel as level, logTime as when} from "/ui.js";

const LEVELS = ["error", "warn", "info", "debug"];
const CHOICES = {
  group: [["apps", "Apps"], ["homelab", "Homelab"], ["", "All"]],
  level: [["", "All levels"], ["error,warn", "Problems"], ["error", "Errors"]],
  range: [["15m", "15 min"], ["1h", "1 h"], ["6h", "6 h"], ["24h", "24 h"], ["7d", "7 days"]],
};
const RANGE_TEXT = {"15m": "last 15 minutes", "1h": "last hour", "6h": "last 6 hours", "24h": "last 24 hours", "7d": "last 7 days"};
const MAX_ROWS = 2000;

// The filters live in the address, so a view can be bookmarked and the back button works.
const DEFAULTS = {group: "apps", level: "", range: "1h", app: "", q: "", start: "", end: ""};
const readAddress = () => {
  const address = new URLSearchParams(location.search);
  return Object.fromEntries(Object.entries(DEFAULTS).map(([name, value]) => [name, address.get(name) ?? value]));
};
let filters = readAddress(), logs = [], keys = new Set(), stream = null, paused = false, request = 0, open = null;

const fixed = () => Boolean(filters.start);
const query = extra => new URLSearchParams(Object.entries({...filters, ...extra}).filter(([, value]) => value));

async function api(path, options) {
  const response = await fetch(path, {cache: "no-store", ...options});
  const body = await response.json().catch(() => ({}));
  if (response.status === 401 && !options) showLogin();
  if (!response.ok) throw Object.assign(new Error(body.error || "The server does not answer"), {status: response.status});
  return body;
}

function showLogin() {
  stopStream();
  $("#login").hidden = false;
  $("#main").hidden = $("#live").hidden = true;
  $("#password").focus();
}

function rowHtml(log, fresh) {
  const key = keyOf(log), name = level(log);
  return `<button class="row ${name}${fresh ? " new" : ""}" data-key="${escapeHtml(key)}" aria-expanded="false"><time>${when(log._time)}</time><span class="lv">${name}</span>
    <span class="ap">${escapeHtml(log.app)}</span><span class="ms">${escapeHtml(log._msg)}</span></button>`;
}

function detailHtml(log) {
  return `<div class="more-info"><pre>${escapeHtml(log._msg)}</pre><p><span>${new Date(log._time).toLocaleString("en-GB")}</span>
    <span>Machine: ${escapeHtml(log.host)}</span><span>Source: ${escapeHtml(log.source)}</span></p></div>`;
}

function note(text) { $("#note").textContent = text; }

function showRows() {
  $("#rows").innerHTML = logs.map(log => rowHtml(log)).join("");
  open = null;
  note(logs.length ? "" : "No logs match these filters.");
}

function addLive(batch) {
  const fresh = batch.filter(log => !keys.has(keyOf(log)));
  if (!fresh.length) return;
  fresh.forEach(log => keys.add(keyOf(log)));
  fresh.reverse();
  // Keep the text under the reader's eyes still when new rows arrive above it.
  const list = $("#rows"), reading = scrollY > 300, before = list.offsetHeight;
  logs = [...fresh, ...logs];
  list.insertAdjacentHTML("afterbegin", fresh.map(log => rowHtml(log, true)).join(""));
  if (reading) scrollBy(0, list.offsetHeight - before);
  for (const log of logs.splice(MAX_ROWS)) keys.delete(keyOf(log));
  $$(".row", list).slice(MAX_ROWS).forEach(row => row.remove());
  note("");
}

function showChart({hits, step, start, end}) {
  const first = Math.floor(start / step) * step, count = Math.ceil((end - first) / step);
  const bars = Array.from({length: count}, () => ({}));
  for (const series of hits) series.timestamps.forEach((time, i) => {
    const bar = bars[Math.round((Date.parse(time) / 1000 - first) / step)], name = level(series.fields);
    if (bar) bar[name] = (bar[name] || 0) + series.values[i];
  });
  const sum = bar => LEVELS.reduce((total, name) => total + (bar[name] || 0), 0), max = Math.max(1, ...bars.map(sum));
  const total = bars.reduce((all, bar) => all + sum(bar), 0);
  $("#chart-title").textContent = `${format(total)} log${total === 1 ? "" : "s"}, ${fixed() ? "selected time" : RANGE_TEXT[filters.range]}`;
  $("#legend").innerHTML = LEVELS.map(name => [name, bars.reduce((all, bar) => all + (bar[name] || 0), 0)]).filter(([, n]) => n)
    .map(([name, n]) => `<span class="${name}"><i></i>${format(n)} ${name}</span>`).join("");
  $("#bars").innerHTML = bars.map((bar, i) => {
    const from = first + i * step, label = `${when(from * 1000)}: ${LEVELS.filter(name => bar[name]).map(name => `${bar[name]} ${name}`).join(", ") || "no logs"}`;
    return `<button data-start="${from}" data-end="${from + step}" title="${label}" aria-label="${label}">${LEVELS.filter(name => bar[name])
      .map(name => `<i class="${name}" style="height:${bar[name] / max * 92}%"></i>`).join("")}</button>`;
  }).join("");
  $("#from").textContent = when(start * 1000);
  $("#to").textContent = fixed() ? when(end * 1000) : "now";
}

function showApps(apps) {
  const list = apps.filter(a => !filters.group || a.group === filters.group);
  if (filters.app && !list.some(a => a.app === filters.app)) list.push({app: filters.app, errors: 0});
  const names = [...new Set(list.map(a => a.app))];
  $("#apps").innerHTML = ["", ...names].map(name => {
    const errors = list.filter(a => a.app === name).reduce((n, a) => n + a.errors, 0);
    return `<button data-app="${escapeHtml(name)}" class="${name === filters.app ? "on" : ""}" aria-pressed="${name === filters.app}">${escapeHtml(name || "All")}${
      errors ? `<em>${format(errors)} error${errors === 1 ? "" : "s"}</em>` : ""}</button>`;
  }).join("");
}

function showFilters() {
  for (const [name, choices] of Object.entries(CHOICES)) {
    const current = name === "range" && fixed() ? null : filters[name];
    $("#" + name).innerHTML = choices.map(([value, text]) => `<button type="button" data-value="${value}" class="${value === current ? "on" : ""}" aria-pressed="${value === current}">${text}</button>`).join("");
  }
  if (document.activeElement !== $("#search")) $("#search").value = filters.q;
}

function showLive(lost = false) {
  const button = $("#live"), on = !paused && !fixed();
  button.hidden = $("#main").hidden;
  button.className = `live ${lost && on ? "lost" : on ? "on" : ""}`;
  $("span", button).textContent = fixed() ? "Back to live" : paused ? "Paused" : lost ? "Reconnecting" : "Live";
}

function stopStream() { stream?.close(); stream = null; }

function startStream() {
  stopStream();
  showLive();
  if (paused || fixed() || document.hidden) return;
  const current = stream = new EventSource("/api/logs/stream?" + query());
  current.onopen = () => showLive();
  current.onmessage = event => { if (stream === current) addLive(JSON.parse(event.data)); };
  current.onerror = () => {
    if (stream !== current) return;
    showLive(true);
    // After an error reply the browser gives up, so start again ourselves.
    if (current.readyState === EventSource.CLOSED) setTimeout(() => { if (stream === current) load(); }, 5000);
  };
}

async function load() {
  const id = ++request;
  stopStream();
  showFilters();
  try {
    const found = await api("/api/logs?" + query());
    if (id !== request) return;
    $("#login").hidden = true;
    $("#main").hidden = false;
    logs = found.logs;
    keys = new Set(logs.map(keyOf));
    showRows(); showChart(found); showApps(found.apps);
    $("#more").hidden = logs.length < found.page;
    startStream();
  } catch (error) {
    if (id !== request || error.status === 401) return;
    $("#main").hidden = false;
    $("#rows").innerHTML = "";
    $("#more").hidden = true;
    note(error.message);
    if (error.status !== 404) setTimeout(() => { if (id === request) load(); }, 10000);
  }
}

// The stream adds rows; the chart and the error counts follow a little slower.
async function refreshChart() {
  if (!stream || document.hidden) return;
  const id = request;
  try {
    const found = await api("/api/logs?" + query());
    if (id === request && stream) { showChart(found); showApps(found.apps); }
  } catch (error) { console.error(error); }
}

function change(next) {
  filters = {...filters, ...next};
  const address = new URLSearchParams(Object.entries(filters).filter(([name, value]) => value !== DEFAULTS[name]));
  history.pushState(null, "", address.size ? "?" + address : location.pathname);
  load();
}

for (const name of Object.keys(CHOICES)) $("#" + name).addEventListener("click", event => {
  const button = event.target.closest("button");
  if (!button) return;
  change({[name]: button.dataset.value, ...(name === "group" ? {app: ""} : {}), ...(name === "range" ? {start: "", end: ""} : {})});
});
$("#apps").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button) change({app: button.dataset.app === filters.app ? "" : button.dataset.app});
});
$("#bars").addEventListener("click", event => {
  const button = event.target.closest("button");
  if (button) change({start: button.dataset.start, end: button.dataset.end});
});
let typing;
$("#search").addEventListener("input", event => { clearTimeout(typing); typing = setTimeout(() => change({q: event.target.value.trim()}), 350); });
$("#rows").addEventListener("click", event => {
  const row = event.target.closest(".row");
  if (!row) return;
  const same = open === row;
  if (open) { open.setAttribute("aria-expanded", "false"); open.nextElementSibling?.classList.contains("more-info") && open.nextElementSibling.remove(); }
  open = same ? null : row;
  if (same) return;
  row.setAttribute("aria-expanded", "true");
  row.insertAdjacentHTML("afterend", detailHtml(logs.find(log => keyOf(log) === row.dataset.key)));
});
$("#more").addEventListener("click", async () => {
  const id = request, button = $("#more");
  button.disabled = true;
  try {
    const older = await api("/api/logs?" + query({before: logs.at(-1)._time}));
    if (id !== request) return;
    const added = older.logs.filter(log => !keys.has(keyOf(log)));
    added.forEach(log => keys.add(keyOf(log)));
    logs.push(...added);
    $("#rows").insertAdjacentHTML("beforeend", added.map(log => rowHtml(log)).join(""));
    button.hidden = older.logs.length < older.page || logs.length >= MAX_ROWS;
  } catch (error) { console.error(error); } finally { button.disabled = false; }
});
$("#live").addEventListener("click", () => {
  if (fixed()) { paused = false; return change({start: "", end: ""}); }
  paused = !paused;
  if (paused) { stopStream(); showLive(); } else load();
});
$("#login").addEventListener("submit", async event => {
  event.preventDefault();
  $("#login-error").textContent = "";
  try {
    await api("/api/logs/login", {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({password: $("#password").value})});
    $("#password").value = "";
    load();
  } catch (error) { $("#login-error").textContent = error.message; }
});
addEventListener("popstate", () => { filters = readAddress(); load(); });
document.addEventListener("visibilitychange", () => { if (document.hidden) stopStream(); else if (!paused && !fixed() && $("#login").hidden) load(); });
setInterval(refreshChart, 15000);
load();
