import {$, escapeHtml, logKey, logLevel, logTime} from "/ui.js";

const ROWS = 30, RETRY = 10000, LOGIN_RETRY = 60000, RELOAD = 600000;

let list = null, logs = [], stream = null, timer, request = 0;

const message = html => list.innerHTML = `<p>${html}</p>`;
const link = log => "/logs?" + new URLSearchParams({group: log.group || "", app: log.app || ""});
const row = (log, fresh) => `<a class="lr ${logLevel(log)}${fresh ? " new" : ""}" href="${escapeHtml(link(log))}"><time>${logTime(log._time)}</time>
  <i title="${logLevel(log)}"></i><b>${escapeHtml(log.app)}</b><span>${escapeHtml(log._msg)}</span></a>`;

function show(fresh = new Set()) {
  if (!logs.length) return message("No logs in the last 24 hours.");
  list.innerHTML = logs.map(log => row(log, fresh.has(logKey(log)))).join("");
}

function add(batch) {
  const known = new Set(logs.map(logKey)), fresh = batch.filter(log => !known.has(logKey(log)));
  if (!fresh.length) return;
  logs = [...fresh.reverse(), ...logs].slice(0, ROWS);
  show(new Set(fresh.map(logKey)));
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
    const response = await fetch("/api/logs?range=24h", {cache: "no-store"});
    const found = await response.json();
    if (id !== request) return;
    if (response.status === 401) {
      logs = [];
      message(`<a href="/logs">Log in to see the logs here ›</a>`);
      return again(LOGIN_RETRY);
    }
    if (!response.ok) throw new Error(found.error);
    logs = found.logs.slice(0, ROWS);
    show();
    const current = stream = new EventSource("/api/logs/stream");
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
  list = $(".ll", root);
  load();
}

document.addEventListener("visibilitychange", () => { if (list) document.hidden ? stop() : load(); });
addEventListener("pageshow", event => { if (event.persisted && list) load(); });
