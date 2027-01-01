// Animated building blocks: numbers, sparklines and rings driven by springs.
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
export const escapeHtml = text => String(text ?? "").replace(/[&<>"']/g, c => `&#${c.charCodeAt(0)};`);

const formats = {};
export function format(value, digits = 0) {
  formats[digits] ??= new Intl.NumberFormat("en-GB", {minimumFractionDigits: digits, maximumFractionDigits: digits});
  return formats[digits].format(value);
}

const moving = new Set();
let frameId = 0, previous = 0;
function frame(now) {
  const dt = Math.min(.25, (now - (previous || now)) / 1000);
  previous = now;
  for (const spring of moving) spring.tick(dt);
  frameId = moving.size ? requestAnimationFrame(frame) : 0;
  if (!frameId) previous = 0;
}

// A new target keeps the current position and speed, so animations never jump.
export class Spring {
  constructor(x, {response = .5, damping = 1, precision = 1e-3, onUpdate}) {
    Object.assign(this, {x, target: x, v: 0, delay: 0, response, damping, precision, onUpdate});
  }
  to(target, {response = this.response, delay = 0} = {}) {
    Object.assign(this, {target, response, delay});
    if (REDUCED) { this.jump(target); return; }
    moving.add(this);
    if (!frameId) frameId = requestAnimationFrame(frame);
  }
  jump(x) { this.stop(); this.x = this.target = x; this.v = 0; this.onUpdate(x); }
  stop() { moving.delete(this); }
  tick(dt) {
    if (this.delay > 0) { this.delay -= dt; return; }
    const w = 2 * Math.PI / this.response, steps = Math.ceil(dt * 240), h = dt / steps;
    for (let i = 0; i < steps; i++) {
      this.v += (-w * w * (this.x - this.target) - 2 * this.damping * w * this.v) * h;
      this.x += this.v * h;
    }
    if (Math.abs(this.x - this.target) < this.precision && Math.abs(this.v) < this.precision * 8) {
      this.x = this.target; this.v = 0; this.stop();
    }
    this.onUpdate(this.x);
  }
}

export class NumberView {
  constructor(element, digits = 0) {
    this.element = element;
    this.digits = digits;
    this.spring = new Spring(0, {response: .55, precision: 10 ** -digits / 20, onUpdate: x => this.show(x)});
  }
  show(x) { this.element.textContent = x == null ? "–" : format(Math.abs(x) < 10 ** -this.digits / 2 ? 0 : x, this.digits); }
  set(value, options) {
    if (value == null) { this.spring.stop(); this.show(null); return; }
    this.spring.to(value, options);
  }
}

const POINTS = 48, WIDTH = 300;
function resample(values) {
  return Array.from({length: POINTS}, (_, i) => {
    const x = i / (POINTS - 1) * (values.length - 1), left = Math.floor(x), right = Math.min(values.length - 1, left + 1);
    return values[left] + (values[right] - values[left]) * (x - left);
  });
}

export class Sparkline {
  constructor(box, color, height = 36) {
    const id = "g" + Math.random().toString(36).slice(2, 8);
    this.height = height;
    box.innerHTML = `<svg viewBox="0 0 ${WIDTH} ${height}" preserveAspectRatio="none"><defs><linearGradient id="${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="${color}" stop-opacity=".22"/><stop offset="1" stop-color="${color}" stop-opacity="0"/></linearGradient></defs>
      <path fill="url(#${id})"/><path fill="none" stroke="${color}" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
    [this.area, this.line] = $$("path", box);
    this.springs = Array.from({length: POINTS}, () => new Spring(height - 4, {response: .75, precision: .02, onUpdate: () => this.draw()}));
  }
  set(values, {delay = 0} = {}) {
    if (!values || values.length < 2) { this.area.removeAttribute("d"); this.line.removeAttribute("d"); return; }
    const points = resample(values), min = Math.min(...points), range = Math.max(...points) - min || 1;
    points.forEach((v, i) => this.springs[i].to(4 + (1 - (v - min) / range) * (this.height - 8), {delay: delay + i * .006}));
  }
  draw() {
    const p = this.springs.map((s, i) => [i / (POINTS - 1) * WIDTH, s.x]);
    let d = `M${p[0][0]} ${p[0][1].toFixed(2)}`;
    for (let i = 0; i < p.length - 1; i++) {
      const before = p[i - 1] || p[i], a = p[i], b = p[i + 1], after = p[i + 2] || b;
      d += `C${(a[0] + (b[0] - before[0]) / 6).toFixed(1)} ${(a[1] + (b[1] - before[1]) / 6).toFixed(2)},`
        + `${(b[0] - (after[0] - a[0]) / 6).toFixed(1)} ${(b[1] - (after[1] - a[1]) / 6).toFixed(2)},${b[0].toFixed(1)} ${b[1].toFixed(2)}`;
    }
    this.line.setAttribute("d", d);
    this.area.setAttribute("d", `${d}L${WIDTH} ${this.height}L0 ${this.height}Z`);
  }
}

const circle = (radius, color, extra = "") => `<circle cx="125" cy="125" r="${radius}" fill="none" stroke="${color}" stroke-width="22" ${extra}/>`;

// Concentric percentage rings.
export class Rings {
  constructor(box, colors) {
    this.colors = colors;
    this.radii = colors.map((_, i) => 108 - i * 26);
    box.insertAdjacentHTML("afterbegin", `<svg viewBox="0 0 250 250">${this.radii.map((r, i) => circle(r, colors[i], 'stroke-opacity=".16"')
      + circle(r, colors[i], 'class="value" stroke-linecap="round" stroke-dasharray="0 999" transform="rotate(-90 125 125)"')).join("")}</svg>`);
    this.circles = $$(".value", box);
    this.springs = this.circles.map((c, i) => new Spring(0, {response: .9, precision: 1e-4, onUpdate: f => {
      const length = 2 * Math.PI * this.radii[i];
      c.setAttribute("stroke-dasharray", `${Math.max(.0001, f) * length} ${length}`);
    }}));
  }
  set(values, alarmColors = []) {
    values.forEach((v, i) => {
      this.circles[i].setAttribute("stroke", alarmColors[i] || this.colors[i]);
      this.springs[i].to(Math.min(1, (v || 0) / 100), {delay: i * .06});
    });
  }
}

// Two rings of 24 segments, one per hour, newest just left of the top.
export class HourRings {
  constructor(box, colors) {
    this.colors = colors;
    const arc = (r, i) => {
      const at = degrees => { const a = degrees * Math.PI / 180; return `${(125 + r * Math.cos(a)).toFixed(2)} ${(125 + r * Math.sin(a)).toFixed(2)}`; };
      return `M${at(-90 + i * 15 + 1.4)}A${r} ${r} 0 0 1 ${at(-90 + (i + 1) * 15 - 1.4)}`;
    };
    box.insertAdjacentHTML("afterbegin", `<svg viewBox="0 0 250 250">${colors.map((_, k) => "<g>" + Array.from({length: 24}, (_, i) =>
      `<path d="${arc(108 - k * 26, i)}" fill="none" stroke-width="22"/>`).join("") + "</g>").join("")}</svg>`);
    this.groups = $$("g", box);
  }
  set(rings) {
    rings.forEach((hours, k) => $$("path", this.groups[k]).forEach((path, i) => {
      const v = hours?.[i];
      path.setAttribute("stroke", v == null || v === 100 ? this.colors[k] : v < 90 ? "var(--red)" : "var(--orange)");
      path.setAttribute("stroke-opacity", v == null ? .16 : 1);
    }));
  }
}

// Sideways pager: drag, wheel, dots or arrow keys. The kiosk returns to the first page after a minute.
export function carousel(root) {
  const track = $(".trk", root), dots = $$(".dots button", root), view = $(".car", root), count = dots.length;
  let page = 0, touched = 0, drag = null, wheelLock = 0;
  const x = new Spring(0, {response: .5, damping: .9, precision: .3, onUpdate: v => track.style.transform = `translateX(${v}px)`});
  const go = (next, animate = true) => {
    page = Math.max(0, Math.min(count - 1, next));
    touched = Date.now();
    if (animate) x.to(-page * view.offsetWidth); else x.jump(-page * view.offsetWidth);
    dots.forEach((dot, i) => dot.classList.toggle("on", i === page));
  };
  const scale = () => view.getBoundingClientRect().width / view.offsetWidth;
  dots.forEach((dot, i) => dot.addEventListener("click", () => go(i)));
  view.addEventListener("pointerdown", e => { if (!e.button) drag = {start: e.clientX, from: x.x, active: false}; });
  view.addEventListener("pointermove", e => {
    if (!drag) return;
    const dx = (e.clientX - drag.start) / scale();
    if (!drag.active && Math.abs(dx) < 6) return;
    if (!drag.active) { drag.active = true; view.setPointerCapture(e.pointerId); view.classList.add("drag"); }
    x.jump(drag.from + dx);
  });
  const release = e => {
    if (drag?.active) {
      const dx = (e.clientX - drag.start) / scale();
      view.classList.remove("drag");
      go(Math.abs(dx) > view.offsetWidth / 6 ? page - Math.sign(dx) : page);
    }
    drag = null;
  };
  view.addEventListener("pointerup", release);
  view.addEventListener("pointercancel", release);
  view.addEventListener("wheel", e => {
    const kiosk = document.documentElement.classList.contains("kiosk");
    if (!kiosk && Math.abs(e.deltaY) >= Math.abs(e.deltaX)) return;  // let the page scroll
    e.preventDefault();
    const delta = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.deltaY, now = Date.now();
    if (now > wheelLock && Math.abs(delta) > 4) go(page + Math.sign(delta));
    wheelLock = now + 250;
  }, {passive: false});
  addEventListener("keydown", e => { if (e.key === "ArrowRight") go(page + 1); if (e.key === "ArrowLeft") go(page - 1); });
  new ResizeObserver(() => go(page, false)).observe(view);
  setInterval(() => { if (page && document.documentElement.classList.contains("kiosk") && Date.now() - touched > 60000) go(0); }, 5000);
  go(Number(new URLSearchParams(location.search).get("page")) || 0, false);
}

// Shared by the logs page and the card on the main page.
const pad = n => String(n).padStart(2, "0");
const LOG_LEVELS = ["error", "warn", "info", "debug"];
export const logKey = log => `${log._time}|${log._stream_id}|${log._msg}`;
export const logLevel = log => LOG_LEVELS.includes(log.level) ? log.level : "info";
export const logTime = time => {
  const d = new Date(time), clock = `${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())}`;
  return d.toDateString() === new Date().toDateString() ? clock : `${d.toLocaleDateString("en-GB", {day: "numeric", month: "short"})} ${clock}`;
};
export const LOG_FILTERS = {
  group: [["", "All"], ["apps", "Apps"], ["homelab", "Homelab"]],
  level: [["", "All levels"], ["error,warn", "Problems"], ["error", "Errors"], ["warn", "Warnings"]],
  range: [["15m", "15 min"], ["1h", "1 h"], ["6h", "6 h"], ["24h", "24 h"], ["7d", "7 days"]],
};
export const filterButtons = (choices, current) => choices.map(([value, text]) =>
  `<button type="button" data-value="${value}" class="${value === current ? "on" : ""}" aria-pressed="${value === current}">${text}</button>`).join("");
