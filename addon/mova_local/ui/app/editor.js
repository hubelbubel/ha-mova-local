// The map of one robot: look at it, edit what lies on it, set up the rooms, manage the saved maps.
import * as C from "./core.js";
import {$, S, ask, button, choice, closeSheet, el, field, get, icon, iconButton, ok, openSheet, post, select, svg, textInput,
        toast, wait} from "./ui.js";

const EMPTY = {m: null, draw: null, grid: null, items: [], past: [], future: [], sel: null, room: null, rooms: null, merge: null,
               split: null, path: null, history: null, from: "live", saving: null, view: null, touched: false};
const E = {...EMPTY, tab: "view"};
const POLL = 5000, UPLOAD_WAIT = 120000, STEP = 2500;
const HANDLE = 26, NEAR = 16, TAP = 6;  // screen pixels: a finger's reach on a handle, beside an item, and a tap's wobble
let uid = 0, timer = 0, round = 0;

const ROUTES = {zones: "api/mapedit/zones", thresholds: "api/mapedit/thresholds", curtains: "api/mapedit/curtains",
  low_lying: "api/mapedit/low_lying", carpets: "api/mapedit/carpets", furniture: "api/mapedit/furniture"};

const dirty = () => !!E.m && C.changes(E.m, E.items) > 0;
const selected = () => E.items.find(i => i.uid === E.sel) || null;
const roomOf = id => (E.m ? E.m.rooms : []).find(r => r.id === id) || null;
const setOf = id => (E.rooms && E.rooms.rooms || []).find(r => r.id === id) || null;

// ---------------------------------------------------------------- loading

export async function hasMap() {
  const res = await get("api/map");
  return ok(res) && res.data.map === true;
}

export function reset() {
  Object.assign(E, EMPTY, {items: [], past: [], future: []});
  round++;
  draw();
  panel();
  refresh();
}

// Leaving this robot or this map: unsent changes would be lost.
export function leave(fn) {
  if (E.saving) toast("Bitte warten, bis gespeichert ist.");
  else if (!dirty()) fn();
  else ask("Änderungen verwerfen?", "Die Änderungen auf der Karte sind noch nicht gespeichert.", "Verwerfen", fn);
}

async function loadMap(force) {
  const mine = round, res = await get("api/map");
  if (mine !== round) return;
  if (!ok(res)) {
    if (!E.m) emptyMap(C.german(res));
    return;
  }
  const m = res.data;
  if (!m.map) {
    E.m = E.draw = null;
    emptyMap(null);
    return;
  }
  const sameMap = E.m && E.m.map_id === m.map_id;
  if (E.m && sameMap && m.version === E.m.version && !force) {
    E.m.robot = m.robot;
    E.m.destructive_enabled = m.destructive_enabled;
    return;
  }
  const g = await get("api/map/grid");
  if (mine !== round || !ok(g) || g.data.version !== m.version) return;  // changed in between: the next round reads it
  if (!force && sameMap && dirty() && JSON.stringify(C.itemsOf(m)) !== JSON.stringify(C.itemsOf(E.m))) return;
  const keep = !force && sameMap && dirty();
  E.m = m;
  E.grid = C.unpack(g.data.cells, m.width * m.height);
  E.draw = C.drawing(m, E.grid);
  if (!keep) {
    const at = selected();
    E.items = C.itemsOf(m);
    E.past = [];
    E.future = [];
    if (!at || !E.items.some(i => i.uid === E.sel)) E.sel = null;
  }
  $("empty").hidden = true;
  if (!E.view || !sameMap || !E.touched) fitView();
}

async function loadPath() {
  const mine = round, from = E.from;
  const res = from === "live" ? await get("api/map/path") : await get("api/map/path?history=" + from);
  if (mine === round && from === E.from) E.path = ok(res) && res.data.available ? res.data : null;
}

async function loadRooms() {
  const mine = round, res = await get("api/rooms");
  if (mine === round && ok(res)) E.rooms = res.data;
}

async function loadHistory() {
  const mine = round, res = await get("api/gallery");
  if (mine === round) E.history = ok(res) ? (res.data.history_maps || []).filter(h => h.path) : [];
}

export async function refresh(force) {
  await Promise.all([loadMap(force), loadPath(), E.rooms && !force ? null : loadRooms(), E.history ? null : loadHistory()]);
  draw();
  if (!busyTyping()) panel();
}

// The panel is rebuilt on every refresh: not while someone uses a field of it.
const busyTyping = () => $("panel").contains(document.activeElement) && /^(INPUT|SELECT)$/.test(document.activeElement.tagName);

function emptyMap(why) {
  $("empty").replaceChildren(icon("map"), el("h2", null, why ? "Keine Verbindung" : "Noch keine Karte"),
    el("p", null, why || "Der Roboter hat seine gespeicherte Karte noch nicht geschickt. Das macht er kurz nach dem Verbinden " +
      "und nach jeder Reinigung."));
  $("empty").hidden = false;
}

function poll() {
  clearTimeout(timer);
  timer = setTimeout(async () => {
    if (!document.hidden && !$("map-view").hidden && !E.saving && !drag) await refresh();
    poll();
  }, POLL);
}

export function open(tab) {
  E.tab = tab;
  E.merge = E.split = null;
  if (tab !== "edit") E.sel = null;
  if (tab !== "rooms") E.room = null;
  if (E.m && !E.touched) fitView();
  draw();
  panel();
  refresh();
  poll();
}

// ---------------------------------------------------------------- the view

function size() {
  const r = $("stage").getBoundingClientRect();
  return [r.width || 390, r.height || 600];
}

// The panel lies beside the map (as in app.css), not under it.
const beside = () => window.matchMedia("(min-width: 760px) and (min-aspect-ratio: 1/1)").matches;

function fitView() {
  if (!E.draw || !E.draw.box) return;
  const [w, h] = size(), wide = beside();
  const turn = [0, 90, 180, 270].includes(E.m.rotation) ? E.m.rotation : 0;
  E.view = C.fit(E.draw.box, w, h, wide ? [30, 420, 100, 90] : [24, 20, Math.min(330, h * 0.46), 20], turn);
  E.least = E.view.k * 0.5;
  E.touched = false;
}

function zoomBy(f) {
  if (!E.view) return;
  const [w, h] = size();
  E.view = C.zoom(E.view, f, [w / 2, h / 2], E.least, 1);
  E.touched = true;
  drawView();
}

const px = n => n / E.view.k;

// Moves the map up when the panel covers this point.
function reveal(point) {
  const y = C.toScreen(E.view, point)[1], free = size()[1] - (beside() ? 100 : $("panel").offsetHeight + 110);
  if (y > free) {
    E.view = {...E.view, y: E.view.y + free - y};
    E.touched = true;
  }
  drawView();
}

function pickRoom(id) {
  E.room = id;
  drawRooms();
  panel();
  const r = roomOf(id);
  if (r && r.x !== null) reveal([r.x, r.y]);
}

// ---------------------------------------------------------------- drawing

function draw() {
  drawRooms();
  drawPath();
  drawItems();
  drawView();
}

function drawRooms() {
  const g = $("g-rooms");
  g.replaceChildren();
  if (!E.draw) return;
  g.append(svg("path", {d: E.draw.base, class: "base"}));
  for (const [id, d] of Object.entries(E.draw.rooms)) {
    const r = roomOf(Number(id)), on = E.tab === "rooms" && (E.merge ? E.merge.includes(Number(id)) : E.room === Number(id));
    g.append(svg("path", {d, class: "room c" + ((r && r.color) || 0) + (r && r.hidden ? " hidden-room" : "") + (on ? " on" : "")}));
  }
}

function drawPath() {
  const g = $("g-path");
  g.replaceChildren();
  if (!E.path || E.tab !== "view" || !E.m || (E.path.map_id !== null && E.from !== "live" && E.path.map_id !== E.m.map_id)) return;
  for (const s of E.path.segments) {
    const points = s.points.map(p => p[0] + "," + -p[1]).join(" ");
    if (s.type !== "sweep") g.append(svg("polyline", {points, class: "wet"}));
    g.append(svg("polyline", {points, class: "way " + s.type}));
  }
}

function shape(i) {
  const b = i.box, cls = "item " + i.kind + (i.uid === E.sel ? " sel" : "") + (i.fixed ? " fixed" : "");
  if (C.KINDS[i.kind].shape === "line") return svg("line", {x1: b[0], y1: -b[1], x2: b[2], y2: -b[3], class: cls});
  const w = b[2] - b[0], h = b[3] - b[1], x = b[0], y = -b[3];
  const turn = i.kind !== "furniture" && i.angle % 180 ? {transform: "rotate(" + -i.angle + " " + (x + w / 2) + " " + (y + h / 2) + ")"} : {};
  if (i.round) return svg("ellipse", {cx: x + w / 2, cy: y + h / 2, rx: w / 2, ry: h / 2, class: cls});
  return svg("rect", {x, y, width: w, height: h, rx: Math.min(60, w / 5, h / 5), class: cls, ...turn});
}

function drawItems() {
  const g = $("g-items"), top = selected(), order = ["carpet", "furniture"];
  const sorted = E.items.filter(i => i.box).sort((a, b) => (order.indexOf(b.kind) - order.indexOf(a.kind)));
  g.replaceChildren(...sorted.filter(i => i !== top).map(shape), ...(top && top.box ? [shape(top)] : []));
  g.setAttribute("class", E.tab === "edit" ? "" : "quiet");
}

// Everything that keeps its size on the screen: names, the robot, handles.
function drawOver() {
  const g = $("g-over");
  g.replaceChildren();
  if (!E.view || !E.m) return;
  const at = p => C.toScreen(E.view, p);
  for (const r of E.m.rooms) {
    if (r.x === null || r.x === undefined || r.hidden) continue;
    const [x, y] = at([r.x, r.y]), least = Math.min(r.x1 - r.x0, r.y1 - r.y0) * E.view.k;
    if (least < 26) continue;
    const order = E.tab === "rooms" && setOf(r.id) ? setOf(r.id).order : null;
    g.append(svg("text", {x, y: y + 4, class: "name" + (E.tab === "edit" ? " soft" : "")}, (order ? order + ". " : "") + C.roomName(r)));
  }
  if (E.m.charger) {
    const [x, y] = at([E.m.charger.x, E.m.charger.y]);
    g.append(svg("g", {class: "dock", transform: "translate(" + x + " " + y + ")"}, svg("rect", {x: -9, y: -9, width: 18, height: 18, rx: 5}),
      svg("path", {d: "M1.5 -6 -4 1h3.5L-1.5 6 4 -1H.5z"})));
  }
  const bot = E.m.robot;
  if (bot && E.tab === "view") {
    const [x, y] = at([bot.x, bot.y]);
    g.append(svg("g", {class: "bot", transform: "translate(" + x + " " + y + ") rotate(" + (E.view.turn - (bot.a || 0)) + ")"},
      svg("circle", {r: 11}), svg("circle", {r: 4, class: "eye"}), svg("path", {d: "M7 -4 10 0 7 4"})));
  }
  if (E.tab === "edit") {
    for (const i of E.items) {
      if (!i.box || i.uid === E.sel) continue;
      const wide = Math.max(i.box[2] - i.box[0], i.box[3] - i.box[1]) * E.view.k;
      if (wide < 34 || C.KINDS[i.kind].shape === "line") continue;
      const [x, y] = at([(i.box[0] + i.box[2]) / 2, (i.box[1] + i.box[3]) / 2]);
      const mark = icon(i.kind);
      for (const [k, v] of Object.entries({x: x - 9, y: y - 9, width: 18, height: 18, class: "mark " + i.kind})) mark.setAttribute(k, v);
      g.append(mark);
    }
    const s = selected();
    if (s && s.box && s.sized) for (const c of C.corners(s)) handle(g, at(c));
  }
  if (E.split) {
    const [a, b] = [at(E.split.line[0]), at(E.split.line[1])];
    g.append(svg("line", {x1: a[0], y1: a[1], x2: b[0], y2: b[1], class: "cut"}));
    handle(g, a);
    handle(g, b);
  }
}

function handle(g, [x, y]) {
  g.append(svg("circle", {cx: x, cy: y, r: 9, class: "handle"}));
}

function drawView() {
  const v = E.view;
  if (v) {
    const [c, s] = {0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1]}[v.turn];
    $("world").setAttribute("transform", "matrix(" + [c * v.k, s * v.k, -s * v.k, c * v.k, v.x, v.y].join(" ") + ")");
  }
  drawOver();
}

// ---------------------------------------------------------------- fingers and mouse

const touches = new Map();
let drag = null;  // {type: "pan" | "pinch" | "item" | "handle" | "cut", ...}

function local(e) {
  const r = $("stage").getBoundingClientRect();
  return [e.clientX - r.left, e.clientY - r.top];
}

function grab(p) {
  const near = q => Math.hypot(q[0] - p[0], q[1] - p[1]) <= HANDLE;
  if (E.split) {
    const n = E.split.line.map(q => C.toScreen(E.view, q)).findIndex(near);
    if (n >= 0) return {type: "cut", n};
  }
  const s = E.tab === "edit" && !E.saving ? selected() : null;
  if (s && s.box) {
    if (s.sized) {
      const n = C.corners(s).map(q => C.toScreen(E.view, q)).findIndex(near);
      if (n >= 0) return {type: "handle", n, item: s, before: E.items};
    }
    if (!s.fixed && C.distance(s, C.toMap(E.view, p)) <= px(NEAR)) return {type: "item", item: s, before: E.items};
  }
  return {type: "pan", view: E.view};
}

function down(e) {
  if (!E.view) return;
  $("stage").setPointerCapture(e.pointerId);
  const p = local(e);
  touches.set(e.pointerId, p);
  if (touches.size === 1) {
    drag = {...grab(p), start: p, far: false};
  } else if (touches.size === 2) {
    if (drag && drag.before) E.items = drag.before;  // a second finger means zoom, not move
    const [a, b] = [...touches.values()];
    drag = {type: "pinch", far: true, view: E.view, gap: Math.hypot(a[0] - b[0], a[1] - b[1]) || 1, mid: [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]};
    drawItems();
  }
}

function put(item) {
  E.items = E.items.map(i => (i.uid === item.uid ? item : i));
}

function move(e) {
  if (!touches.has(e.pointerId) || !drag) return;
  const p = local(e);
  touches.set(e.pointerId, p);
  if (drag.type === "pinch") {
    if (touches.size < 2) return;
    const [a, b] = [...touches.values()], mid = [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    const v = C.zoom(drag.view, Math.hypot(a[0] - b[0], a[1] - b[1]) / drag.gap, drag.mid, E.least, 1);
    E.view = {...v, x: v.x + mid[0] - drag.mid[0], y: v.y + mid[1] - drag.mid[1]};
    E.touched = true;
    drawView();
    return;
  }
  const dx = p[0] - drag.start[0], dy = p[1] - drag.start[1];
  if (!drag.far && Math.hypot(dx, dy) < TAP) return;
  drag.far = true;
  if (drag.type === "pan") {
    E.view = {...drag.view, x: drag.view.x + dx, y: drag.view.y + dy};
    E.touched = true;
  } else if (drag.type === "cut") {
    E.split.line[drag.n] = C.toMap(E.view, p).map(Math.round);
  } else {
    const a = C.toMap(E.view, drag.start), b = C.toMap(E.view, p);
    put(drag.type === "item" ? C.moved(drag.item, b[0] - a[0], b[1] - a[1]) : C.resized(drag.item, drag.n, b));
    drawItems();
    const s = $("sel-size");
    if (s) s.textContent = C.sizeText(selected());
  }
  drawView();
}

function up(e) {
  if (!touches.delete(e.pointerId) || !drag) return;
  if (drag.type === "pinch") {
    if (!touches.size) drag = null;
    return;
  }
  const d = drag;
  drag = null;
  if (e.type === "pointercancel") {
    if (d.before) E.items = d.before;
    draw();
  } else if (!d.far) {
    tap(d.start);
  } else if (d.before) {
    const now = E.items;
    E.items = d.before;
    commit(now);
  }
}

function tap(p) {
  if (!E.m) return;
  const at = C.toMap(E.view, p);
  if (E.tab === "edit" && !E.saving) {
    const i = C.hit(E.items, at, px(NEAR));
    E.sel = i ? i.uid : null;
    drawItems();
    panel();
    if (i) reveal([(i.box[0] + i.box[2]) / 2, i.box[1]]);
    else drawView();
  } else if (E.tab === "rooms" && !E.split) {
    const id = C.roomAt(E.m, E.grid, at);
    if (E.merge) {
      if (id !== null) E.merge = E.merge.includes(id) ? E.merge.filter(r => r !== id) : [...E.merge, id];
    } else {
      pickRoom(id);
      return;
    }
    drawRooms();
    panel();
  }
}

// ---------------------------------------------------------------- editing (nothing is sent before "Speichern")

function commit(items) {
  E.past.push(E.items);
  E.future = [];
  E.items = items;
  after();
}

function after() {
  if (!selected()) E.sel = null;
  drawItems();
  drawView();
  panel();
}

function step(from, to) {
  if (!from.length) return;
  to.push(E.items);
  E.items = from.pop();
  after();
}

function add(kind, type) {
  const k = C.KINDS[kind];
  if (E.items.filter(i => i.kind === kind).length >= k.max) {
    toast("Mehr als " + k.max + " davon nimmt der Roboter nicht an.", true);
    return;
  }
  const [w, h] = size(), wide = beside();
  const middle = C.toMap(E.view, wide ? [(w - 380) / 2, h / 2] : [w / 2, Math.max(120, (h - 300) / 2)]);
  const aside = (uid % 5) * 150;  // several new ones do not cover each other
  const item = C.newItem(kind, "new" + ++uid, [middle[0] + aside, middle[1] - aside], type);
  closeSheet();
  E.sel = item.uid;
  commit([...E.items, item]);
}

function remove() {
  const s = selected();
  if (!s) return;
  commit(E.items.filter(i => i !== s));
  toast(C.nameOf(s) + " entfernt. Wird mit „Speichern“ übernommen.");
}

function copy() {
  const s = selected();
  if (!s) return;
  const twin = {...C.moved(s, 300, -300), uid: "new" + ++uid, raw: null, from: null, id: null, angle: s.kind === "furniture" ? s.angle : 0,
                sized: s.kind !== "furniture"};
  E.sel = twin.uid;
  commit([...E.items, twin]);
}

function keys(e) {
  if (E.tab !== "edit" || $("map-view").hidden || $("sheet").open || /^(INPUT|SELECT)$/.test(e.target.tagName) || E.saving) return;
  const s = selected(), far = e.shiftKey ? 100 : 10;
  const go = {ArrowLeft: [-far, 0], ArrowRight: [far, 0], ArrowUp: [0, far], ArrowDown: [0, -far]}[e.key];
  if ((e.key === "Delete" || e.key === "Backspace") && s && !s.fixed) remove();
  else if (go && s && !s.fixed) commit(E.items.map(i => (i === s ? C.moved(s, ...go) : i)));
  else if (e.key === "z" && (e.ctrlKey || e.metaKey)) step(e.shiftKey ? E.future : E.past, e.shiftKey ? E.past : E.future);
  else if (e.key === "Escape") {
    E.sel = null;
    after();
  } else return;
  e.preventDefault();
}

// ---------------------------------------------------------------- sending

// One map edit after the other: the robot takes the next one only after it has sent its map again. True when all went.
async function send(list) {
  const mine = round;
  let version = null;
  for (let n = 0; n < list.length; n++) {
    const end = Date.now() + UPLOAD_WAIT;
    for (;;) {
      saving(list.length > 1 ? "Speichert " + (n + 1) + " von " + list.length + " …" : "Speichert …");
      const m = await get("api/map");
      version = ok(m) ? m.data.version : version;
      const res = await post(list[n].path, list[n].body);
      if (mine !== round) return false;
      if (ok(res)) break;
      if (C.busy(res) && Date.now() < end) {
        await wait(STEP);
        continue;
      }
      saving(null);
      toast(C.german(res), true);
      if (n) await refresh(true);  // the ones before are saved
      return false;
    }
  }
  saving("Der Roboter übernimmt die Änderung …");
  let seen = false;
  for (const end = Date.now() + UPLOAD_WAIT / 2; !seen && Date.now() < end && mine === round;) {
    await wait(STEP / 2);
    const m = await get("api/map");
    seen = ok(m) && m.data.version !== version;
  }
  if (mine !== round) return false;
  saving(null);
  E.rooms = null;
  await refresh(true);
  toast(seen ? "Gespeichert." : "Gesendet. Der Roboter hat die Karte aber noch nicht neu geschickt.", !seen);
  return true;
}

function saving(text) {
  E.saving = text;
  panel();
}

async function save() {
  E.sel = null;
  drawItems();
  drawView();
  await send(C.requests(E.m, E.items).map(r => ({path: ROUTES[r.route], body: r.body})));
}

const edit = (path, body) => {
  closeSheet();
  return send([{path, body: {map_id: E.m.map_id, ...body}}]);
};

// Steps that rebuild the map: the add-on first wants a fresh picture from the robot, then makes a backup by itself.
async function rebuild(path, body, typed) {
  saving("Holt eine frische Karte vom Roboter …");
  const before = E.m.live_frame_id, version = E.m.version;
  if (ok(await post("api/map/request", {}))) {
    for (let i = 0; i < 10; i++) {
      const m = await get("api/map");
      if (ok(m) && m.data.live_frame_id !== null && m.data.live_frame_id !== before) break;
      await wait(1000);
    }
  }
  saving("Sichert die Karte und ändert sie …");
  const res = await post(path, {map_id: E.m.map_id, ...body, confirm: typed});
  if (ok(res)) {
    for (let i = 0; i < 30; i++) {
      await wait(STEP / 2);
      const m = await get("api/map");
      if (ok(m) && m.data.version !== version) break;
    }
  }
  E.merge = E.split = E.room = E.rooms = null;
  saving(null);
  await refresh(true);
  toast(ok(res) ? "Fertig." : C.german(res), !ok(res));
}

// ---------------------------------------------------------------- the panel under (or beside) the map

function panel() {
  const p = $("panel");
  p.hidden = !E.m;
  if (!E.m) return;
  const at = p.scrollTop;
  if (E.saving) p.replaceChildren(el("div", "wait", el("span", "spin"), el("p", null, E.saving)));
  else p.replaceChildren(...{view: viewPanel, edit: editPanel, rooms: roomsPanel}[E.tab]().filter(Boolean));
  p.scrollTop = at;
}

const when = t => new Date(t * 1000).toLocaleString("de-DE", {weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit"});

function viewPanel() {
  const past = E.history || [], show = E.from === "live" ? "live" : "past";
  const pick = v => {
    E.from = v;
    E.path = null;
    loadPath().then(() => {
      drawPath();
      panel();
    });
  };
  const far = E.path ? E.path.length.toFixed(0) + " m gefahren" : E.from === "live" ? "Noch keine Fahrspur seit der letzten Reinigung" :
    "Keine Fahrspur";
  const types = new Set(E.path ? E.path.segments.map(s => s.type) : []);
  const other = E.path && E.from !== "live" && E.path.map_id !== null && E.path.map_id !== E.m.map_id;
  return [
    el("div", "head", el("h2", null, E.m.name), el("p", "sub", far)),
    choice("Fahrspur", [["live", "Aktuelle Fahrt"], ["past", "Frühere Fahrten"]], show, v => {
      if (v === "live") pick("live");
      else if (past.length) pick(past[0].n);
      else toast("Der Roboter hat noch keine frühere Fahrt mit Fahrspur geschickt.");
    }),
    show === "past" ? (() => {
      const s = select(past.map(h => [h.n, h.time ? when(h.time) : "Fahrt " + (h.n + 1)]), E.from);
      s.setAttribute("aria-label", "Frühere Fahrt");
      s.addEventListener("change", () => pick(Number(s.value)));
      return s;
    })() : null,
    other ? el("p", "hint", "Diese Fahrt gehört zu einer anderen gespeicherten Karte.") : null,
    types.size ? el("p", "legend", types.has("sweep") ? el("span", "key sweep", "Saugen") : null, types.has("mop") ? el("span", "key mop", "Wischen") : null,
      types.has("sweep_and_mop") ? el("span", "key both", "Saugen und Wischen") : null) : null,
  ];
}

function editPanel() {
  const s = selected(), n = C.changes(E.m, E.items), out = [];
  if (s) {
    const type = s.kind === "carpet" && !s.fixed ? choice("Flor", [[5, "Langflor"], [6, "Kurzflor"], [7, "Anderer"]], s.type, v =>
      commit(E.items.map(i => (i.uid === s.uid ? {...s, type: v} : i)))) : null;
    const form = s.kind === "carpet" && !s.fixed ? choice("Form", [[false, "Eckig"], [true, "Rund"]], s.round, v =>
      commit(E.items.map(i => (i.uid === s.uid ? {...s, round: v} : i)))) : null;
    const size = el("p", "sub", C.sizeText(s));
    size.id = "sel-size";
    out.push(el("div", "head with", el("span", "badge " + s.kind, icon(s.kind)), el("div", null, el("h2", null, C.nameOf(s)), size),
      iconButton("Auswahl aufheben", "close", () => {
        E.sel = null;
        after();
      })), type, form);
    if (s.fixed) out.push(el("p", "hint", "Dieses Teil kann hier nur angezeigt werden."));
    else {
      out.push(el("div", "row", s.kind === "furniture" ? button("Drehen", "btn", () => commit(E.items.map(i => (i.uid === s.uid ? C.turned(s) : i))), "turn") : null,
        button("Kopieren", "btn", copy, "copy"), button("Löschen", "btn danger", remove, "trash")));
    }
  } else {
    out.push(button("Hinzufügen", "btn gold wide", addSheet, "plus"),
      n ? null : el("p", "hint", "Antippen zum Auswählen, dann ziehen, an den Ecken vergrößern oder löschen."));
  }
  if (n || E.past.length || E.future.length) {
    const back = iconButton("Rückgängig", "undo", () => step(E.past, E.future)), fore = iconButton("Wiederholen", "redo", () => step(E.future, E.past));
    back.disabled = !E.past.length;
    fore.disabled = !E.future.length;
    const go = button("Speichern", "btn gold", save, "check");
    go.disabled = !n;
    out.push(el("div", "savebar", back, fore, el("span", "count", n === 1 ? "1 Änderung" : n + " Änderungen"), go));
  }
  return out;
}

function addSheet() {
  const tile = (kind, name, hint, fn) => {
    const b = button("", "tile", fn);
    b.append(el("span", "badge " + kind, icon(kind)), el("span", null, el("strong", null, name), el("small", null, hint)));
    return b;
  };
  const kinds = Object.keys(C.KINDS).filter(k => C.canAdd(E.m, k)), missing = Object.keys(C.KINDS).filter(k => !kinds.includes(k));
  openSheet("Was soll dazu?", el("div", "tiles", ...kinds.map(k => tile(k, C.KINDS[k].name, C.KINDS[k].hint, () =>
    k === "furniture" ? furnitureSheet() : add(k)))),
  missing.length ? el("p", "hint", "Von diesem Roboter nicht gemeldet: " + missing.map(k => C.KINDS[k].name).join(", ") + ".") : null);
}

function furnitureSheet() {
  openSheet("Welches Möbel?", el("div", "tiles small", ...Object.entries(C.FURNITURE).sort((a, b) => a[1][0].localeCompare(b[1][0], "de"))
    .map(([type, [name, w, h]]) => {
      const b = button("", "tile", () => add("furniture", type));
      b.append(el("span", null, el("strong", null, name), el("small", null, (w / 10) + " × " + (h / 10) + " cm")));
      return b;
    })));
}

// ---------------------------------------------------------------- rooms

const SUCTION = [[0, "Leise"], [1, "Standard"], [2, "Turbo"], [3, "Max"]], WATER = [[1, "Wenig"], [2, "Mittel"], [3, "Viel"]];
const TIMES = [[1, "1×"], [2, "2×"], [3, "3×"]], MODES = [[0, "Saugen"], [1, "Wischen"], [2, "Beides"]];
const FLOORS = [["0", "Keine Angabe"], ["1:0", "Holz, quer"], ["1:90", "Holz, längs"], ["2", "Fliesen"]];

function roomsPanel() {
  if (E.merge) return mergePanel();
  if (E.split) return splitPanel();
  const r = roomOf(E.room);
  if (r) return roomPanel(r);
  const hidden = E.m.rooms.filter(x => x.hidden);
  return [el("div", "head", el("h2", null, "Räume"), el("p", "sub", "Tippe einen Raum auf der Karte an.")),
    el("div", "chips", ...E.m.rooms.filter(x => !x.hidden).map(x => button(C.roomName(x), "chip", () => pickRoom(x.id)))),
    hidden.length ? el("div", "chips", el("span", "hint", "Ausgeblendet:"), ...hidden.map(x => button(C.roomName(x), "chip", () =>
      edit("api/mapedit/room/hidden", {room: x.id, hidden: false}), "eye"))) : null,
    el("div", "row", button("Reihenfolge", "btn", orderSheet, "list"), button("Räume verbinden", "btn", () => {
      E.merge = [];
      drawRooms();
      panel();
    }, "join"))];
}

async function roomPost(path, body) {
  const res = await post(path, body);
  if (!ok(res)) toast(C.german(res), true);
  E.rooms = null;
  await loadRooms();
  drawView();
  panel();
}

function roomPanel(r) {
  const s = setOf(r.id), off = E.rooms && E.rooms.customized_cleaning === false, live = s && E.rooms.map && s.suction !== null;
  const set = (key, v) => roomPost("api/rooms/settings", {room: r.id, [key]: v});
  const row = (label, options, value, key) => el("div", "setting", el("span", null, label), choice(label, options, value, v => set(key, v)));
  return [el("div", "head with", el("div", null, el("h2", null, C.roomName(r)), el("p", "sub", r.x0 === null ? "Ohne Fläche" : C.sizeText({kind: "no_go", box: [r.x0, r.y0, r.x1, r.y1]}))),
    iconButton("Auswahl aufheben", "close", () => {
      E.room = null;
      drawRooms();
      panel();
    })),
  live && !off ? el("div", "settings", s.mode === null || s.mode === undefined ? null : row("Reinigung", MODES, s.mode, "mode"),
    row("Saugkraft", SUCTION, s.suction, "suction"), row("Wasser", WATER, s.water_level, "water"), row("Durchgänge", TIMES, s.times, "times")) :
    el("p", "hint", off ? "Eigene Einstellungen je Raum sind am Roboter ausgeschaltet („Customized Cleaning“ in Home Assistant)." :
      "Saugkraft und Wasser je Raum erscheinen, sobald der Roboter seine aktuelle Karte geschickt hat."),
  el("div", "row", button("Name und Art", "btn", () => roomSheet(r), "edit"), button("Teilen", "btn", () => startSplit(r), "cut"),
    button("Ausblenden", "btn", () => ask("„" + C.roomName(r) + "“ ausblenden?", "Der Raum wird dann nicht mehr angeboten und nicht gereinigt. " +
      "Unter „Räume“ kannst du ihn wieder einblenden.", "Ausblenden", () => {
      E.room = null;
      edit("api/mapedit/room/hidden", {room: r.id, hidden: true});
    }), "eye"))];
}

// A room has a type (the robot names it) or a name of its own, never both: each one replaces the other.
function roomSheet(r) {
  const own = !C.ROOM_TYPES[r.type], name = textInput(own ? C.roomName(r) : "", 40);
  const type = select([["", "Eigener Name"], ...Object.entries(C.ROOM_TYPES)], own ? "" : r.type), nameField = field("Name", name);
  const s = setOf(r.id), now = s && s.material !== null && s.material !== undefined ? (s.material === 1 ? "1:" + (s.direction || 0) : String(s.material)) : "";
  const floor = select([["", "Unbekannt"], ...FLOORS], now);
  nameField.hidden = !own;
  type.addEventListener("change", () => { nameField.hidden = type.value !== ""; });
  openSheet("Raum bearbeiten", field("Bezeichnung", type), nameField, field("Boden", floor),
    el("div", "row end", button("Abbrechen", "btn", closeSheet), button("Speichern", "btn gold", async () => {
      const wanted = name.value.trim(), rename = type.value === "" && wanted && wanted !== (own ? C.roomName(r) : "");
      const retype = type.value !== "" && Number(type.value) !== r.type;
      closeSheet();
      if (floor.value && floor.value !== now) {
        const [material, direction] = floor.value.split(":").map(Number);
        await roomPost("api/rooms/floor", {room: r.id, material, ...(material === 1 ? {direction} : {})});
      }
      if (rename) await edit("api/mapedit/room/rename", {room: r.id, name: wanted});
      else if (retype) await edit("api/mapedit/room/type", {room: r.id, type: Number(type.value)});
    }, "check")));
}

function orderSheet() {
  const names = new Map(E.m.rooms.filter(r => !r.hidden).map(r => [r.id, C.roomName(r)]));
  if (!E.rooms || !E.rooms.map) {
    toast("Die Reihenfolge erscheint, sobald der Roboter seine aktuelle Karte geschickt hat.");
    return;
  }
  let order = [...(E.rooms.order || []).filter(id => names.has(id))];
  for (const id of names.keys()) if (!order.includes(id)) order.push(id);
  const list = el("ol", "order");
  const fill = () => list.replaceChildren(...order.map((id, n) => {
    const swap = by => () => {
      [order[n], order[n + by]] = [order[n + by], order[n]];
      fill();
    };
    const a = iconButton(names.get(id) + " früher", "up", swap(-1)), b = iconButton(names.get(id) + " später", "down", swap(1));
    a.disabled = n === 0;
    b.disabled = n === order.length - 1;
    return el("li", null, el("span", "no", String(n + 1)), el("span", "grow", names.get(id)), a, b);
  }));
  fill();
  openSheet("Reihenfolge der Reinigung", list, el("div", "row end", button("Abbrechen", "btn", closeSheet), button("Speichern", "btn gold", () => {
    closeSheet();
    roomPost("api/rooms/order", {order});
  }, "check")));
}

const locked = () => (E.m.destructive_enabled ? null : el("p", "hint warn", "Dafür muss in den Optionen des Add-ons „map_destructive“ " +
  "eingeschaltet sein. Das schützt die Karte, denn dieser Schritt lässt sich nur über eine Sicherung zurücknehmen."));

function mergePanel() {
  const names = E.merge.map(id => C.roomName(roomOf(id))), go = button("Verbinden", "btn gold", () => ask("Räume verbinden?",
    names.join(" und ") + " werden zu einem Raum. Vorher wird die Karte gesichert.", "Verbinden", typed =>
      rebuild("api/mapedit/x/merge", {rooms: E.merge}, typed), roomOf(E.merge[0]).name), "join");
  go.disabled = names.length < 2 || !E.m.destructive_enabled;
  return [el("div", "head", el("h2", null, "Räume verbinden"), el("p", "sub", names.length ? names.join(" + ") : "Tippe benachbarte Räume an.")), locked(),
    el("div", "row", button("Abbrechen", "btn", () => {
      E.merge = null;
      drawRooms();
      panel();
    }), go)];
}

function startSplit(r) {
  const x = (r.x0 + r.x1) / 2, y = (r.y0 + r.y1) / 2, flat = r.x1 - r.x0 < r.y1 - r.y0;  // across the longer side
  E.split = {room: r.id, line: (flat ? [[r.x0 - 100, y], [r.x1 + 100, y]] : [[x, r.y0 - 100], [x, r.y1 + 100]]).map(p => p.map(Math.round))};
  drawView();
  panel();
}

function splitPanel() {
  const r = roomOf(E.split.room), stop = () => {
    E.split = null;
    drawView();
    panel();
  };
  const go = button("Teilen", "btn gold", () => ask("„" + C.roomName(r) + "“ teilen?", "Der Raum wird an der Linie geteilt. Vorher wird die Karte gesichert.",
    "Teilen", typed => rebuild("api/mapedit/x/split", {room: r.id, line: E.split.line.flat()}, typed), r.name), "cut");
  go.disabled = !E.m.destructive_enabled;
  return [el("div", "head", el("h2", null, "„" + C.roomName(r) + "“ teilen"), el("p", "sub", "Zieh die beiden Enden der Linie von Wand zu Wand.")), locked(),
    el("div", "row", button("Abbrechen", "btn", stop), go)];
}

// ---------------------------------------------------------------- saved maps, backups, history of edits

async function menu() {
  const rows = [];
  const line = (name, sub, ico, fn) => {
    const b = button("", "line", fn, ico);
    b.append(el("span", "grow", el("strong", null, name), sub ? el("small", null, sub) : null), icon("next"));
    return b;
  };
  if (E.m) {
    if (E.m.maps.length > 1) {
      rows.push(el("div", "maps", ...E.m.maps.map(m => {
        const b = button(m.name, "chip", () => leave(async () => {
          closeSheet();
          const res = m.selected ? null : await post("api/mapedit/select", {map_id: m.map_id});
          if (res) toast(ok(res) ? "Karte gewählt. Der Roboter schickt sie gleich." : C.german(res), !ok(res));
        }));
        b.setAttribute("aria-pressed", String(m.selected));
        return b;
      })));
    }
    rows.push(line("Karte umbenennen", E.m.name, "edit", renameSheet),
      line("Karte drehen", "Um 90 Grad im Uhrzeigersinn", "turn", () => leave(() => {
        E.touched = false;
        edit("api/mapedit/map/rotate", {rotation: ((E.m.rotation || 0) + 90) % 360});
      })),
      line("Sicherungen", "Karte sichern und wiederherstellen", "copy", backups),
      line("Letzte Änderungen", "Gespeichertes zurücknehmen", "undo", edits));
  }
  const link = (href, name, sub, ico) => {
    const a = el("a", "line", icon(ico), el("span", "grow", el("strong", null, name), el("small", null, sub)), icon("next"));
    a.href = href;
    return a;
  };
  rows.push(link(S.robot ? "map?robot=" + encodeURIComponent(S.robot) : "map", "Weitere Funktionen", "Kurzbefehle, Ruhezeiten, Wände, neue Karte (englisch)", "list"),
    link("setup", "Einrichtung des Add-ons", "Zertifikat, DNS, Prüfungen (englisch)", "robot"));
  openSheet("Karten und mehr", el("div", "lines", ...rows));
}

function renameSheet() {
  const name = textInput(E.m.name, 40);
  openSheet("Karte umbenennen", field("Name", name), el("div", "row end", button("Abbrechen", "btn", closeSheet),
    button("Speichern", "btn gold", () => leave(() => edit("api/mapedit/map/rename", {name: name.value.trim()})), "check")));
}

const stamp = t => {  // 20261229T160000Z
  const d = new Date(t.replace(/^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z$/, "$1-$2-$3T$4:$5:$6Z"));
  return isNaN(d) ? t : when(d.getTime() / 1000);
};

async function backups() {
  openSheet("Sicherungen", el("div", "wait", el("span", "spin")));
  const res = await get("api/mapvault");
  const list = ok(res) ? res.data.entries.filter(e => e.kind === "archive" && e.map_id === E.m.map_id) : [];
  openSheet("Sicherungen", el("p", "hint", "Vor jedem Verbinden oder Teilen von Räumen sichert das Add-on die Karte von selbst."),
    button("Jetzt sichern", "btn gold wide", async () => {
      closeSheet();
      saving("Der Roboter sichert die Karte …");
      const done = await post("api/mapvault/backup", {map_id: E.m.map_id});
      saving(null);
      toast(ok(done) ? "Karte gesichert." : C.german(done), !ok(done));
    }, "copy"),
    locked(),
    el("div", "lines", ...list.map(e => {
      const b = button("Zurückholen", "btn", () => ask("Karte zurückholen?", "Die Karte wird auf den Stand vom " + stamp(e.time) +
        " gesetzt. Alles, was danach geändert wurde, geht verloren.", "Zurückholen", typed =>
        rebuild("api/mapedit/x/restore", {name: e.name}, typed), E.m.name));
      b.disabled = !E.m.destructive_enabled;
      return el("div", "line", el("span", "grow", el("strong", null, stamp(e.time)), el("small", null, Math.round(e.size / 1024) + " KB")), b);
    })), list.length ? null : el("p", "hint", "Noch keine Sicherung dieser Karte."));
}

async function edits() {
  openSheet("Letzte Änderungen", el("div", "wait", el("span", "spin")));
  const res = await get("api/mapedit/edits"), all = ok(res) ? res.data.edits : [], next = all.find(e => !e.undone && !e.sealed);
  openSheet("Letzte Änderungen", el("div", "lines", ...all.slice(0, 20).map(e => el("div", "line" + (e.undone ? " gone" : ""),
    el("span", "grow", el("strong", null, C.EDIT_NAMES[e.kind] || e.kind), el("small", null, when(e.t) + (e.undone ? ", zurückgenommen" : e.sealed ?
      ", vor einem Umbau der Karte" : ""))),
    e === next ? button("Zurücknehmen", "btn", () => leave(() => {
      closeSheet();
      send([{path: "api/mapedit/undo", body: {id: e.id}}]);
    }), "undo") : null))), all.length ? null : el("p", "hint", "Hier stehen gespeicherte Änderungen. Die neueste lässt sich zurücknehmen."));
}

// ---------------------------------------------------------------- start

export function setup() {
  const s = $("stage");
  s.addEventListener("pointerdown", down);
  s.addEventListener("pointermove", move);
  s.addEventListener("pointerup", up);
  s.addEventListener("pointercancel", up);
  s.addEventListener("wheel", e => {
    if (!E.view) return;
    e.preventDefault();
    E.view = C.zoom(E.view, Math.exp(-e.deltaY / 400), local(e), E.least, 1);
    E.touched = true;
    drawView();
  }, {passive: false});
  $("btn-in").append(icon("plus"));
  $("btn-in").addEventListener("click", () => zoomBy(1.4));
  $("btn-out").append(icon("minus"));
  $("btn-out").addEventListener("click", () => zoomBy(1 / 1.4));
  $("btn-fit").append(icon("fit"));
  $("btn-fit").addEventListener("click", () => {
    fitView();
    drawView();
  });
  $("btn-menu").addEventListener("click", menu);
  document.addEventListener("keydown", keys);
  window.addEventListener("resize", () => {
    if (!E.touched) fitView();
    drawView();
  });
  window.addEventListener("beforeunload", e => { if (dirty()) e.preventDefault(); });
}
