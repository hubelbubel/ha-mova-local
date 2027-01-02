"""The pages with two made-up robots, to look at them without a robot: python3 tools/demo.py [port], then open
http://127.0.0.1:<port>/ (robots), /map or /setup. The map edits go through the real guard, mapedit and mapdata; a stand-in robot applies them to
its saved map and "uploads" it again a second later. Every map, name and number here is invented. --fresh starts as
a new install next to an older one (the move)."""
import asyncio
import base64
import json
import math
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from mova_local import frames, mapedit, robots, rooms, web  # noqa: E402
from mova_local.guard import INTERNAL, Guard  # noqa: E402
from mova_local.mapvault import Vault  # noqa: E402
from mova_local.store import Store  # noqa: E402
from mova_local.ui import app as app_page  # noqa: E402
from mova_local.ui import map as map_page  # noqa: E402
from mova_local.ui import setup as setup_page  # noqa: E402

GRID, WIDTH, HEIGHT = 50, 240, 180
WALL, FLOOR = 31 | 1 << 5, 31  # layout C: bits 0-4 room, 5-6 wall


def b64(s):
    return base64.b64encode(s.encode()).decode()


def cells(plan):
    """plan: {room id: [(x0, y0, x1, y1), ...]} in cells; borders become walls, one slanted corner and some noise."""
    px = bytearray(WIDTH * HEIGHT)
    for rid, boxes in plan.items():
        for x0, y0, x1, y1 in boxes:
            for y in range(y0, y1):
                for x in range(x0, x1):
                    if x + y < 40 or (rid == 1 and x + y > 340):
                        continue
                    edge = x in (x0, x1 - 1) or y in (y0, y1 - 1)
                    px[y * WIDTH + x] = rid | (1 << 5 if edge else 0)
    return bytes(px)


GROUND = {1: [(120, 70, 210, 150)], 2: [(60, 100, 120, 150)], 3: [(120, 20, 170, 70)], 4: [(60, 55, 120, 100)], 5: [(20, 15, 120, 55), (20, 55, 60, 90)]}
UPPER = {1: [(30, 90, 110, 160)], 2: [(110, 90, 190, 160)], 3: [(30, 50, 190, 90)], 4: [(30, 15, 90, 50)], 5: [(90, 15, 190, 50)]}


def tail(names, extra):
    seg = {str(i): {"type": t, "index": 0, **({"name": b64(n)} if n else {}), "material": 1 if t in (1, 5) else 2, "direction": 0}
           for i, (n, t) in names.items()}
    return {"ris": 2, "seg_inf": seg, "delsr": [], "curtain": {"line": []}, "vws": {"vwsl": [], "npthrsd": [], "ramp": []},
            "vw": {"line": [], "rect": [], "mop": [], "addcpt": [], "nocpt": []}, "sneak_areas_end": [], "funiture_info": [],
            "cleanOrder": [3, 2, 1, 4, 5], "cleanset": {str(i): [1, 16, 1, 0, 2, 33, 0] for i in names}, **extra}


E40 = tail({1: ("", 1), 2: ("", 4), 3: ("", 5), 4: ("", 8), 5: ("Werkstatt", 0)}, {
    "vw": {"line": [[1000, 2500, 1000, 3400]], "rect": [[4800, 3600, 6000, 5000, 0], [-2700, -1700, -1700, -900, 0]],
           "mop": [[1500, 0, 3300, 1500, 0]], "addcpt": [[2200, 2600, 4400, 4200, 1, 0, 6]], "nocpt": []},
    "vws": {"vwsl": [[0, 1700, 0, 2500]], "npthrsd": [], "ramp": []}, "curtain": {"line": [[4000, 6000, 5600, 6000]]},
    "funiture_info": [[0, 5, 1, 2300, 700, 0, 3400, 4900, 0, 0, 0, 0, 1, 1, 1], [1, 6, 3, 1200, 800, 0, 1500, -600, 0, 0, 0, 0, 1, 1, 1]]})
E30 = tail({1: ("", 2), 2: ("Kinderzimmer", 0), 3: ("", 8), 4: ("", 6), 5: ("", 12)}, {
    "vw": {"line": [], "rect": [[-3500, 4000, -2300, 5200, 0]], "mop": [], "addcpt": [], "nocpt": []}})


def frame(map_id, plan, t):
    return frames.Frame(map_id, 1, ord("I"), 900, 800, 40, -2900, -1900, 0, GRID, WIDTH, HEIGHT, -5000, -3000, cells(plan),
                        json.dumps(t).encode())


def zigzag(boxes):
    out = []
    for x0, y0, x1, y1 in boxes:
        X = lambda c: -5000 + c * GRID  # noqa: E731
        Y = lambda c: -3000 + c * GRID  # noqa: E731
        points, left = [], True
        for y in range(y0 + 5, y1 - 4, 5):
            row = [[X(x0 + 5), Y(y)], [X(x1 - 5), Y(y)]]
            points += row if left else row[::-1]
            left = not left
        out.append({"type": "sweep_and_mop" if len(out) % 2 else "sweep", "points": points})
    return out


class Robot:
    """One made-up robot: its saved map file, the calls of the providers, and the re-upload after an edit."""

    def __init__(self, root, name, plan, t, map_id):
        self.name, self.plan, self.t, self.map_id = name, plan, t, map_id
        self.store = Store(root)
        root.mkdir(parents=True, exist_ok=True)
        self.file = root / "nine"
        self.guard = Guard(self.store, advertise_host="192.0.2.10", upload_port=19980)
        self.vault = Vault(self.store)
        self.maps = [{"id": map_id, "name": name.split()[-1], "angle": 0}]
        self.upload()
        live = json.loads(json.dumps(t))
        self.live = frame(map_id, plan, {**live, "curid": map_id})
        self.cache = {(3, 1): (87, 0), (3, 2): (0, 0), (4, 1): (1, 0), (4, 26): (1, 0)}
        self.edit = mapedit.MapEdit(self.guard, self.store, self.vault, lambda: self.file, lambda: self.live, "192.0.2.10", 19980,
                                    destructive_enabled=True)
        self.providers = [map_page.MapPage(lambda: self.file, lambda: self.live, lambda: True), self.edit,
                          rooms.Rooms(self.store, lambda: map_id, robot={"name": name, "entity_prefix": robots.config._slug(name)}), Paths(self)]
        from mova_local import mapdata
        self.map = mapdata.from_frame(self.live)
        self.map["map_id"] = map_id

    def upload(self):
        self.file.write_text(json.dumps({"curr_id": self.map_id, "mapstr": [
            {"map": frames.encode(frame(m["id"], self.plan, self.t)), "name": m["name"], "angle": m["angle"]} for m in self.maps]}))

    def value(self, siid, piid):
        return self.cache.get((siid, piid), (None,))[0]

    async def call(self, method, params, key=None, period=1.0):
        safe = self.guard.check(method, params, INTERNAL)
        if method == "action" and (safe["siid"], safe["aiid"]) == (6, 2):
            self.apply(json.loads(safe["in"][0]["value"]))
            asyncio.get_running_loop().call_later(1.2, self.upload)
        return {"code": 0} if method == "action" else [{**i, "code": 0} for i in safe]

    def apply(self, p):
        t = self.t
        if "vw" in p:
            t["vw"] = {**p["vw"]}
        if "vws" in p:
            t["vws"] = p["vws"]
        if "curtain" in p:
            t["curtain"] = p["curtain"]
        if "cpt" in p:
            free = iter(range(100, 200))
            t["vw"]["addcpt"] = [[*c[:4], next(free) if c[4] == -1 else c[4], *c[5:7]] for c in p["cpt"]["addcpt"]]
        if "asa" in p:
            t["sneak_areas_end"] = [{"id": n, "type": 1, "hide": 0, "roi": a} for n, a in enumerate(p["asa"])]
        if "mapfurniture_v2" in p:
            t["funiture_info"] = [r[:15] for r in p["mapfurniture_v2"] if r[13] != 3]
        for rid, v in p.get("nsr", {}).items():
            t["seg_inf"][rid] = {**{k: x for k, x in t["seg_inf"][rid].items() if k not in ("name", "type", "index")}, **v}
        if "delsr" in p:
            t["delsr"] = p["delsr"]
        for mid, v in p.get("nrism", {}).items():
            self.maps[0]["name"] = v["name"]
        for mid, v in p.get("smra", {}).items():
            self.maps[0]["angle"] = v["ra"]


class Paths:
    """Stand-in for the gallery's index and paths."""
    def __init__(self, robot):
        self.robot = robot
        self.routes = {("GET", "/api/map/path"): (self.path, "ha"), ("GET", "/api/gallery"): (self.index, "ha"),
                       ("POST", "/api/map/request"): (self.request, "ha")}

    async def path(self, ctx, req, body):
        boxes = [b for bs in self.robot.plan.values() for b in bs]
        segments = zigzag(boxes[:2] if "history" not in (req.query or "") else boxes)
        meters = sum(math.dist(a, b) for s in segments for a, b in zip(s["points"], s["points"][1:])) / 1000
        return 200, {"available": True, "reason": None, "source": "live", "map_id": self.robot.map_id, "time": None, "length": round(meters, 1),
                     "segments": segments}, {}

    async def index(self, ctx, req, body):
        now = int(time.time())
        return 200, {"history_maps": [{"n": n, "time": now - 86400 * n - 5000, "available": True, "reason": None, "path": True} for n in range(4)]}, {}

    async def request(self, ctx, req, body):
        return 200, {"ok": True}, {}


class Move:
    """Stand-in for migrate.Migrate: an older add-on is found and moves in a few seconds."""
    def __init__(self, found):
        self.step, self.found = None, found
        self.routes = {("GET", "/api/setup/migrate"): (self.get, "ingress"), ("POST", "/api/setup/migrate"): (self.post, "ingress")}

    async def get(self, ctx, req, body):
        found = {"name": "MOVA Local", "version": "0.3.20", "state": "stopped"} if self.found else None
        return 200, {"ok": True, "found": found, "fresh": self.found, "step": self.step, "error": None}, {}

    async def post(self, ctx, req, body):
        async def run():
            for self.step in ("backup", "download", "unpack", "settings", "done"):
                await asyncio.sleep(2)
        self.task = asyncio.get_running_loop().create_task(run())
        self.step = "backup"
        return 200, {"ok": True}, {}


async def main(port, fresh):
    root = Path(tempfile.mkdtemp(prefix="mova-demo-"))
    both = [Robot(root, "E40 Erdgeschoss", GROUND, E40, 7), Robot(root / "robots" / "e30", "E30 Obergeschoss", UPPER, E30, 9)]
    models = ("mova.vacuum.r9504a", "mova.vacuum.r2427a")
    ips = ("192.0.2.21", "192.0.2.22")
    parts = [SimpleNamespace(
        cfg=SimpleNamespace(device_name=r.name, device_model=m), store=r.store,
        broker=SimpleNamespace(robot_online=not fresh, peer=ip, refused={"192.0.2.30": time.monotonic()} if n == 0 else {}),
        robot=SimpleNamespace(reported_model=m, firmware="4.3.9_1803", cache=r.cache)) for n, (r, m, ip) in enumerate(zip(both, models, ips))]
    listed = [{"id": i, "name": r.name, "ip": ip, "model": m} for i, r, ip, m in zip(("main", "e30"), both, ips, models)]
    if fresh:
        for r in both:
            r.file.unlink()
    first = SimpleNamespace(providers=[*both[0].providers, robots.Robots(both[0].store, lambda: listed, lambda: list(zip(("main", "e30"), parts))),
                                       Move(fresh), app_page.AppPage(), setup_page.SetupPage()])
    for name in ("cache", "map", "value", "call"):
        setattr(first, name, getattr(both[0], name))
    web.INGRESS_PEERS.add("127.0.0.1")
    slugs = [robots.config._slug(r.name) for r in both]
    server = await web.serve("127.0.0.1", port, lambda: {}, ctx=first, robot=slugs[0], more={slugs[1]: SimpleNamespace(
        ctx=both[1], state=lambda: {}, extras=None, saved_map_file=lambda: both[1].file)})
    print(f"http://127.0.0.1:{port}/", flush=True)
    async with server:
        await server.serve_forever()


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a.isdigit()]
    asyncio.run(main(int(args[0]) if args else 8199, "--fresh" in sys.argv))
