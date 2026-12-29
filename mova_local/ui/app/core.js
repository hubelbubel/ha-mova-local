// Pure functions of the app page: no DOM, no request (tests/test_ui_app.py runs them in node).
// Coordinates: robot millimetres [x, y], y up. The drawing's own units are the same with y turned over: (x, -y).

// ---------------------------------------------------------------- the rooms' outlines

export function unpack(cells, size) {
  const out = new Uint8Array(size);
  let at = 0;
  for (let i = 0; i + 1 < cells.length; i += 2) {
    out.fill(cells[i], at, at + cells[i + 1]);
    at += cells[i + 1];
  }
  return out;
}

// Closed loops of lattice points [column, row] around the cells `inside` accepts (holes are loops too).
export function outlines(grid, width, height, inside) {
  const is = (x, y) => x >= 0 && y >= 0 && x < width && y < height && inside(grid[y * width + x]);
  const next = new Map(), w = width + 1;
  const edge = (x0, y0, x1, y1) => {
    const k = y0 * w + x0, v = y1 * w + x1;
    if (next.has(k)) next.get(k).push(v);
    else next.set(k, [v]);
  };
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      if (!is(x, y)) continue;
      if (!is(x, y - 1)) edge(x, y, x + 1, y);
      if (!is(x + 1, y)) edge(x + 1, y, x + 1, y + 1);
      if (!is(x, y + 1)) edge(x + 1, y + 1, x, y + 1);
      if (!is(x - 1, y)) edge(x, y + 1, x, y);
    }
  }
  const loops = [];
  for (const [start, ends] of next) {
    while (ends.length) {
      const loop = [];
      let at = start;
      do {
        loop.push([at % w, Math.floor(at / w)]);
        at = next.get(at).pop();
      } while (at !== start);
      loops.push(loop);
    }
  }
  return loops;
}

function farthest(p, a, b) {
  const dx = b[0] - a[0], dy = b[1] - a[1], n = Math.hypot(dx, dy);
  return n ? Math.abs((p[0] - a[0]) * dy - (p[1] - a[1]) * dx) / n : Math.hypot(p[0] - a[0], p[1] - a[1]);
}

// Douglas-Peucker on an open line: the staircase of a slanted wall becomes one line.
export function simplify(points, eps) {
  if (points.length < 3) return points.slice();
  const keep = new Uint8Array(points.length), todo = [[0, points.length - 1]];
  keep[0] = keep[points.length - 1] = 1;
  while (todo.length) {
    const [a, b] = todo.pop();
    let best = 0, at = -1;
    for (let i = a + 1; i < b; i++) {
      const d = farthest(points[i], points[a], points[b]);
      if (d > best) {
        best = d;
        at = i;
      }
    }
    if (best > eps) {
      keep[at] = 1;
      todo.push([a, at], [at, b]);
    }
  }
  return points.filter((p, i) => keep[i]);
}

export function simplifyLoop(loop, eps) {
  let far = 0, at = 0;
  loop.forEach((p, i) => {
    const d = Math.hypot(p[0] - loop[0][0], p[1] - loop[0][1]);
    if (d > far) {
      far = d;
      at = i;
    }
  });
  const half = simplify(loop.slice(0, at + 1), eps), rest = simplify([...loop.slice(at), loop[0]], eps);
  return [...half, ...rest.slice(1, -1)];
}

export function pathOf(loops, m) {
  return loops.map(l => "M" + l.map(([c, r]) => (m.left + c * m.grid) + " " + -(m.top + r * m.grid)).join("L") + "Z").join("");
}

// {rooms: {id: path}, base: path of everything the robot knows, box: [x0, y0, x1, y1] | null}
export function drawing(m, grid) {
  const ids = [...new Set(grid)].filter(v => v >= 1 && v <= 63), rooms = {};
  const shape = (inside, eps, least) => outlines(grid, m.width, m.height, inside)
    .filter(l => l.length >= least).map(l => simplifyLoop(l, eps)).filter(l => l.length > 2);
  for (const id of ids) rooms[id] = pathOf(shape(v => v === id, 0.95, 8), m);
  const base = shape(v => v !== 0, 0.95, 8);
  const all = base.flat();
  const box = all.length ? [m.left + Math.min(...all.map(p => p[0])) * m.grid, m.top + Math.min(...all.map(p => p[1])) * m.grid,
    m.left + Math.max(...all.map(p => p[0])) * m.grid, m.top + Math.max(...all.map(p => p[1])) * m.grid] : null;
  return {rooms, base: pathOf(base, m), box};
}

export function roomAt(m, grid, [x, y]) {
  const c = Math.floor((x - m.left) / m.grid), r = Math.floor((y - m.top) / m.grid);
  if (c < 0 || r < 0 || c >= m.width || r >= m.height) return null;
  const v = grid[r * m.width + c];
  return v >= 1 && v <= 63 ? v : null;
}

// ---------------------------------------------------------------- the view: screen = turn(scale * (x, -y)) + shift

const TURN = {0: [1, 0], 90: [0, 1], 180: [-1, 0], 270: [0, -1]};

export function toScreen(v, [x, y]) {
  const [c, s] = TURN[v.turn], X = x * v.k, Y = -y * v.k;
  return [c * X - s * Y + v.x, s * X + c * Y + v.y];
}

export function toMap(v, [x, y]) {
  const [c, s] = TURN[v.turn], X = x - v.x, Y = y - v.y;
  return [(c * X + s * Y) / v.k, -(-s * X + c * Y) / v.k];
}

// The view that shows box in width x height, free of pad = [top, right, bottom, left].
export function fit(box, width, height, pad, turn) {
  const w = Math.max(1, box[2] - box[0]), h = Math.max(1, box[3] - box[1]), flat = turn % 180 === 0;
  const W = Math.max(40, width - pad[1] - pad[3]), H = Math.max(40, height - pad[0] - pad[2]);
  const v = {k: Math.min(W / (flat ? w : h), H / (flat ? h : w)), x: 0, y: 0, turn};
  const [cx, cy] = toScreen(v, [(box[0] + box[2]) / 2, (box[1] + box[3]) / 2]);
  return {...v, x: pad[3] + W / 2 - cx, y: pad[0] + H / 2 - cy};
}

export function zoom(v, factor, [x, y], least, most) {
  const k = Math.min(most, Math.max(least, v.k * factor)), f = k / v.k;
  return {...v, k, x: x - (x - v.x) * f, y: y - (y - v.y) * f};
}

// ---------------------------------------------------------------- the items one can edit

// kind: name, shape, the route that takes it and the key of its list there, the most items the robot gets.
export const KINDS = {
  no_go: {name: "Sperrzone", hint: "Hier fährt der Roboter nie", shape: "rect", route: "zones", key: "no_go", max: 50, size: [1000, 1000]},
  no_mop: {name: "Wischverbot", hint: "Hier wird nur gesaugt", shape: "rect", route: "zones", key: "no_mop", max: 50, size: [1200, 1000]},
  walls: {name: "Virtuelle Wand", hint: "Linie, die er nicht überquert", shape: "line", route: "zones", key: "walls", max: 50, size: [1200, 0]},
  passable: {name: "Schwelle", hint: "Darf überfahren werden", shape: "line", route: "thresholds", key: "passable", max: 20, size: [900, 0]},
  impassable: {name: "Hohe Schwelle", hint: "Nicht überfahren", shape: "line", route: "thresholds", key: "impassable", max: 20, size: [900, 0]},
  ramps: {name: "Rampe", hint: "Schräge zwischen Räumen", shape: "rect", route: "thresholds", key: "ramps", max: 20, size: [800, 500]},
  curtains: {name: "Vorhang", hint: "Darf durchfahren werden", shape: "line", route: "curtains", key: "lines", max: 10, size: [1200, 0]},
  low_lying: {name: "Niedrige Stelle", hint: "Unter Sofa oder Bett", shape: "rect", route: "low_lying", key: "areas", max: 20, size: [1500, 900]},
  carpet: {name: "Teppich", hint: "Den er nicht selbst erkennt", shape: "rect", route: "carpets", key: null, max: 20, size: [1600, 1200]},
  furniture: {name: "Möbel", hint: "Sofa, Tisch, Bett und mehr", shape: "rect", route: "furniture", key: null, max: 30, size: [1000, 1000]},
};
export const LIST_KINDS = ["no_go", "no_mop", "walls", "passable", "impassable", "ramps", "curtains", "low_lying"];
export const LEAST = 100;  // mm, the shortest side a new or resized item gets

// Type: name, width, depth in mm (the robot maker's catalogue, mapdata.FURNITURE)
export const FURNITURE = {
  1: ["Einzelbett", 1000, 2000], 2: ["Doppelbett", 1500, 2000], 3: ["Sessel", 800, 700], 4: ["Sofa, 2 Sitze", 1400, 600],
  5: ["Sofa, 3 Sitze", 2300, 700], 24: ["Ecksofa", 2800, 1700], 6: ["Esstisch", 1200, 800], 8: ["Couchtisch, rund", 1000, 1000],
  25: ["Couchtisch, eckig", 800, 800], 7: ["Nachttisch", 500, 400], 18: ["TV-Schrank", 1600, 300], 19: ["Bücherregal", 800, 300],
  21: ["Kleiderschrank", 2000, 600], 20: ["Schuhschrank", 800, 400], 23: ["Standspiegel", 800, 400], 14: ["Kühlschrank", 600, 600],
  15: ["Waschmaschine", 600, 600], 17: ["Klimagerät", 400, 400], 9: ["Toilette", 400, 600], 22: ["Pflanzen", 300, 300],
  11: ["Tierbett", 500, 400], 12: ["Futternapf", 400, 200], 10: ["Katzenklo, offen", 300, 500], 16: ["Katzenklo, zu", 300, 500],
  13: ["Tierunterlage", 400, 600],
};

const numbers = (v, n) => Array.isArray(v) && v.length >= n && v.slice(0, n).every(x => typeof x === "number");

function ofList(kind, item, n) {
  const quad = kind === "low_lying", ok = numbers(item.box, 4) && numbers(item.raw, quad ? 8 : 4);
  const turned = !quad && KINDS[kind].shape === "rect" && ok && item.raw.length > 4 && typeof item.raw[4] === "number" ? item.raw[4] : 0;
  return {uid: kind + n, kind, box: ok ? item.box.slice() : null, raw: item.raw, from: ok ? item.box.slice() : null,
          angle: turned, id: null, type: null, round: false, fixed: !ok, sized: ok && turned % 360 === 0};
}

// Every item of GET /api/map. A list the robot does not report gives no items; canAdd() then says no.
export function itemsOf(m) {
  const out = [], lists = m.lists || {};
  for (const kind of LIST_KINDS) (lists[kind] || []).forEach((item, n) => out.push(ofList(kind, item, n)));
  (m.carpets || []).forEach((c, n) => {
    const ok = numbers(c.box, 4) && typeof c.id === "number" && [5, 6, 7].includes(c.type);
    out.push({uid: "carpet" + n, kind: "carpet", box: numbers(c.box, 4) ? c.box.map(Math.round) : null, raw: c.raw, from: null,
              angle: 0, id: c.id, type: c.type, round: c.shape === "ellipse" || c.shape === 1, fixed: !ok, sized: ok});
  });
  (m.furniture || []).forEach((f, n) => {
    if (f.edit_type === 3) return;
    const box = [f.x0, f.y0, f.x1, f.y1], ok = numbers(box, 4) && f.type in FURNITURE;
    out.push({uid: "furniture" + n, kind: "furniture", box: numbers(box, 4) ? box : null, raw: f.raw, from: null, angle: f.angle || 0,
              id: f.id, type: f.type, round: false, fixed: !ok, sized: false});
  });
  return out;
}

export function canAdd(m, kind) {
  if (kind === "carpet") return Array.isArray(m.carpets);
  if (kind === "furniture") return Array.isArray(m.furniture);
  return !!(m.lists && Array.isArray(m.lists[kind]));
}

export function newItem(kind, uid, [x, y], type) {
  const f = kind === "furniture" ? FURNITURE[type] : null, [w, h] = f ? [f[1], f[2]] : KINDS[kind].size;
  const X = Math.round(x / 10) * 10, Y = Math.round(y / 10) * 10;
  return {uid, kind, box: [X - w / 2, Y - h / 2, X + w / 2, Y + h / 2], raw: null, from: null, angle: 0, id: null,
          type: kind === "carpet" ? 6 : f ? Number(type) : null, round: false, fixed: false, sized: !f};
}

export function nameOf(item) {
  if (item.kind === "furniture") return FURNITURE[item.type] ? FURNITURE[item.type][0] : "Möbel";
  return KINDS[item.kind].name;
}

export function sizeText(item) {
  const m = v => (Math.abs(v) / 1000).toFixed(2).replace(".", ","), b = item.box;
  if (!b) return "";
  if (KINDS[item.kind].shape === "line") return m(Math.hypot(b[2] - b[0], b[3] - b[1])) + " m lang";
  return m(b[2] - b[0]) + " × " + m(b[3] - b[1]) + " m";
}

export function moved(item, dx, dy) {
  const b = item.box;
  dx = Math.round(dx);
  dy = Math.round(dy);
  return {...item, box: [b[0] + dx, b[1] + dy, b[2] + dx, b[3] + dy]};
}

// Corner n of a rect (0 left-bottom, 1 right-bottom, 2 right-top, 3 left-top) or end n of a line, dragged to a point.
export function resized(item, n, [x, y]) {
  const b = item.box.slice(), X = Math.round(x), Y = Math.round(y);
  if (KINDS[item.kind].shape === "line") {
    const o = n ? [b[0], b[1]] : [b[2], b[3]], near = 60;  // almost level or upright: snap to it
    const p = [Math.abs(X - o[0]) < near ? o[0] : X, Math.abs(Y - o[1]) < near ? o[1] : Y];
    if (Math.hypot(p[0] - o[0], p[1] - o[1]) < LEAST) return item;
    return {...item, box: n ? [...o, ...p] : [...p, ...o]};
  }
  if (n === 0 || n === 3) b[0] = Math.min(X, b[2] - LEAST);
  else b[2] = Math.max(X, b[0] + LEAST);
  if (n < 2) b[1] = Math.min(Y, b[3] - LEAST);
  else b[3] = Math.max(Y, b[1] + LEAST);
  return {...item, box: b};
}

export function corners(item) {
  const b = item.box;
  return KINDS[item.kind].shape === "line" ? [[b[0], b[1]], [b[2], b[3]]] : [[b[0], b[1]], [b[2], b[1]], [b[2], b[3]], [b[0], b[3]]];
}

// The app's rotate button: a quarter turn, width and depth swap around the centre.
export function turned(item) {
  const b = item.box, x = (b[0] + b[2]) / 2, y = (b[1] + b[3]) / 2, w = b[3] - b[1], h = b[2] - b[0];
  return {...item, angle: (item.angle + 270) % 360, box: [x - w / 2, y - h / 2, x + w / 2, y + h / 2]};
}

// Distance in mm from a point to an item: 0 inside a rect.
export function distance(item, [x, y]) {
  const b = item.box;
  if (!b) return Infinity;
  if (KINDS[item.kind].shape === "line") {
    const dx = b[2] - b[0], dy = b[3] - b[1], n = dx * dx + dy * dy;
    const t = n ? Math.max(0, Math.min(1, ((x - b[0]) * dx + (y - b[1]) * dy) / n)) : 0;
    return Math.hypot(x - b[0] - t * dx, y - b[1] - t * dy);
  }
  return Math.hypot(Math.max(b[0] - x, 0, x - b[2]), Math.max(b[1] - y, 0, y - b[3]));
}

// The item under a point: within `near` mm, the closest, then the smallest.
export function hit(items, point, near) {
  const area = i => (KINDS[i.kind].shape === "line" ? 0 : (i.box[2] - i.box[0]) * (i.box[3] - i.box[1]));
  return items.filter(i => i.box && distance(i, point) <= near)
    .sort((a, b) => area(a) - area(b) || distance(a, point) - distance(b, point))[0] || null;
}

// ---------------------------------------------------------------- what is sent

const whole = v => v.map(Math.round);
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// An item as its full-list route takes it: untouched ones exactly as the robot holds them; a moved one keeps the
// robot's own form (angle, corner order), shifted; anything else is its box.
export function wire(item) {
  if (item.raw !== null && item.raw !== undefined && (!item.from || same(item.from, item.box))) return item.raw;
  const b = item.box, f = item.from, quad = item.kind === "low_lying", rect = KINDS[item.kind].shape === "rect";
  if (f && b[2] - b[0] === f[2] - f[0] && b[3] - b[1] === f[3] - f[1]) {
    const d = [b[0] - f[0], b[1] - f[1]], n = quad ? 8 : 4;
    const out = item.raw.slice(0, n).map((v, i) => Math.round(v + d[i % 2]));
    return rect && !quad && item.raw.length > 4 ? [...out, Math.round(item.raw[4])] : out;
  }
  const w = whole(b);
  return quad ? [w[0], w[1], w[2], w[1], w[2], w[3], w[0], w[3]] : w;
}

export function carpetSpec(item) {
  const b = whole(item.box);
  return item.round ? {shape: "ellipse", coords: [Math.round((b[0] + b[2]) / 2), Math.round((b[1] + b[3]) / 2),
                                                  Math.max(1, Math.round((b[2] - b[0]) / 2)), Math.max(1, Math.round((b[3] - b[1]) / 2))], type: item.type}
    : {shape: "rect", coords: b, type: item.type};
}

const centre = b => [Math.round((b[0] + b[2]) / 2), Math.round((b[1] + b[3]) / 2)];

// [{route, body}], one per route whose items changed. m: the map the items come from.
export function requests(m, items) {
  const before = itemsOf(m), out = [], ofKind = (list, k) => list.filter(i => i.kind === k);
  for (const route of ["zones", "thresholds", "curtains", "low_lying"]) {
    const body = {map_id: m.map_id};
    for (const kind of LIST_KINDS.filter(k => KINDS[k].route === route)) {
      const now = ofKind(items, kind).map(wire);
      if (!same(now, ofKind(before, kind).map(wire))) body[KINDS[kind].key] = now;
    }
    if (Object.keys(body).length > 1) out.push({route, body});
  }
  const byId = kind => new Map(ofKind(before, kind).map(i => [i.id, i]));
  const old = byId("carpet"), rugs = ofKind(items, "carpet"), key = i => JSON.stringify([i.box, i.type, i.round]);
  const changed = rugs.filter(i => !i.fixed && (i.id === null || key(i) !== key(old.get(i.id))));
  const kept = new Set(rugs.filter(i => i.id !== null && !changed.includes(i)).map(i => i.id));
  const remove = [...old.values()].filter(i => !i.fixed && !kept.has(i.id)).map(i => i.id);
  if (changed.length || remove.length) {
    out.push({route: "carpets", body: {map_id: m.map_id, ...(changed.length ? {add: changed.map(carpetSpec)} : {}),
                                       ...(remove.length ? {remove} : {})}});
  }
  const had = byId("furniture"), things = ofKind(items, "furniture").filter(i => !i.fixed), body = {map_id: m.map_id};
  const place = i => ({x: centre(i.box)[0], y: centre(i.box)[1], angle: i.angle});
  const add = things.filter(i => i.id === null).map(i => ({type: i.type, ...place(i)}));
  const move = things.filter(i => i.id !== null && !same([i.box, i.angle], [had.get(i.id).box, had.get(i.id).angle]))
    .map(i => ({id: i.id, ...place(i)}));
  const gone = [...had.values()].filter(i => !i.fixed && !things.some(t => t.id === i.id)).map(i => i.id);
  if (add.length) body.add = add;
  if (move.length) body.move = move;
  if (gone.length) body.remove = gone;
  if (move.length || gone.length) body.read = (m.furniture || []).map(f => f.raw);
  if (Object.keys(body).length > 1) out.push({route: "furniture", body});
  return out;
}

// How many items were added, changed or removed.
export function changes(m, items) {
  const old = new Map(itemsOf(m).map(i => [i.uid, i])), look = i => JSON.stringify([i.box, i.angle, i.type, i.round]);
  let n = 0;
  for (const i of items) {
    if (!old.has(i.uid) || look(old.get(i.uid)) !== look(i)) n++;
    old.delete(i.uid);
  }
  return n + old.size;
}

// ---------------------------------------------------------------- names and texts

export const ROOM_TYPES = {1: "Wohnzimmer", 2: "Hauptschlafzimmer", 3: "Arbeitszimmer", 4: "Küche", 5: "Esszimmer", 6: "Bad",
  7: "Balkon", 8: "Flur", 9: "Hauswirtschaftsraum", 10: "Abstellraum", 11: "Besprechungsraum", 12: "Büro", 13: "Fitnessraum",
  14: "Freizeitraum", 15: "Schlafzimmer"};

// A room with a type has the robot maker's English name; one with neither name nor type is "Room <id>".
export function roomName(r) {
  const n = / (\d+)$/.exec(r.name);
  if (ROOM_TYPES[r.type]) return ROOM_TYPES[r.type] + (n ? " " + n[1] : "");
  return r.name === "Room " + r.id ? "Raum " + r.id : r.name;
}

export const EDIT_NAMES = {zones: "Sperrzonen und Wände", thresholds: "Schwellen", curtains: "Vorhänge", low_lying: "Niedrige Stellen",
  carpets: "Teppiche", carpet_masks: "Teppiche", carpet_cleanset: "Teppich-Reinigung", furniture: "Möbel", rename_room: "Raum umbenannt",
  set_room_type: "Raumart", hide_room: "Raum ausgeblendet", show_room: "Raum eingeblendet", rename_map: "Karte umbenannt",
  rotate_map: "Karte gedreht", select_map: "Karte gewählt", move_wall: "Wand verschoben", reset_walls: "Wände zurückgesetzt",
  router: "Router"};

const REFUSALS = [
  [/robot offline/, "Der Roboter ist nicht verbunden."],
  [/no reply from the robot/, "Der Roboter hat nicht geantwortet."],
  [/robot error|non-zero code/, "Der Roboter hat die Änderung abgelehnt."],
  [/rate limit/, "Das ging zu schnell. Bitte kurz warten."],
  [/while a task is open|a task is open/, "Das geht nicht, solange der Roboter arbeitet."],
  [/must be on the dock/, "Der Roboter muss dafür in der Station stehen."],
  [/waiting for the robot to upload/, "Der Roboter übernimmt noch die letzte Änderung."],
  [/temporary map is open/, "Der Roboter hat gerade eine vorläufige Karte offen."],
  [/temporary map state unknown/, "Der Roboter hat noch keine aktuelle Karte geschickt. Bitte gleich noch einmal versuchen."],
  [/current value is unknown/, "Der Roboter meldet die bisherigen Werte nicht. Deshalb wird hier nichts überschrieben."],
  [/confirm does not match/, "Der eingegebene Name stimmt nicht genau überein."],
  [/destructive map edits are off/, "Dafür muss in den Optionen des Add-ons „map_destructive“ eingeschaltet sein."],
  [/multi-floor maps are off/, "Dafür müssen mehrere Karten (Etagen) eingeschaltet sein."],
  [/does not hold the old settings/, "In der Sicherung fehlen die Einstellungen des bisherigen Add-ons. Es wurde nichts geändert."],
  [/backup failed/, "Die Sicherung vorher ist nicht gelungen, deshalb wurde nichts geändert."],
  [/nothing to undo/, "Es gibt nichts zurückzunehmen."],
  [/furniture list (does not match|changed)|robot's furniture list/, "Die Möbel haben sich am Roboter geändert. Bitte die Karte neu laden."],
  [/customi[sz]ed cleaning/, "Eigene Einstellungen je Raum sind am Roboter ausgeschaltet."],
  [/stop the old add-on first/, "Bitte zuerst das bisherige Add-on stoppen."],
  [/old add-on was not found/, "Das bisherige Add-on wurde nicht gefunden."],
  [/needs its IP address/, "Bei mehreren Robotern braucht jeder seine IP-Adresse."],
  [/not an IP address/, "Das ist keine IP-Adresse."],
  [/its own IP address/, "Zwei Roboter haben dieselbe IP-Adresse."],
  [/its own name/, "Zwei Roboter haben denselben Namen."],
  [/name needs/, "Der Name braucht 1 bis 40 Zeichen, darunter einen Buchstaben oder eine Zahl."],
  [/model must look like/, "Das Modell muss so aussehen: mova.vacuum.r9504a"],
];

export function german(res) {
  const text = res.data && typeof res.data.error === "string" ? res.data.error : "";
  const known = REFUSALS.find(([re]) => re.test(text));
  if (known) return known[1];
  if (text) return text;
  return res.status ? "Fehler " + res.status : "Das Add-on antwortet nicht.";
}

export const busy = res => res.status === 409 && /waiting for the robot to upload/.test((res.data && res.data.error) || "");
