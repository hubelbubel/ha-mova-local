// The tabs, and which robot is shown.
import {$, S, button, el, getOwn, icon, ok, setupUi} from "./ui.js";
import * as editor from "./editor.js";
import * as robots from "./robots.js";
import * as frame from "./frame.js";

const TABS = {view: ["Karte", "map"], edit: ["Bearbeiten", "edit"], rooms: ["Räume", "rooms"], robots: ["Roboter", "robot"]};
let tab = "view";

function show(name) {
  tab = name;
  for (const t of Object.keys(TABS)) $("tab-" + t).setAttribute("aria-current", t === name ? "page" : "false");
  $("map-view").hidden = name === "robots";
  $("robots-view").hidden = name !== "robots";
  $("robot-pick").hidden = name === "robots";
  $("btn-menu").hidden = name === "robots";
  document.body.dataset.tab = name;
  if (name === "robots") robots.open();
  else editor.open(name);
}

function pick() {
  const box = $("robot-pick");
  if (S.robots.length < 2) {
    box.replaceChildren(el("h1", null, S.robots.length ? S.robots[0].name : "MOVA Hub"));
    return;
  }
  box.replaceChildren(...S.robots.map((r, n) => {
    const chosen = r.robot === S.robot || (n === 0 && S.robot === null);
    const b = button(r.name, "chip", () => editor.leave(() => {
      S.robot = n ? r.robot : null;
      try {
        sessionStorage.setItem("robot", S.robot || "");
      } catch (e) { /* no storage in this frame: only the choice is not kept */ }
      pick();
      editor.reset();
    }));
    b.prepend(el("span", r.online ? "dot on" : "dot"));
    b.setAttribute("aria-pressed", String(chosen));
    b.title = r.online ? "Verbunden" : "Nicht verbunden";
    return b;
  }));
}

async function load() {
  setupUi();
  for (const [t, [name, ico]] of Object.entries(TABS)) {
    $("tab-" + t).append(icon(ico), el("span", null, name));
    $("tab-" + t).addEventListener("click", () => show(t));
  }
  $("btn-menu").append(icon("menu"));
  editor.setup();
  const res = await getOwn("api/robots");
  S.robots = ok(res) && Array.isArray(res.data.robots) ? res.data.robots : [];
  let kept = "";
  try {
    kept = sessionStorage.getItem("robot") || "";
  } catch (e) { /* see above */ }
  S.robot = S.robots.slice(1).some(r => r.robot === kept) ? kept : null;
  pick();
  // a new install has nothing to show on the map: start with the robots (and the move from the old add-on)
  const fresh = !S.robots.some(r => r.online) && !(await editor.hasMap());
  show(fresh ? "robots" : tab);
}

frame.setup();
document.addEventListener("DOMContentLoaded", load);
