"""The app page (mova_local/ui/app/): static checks, every call maps to a route with its method and robot scope, the page
load only reads, and the pure functions of core.js run in node: what an edit sends is checked against the real mapedit."""
import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import http_request

from mova_local import frames, gallery, mapdata, mapedit, migrate, robots, rooms, web
from mova_local.frames import Frame
from mova_local.mapvault import Vault
from mova_local.store import Store
from mova_local.ui import app as page
from mova_local.ui import map as map_page

UI = Path(page.__file__).parent / "app"
FILES = {f: (UI / f).read_text() for f in ("index.html", *page.FILES)}
HTML, JS = FILES["index.html"], "\n".join(FILES[f] for f in page.FILES if f.endswith(".js"))
OWN = {("GET", "/api/robots"), ("GET", "/api/setup/robots"), ("POST", "/api/setup/robots"), ("GET", "/api/setup/migrate"),
       ("POST", "/api/setup/migrate"), ("POST", "/api/setup/restart")}


def robot_routes(tmp_path):
    store = Store(tmp_path)
    out = {("POST", "/api/map/request")}
    for prov in (mapedit.MapEdit(None, store, Vault(store), lambda: None, lambda: None, "192.0.2.1", 1), rooms.Rooms(store),
                 gallery.Gallery(store, lambda: None), map_page.MapPage(lambda: None, lambda: None)):
        out |= set(prov.routes)
    return out


# ---------------------------------------------------------------- static checks

def test_the_folder_holds_exactly_the_served_files():
    assert {p.name for p in UI.iterdir() if p.is_file()} == set(FILES)


@pytest.mark.parametrize("name", FILES)
def test_no_external_url_secret_or_address(name):
    text = FILES[name]
    assert not re.search(r"https?:|wss?:|ftp:", text, re.I) and not re.search(r"""["'(=]\s*//[^/\s]""", text)
    assert "@import" not in text and "url(" not in text and "-----BEGIN" not in text
    assert not re.search(r"\b\d{1,3}(?:\.\d{1,3}){3}\b", text)


def test_no_inline_script_style_or_markup_from_text():
    assert not re.search(r"<script(?![^>]*\bsrc=)", HTML) and not re.search(r"<style\b|\sstyle\s*=|\son[a-z]+\s*=", HTML, re.I)
    for bad in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function", ".style."):
        assert bad not in JS, bad
    assert "<form" not in HTML and all('type="button"' in b for b in re.findall(r"<button\b[^>]*>", HTML))
    refs = re.findall(r'\b(?:src|href)\s*=\s*"([^"]*)"', HTML)
    assert refs == ["app/app.css", "app/main.js"]  # relative: ingress prefixes the path


def test_the_page_takes_the_full_height_in_home_assistant_and_the_older_pages_give_it_back():
    assert '"home-assistant/subscribe-properties", handleSafeArea: true' in FILES["frame.js"]
    for name in ("setup.js", "map.js"):
        assert "home-assistant/unsubscribe-properties" in (UI.parent / name).read_text()


def test_every_id_the_scripts_name_exists():
    ids = set(re.findall(r'\bid="([^"]+)"', HTML)) | {"sel-size"}  # made by the editor
    assert set(re.findall(r'\$\("([^"]+)"\)', JS)) <= ids


def test_every_call_is_a_known_route_with_its_method(tmp_path):
    known = robot_routes(tmp_path)
    made = {({"g": "GET", "p": "POST"}[m[0]], "/" + p) for m, own, p in
            re.findall(r'(?<![\w.])(get|post)(Own)?\(\s*"(api/[^"?]*)', JS) if not own}
    made |= {("POST", "/" + p) for p in re.findall(r'(?:edit|rebuild|roomPost)\("(api/[^"?]*)"', JS)}
    made |= {("POST", "/" + p) for p in re.findall(r'(?:path|zones|thresholds|curtains|low_lying|carpets|furniture): "(api/[^"?]*)"', JS)}
    assert made <= known, made - known
    own = {({"g": "GET", "p": "POST"}[m[0]], "/" + p) for m, p in re.findall(r'(?<![\w.])(get|post)Own\(\s*"(api/[^"?]*)', JS)}
    assert own == OWN  # the routes only the first robot's listener has go out without robot=
    assert {p for _, p in made | own} == {"/" + p for p in re.findall(r'"(api/[^"?]*)', JS)}  # no path another way
    assert len(re.findall(r"\bfetch\(", FILES["ui.js"])) == 2 and JS.count("await fetch(") == 1  # one is in the comment


def test_steps_that_rebuild_the_map_send_the_typed_name():
    x = re.findall(r'(\w+)\("api/mapedit/x/', JS)
    assert x and set(x) == {"rebuild"}
    assert re.search(r"confirm: typed", FILES["editor.js"]) and "fn(input ? input.value : null)" in FILES["ui.js"]
    assert not re.search(r"input\.value\s*=[^=]", FILES["ui.js"])  # never filled in for the user


def test_load_only_reads():
    main = FILES["main.js"]
    assert "post" not in main
    for start in ("export async function refresh", "export async function hasMap", "async function loadMap"):
        body = FILES["editor.js"].split(start, 1)[1].split("\n}\n", 1)[0]
        assert "post(" not in body and "send(" not in body, start


def test_served_to_ingress_only_with_a_strict_policy():
    async def go():
        server = await web.serve("127.0.0.1", 0, lambda: {}, ctx=SimpleNamespace(providers=[page.AppPage()]))
        port = server.sockets[0].getsockname()[1]
        try:
            refused = await http_request(port, "GET", "/", tls=False)
            web.INGRESS_PEERS.add("127.0.0.1")
            return refused, [await http_request(port, "GET", p, tls=False) for p in ("/", "/app", "/app/core.js", "/app/app.css")]
        finally:
            server.close()
    refused, got = asyncio.run(go())
    assert refused[0] == 403 and [r[0] for r in got] == [200] * 4
    assert got[0][2] == got[1][2] == HTML.encode() and got[2][1]["content-type"].startswith("text/javascript")
    assert "default-src 'self'" in got[0][1]["content-security-policy"]


# ---------------------------------------------------------------- core.js in node

def run_js(tmp_path, code, data=None):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed: this test runs the page's own functions")
    core = tmp_path / "core.mjs"
    core.write_text(FILES["core.js"])
    (tmp_path / "data.json").write_text(json.dumps(data))
    script = tmp_path / "run.mjs"
    script.write_text(f"import fs from 'node:fs';\nimport * as C from {json.dumps(core.as_uri())};\n"
                      f"const data = JSON.parse(fs.readFileSync({json.dumps(str(tmp_path / 'data.json'))}, 'utf8'));\n"
                      f"const out = (() => {{ {code} }})();\nprocess.stdout.write(JSON.stringify(out));\n")
    done = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_outlines_and_rooms(tmp_path):
    out = run_js(tmp_path, """
      const m = {left: 0, top: 0, grid: 50, width: 6, height: 5};
      const g = C.unpack([0, 7, 1, 2, 2, 2, 0, 2, 1, 2, 2, 2, 0, 13], 30);
      const ring = C.unpack([1, 5, 1, 1, 0, 3, 1, 2, 0, 3, 1, 2, 0, 3, 1, 6], 25);
      const stairs = []; for (let i = 0; i < 20; i++) stairs.push([i, i], [i + 1, i]);
      return [C.outlines(g, 6, 5, v => v === 1).map(l => C.simplifyLoop(l, 0.95)),
              C.outlines(ring, 5, 5, v => v === 1).length, C.simplify(stairs, 0.95).length,
              C.roomAt(m, g, [60, 60]), C.roomAt(m, g, [160, 60]), C.roomAt(m, g, [10, 10]), C.roomAt(m, g, [-10, 10])];""")
    loops, ring, stairs, a, b, none, outside = out
    assert len(loops) == 1 and sorted(loops[0]) == [[1, 1], [1, 3], [3, 1], [3, 3]]
    assert ring == 2  # outside and the hole
    assert stairs <= 3  # a slanted wall is one line, not forty steps
    assert (a, b, none, outside) == (1, 2, None, None)


def test_view_round_trip_and_fit(tmp_path):
    out = run_js(tmp_path, """
      const r = [];
      for (const turn of [0, 90, 180, 270]) {
        const v = C.fit([-1000, -500, 3000, 1500], 390, 800, [20, 20, 300, 20], turn);
        const corners = [[-1000, -500], [3000, 1500], [-1000, 1500], [3000, -500]].map(p => C.toScreen(v, p));
        const back = C.toMap(v, C.toScreen(v, [1234, -56])), z = C.zoom(v, 2, [100, 100], 0, 1);
        const p = C.toMap(v, [100, 100]), q = C.toMap(z, [100, 100]);
        r.push([corners.every(([x, y]) => x > 19 && x < 371 && y > 19 && y < 501), Math.round(back[0]), Math.round(back[1]),
                Math.hypot(p[0] - q[0], p[1] - q[1]) < 1e-6]);
      }
      return r;""")
    assert out == [[True, 1234, -56, True]] * 4


TAIL = {"ris": 2, "seg_inf": {"1": {"type": 4, "index": 0}, "2": {"type": 1, "index": 0}}, "delsr": [],
        "vw": {"line": [[0, 0, 1000, 0]], "rect": [[500, 900, 100, 200, 30], [0, 0, 800, 600]], "mop": [],
               "addcpt": [[0, 0, 900, 500, 3, 0, 6], [1000, 1000, 300, 200, 4, 1, 5]], "nocpt": [], "cliff": []},
        "vws": {"vwsl": [], "npthrsd": [], "ramp": [], "pthrsd": [[1, 2, 3, 4]]}, "curtain": {"line": []},
        "sneak_areas_end": [{"id": 0, "type": 1, "hide": 0, "roi": [0, 0, 400, 0, 400, 300, 0, 300]}],
        "funiture_info": [[0, 5, 1, 2300, 700, 0, 2000, 1000, 0, 0, 0, 0, 1, 1, 1], [1, 2, 1, 1500, 2000, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1]]}


@pytest.fixture
def saved(tmp_path):
    f = tmp_path / "nine"
    frame = Frame(7, 1, ord("I"), 0, 0, 0, 0, 0, 0, 50, 3, 1, -100, -100, b"\x01\x02\x02", json.dumps(TAIL).encode())
    f.write_text(json.dumps({"curr_id": 7, "mapstr": [{"map": frames.encode(frame), "name": "Ground", "angle": 0}]}))
    p = map_page.MapPage(lambda: f, lambda: None)
    status, body, _ = asyncio.run(p.routes[("GET", "/api/map")][0](SimpleNamespace(cache={}), SimpleNamespace(query=""), None))
    assert status == 200 and body["map"]
    return body, mapdata.from_frame(frame)


def test_an_untouched_map_sends_nothing(tmp_path, saved):
    out = run_js(tmp_path, "const i = C.itemsOf(data); return [C.requests(data, i), C.changes(data, i), i.length];", saved[0])
    assert out == [[], 0, 8]


def test_edits_send_what_mapedit_takes(tmp_path, saved):
    body, model = saved
    out = run_js(tmp_path, """
      let i = C.itemsOf(data);
      const of = (k, n) => i.filter(x => x.kind === k)[n || 0], put = x => { i = i.map(y => y.uid === x.uid ? x : y); };
      put(C.moved(of("no_go", 0), 100, -50));             // turned by 30 degrees: keeps its form and angle
      put(C.resized(of("no_go", 1), 2, [1200.4, 900.6]));
      i = i.filter(x => x.kind !== "walls");
      i.push(C.newItem("no_mop", "a", [1003, 998]), C.newItem("passable", "b", [0, 0]), C.newItem("curtains", "c", [0, 0]));
      put(C.moved(of("low_lying"), 10, 20));
      put(C.moved(of("carpet", 0), 50, 0));
      i = i.filter(x => x.uid !== "carpet1");
      put(C.turned(of("furniture", 0)));
      i = i.filter(x => x.uid !== "furniture1");
      i.push(C.newItem("furniture", "d", [500, 500], 22));
      return [C.requests(data, i), C.changes(data, i)];""", body)
    sent, n = {r["route"]: r["body"] for r in out[0]}, out[1]
    assert n == 12
    assert sent["zones"] == {"map_id": 7, "no_go": [[600, 850, 200, 150, 30], [0, 0, 1200, 901]],
                             "no_mop": [[400, 500, 1600, 1500]], "walls": []}
    assert sent["thresholds"] == {"map_id": 7, "passable": [[-450, 0, 450, 0]]}
    assert sent["curtains"] == {"map_id": 7, "lines": [[-600, 0, 600, 0]]}
    assert sent["low_lying"] == {"map_id": 7, "areas": [[10, 20, 410, 20, 410, 320, 10, 320]]}
    assert sent["carpets"] == {"map_id": 7, "add": [{"shape": "rect", "coords": [50, 0, 950, 500], "type": 6}], "remove": [3, 4]}
    assert sent["furniture"] == {"map_id": 7, "add": [{"type": 22, "x": 500, "y": 500, "angle": 0}],
                                 "move": [{"id": 0, "x": 2000, "y": 1000, "angle": 270}], "remove": [1],
                                 "read": TAIL["funiture_info"]}
    # the real edit builders take each body, and the parts not on the page stay as read
    vw, _ = mapedit.set_zones(model, {"line": sent["zones"]["walls"], "rect": sent["zones"]["no_go"], "mop": sent["zones"]["no_mop"]})
    assert vw["vw"]["rect"] == [[600, 850, 200, 150, 30], [0, 0, 1200, 901, 0]] and vw["vw"]["addcpt"] == TAIL["vw"]["addcpt"]
    assert mapedit.set_thresholds(model, {"vwsl": sent["thresholds"]["passable"]})[0]["vws"]["pthrsd"] == [[1, 2, 3, 4]]
    mapedit.set_curtains(model, sent["curtains"]["lines"])
    mapedit.set_low_lying(model, sent["low_lying"]["areas"])
    mapedit.set_carpets(model, sent["carpets"]["add"], sent["carpets"]["remove"])
    f = sent["furniture"]
    rows = mapedit.set_furniture(model, f["add"], f["move"], f["remove"], f["read"])[0]["mapfurniture_v2"]
    assert rows[0][3:10] == [700, 2300, 0, 2000, 1000, 0, 270]


def test_hit_prefers_the_small_item_and_lines(tmp_path, saved):
    out = run_js(tmp_path, """
      const big = C.newItem("no_go", "big", [0, 0]), small = C.newItem("furniture", "small", [0, 0], 22), line = C.newItem("walls", "line", [0, 400]);
      const all = [big, small, line], at = p => (C.hit(all, p, 40) || {}).uid;
      return [at([0, 0]), at([300, 200]), at([100, 430]), at([2000, 0]), C.sizeText(big), C.sizeText(line),
              C.resized(big, 0, [499, 499]).box, C.resized(line, 1, [30, 1400]).box];""", saved[0])
    assert out == ["small", "big", "line", None, "1,00 × 1,00 m", "1,20 m lang", [400, 400, 500, 500], [-600, 400, 30, 1400]]


def test_catalogue_and_limits_match_the_add_on(tmp_path):
    out = run_js(tmp_path, "return [C.FURNITURE, C.ROOM_TYPES, C.KINDS];")
    assert {int(k): (v[1], v[2]) for k, v in out[0].items()} == {k: v[1:] for k, v in mapdata.FURNITURE.items()}
    assert {int(k) for k in out[1]} == set(mapedit.ROOM_TYPES)
    k = out[2]
    assert all(k[n]["max"] == mapedit.MAX_ITEMS for n in ("no_go", "no_mop", "walls"))
    assert (k["passable"]["max"], k["curtains"]["max"], k["low_lying"]["max"], k["furniture"]["max"], k["carpet"]["max"]) == (
        mapedit.VWS["vwsl"][0], mapedit.CURTAINS[0], mapedit.LOW_LYING[0], mapedit.MAX_FURNITURE, mapedit.CARPETS)


def test_refusals_are_shown_in_german(tmp_path):
    asked = ["robot offline", "not while a task is open", "waiting for the robot to upload the edited map; try again in a moment",
             mapedit.NOT_PROVEN, "stop the old add-on first", "something new"]
    out = run_js(tmp_path, "return data.map(e => C.german({status: 409, data: {error: e}}));", asked)
    assert out[-1] == "something new" and not set(out[:-1]) & set(asked)
    source = "".join(Path(m.__file__).read_text() for m in (mapedit, web, migrate, robots))
    assert all(a in source for a in asked[:-1] if a is not mapedit.NOT_PROVEN)
