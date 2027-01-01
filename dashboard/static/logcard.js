import {$, LOG_FILTERS, escapeHtml, filterButtons, logKey, logLevel, logTime} from "/ui.js";

const ROWS = 200, RETRY = 10000, LOGIN_RETRY = 60000, RELOAD = 600000;

const filters = {group: "", level: "", range: "24h"};
let card = null, list = null, logs = [], stream = null, timer, request = 0, scrolled = 0;

const address = values => "/logs?" + new URLSearchParams({...filters, ...values});
const message = html => list.innerHTML = `<p>${html}</p>`;
const row = (log, fresh) => `<a class="lr ${logLevel(log)}${fresh ? " new" : ""}" href="${escapeHtml(address({group: log.group || "", app: log.app || ""}))}"><time>${logTime(log._time)}</time>
  <i title="${logLevel(log)}"></i><b>${escapeHtml(log.app)}</b><span>${escapeHtml(log._msg)}</span></a>`;

function showFilters() {
  for (const name of Object.keys(filters)) $(`[data-filter=${name}]`, card).innerHTML = filterButtons(LOG_FILTERS[name], filters[name]);
  $(".more", card).href = address();
}

// Rows from another day need room for the date.
const fitTimes = () => list.classList.toggle("dates", logs.some(log => logTime(log._time).length > 8));

function show() {
  list.scrollTop = 0;
  if (!logs.length) return message("No logs match these filters.");
  list.innerHTML = logs.map(log => row(log)).join("");
  fitTimes();
}

function add(batch) {
  const known = new Set(logs.map(logKey)), fresh = batch.filter(log => !known.has(logKey(log))).reverse();
  if (!fresh.length) return;
  if (!logs.length) list.innerHTML = "";
  const before = list.scrollHeight, reading = list.scrollTop > 0;
  logs = [...fresh, ...logs].slice(0, ROWS);
  list.insertAdjacentHTML("afterbegin", fresh.map(log => row(log, true)).join(""));
  if (reading) list.scrollTop += list.scrollHeight - before;  // keep the same rows under the reader's eyes
  while (list.children.length > ROWS) list.lastElementChild.remove();
  fitTimes();
}

function stop() {
  clearTimeout(timer);
  stream?.close();
  stream = null;
}

async function load() {
  stop();
  if (document.hidden) return;
  const id = ++request;
  const again = delay => { clearTimeout(timer); timer = setTimeout(load, delay); };
  try {
    const response = await fetch("/api/logs?" + new URLSearchParams(filters), {cache: "no-store"});
    const found = await response.json();
    if (id !== request) return;
    card.classList.toggle("out", response.status === 401);
    if (response.status === 401) {
      logs = [];
      message(`<a href="/logs">Log in to see the logs here ›</a>`);
      return again(LOGIN_RETRY);
    }
    if (!response.ok) throw new Error(found.error);
    const same = list.scrollTop > 0 && logs.length;  // do not jump while someone reads
    if (same) add([...found.logs].reverse());
    else { logs = found.logs.slice(0, ROWS); show(); }
    const current = stream = new EventSource("/api/logs/stream?" + new URLSearchParams(filters));
    current.onmessage = event => { if (stream === current) add(JSON.parse(event.data)); };
    current.onerror = () => { if (stream === current && current.readyState === EventSource.CLOSED) again(RETRY); };
    again(RELOAD);  // also keeps the login of a screen that is always on
  } catch (error) {
    if (id !== request) return;
    console.error(error);
    if (!logs.length) message("The log store does not answer.");
    again(RETRY);
  }
}

// Called again when the page is rebuilt.
export function logCard(root) {
  card = root;
  list = $(".ll", root);
  logs = [];
  showFilters();
  $(".lf", root).addEventListener("click", event => {
    const button = event.target.closest("button");
    if (!button) return;
    filters[button.parentElement.dataset.filter] = button.dataset.value;
    logs = [];
    showFilters();
    load();
  });
  list.addEventListener("scroll", () => scrolled = Date.now());
  load();
}

// Like the card above it, the kiosk goes back to the newest rows after a minute.
setInterval(() => {
  if (list?.scrollTop && document.documentElement.classList.contains("kiosk") && Date.now() - scrolled > 60000) list.scrollTop = 0;
}, 5000);
document.addEventListener("visibilitychange", () => { if (list) document.hidden ? stop() : load(); });
addEventListener("pageshow", event => { if (event.persisted && list) load(); });
