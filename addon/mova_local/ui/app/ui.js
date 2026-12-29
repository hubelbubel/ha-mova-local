// Talking to the add-on, and the small parts every tab uses. Texts from the robot reach the page as text, never markup.

export const S = {robot: null, robots: []};  // robot: the entity prefix of the robot shown, null = the first one

export const $ = id => document.getElementById(id);
export const wait = ms => new Promise(r => setTimeout(r, ms));

// The one fetch(). own: the route belongs to the add-on, not to a robot.
async function request(method, path, body, own) {
  const init = {method, cache: "no-store", headers: {}};
  if (body !== undefined) {
    init.headers = {"Content-Type": "application/json"};
    init.body = JSON.stringify(body);
  }
  const url = own || !S.robot ? path : path + (path.includes("?") ? "&" : "?") + "robot=" + encodeURIComponent(S.robot);
  try {
    const r = await fetch(url, init);
    let data = null;
    try {
      data = await r.json();
    } catch (e) {
      data = null;  // a proxy's error page is not JSON
    }
    return {status: r.status, data};
  } catch (e) {
    return {status: 0, data: null};
  }
}

export const get = path => request("GET", path);
export const post = (path, body) => request("POST", path, body);
export const getOwn = path => request("GET", path, undefined, true);
export const postOwn = (path, body) => request("POST", path, body, true);
export const ok = res => res.status === 200 && !!res.data && res.data.ok !== false;

// ---------------------------------------------------------------- elements

export function el(tag, cls, ...children) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...children.filter(c => c !== null && c !== undefined && c !== false));
  return e;
}

const NS = document.documentElement.querySelector("svg").namespaceURI;

export function svg(tag, attrs, ...children) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  e.append(...children);
  return e;
}

const ICONS = {  // 24 x 24, drawn as lines
  map: "M9 4 3 6v14l6-2 6 2 6-2V4l-6 2zM9 4v14M15 6v14",
  edit: "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4",
  rooms: "M4 11 12 4l8 7v9H4zM10 20v-6h4v6",
  robot: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM7 16.5c3 1.6 7 1.6 10 0",
  menu: "M5 12h.01M12 12h.01M19 12h.01", plus: "M12 5v14M5 12h14", minus: "M5 12h14",
  fit: "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5", close: "M6 6l12 12M18 6 6 18",
  undo: "M9 7 4 12l5 5M4 12h10a5 5 0 0 1 0 10h-3", redo: "M15 7l5 5-5 5M20 12H10a5 5 0 0 0 0 10h3",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5", copy: "M9 9h11v11H9zM5 15H4V4h11v1",
  turn: "M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6", check: "M5 12.5l4.5 4.5L19 7.5", up: "M6 15l6-6 6 6", down: "M6 9l6 6 6-6",
  eye: "M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6z",
  cut: "M4 4l16 16M4 20 20 4", join: "M4 12h16M8 8l-4 4 4 4M16 8l4 4-4 4", list: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  next: "M9 6l6 6-6 6",
  no_go: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM5.7 5.7l12.6 12.6", no_mop: "M12 4s6 6.5 6 10.5a6 6 0 0 1-12 0C6 10.5 12 4 12 4zM5 5l14 14",
  walls: "M3 12h18M6 8v8M18 8v8", passable: "M3 17h5l2-4h4l2 4h5", impassable: "M3 18h5V8h8v10h5", ramps: "M3 18h18V8z",
  curtains: "M4 4h16M6 4c0 6 0 10-1 16M10 4v16M14 4v16M18 4c0 6 0 10 1 16", low_lying: "M3 8h18M5 8v11M19 8v11M9 17h6",
  carpet: "M4 7h16v10H4zM7 10h10v4H7zM4 7V5M20 7V5M4 17v2M20 17v2", furniture: "M5 11V8a2 2 0 0 1 2-2h10a2 2 0 0 1 2 2v3M3 12a2 2 0 0 1 4 0v2h10v-2a2 2 0 0 1 4 0v6H3zM6 18v2M18 18v2",
};

export function icon(name) {
  return svg("svg", {viewBox: "0 0 24 24", class: "icon", "aria-hidden": "true"}, svg("path", {d: ICONS[name]}));
}

export function button(text, cls, fn, ico) {
  const b = el("button", cls, ico ? icon(ico) : null, text ? el("span", null, text) : null);
  b.type = "button";
  b.addEventListener("click", () => fn(b));
  return b;
}

export function iconButton(label, ico, fn, cls) {
  const b = button("", cls || "round", fn, ico);
  b.setAttribute("aria-label", label);
  b.title = label;
  return b;
}

let fieldNo = 0;

export function field(label, input, hint) {
  input.id = input.id || "f" + ++fieldNo;
  const l = el("label", null, label);
  l.htmlFor = input.id;
  return el("div", "field", l, input, hint ? el("p", "hint", hint) : null);
}

export function textInput(value, max) {
  const i = el("input");
  i.type = "text";
  i.value = value;
  i.maxLength = max || 40;
  i.autocomplete = "off";
  return i;
}

export function select(options, value) {
  const s = el("select");
  for (const [v, text] of options) {
    const o = el("option", null, text);
    o.value = String(v);
    s.append(o);
  }
  s.value = String(value ?? "");
  return s;
}

// Buttons side by side, one of them chosen. options: [[value, text]]
export function choice(label, options, value, fn) {
  const box = el("div", "choice");
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", label);
  for (const [v, text] of options) {
    const b = button(text, null, () => {
      for (const o of box.children) o.setAttribute("aria-pressed", String(o === b));
      fn(v);
    });
    b.setAttribute("aria-pressed", String(v === value));
    box.append(b);
  }
  return box;
}

// ---------------------------------------------------------------- messages and sheets

let toastTimer = 0;

export function toast(text, bad) {
  const t = $("toast");
  t.textContent = text;
  t.className = bad ? "toast bad" : "toast";
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { t.hidden = true; }, bad ? 7000 : 3500);
}

export function openSheet(title, ...body) {
  $("sheet-title").textContent = title;
  $("sheet-body").replaceChildren(...body.filter(Boolean));
  $("sheet-body").scrollTop = 0;
  if (!$("sheet").open) $("sheet").showModal();
}

export function closeSheet() {
  if ($("sheet").open) $("sheet").close();
}

// A question with one button; `typed`: the name one has to type for a step that cannot be taken back.
export function ask(title, text, action, fn, typed) {
  const input = typed ? textInput("", 60) : null;
  openSheet(title, el("p", null, text), input ? field("Zum Bestätigen „" + typed + "“ eintippen", input) : null,
    el("div", "row end", button("Abbrechen", "btn", closeSheet), button(action, "btn danger", () => {
      if (input && !input.value) {
        input.focus();
        return;
      }
      closeSheet();
      fn(input ? input.value : null);
    })));
}

export function setupUi() {
  $("sheet-close").append(icon("close"));
  $("sheet-close").addEventListener("click", closeSheet);
  $("sheet").addEventListener("click", e => { if (e.target === $("sheet")) closeSheet(); });
}
