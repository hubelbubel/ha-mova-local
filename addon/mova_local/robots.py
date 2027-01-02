"""The robots of this add-on as one list (docs/MULTI-ROBOT.md): the Robots page's routes and /data/robots.json.

    /data/robots.json   {"robots": [{"id", "name", "ip", "model", "device_id"?, "device_uid"?, "mac"?}, ...]}
The first entry is the main robot (id "main", data in /data); every other one has its data in /data/robots/<id>/. The
id stays when a robot is renamed, so it keeps its data. Without the file the options device_* and extra_robots count,
as before; with it they do not (the page is then the one place).

Routes:
    GET  /api/robots         (ha) {"robots": [{"robot": entity prefix, "name", "model", "main", "online"}]}: the running
                             robots; `robot` is the value of the robot= argument of every other route (web.py)
    GET  /api/setup/robots   (ingress) {"managed", "robots": [...], "unknown": [{"ip", "seconds"}], "models", "restart"}
                             robots: the saved list with, for running ones, robot (as in /api/robots),
                             online, seen_ip, seen_model, firmware, battery. unknown: robots that dialled in and that no entry fits. restart: the saved list
                             is not the running one.
    POST /api/setup/robots   (ingress) {"robots": [{"id": known id or null, "name", "ip", "model"}]}: replaces the list
                             and answers like GET. The main robot stays first. Nothing is deleted on disk.
No answer carries a DID, uid or MAC (R6).
"""
import dataclasses
import json
import logging
import re
import time

from . import config
from .config import ConfigError

log = logging.getLogger(__name__)

FILE = "robots.json"
MAIN = "main"
MAX_ROBOTS = 8  # [inferred]
NAME_MAX = 40
ID = re.compile(r"[a-z0-9_]{1,64}")
MODEL = re.compile(r"[a-z]{2,16}\.vacuum\.[a-z0-9]{2,16}")
HIDDEN = ("device_id", "device_uid", "mac")  # kept in the file, never shown
BATTERY = (3, 1)
# Models users named with their product name (README "Tested robots", issues). Any other one is typed in.
MODELS = (("mova.vacuum.r9504a", "MOVA E40 Ultra"), ("mova.vacuum.r2427a", "MOVA E30 Ultra"),
          ("mova.vacuum.r2582a", "MOVA V50 Ultra"), ("mova.vacuum.r2582c", "MOVA V50 Ultra Complete"))


class Refused(Exception):
    pass


def from_config(cfg):
    """The list the options (and setup.json) describe."""
    out = [{"id": MAIN, "name": cfg.device_name, "ip": cfg.device_ip, "model": cfg.device_model,
            **{k: getattr(cfg, k) for k in HIDDEN if getattr(cfg, k)}}]
    for item in config.extra_entries(cfg.extra_robots):
        out.append({"id": config._slug(item["device_name"]), "name": item["device_name"].strip(),
                    "ip": item["device_ip"], "model": item.get("device_model") or cfg.device_model,
                    **{k: item[k] for k in HIDDEN if item.get(k)}})
    return out


def read(store):
    """The saved list, or None when there is none or it cannot be used (logged)."""
    if not (store.root / FILE).exists():
        return None
    doc = store.read_json(FILE)
    items = doc.get("robots") if isinstance(doc, dict) else None
    try:
        return check(items)
    except Refused as e:
        log.error("%s ignored, using the options: %s", FILE, e)
        return None


def check(items):
    """items as a list that can run, or Refused(why)."""
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ROBOTS:
        raise Refused(f"give 1 to {MAX_ROBOTS} robots")
    out = []
    for n, r in enumerate(items):
        if not isinstance(r, dict) or any(not isinstance(v, str) for v in r.values()):
            raise Refused("each robot is an object of texts")
        name, ip, model = (r.get(k, "").strip() for k in ("name", "ip", "model"))
        if not 1 <= len(name) <= NAME_MAX or not name.isprintable() or not config._slug(name):
            raise Refused(f"robot {n + 1}: the name needs 1 to {NAME_MAX} characters, with a letter or digit")
        if not MODEL.fullmatch(model):
            raise Refused(f"{name}: the model must look like mova.vacuum.r9504a")
        if ip and not config._ip(ip):
            raise Refused(f"{name}: this is not an IP address")
        if len(items) > 1 and not ip:
            raise Refused(f"{name}: with several robots each one needs its IP address")
        if not ID.fullmatch(r.get("id", "")) or (r["id"] == MAIN) != (n == 0):
            raise Refused(f"{name}: bad id")
        out.append({**{k: r[k] for k in HIDDEN if r.get(k)}, "id": r["id"], "name": name, "ip": ip, "model": model})
    if len({r["id"] for r in out}) != len(out):
        raise Refused("an id is used twice")
    if len({config._slug(r["name"]) for r in out}) != len(out):
        raise Refused("every robot needs its own name (the entity ids come from it)")
    if len({config._ip(r["ip"]) for r in out if r["ip"]}) != len([r for r in out if r["ip"]]):
        raise Refused("every robot needs its own IP address")
    return out


def apply(cfg, store):
    """The Config to run with: the saved list in place of the device_* and extra_robots options."""
    robots = read(store)
    if robots is None:
        return cfg
    main, extra = robots[0], [{"device_name": r["name"], "device_ip": r["ip"], "device_model": r["model"],
                               **{k: r[k] for k in HIDDEN if r.get(k)}} for r in robots[1:]]
    new = dataclasses.replace(cfg, device_name=main["name"], device_ip=main["ip"], device_model=main["model"],
                              extra_robots=json.dumps(extra) if extra else "",
                              **{k: main.get(k, "") for k in HIDDEN})
    try:
        items = config.extra_entries(new.extra_robots)
        errors = config._extras_apart(dataclasses.asdict(new), items)
    except ConfigError as e:
        errors = [str(e)]
    if errors:
        log.error("%s ignored, using the options: %s", FILE, "; ".join(errors))
        return cfg
    return new


def folder(store, cfg):
    """The data folder name of the extra robot cfg describes (under /data/robots)."""
    slug = config._slug(cfg.device_name)
    return next((r["id"] for r in read(store) or () if config._slug(r["name"]) == slug), slug)


def save(store, robots):
    store.write_atomic(FILE, json.dumps({"robots": check(robots)}).encode())


def set_main_ip(store, ip):
    """The setup page's address of the first robot, when the list is managed here."""
    robots = read(store)
    if robots is not None and (ip or len(robots) == 1):
        save(store, [{**robots[0], "ip": ip}, *robots[1:]])


def merge(old, body):
    """The new list from the page's one: the hidden values of known ids kept, a new robot given a free id."""
    items = body.get("robots") if isinstance(body, dict) and set(body) == {"robots"} else None
    if not isinstance(items, list) or not items or any(
            not isinstance(r, dict) or set(r) != {"id", "name", "ip", "model"} for r in items):
        raise Refused("give robots: a list of {id, name, ip, model}")
    known, out = {r["id"]: r for r in old}, []
    used = {r["id"] for r in items if isinstance(r["id"], str)}
    if items[0]["id"] != MAIN:
        raise Refused("the main robot cannot be removed: change its name, address and model instead")
    for r in items:
        rid = r["id"]
        if rid is None:
            base = config._slug(r["name"]) if isinstance(r["name"], str) else ""
            base = base[:56] if base and base != MAIN else "robot"
            rid = next(i for i in [base, *(f"{base}_{n}" for n in range(2, 99))] if i not in used)
            used.add(rid)
        elif rid not in known:
            raise Refused("a robot of the list is not known here: load the page again")
        out.append({**{k: v for k, v in known.get(rid, {}).items() if k in HIDDEN}, "id": rid,
                    **{k: r[k] for k in ("name", "ip", "model")}})
    return check(out)


class Robots:
    name = "robots"
    poll = ()
    commands = {}
    send_commands = {}

    def __init__(self, store, fallback, running):
        """fallback(): the list the options describe, used while there is no robots.json. running(): [(id, parts)] of the running robots, parts
        with cfg, broker, robot and store; the first one is the main robot."""
        self.store, self._fallback, self._running = store, fallback, running
        self._started = self._list()  # what this process runs with
        self.routes = {("GET", "/api/robots"): (self._names, "ha"),
                       ("GET", "/api/setup/robots"): (self._get, "ingress"),
                       ("POST", "/api/setup/robots"): (self._post, "ingress")}

    def configs(self, ctx):
        return ()

    def states(self, ctx):
        return {}

    def _list(self):
        return read(self.store) or self._fallback()

    async def _names(self, ctx, req, body):
        return 200, {"robots": [{"robot": config._slug(x.cfg.device_name), "name": x.cfg.device_name,
                                 "model": x.cfg.device_model, "main": n == 0, "online": x.broker.robot_online}
                                for n, (_, x) in enumerate(self._running())]}, {}

    def _answer(self):
        robots, live = self._list(), dict(self._running())
        out = []
        for r in robots:
            row, x = {k: r[k] for k in ("id", "name", "ip", "model")}, live.get(r["id"])
            row.update(main=r["id"] == MAIN, running=x is not None)
            if x is not None:
                row.update(robot=config._slug(x.cfg.device_name), online=x.broker.robot_online,
                           seen_ip=x.broker.peer, seen_model=x.robot.reported_model,
                           firmware=x.robot.firmware, battery=x.robot.cache.get(BATTERY, (None,))[0])
            out.append(row)
        main = next(iter(live.values()), None)
        now, pinned = time.monotonic(), {config._ip(r["ip"]) for r in robots if r["ip"]}
        unknown = [{"ip": ip, "seconds": int(now - t)} for ip, t in main.broker.refused.items() if ip not in pinned] \
            if main is not None else []
        return 200, {"ok": True, "managed": (self.store.root / FILE).exists(), "robots": out, "unknown": unknown,
                     "models": [{"model": m, "name": n} for m, n in MODELS], "restart": robots != self._started}, {}

    async def _get(self, ctx, req, body):
        return self._answer()

    async def _post(self, ctx, req, body):
        try:
            save(self.store, merge(self._list(), body))
        except Refused as e:
            return 400, {"ok": False, "error": str(e)}, {}
        log.info("robot list saved: %d robots", len(body["robots"]))
        return self._answer()
