// The board: a grid of tiles, and one tile opened as a hero beside the rest.
// It draws however many tiles it is given. These have a color, group and icon of
// their own. A tile not listed here takes the next color from COLORS.
const LOOK = {
  sleep:    { color: "#3d3fa8", group: "Recover", icon: '<path d="M20 14.5A8.5 8.5 0 1 1 9.5 4a7 7 0 0 0 10.5 10.5z"/>' },
  recovery: { color: "#7b4fd3", group: "Recover", icon: '<path d="M2 12h5l3-8 4 16 3-8h5"/>' },
  training: { color: "#c0382b", group: "Move",    icon: '<path d="M12 20.5S3 15 3 8.8A4.8 4.8 0 0 1 12 6.5 4.8 4.8 0 0 1 21 8.8C21 15 12 20.5 12 20.5z"/>' },
  steps:    { color: "#b4531a", group: "Move",    icon: '<ellipse cx="8" cy="8" rx="3.2" ry="5"/><ellipse cx="16.5" cy="15" rx="3.2" ry="5"/>' },
  food:     { color: "#94650a", group: "Fuel",    icon: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>' },
  glucose:  { color: "#117a80", group: "Body",    icon: '<path d="M12 3s6.5 7.5 6.5 12a6.5 6.5 0 0 1-13 0C5.5 10.5 12 3 12 3z"/>' },
  weight:   { color: "#1f6fb5", group: "Body",    icon: '<rect x="3.5" y="3.5" width="17" height="17" rx="4"/><path d="M8 10a6 6 0 0 1 8 0"/>' },
  pressure: { color: "#a8326e", group: "Body",    icon: '<circle cx="12" cy="12" r="9"/><path d="M11 13l5-4"/>' },
  run:      { color: "#1f7d55", group: "Move",    icon: '<path d="M12 21.5s-7-6.5-7-12a7 7 0 0 1 14 0c0 5.5-7 12-7 12z"/><circle cx="12" cy="9.5" r="2.5"/>' },
  ride:     { color: "#8e44ad", group: "Move",    icon: '<circle cx="5.5" cy="16" r="4"/><circle cx="18.5" cy="16" r="4"/><path d="M5.5 16l4-7.5h6l3 7.5M9.5 8.5L13 16l2.5-7.5M14 5h2.5"/>' },
  strength: { color: "#455069", group: "Move",    icon: '<path d="M2 9.5v5M5.5 6v12M18.5 6v12M22 9.5v5M5.5 12h13"/>' },
  mind:     { color: "#5d7a1e", group: "Recover", icon: '<path d="M2 13c2-4 4-4 6 0s4 4 6 0 4-4 6 0 2 1 2 1"/>' },
};
// The apps with a picture in logos/. A tile named "Garmin Forerunner 265" finds "garmin".
const LOGOS = `
  adidasrunning alltrails amazfit asken autosleep clue concept2 coros cronometer dexcom eightsleep eufylife fatsecret
  fitatu fitify freeletics garmin googlehealth gymaholic hevy huawei hume ifit intervals komoot lifesum lingo loseit
  lyfta muse myfitnesspal naturalcycles nightscout nikerunclub ohealth omron oura peloton polar renpho ridewithgps
  ringconn runalyze sleep2 sleepcycle strava strengthlog strong suunto tanita tonal tredict ultrahuman wahoo whoop
  withings xiaomi yazio zepplife`.trim().split(/\s+/).sort((a, b) => b.length - a.length);
const GROUPS = ["Recover", "Body", "Move", "Fuel", "More"];
const COLORS = ["#2c5aa0", "#8a4b2a", "#0b6e5f", "#8f3a86", "#5b6b12", "#a13d3d", "#4b4fb5", "#3f6f8c", "#7a5c1e", "#6a3fa0", "#2f7336", "#96405c"];
const DOT = '<circle cx="12" cy="12" r="9"/><path d="M7 14l3.5-4 3 2.5L17 9"/>';
const $ = s => document.querySelector(s), esc = Charts.esc;
const still = matchMedia("(prefers-reduced-motion: reduce)");
const mayOpen = () => location.hash.slice(1);

let board = window.DEMO, open = "", filter = "All", saved = {}, reconnect = "";
const store = () => "openquilt" + (board.live ? "-live" : "-demo");
const load = () => { try { saved = JSON.parse(localStorage.getItem(store())) || {}; } catch { saved = {}; } };
const keep = () => { try { localStorage.setItem(store(), JSON.stringify(saved)); } catch { /* private window */ } };

// The tiles in the user's order, under the user's names.
function ordered() {
  const rank = id => { const i = (saved.order || []).indexOf(id); return i < 0 ? 99 : i; };
  let next = 0;
  return board.tiles.map((t, i) => {
    const look = LOOK[t.id] || { color: COLORS[next++ % COLORS.length], icon: DOT };
    return { group: "More", ...t, ...look, color: (saved.colors || {})[t.id] || look.color, app: (saved.names || {})[t.id] || t.app, i };
  })
    .sort((a, b) => rank(a.id) - rank(b.id) || a.i - b.i);
}
// A tile marked off is one more thing the server has. It stays in Edit board until it is switched on.
const isOn = t => t.off ? (saved.shown || []).includes(t.id) : !(saved.hidden || []).includes(t.id);
const shown = () => ordered().filter(t => isOn(t) && t.big);

const chart = t => `<span class="chart" data-id="${t.id}"></span>`;
const stats = (t, max) => `<div class="stats">${t.stats.slice(0, max).map(([v, l]) => `<div><b>${esc(v)}</b><span>${esc(l)}</span></div>`).join("")}</div>`;
function logo(t) {
  const name = String(t.app || "").toLowerCase().replace(/^fitbit/, "googlehealth").replace(/[^a-z0-9]/g, ""), found = LOGOS.find(l => name.startsWith(l));
  return found ? `<img class="logo" src="logos/${found}.webp" alt="">`
    : `<svg class="logo icon" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${t.icon}</svg>`;
}
// The smaller charts and tables of an opened tile.
function panel(p, t, i) {
  const body = p.table
    ? `<table><thead><tr>${p.table.head.map(c => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${p.table.rows.map(r => `<tr>${r.map(c => `<td>${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`
    : `<span class="chart" data-id="${t.id}" data-more="${i}"></span>`;
  return `<section class="panel"><h3>${esc(p.title)}${p.value ? `<b>${esc(p.value)}</b>` : ""}</h3>${body}</section>`;
}
// A tile with no app name uses its metric as the name.
const titles = t => [t.app || t.metric, t.app ? t.metric : ""];

function gridTile(t) {
  const [name, metric] = titles(t);
  return `<button type="button" class="tile" data-open="${t.id}" style="--c:${t.color};view-transition-name:t-${t.id}">
    ${logo(t)}<span class="name">${esc(name)}</span><span class="metric">${esc(metric)}</span>
    <span class="value"><b>${esc(t.big)}</b><span>${esc(t.note || t.unit || "")}</span></span>
    ${chart(t)}${stats(t, 3)}</button>`;
}
function railTile(t) {
  const [name, metric] = titles(t), on = t.id === open;
  return `<button type="button" class="tile" data-open="${t.id}" ${on ? 'aria-current="true"' : ""} style="--c:${t.color};${on ? "" : `view-transition-name:t-${t.id}`}">
    <span class="top">${logo(t)}<span class="name">${esc(name)}</span><span class="metric">${esc(metric && (t.short || metric))}</span></span>
    <span class="value"><b>${esc(t.big)}</b><span>${esc(t.unit || "")}</span></span>${chart(t)}</button>`;
}
function heroTile(t) {
  const [name, metric] = titles(t);
  return `<section class="tile hero" aria-label="${esc(name)}" style="--c:${t.color};view-transition-name:t-${t.id}">
    <div class="who">${logo(t)}<div><h2 class="name">${esc(name)}</h2><span class="metric">${esc(metric)}</span></div></div>
    ${t.updated ? `<span class="updated">${esc(t.updated)}</span>` : ""}
    <div class="value"><b>${esc(t.big)}</b><span><strong>${esc(t.unit || "")}</strong>${esc(t.detail || "")}</span></div>
    ${t.title ? `<p class="title">${esc(t.title)}</p>` : ""}${chart(t)}${stats(t, 8)}
    ${t.more?.length ? `<div class="panels">${t.more.map((p, i) => panel(p, t, i)).join("")}</div>` : ""}</section>`;
}

function render() {
  $("#tip").hidden = true;
  const at = $(".rail")?.scrollTop || 0, tiles = shown(), main = $("#board"), now = tiles.find(t => t.id === open);
  const apps = new Set(tiles.map(t => t.app || t.metric)).size;
  if (!now) open = "";
  $("#when").textContent = board.when;
  $("#demo").hidden = !!board.live;
  $("#feed").textContent = reconnect || (board.live ? `${tiles.length} ${tiles.length === 1 ? "tile" : "tiles"}, live from Marrow` : `${apps} ${apps === 1 ? "app" : "apps"}, one feed`);
  document.title = now ? `${titles(now)[0]} | OpenQuilt` : "OpenQuilt";
  if (!tiles.length) {
    main.className = "";
    main.innerHTML = `<p class="empty">${esc(board.tiles.length ? "Every tile is hidden. Turn some back on in Edit board." : board.message || "Nothing here yet. Open Marrow on your phone so it can sync.")}</p>`;
  } else if (!now) {
    main.className = "grid";
    const across = tiles.length < 5 ? tiles.length : tiles.length < 7 ? 3 : 4;
    main.style.setProperty("--across", across);
    main.style.setProperty("--across-less", Math.min(across, 3));
    main.innerHTML = tiles.map(gridTile).join("");
  } else {
    const groups = GROUPS.map(g => [g, tiles.filter(t => t.group === g).length]).filter(g => g[1]);
    if (filter !== "All" && !groups.some(g => g[0] === filter)) filter = "All";
    const beside = tiles.filter(t => filter === "All" || t.group === filter), size = beside.length;
    main.className = "focus";
    main.innerHTML = heroTile(now) + `<div class="side"><div class="filters">${[["All", tiles.length], ...groups]
      .map(([g, c]) => `<button type="button" data-filter="${g}" aria-pressed="${g === filter}">${g} ${c}</button>`).join("")}</div>
      <div class="rail${size > 12 ? " long" : size > 8 ? "" : " some"}">${beside.map(railTile).join("")}</div></div>`;
    const rail = $(".rail"), here = rail.querySelector('[aria-current]');
    rail.scrollTop = at;
    if (here && (here.offsetTop < rail.scrollTop || here.offsetTop + here.offsetHeight > rail.scrollTop + rail.clientHeight)) rail.scrollTop = here.offsetTop - 8;
  }
  draw();
}

function draw() {
  const byId = Object.fromEntries(board.tiles.map(t => [t.id, t]));
  document.querySelectorAll(".chart").forEach(el => {
    const t = byId[el.dataset.id], more = el.dataset.more;
    const mode = more ? "panel" : el.closest(".hero") ? "hero" : el.closest(".rail") ? "mini" : "tile";
    const data = more ? t.more[more].chart : mode === "hero" ? t.hero || t.chart : t.chart;
    if (el.clientWidth && el.clientHeight) el.innerHTML = Charts.draw(data, el.clientWidth, el.clientHeight, mode);
  });
}

// A tile scrolled out of the column beside the hero stays put. It would fly over the filters.
function settle() {
  const box = $(".rail.long")?.getBoundingClientRect();
  if (box) document.querySelectorAll(".rail .tile").forEach(t => {
    const r = t.getBoundingClientRect();
    if (r.top < box.top || r.bottom > box.bottom) t.style.viewTransitionName = "none";
  });
}

// Redraw inside a view transition, so the picked tile grows into the hero.
function show(change) {
  const focused = document.activeElement?.dataset?.open;
  const go = () => {
    change();
    render();
    settle();
    if (focused) document.querySelector(`[data-open="${focused}"]`)?.focus({ preventScroll: true });
  };
  settle();
  if (document.startViewTransition && !still.matches) document.startViewTransition(go); else go();
}
const front = document.head.appendChild(document.createElement("style"));
function select(id) {
  if (id === open) return;
  try { history.pushState(null, "", id ? `#${id}` : location.pathname + location.search); } catch { /* framed pages may refuse */ }
  // The tile being opened or closed travels above the others.
  front.textContent = `::view-transition-group(t-${id || open}) { z-index: 2; }`;
  const top = !open;            // opened from the grid, which may be scrolled far down
  show(() => { open = id; if (top) scrollTo(0, 0); });
  if (id && innerWidth <= 1120) scrollTo({ top: 0, behavior: still.matches ? "auto" : "smooth" });
}

$("#board").addEventListener("click", e => {
  const tile = e.target.closest("[data-open]"), f = e.target.closest("[data-filter]");
  if (tile) select(tile.dataset.open === open ? "" : tile.dataset.open);
  if (f) show(() => { filter = f.dataset.filter; });
});
$("#home").addEventListener("click", () => select(""));
addEventListener("popstate", () => show(() => { open = mayOpen(); }));
addEventListener("keydown", e => {
  if ($("#editor").open || !open) return;
  if (e.key === "Escape") select("");
  const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
  if (step) {
    e.preventDefault();
    const ids = shown().map(t => t.id);
    select(ids[(ids.indexOf(open) + step + ids.length) % ids.length]);
  }
});
// The readout: the value under the pointer in an opened tile.
const tip = $("#tip");
function read(e) {
  const at = e.target.closest?.(".hit");
  tip.hidden = !at;
  if (!at) return;
  tip.innerHTML = `<b>${esc(at.dataset.tip)}</b>${esc(at.dataset.name)}`;
  const box = at.getBoundingClientRect(), half = tip.offsetWidth / 2 + 8;
  tip.style.left = `${Math.min(innerWidth - half, Math.max(half, box.left + box.width / 2))}px`;
  tip.style.top = `${Math.max(56, e.clientY - 18)}px`;
}
$("#board").addEventListener("pointermove", read);
$("#board").addEventListener("pointerdown", read);
$("#board").addEventListener("pointerleave", () => { tip.hidden = true; });
let sizing;
addEventListener("resize", () => { cancelAnimationFrame(sizing); sizing = requestAnimationFrame(draw); });

// White text has to stay readable, so a light color is darkened.
function deep(hex) {
  let c = [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16));
  const light = () => c.map(x => x / 255).map(x => x <= .04045 ? x / 12.92 : ((x + .055) / 1.055) ** 2.4).reduce((s, x, i) => s + x * [.2126, .7152, .0722][i], 0);
  while (light() > .183) c = c.map(x => Math.floor(x * .95));
  return "#" + c.map(x => x.toString(16).padStart(2, "0")).join("");
}

// Edit board: pick tiles, name them, color them, move them. Kept in this browser only.
function editor() {
  const all = ordered(), tiles = all.filter(isOn), rest = all.filter(t => !isOn(t));
  const row = (t, i) => `<li data-id="${t.id}">
    <input type="checkbox" aria-label="Show ${esc(t.metric)}" ${isOn(t) ? "checked" : ""}>
    <input type="color" aria-label="Color for ${esc(t.metric)}" value="${t.color}">
    <span class="app" style="--c:${t.color}">${logo(t)}</span>
    <input type="text" aria-label="Name for ${esc(t.metric)}" value="${esc(t.app)}" placeholder="App name" maxlength="24"><small>${esc(t.short || t.metric)}</small>
    ${i < 0 ? "" : `<button type="button" data-move="-1" aria-label="Move ${esc(t.metric)} up" ${i ? "" : "disabled"}>↑</button>
    <button type="button" data-move="1" aria-label="Move ${esc(t.metric)} down" ${i < tiles.length - 1 ? "" : "disabled"}>↓</button>`}</li>`;
  $("#editor-list").innerHTML = tiles.map(row).join("") + (rest.length ? `<li class="rest">Connected, not on your board</li>` + rest.map(t => row(t, -1)).join("") : "");
}
$("#edit").addEventListener("click", () => { editor(); $("#editor").showModal(); });
$("#editor-list").addEventListener("input", e => {
  const id = e.target.closest("li").dataset.id, t = board.tiles.find(t => t.id === id), at = e.target.type;
  if (at === "text") saved.names = { ...saved.names, [id]: e.target.value.trim() };
  if (at === "color") saved.colors = { ...saved.colors, [id]: deep(e.target.value) };
  if (at === "checkbox") {
    const list = t.off ? "shown" : "hidden", without = (saved[list] || []).filter(x => x !== id);
    saved[list] = e.target.checked === !!t.off ? [...without, id] : without;
    const top = $("#editor").scrollTop;
    editor();
    $("#editor").scrollTop = top;
    document.querySelector(`#editor-list [data-id="${id}"] [type=checkbox]`)?.focus({ preventScroll: true });
    if (e.target.checked && !t.big) refresh();       // its data has not been asked for yet
  }
  if (at !== "checkbox") {
    const now = ordered().find(t => t.id === id), app = e.target.closest("li").querySelector(".app");
    app.innerHTML = logo(now);
    app.style.setProperty("--c", now.color);
  }
  keep(); render();
});
$("#editor-list").addEventListener("click", e => {
  const by = Number(e.target.dataset.move);
  if (!by) return;
  // Swap with the next tile that is on the board, past any that are off.
  const id = e.target.closest("li").dataset.id, order = ordered().map(t => t.id), seen = ordered().filter(isOn).map(t => t.id);
  const i = order.indexOf(id), j = order.indexOf(seen[seen.indexOf(id) + by]);
  [order[i], order[j]] = [order[j], order[i]];
  saved.order = order;
  keep(); editor(); render();
  document.querySelector(`#editor-list [data-id="${id}"] [data-move="${by}"]:not(:disabled)`)?.focus();
});
$("#reset").addEventListener("click", () => { saved = {}; keep(); editor(); render(); });

// Opened as a file: the demo. Served by serve.py: whatever it answers.
async function refresh() {
  try {
    const r = await fetch("api/board" + (saved.shown?.length ? "?more=" + saved.shown.join() : ""), { cache: "no-store" });
    // No serve.py behind this page: it is the demo.
    if (r.status === 404 || !(r.headers.get("content-type") || "").includes("json")) return;
    const data = await r.json();
    if (!r.ok) throw new Error(data.error);
    const first = !board.live;
    board = data; reconnect = "";
    if (first) {
      load();
      if (saved.shown?.length) return refresh();
    }
  } catch (e) {
    if (e instanceof TypeError && !board.live) return;
    if (!board.live) board = { live: true, when: "", tiles: [], message: e.message };
    load();
    reconnect = "Can't reach Marrow";
  }
  render();
}
load();
open = mayOpen();
// Ask first, so the demo never flashes up in front of your own data.
const served = location.protocol.startsWith("http"), bar = document.querySelectorAll("#edit, #demo");
bar.forEach(e => { e.style.visibility = served ? "hidden" : ""; });
const wait = setTimeout(() => { $("#board").innerHTML = '<p class="empty">Getting your data from Marrow. A long history can take a little while.</p>'; }, 700);
Promise.all([document.fonts.ready, served ? refresh() : 0]).then(() => {
  clearTimeout(wait);
  bar.forEach(e => { e.style.visibility = ""; });
  render();
});
// Every two minutes, and sooner while Marrow can't be reached.
let asked = Date.now();
if (served) setInterval(() => {
  if (document.hidden || !board.live || Date.now() - asked < (reconnect ? 15000 : 120000)) return;
  asked = Date.now();
  refresh();
}, 5000);
