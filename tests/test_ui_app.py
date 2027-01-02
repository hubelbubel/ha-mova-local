"""The app page (mova_local/ui/app/): static checks, every call is one of the add-on's own routes, the page load only reads,
and the refusals in German. Plus what the map editor of the MOVA Cockpit sends, checked against the real mapedit."""
import asyncio
import json
import re
import shutil
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import http_request

from mova_local import mapdata, mapedit, migrate, robots, web
from mova_local.frames import Frame
from mova_local.ui import app as page

UI = Path(page.__file__).parent / "app"
FILES = {f: (UI / f).read_text() for f in ("index.html", *page.FILES)}
HTML, JS = FILES["index.html"], "\n".join(FILES[f] for f in page.FILES if f.endswith(".js"))
OWN = {("GET", "/api/setup/robots"), ("POST", "/api/setup/robots"), ("GET", "/api/setup/migrate"),
       ("POST", "/api/setup/migrate"), ("POST", "/api/setup/restart")}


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
    ids = set(re.findall(r'\bid="([^"]+)"', HTML))
    assert set(re.findall(r'\$\("([^"]+)"\)', JS)) <= ids


def test_every_call_is_one_of_the_add_ons_own_routes():
    made = {({"g": "GET", "p": "POST"}[m[0]], "/" + p) for m, p in re.findall(r'(?<![\w.])(get|post)\(\s*"(api/[^"?]*)', JS)}
    assert made == OWN
    assert {p for _, p in made} == {"/" + p for p in re.findall(r'"(api/[^"?]*)', JS)}  # no path another way
    assert len(re.findall(r"\bfetch\(", JS)) == 2 and JS.count("await fetch(") == 1  # one is in the comment


def test_the_page_leaves_the_map_to_the_cockpit():
    assert "api/map" not in JS and "api/rooms" not in JS
    assert 'a.href = "/mova-cockpit"' in JS and 'a.target = "_top"' in JS  # Home Assistant's own address, out of the frame
    assert {'"setup"', '"map"', '"map?robot="'} <= set(re.findall(r'"(?:setup|map(?:\?robot=)?)"', JS))


def test_load_only_reads():
    assert "post" not in FILES["main.js"]
    for start in ("export async function open", "async function load"):
        assert "post(" not in FILES["robots.js"].split(start, 1)[1].split("\n}\n", 1)[0], start


def test_served_to_ingress_only_with_a_strict_policy():
    async def go():
        server = await web.serve("127.0.0.1", 0, lambda: {}, ctx=SimpleNamespace(providers=[page.AppPage()]))
        port = server.sockets[0].getsockname()[1]
        try:
            refused = await http_request(port, "GET", "/", tls=False)
            web.INGRESS_PEERS.add("127.0.0.1")
            return refused, [await http_request(port, "GET", p, tls=False) for p in ("/", "/app", "/app/ui.js", "/app/app.css")]
        finally:
            server.close()
    refused, got = asyncio.run(go())
    assert refused[0] == 403 and [r[0] for r in got] == [200] * 4
    assert got[0][2] == got[1][2] == HTML.encode() and got[2][1]["content-type"].startswith("text/javascript")
    assert "default-src 'self'" in got[0][1]["content-security-policy"]


def test_refusals_are_shown_in_german(tmp_path):
    node = shutil.which("node")
    if node is None:
        pytest.skip("node not installed: this test runs the page's own function")
    asked = ["stop the old add-on first", "the old add-on was not found", "E40: with several robots each one needs its IP address",
             "E40: this is not an IP address", "every robot needs its own IP address", "something new"]
    code = FILES["ui.js"].split("in German\n", 1)[1].replace("export function", "function")
    script = tmp_path / "run.js"
    script.write_text(f"{code}\nprocess.stdout.write(JSON.stringify({json.dumps(asked)}.map(e => german({{status: 409, data: {{error: e}}}}))));\n")
    done = subprocess.run([node, str(script)], capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, done.stderr
    out = json.loads(done.stdout)
    assert out[-1] == "something new" and not set(out[:-1]) & set(asked) and len(set(out)) == len(out)
    source = "".join(Path(m.__file__).read_text() for m in (migrate, robots))
    assert all(a.removeprefix("E40: ") in source for a in asked[:-1])


# ---------------------------------------------------------------- the map editor of the MOVA Cockpit

TAIL = {"ris": 2, "seg_inf": {"1": {"type": 4, "index": 0}, "2": {"type": 1, "index": 0}}, "delsr": [],
        "vw": {"line": [[0, 0, 1000, 0]], "rect": [[500, 900, 100, 200, 30], [0, 0, 800, 600]], "mop": [],
               "addcpt": [[0, 0, 900, 500, 3, 0, 6], [1000, 1000, 300, 200, 4, 1, 5]], "nocpt": [], "cliff": []},
        "vws": {"vwsl": [], "npthrsd": [], "ramp": [], "pthrsd": [[1, 2, 3, 4]]}, "curtain": {"line": []},
        "sneak_areas_end": [{"id": 0, "type": 1, "hide": 0, "roi": [0, 0, 400, 0, 400, 300, 0, 300]}],
        "funiture_info": [[0, 5, 1, 2300, 700, 0, 2000, 1000, 0, 0, 0, 0, 1, 1, 1], [1, 2, 1, 1500, 2000, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1]]}


LIMITS = (50, 20, 10, 20, 30, 20)  # zones, thresholds, curtains, low areas, furniture, carpets

# What the editor sends for a list of edits on the map above. ha-mova-vacuum-card, frontend/test/map-edit.test.ts, makes
# the same bodies from the same map ("wie MOVA Hub es annimmt"): change both together.
SENT = {
    "zones": {"map_id": 7, "no_go": [[600, 850, 200, 150, 30], [0, 0, 1200, 901]], "no_mop": [[400, 500, 1600, 1500]], "walls": []},
    "thresholds": {"map_id": 7, "passable": [[-450, 0, 450, 0]]},
    "curtains": {"map_id": 7, "lines": [[-600, 0, 600, 0]]},
    "low_lying": {"map_id": 7, "areas": [[10, 20, 410, 20, 410, 320, 10, 320]]},
    "carpets": {"map_id": 7, "add": [{"shape": "rect", "coords": [50, 0, 950, 500], "type": 6}], "remove": [3, 4]},
    "furniture": {"map_id": 7, "add": [{"type": 22, "x": 500, "y": 500, "angle": 0}],
                  "move": [{"id": 0, "x": 2000, "y": 1000, "angle": 270}], "remove": [1], "read": TAIL["funiture_info"]},
}


def test_mapedit_takes_what_the_cockpit_sends():
    model = mapdata.from_frame(Frame(7, 1, ord("I"), 0, 0, 0, 0, 0, 0, 50, 3, 1, -100, -100, b"\x01\x02\x02", json.dumps(TAIL).encode()))
    sent = SENT
    vw, _ = mapedit.set_zones(model, {"line": sent["zones"]["walls"], "rect": sent["zones"]["no_go"], "mop": sent["zones"]["no_mop"]})
    # the parts the editor does not show stay as read
    assert vw["vw"]["rect"] == [[600, 850, 200, 150, 30], [0, 0, 1200, 901, 0]] and vw["vw"]["addcpt"] == TAIL["vw"]["addcpt"]
    assert mapedit.set_thresholds(model, {"vwsl": sent["thresholds"]["passable"]})[0]["vws"]["pthrsd"] == [[1, 2, 3, 4]]
    mapedit.set_curtains(model, sent["curtains"]["lines"])
    mapedit.set_low_lying(model, sent["low_lying"]["areas"])
    mapedit.set_carpets(model, sent["carpets"]["add"], sent["carpets"]["remove"])
    f = sent["furniture"]
    rows = mapedit.set_furniture(model, f["add"], f["move"], f["remove"], f["read"])[0]["mapfurniture_v2"]
    assert rows[0][3:10] == [700, 2300, 0, 2000, 1000, 0, 270]


def test_the_limits_the_cockpit_shows():
    """KINDS and ROOM_TYPES in the Cockpit's map-edit.ts: a change here needs one there."""
    assert (mapedit.MAX_ITEMS, mapedit.VWS["vwsl"][0], mapedit.CURTAINS[0], mapedit.LOW_LYING[0], mapedit.MAX_FURNITURE,
            mapedit.CARPETS) == LIMITS
    assert set(mapedit.ROOM_TYPES) == set(range(1, 16))
