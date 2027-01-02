// Talking to the add-on, and the small parts the page uses. Texts from the robot reach the page as text, never markup.

export const $ = id => document.getElementById(id);
export const wait = ms => new Promise(r => setTimeout(r, ms));

// The one fetch(). Every route of this page belongs to the add-on, not to one robot.
async function request(method, path, body) {
  const init = {method, cache: "no-store", headers: {}};
  if (body !== undefined) {
    init.headers = {"Content-Type": "application/json"};
    init.body = JSON.stringify(body);
  }
  try {
    const r = await fetch(path, init);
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
export const ok = res => res.status === 200 && !!res.data && res.data.ok !== false;

// ---------------------------------------------------------------- elements

export function el(tag, cls, ...children) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  e.append(...children.filter(c => c !== null && c !== undefined && c !== false));
  return e;
}

// The name space comes from the empty <svg> in index.html: the page names no address.
const NS = document.documentElement.querySelector("svg").namespaceURI;

export function svg(tag, attrs, ...children) {
  const e = document.createElementNS(NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) e.setAttribute(k, v);
  e.append(...children);
  return e;
}

const ICONS = {  // 24 x 24, drawn as lines
  edit: "M4 20h4L19 9l-4-4L4 16zM13.5 6.5l4 4",
  robot: "M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM12 7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5zM7 16.5c3 1.6 7 1.6 10 0",
  plus: "M12 5v14M5 12h14",
  close: "M6 6l12 12M18 6 6 18",
  trash: "M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5",
  turn: "M20 11a8 8 0 1 0-2.3 5.7M20 5v6h-6",
  check: "M5 12.5l4.5 4.5L19 7.5",
  next: "M9 6l6 6-6 6",
  list: "M9 6h11M9 12h11M9 18h11M4 6h.01M4 12h.01M4 18h.01",
  app: "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z",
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

// A question with one button.
export function ask(title, text, action, fn) {
  openSheet(title, el("p", null, text), el("div", "row end", button("Abbrechen", "btn", closeSheet), button(action, "btn danger", () => {
    closeSheet();
    fn();
  })));
}

export function setupUi() {
  $("sheet-close").append(icon("close"));
  $("sheet-close").addEventListener("click", closeSheet);
  $("sheet").addEventListener("click", e => { if (e.target === $("sheet")) closeSheet(); });
}

// ---------------------------------------------------------------- refusals of the add-on, in German

const REFUSALS = [
  [/does not hold the old settings/, "In der Sicherung fehlen die Einstellungen des bisherigen Add-ons. Es wurde nichts geändert."],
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
