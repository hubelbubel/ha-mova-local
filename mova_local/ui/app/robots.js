// The robots of this add-on: add, change, remove, and moving here from another install.
import {$, ask, button, closeSheet, el, field, german, get, icon, iconButton, ok, openSheet, post, select, textInput, toast,
        wait} from "./ui.js";

const R = {data: null, move: null, error: null, busy: null};
let timer = 0;

export async function open() {
  draw();
  await load(true);
  clearTimeout(timer);
  timer = setTimeout(function again() {
    timer = setTimeout(again, 5000);
    if (!document.hidden && !R.busy && !$("sheet").open) load(false);
  }, 5000);
}

async function load(all) {
  const [a, b] = await Promise.all([get("api/setup/robots"), all || moving() ? get("api/setup/migrate") : null]);
  R.error = ok(a) ? null : german(a);
  if (ok(a)) R.data = a.data;
  if (b) R.move = ok(b) ? b.data : null;
  draw();
}

const moving = () => !!(R.move && R.move.step && R.move.step !== "done");

function draw() {
  const page = $("robots-view");
  if (R.busy) {
    page.replaceChildren(el("div", "card wait", el("span", "spin"), el("p", null, R.busy)));
    return;
  }
  if (!R.data) {
    page.replaceChildren(el("div", "card wait", R.error ? null : el("span", "spin"), el("p", null, R.error || "Lädt …")));
    return;
  }
  const d = R.data;
  page.replaceChildren(...[
    el("h1", null, "MOVA Hub"),
    d.restart ? el("div", "card note", el("p", null, "Gespeichert. Die Änderung gilt nach einem Neustart des Add-ons."),
      button("Jetzt neu starten", "btn gold", restart, "turn")) : null,
    moveCard(),
    el("h2", "part", "Roboter"),
    ...d.robots.map(card),
    ...d.unknown.map(u => el("div", "card found", el("div", "grow", el("h2", null, "Neuer Roboter gefunden"),
      el("p", "sub", "Unter " + u.ip + " meldet sich ein Roboter, der noch nicht eingerichtet ist.")),
    button("Hinzufügen", "btn gold", () => sheet(null, u.ip), "plus"))),
    button("Roboter hinzufügen", "btn wide", () => sheet(null, ""), "plus"),
    el("h2", "part", "Bedienung"),
    cockpitCard(),
    el("h2", "part", "Technik"),
    el("div", "card lines", link("setup", "robot", "Einrichtung des Add-ons", "Zertifikat, DNS, Prüfungen, Kamera-PIN (englisch)"),
      ...mapLinks()),
  ].filter(Boolean));
}

function link(href, ico, name, sub) {
  const a = el("a", "line", icon(ico), el("span", "grow", el("strong", null, name), el("small", null, sub)), icon("next"));
  a.href = href;
  return a;
}

// Driving the robots, the map and its editor are in the integration, which has its own entry in the sidebar.
function cockpitCard() {
  const a = el("a", "btn gold", icon("app"), el("span", null, "MOVA Cockpit öffnen"));
  a.href = "/mova-cockpit";
  a.target = "_top";  // out of the frame Home Assistant shows this page in
  return el("div", "card start", el("p", null, "MOVA Hub hält die Verbindung zu den Robotern. Steuerung, Karte, Räume, Zeitpläne und Verlauf " +
    "findest du in der Integration MOVA Cockpit."), a);
}

// The older map page has what the Cockpit does not: mapping again, floors, walls, shortcuts, more quiet periods.
function mapLinks() {
  const live = R.data.robots.filter(r => r.running);
  return live.map(r => link(r.main ? "map" : "map?robot=" + encodeURIComponent(r.robot), "list",
    "Seltene Kartenfunktionen" + (live.length > 1 ? ": " + r.name : ""), "Neu kartieren, Etagen, Wände, Kurzbefehle, weitere Ruhezeiten (englisch)"));
}

// The same robot may call itself mova.vacuum.r2427a or dreame.vacuum.r2427a: only the last part names the model.
const code = model => model.split(".").pop();
const known = model => R.data.models.find(m => code(m.model) === code(model));
const modelName = model => (known(model) || {}).name || model;

function card(r) {
  const state = !r.running ? "Wird nach dem Neustart verbunden" : r.online ? "Verbunden" : "Nicht verbunden";
  const facts = [["Modell", modelName(r.model)], ["IP-Adresse", r.ip || (r.seen_ip ? r.seen_ip + " (automatisch)" : "automatisch")],
    r.battery !== null && r.battery !== undefined ? ["Akku", r.battery + " %"] : null, r.firmware ? ["Firmware", r.firmware] : null].filter(Boolean);
  const wrong = r.seen_model && code(r.seen_model) !== code(r.model), away = r.ip && r.seen_ip && r.seen_ip !== r.ip;
  return el("article", "card", el("div", "head with", el("span", "badge", icon("robot")),
    el("div", null, el("h2", null, r.name), el("p", "sub", el("span", r.online ? "dot on" : "dot"), state)),
    iconButton(r.name + " bearbeiten", "edit", () => sheet(r))),
  el("dl", null, ...facts.map(([k, v]) => el("div", null, el("dt", null, k), el("dd", null, v)))),
  wrong ? el("div", "row", el("p", "hint warn grow", "Der Roboter meldet sich als " + modelName(r.seen_model) + "."),
    button("Übernehmen", "btn", () => save(rows().map(x => (x.id === r.id ? {...x, model: r.seen_model} : x))))) : null,
  away ? el("p", "hint warn", "Zuletzt verbunden mit " + r.seen_ip + ".") : null);
}

// The list as it is sent: only what the page may change. A robot that connected without a fixed address keeps the one
// it has now: with several robots each one needs its own.
const rows = () => R.data.robots.map(r => ({id: r.id, name: r.name, ip: r.ip, model: r.model}));

async function save(list) {
  if (list.length > 1) {
    list = list.map(x => {
      const seen = R.data.robots.find(r => r.id === x.id);
      return x.ip || !seen || !seen.seen_ip ? x : {...x, ip: seen.seen_ip};
    });
  }
  const res = await post("api/setup/robots", {robots: list});
  if (ok(res)) {
    R.data = res.data;
    closeSheet();
    draw();
  }
  return ok(res) ? null : german(res);
}

function sheet(r, ip) {
  const name = textInput(r ? r.name : "", 40), address = textInput(r ? r.ip : ip, 45), models = R.data.models;
  const start = r ? r.model : models[0].model, own = !known(start);
  const model = select([...models.map(m => [m.model, m.name]), ["other", "Anderes Modell"]], own ? "other" : known(start).model);
  const typed = textInput(own ? start : "", 40), codeField = field("Modellkennung", typed, "Zum Beispiel mova.vacuum.r9504a. Nach dem Verbinden zeigt diese Seite, als was sich der Roboter meldet.");
  const error = el("p", "hint bad"), single = r && r.main && R.data.robots.length === 1;
  codeField.hidden = !own;
  error.hidden = true;
  address.inputMode = "decimal";
  name.placeholder = "Zum Beispiel E40 Erdgeschoss";
  model.addEventListener("change", () => {
    codeField.hidden = model.value !== "other";
    if (!r && !name.value && model.value !== "other") name.value = model.selectedOptions[0].textContent;
  });
  const store = async () => {
    const next = {id: r ? r.id : null, name: name.value.trim(), ip: address.value.trim(), model: model.value === "other" ? typed.value.trim() : code(model.value) === code(start) ? start : model.value};
    const list = r ? rows().map(x => (x.id === r.id ? next : x)) : [...rows(), next];
    const why = await save(list);
    error.textContent = why || "";
    error.hidden = !why;
  };
  openSheet(r ? r.name : "Roboter hinzufügen", field("Name", name), field("Modell", model), codeField,
    field("IP-Adresse", address, single ? "Kann leer bleiben, solange es nur einen Roboter gibt." :
      "Am besten im Router fest vergeben, damit sie gleich bleibt."), error,
    el("div", "row end", r && !r.main ? button("Entfernen", "btn danger", () => ask("„" + r.name + "“ entfernen?",
      "Der Roboter wird nicht mehr verbunden. Seine Karten und Daten bleiben auf der Platte.", "Entfernen", async () => {
        const why = await save(rows().filter(x => x.id !== r.id));
        if (why) toast(why, true);
      }), "trash") : button("Abbrechen", "btn", closeSheet), button("Speichern", "btn gold", store, "check")));
}

async function restart() {
  const res = await post("api/setup/restart", {});
  if (!ok(res)) {
    toast(german(res), true);
    return;
  }
  R.busy = "Das Add-on startet neu. Das dauert etwa eine halbe Minute …";
  draw();
  await wait(5000);
  for (const end = Date.now() + 180000; Date.now() < end;) {
    if (ok(await get("api/setup/robots"))) {
      location.reload();
      return;
    }
    await wait(2000);
  }
  R.busy = null;
  R.error = "Das Add-on ist noch nicht wieder da. Bitte die Seite neu laden oder im Protokoll des Add-ons nachsehen.";
  R.data = null;
  draw();
}

// ---------------------------------------------------------------- moving here from the add-on this one was forked from

const STEPS = {backup: "Sichert das bisherige Add-on …", download: "Lädt die Sicherung …", unpack: "Packt die Daten aus …",
  settings: "Übernimmt die Einstellungen …"};

function moveCard() {
  const m = R.move;
  if (!m || !m.found) return null;
  const box = (...x) => el("div", "card note", el("h2", null, "Umzug vom bisherigen Add-on"), ...x);
  if (moving()) return box(el("div", "wait", el("span", "spin"), el("p", null, STEPS[m.step] || "Läuft …")));
  if (m.step === "done") return box(el("p", null, "Alles übernommen: Einstellungen, Roboter, Karten und Sicherungen. Jetzt fehlt nur noch der Neustart."),
    button("Jetzt neu starten", "btn gold", restart, "turn"));
  const failed = m.error ? el("p", "hint bad", "Der letzte Versuch hat nicht geklappt: " + german({status: 0, data: {error: m.error}})) : null;
  const mine = !m.fresh && !failed;  // this install has its own data already
  if (mine && m.found.state === "started") return null;
  if (m.found.state === "started") {
    return box(el("p", null, "Gefunden: " + m.found.name + " " + m.found.version + ". Es läuft noch. Bitte stoppe es in den Einstellungen von " +
      "Home Assistant unter „Add-ons“ und schalte dort „Beim Booten starten“ und „Watchdog“ aus. Beide brauchen dieselben Anschlüsse."), failed,
    button("Erneut prüfen", "btn", () => load(true), "turn"));
  }
  const go = overwrite => async () => {
    const res = await post("api/setup/migrate", {overwrite});
    if (!ok(res)) toast(german(res), true);
    load(true);
  };
  const again = () => ask("Noch einmal übernehmen?",
    "Einstellungen, Roboterliste und Daten von MOVA Hub werden durch die des bisherigen Add-ons ersetzt.", "Übernehmen", go(true));
  if (mine) return box(el("p", null, "Fehlt nach dem Umzug ein Roboter oder stimmt ein Name nicht? Dann hol die Daten noch einmal. " +
    "Das bisherige Add-on wird nur gelesen."), button("Noch einmal übernehmen", "btn", again, "next"));
  return box(el("p", null, "Gefunden: " + m.found.name + " " + m.found.version + ". Mit einem Tipp kommen Einstellungen, Roboter, Karten und " +
    "Sicherungen hierher. Das bisherige Add-on wird nur gelesen und bleibt unverändert."), failed,
  m.fresh ? button("Alles übernehmen", "btn gold", go(false), "next") : button("Noch einmal übernehmen", "btn gold", again, "next"));
}
