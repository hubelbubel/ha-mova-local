"""Moving here from another install of this add-on (a fork gets its own add-on and an empty /data).

The Supervisor makes a normal backup of the old add-on; this add-on downloads it, takes the old /data and options out
of it, and restarts. Needs `hassio_role: backup` (add-on config.yaml). The options come out of the backup too: the Supervisor answers
/addons/<slug>/info of another add-on without them unless the asker is a manager. The old add-on is only read: it stays installed,
and its backup stays in Home Assistant's backup list. Both use the same ports, so the old one must be stopped.

    GET  /api/setup/migrate   (ingress) {"ok", "found": {"name", "version", "state"} | None, "fresh": bool,
                              "step": None | "backup" | "download" | "unpack" | "settings" | "done", "error": str | None}
    POST /api/setup/migrate   (ingress) {"overwrite": bool}: starts it; 409 when this install already knows a robot and
                              overwrite is false, or when the old add-on still runs. "done": restart the add-on.
Never logged or answered: an option value, a file name of the backup, the token.
"""
import asyncio
import http.client
import json
import logging
import os
import shutil
import tarfile
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit

from . import config, robots
from .store import DID_FILE

log = logging.getLogger(__name__)

OLD_SLUGS = ("8b8803c5_mova_local",)  # JustAnotherPU/mova-local-ha as an add-on repository; 8b8803c5 = its URL's hash
STAGE = ".migrate"  # under /data: /tmp is memory in this container
KEEP = {"options.json", STAGE}  # the Supervisor's file, and ours
JSON_MAX = 1024 * 1024
SIZE_MAX, FILES_MAX = 4 * 1024 ** 3, 200_000  # [inferred] a few years of photos and maps
HTTP_TIMEOUT, BACKUP_TIMEOUT = 15.0, 1800.0
ROBOT_OPTIONS = {"device_name", "device_model", "device_ip", "device_id", "device_uid", "mac", "extra_robots"}


class Failed(Exception):
    pass


def _json_object(data, m):
    """A small JSON object out of the backup, or {}."""
    if not m.isfile() or m.size > JSON_MAX:
        return {}
    try:
        doc = json.loads(data.extractfile(m).read())
    except ValueError:
        return {}
    return doc if isinstance(doc, dict) else {}


def unpack(outer, slug, stage):
    """The old add-on's /data of a Supervisor backup tar into stage: regular files and folders below data/ only.
    Returns (number of files, the old add-on's options)."""
    count = size = 0
    started, saved = {}, {}  # options of its last start (complete, secrets resolved); as the Supervisor stores them
    with tarfile.open(outer, "r:*") as tar:
        inner = next((m for m in tar if m.isfile() and PurePosixPath(m.name).name in (f"{slug}.tar.gz", f"{slug}.tar")),
                     None)
        if inner is None:
            raise Failed("the backup does not hold the old add-on")
        try:
            with tarfile.open(fileobj=tar.extractfile(inner), mode="r|*") as data:
                for m in data:
                    parts = [p for p in PurePosixPath(m.name).parts if p != "."]
                    if parts == ["addon.json"]:
                        user = _json_object(data, m).get("user")
                        saved = user.get("options") if isinstance(user, dict) else None
                        continue
                    if parts == ["data", "options.json"]:
                        started = _json_object(data, m)
                        continue
                    if len(parts) < 2 or parts[0] != "data" or parts[1] in KEEP:
                        continue
                    if ".." in parts or not (m.isfile() or m.isdir()):
                        continue  # links and devices are never taken
                    target = stage.joinpath(*parts[1:])
                    if m.isdir():
                        target.mkdir(mode=0o700, parents=True, exist_ok=True)
                        continue
                    count, size = count + 1, size + m.size
                    if count > FILES_MAX or size > SIZE_MAX:
                        raise Failed("the old data is larger than expected")
                    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
                    with os.fdopen(fd, "wb") as f:
                        shutil.copyfileobj(data.extractfile(m), f)
                    os.utime(target, (m.mtime, m.mtime))
        except tarfile.TarError:
            raise Failed("the backup cannot be read (is it encrypted?)") from None
    if not count:
        raise Failed("the backup holds no data of the old add-on")
    saved = saved if isinstance(saved, dict) else {}
    return count, {**started, **{k: v for k, v in saved.items()
                                 if not (isinstance(v, str) and v.startswith("!secret"))}}


def move_in(stage, root):
    """Every staged file to its place in /data, over a file of the same name."""
    for file in sorted(p for p in stage.rglob("*") if p.is_file()):
        target = root / file.relative_to(stage)
        target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.replace(file, target)


def split_options(old):
    """(options for this add-on, the robot list) from the old add-on's options. Raises config.ConfigError."""
    known = {f for f in config.Config.__dataclass_fields__}
    options = {k: v for k, v in old.items() if k in known and v is not None}
    cfg = config.Config(**{k: v for k, v in options.items() if k in ROBOT_OPTIONS and isinstance(v, str)})
    return {k: v for k, v in options.items() if k not in ROBOT_OPTIONS}, robots.from_config(cfg)


class Migrate:
    name = "migrate"
    poll = ()
    commands = {}
    send_commands = {}

    def __init__(self, store, token, supervisor):
        """token(): the Supervisor token or None. supervisor: its base URL."""
        self.store, self._token, self._url = store, token, supervisor
        self.step = self.error = self._task = None
        self.routes = {("GET", "/api/setup/migrate"): (self._get, "ingress"),
                       ("POST", "/api/setup/migrate"): (self._post, "ingress")}

    def configs(self, ctx):
        return ()

    def states(self, ctx):
        return {}

    # ---- Supervisor, blocking: run in a thread

    def _request(self, method, path, body=None, timeout=HTTP_TIMEOUT, file=None):
        token = self._token()
        if token is None:
            raise Failed("only an add-on of Home Assistant can do this")
        u = urlsplit(self._url)
        conn = http.client.HTTPConnection(u.hostname, u.port or 80, timeout=timeout)
        try:
            conn.request(method, path, json.dumps(body) if body is not None else None,
                         {"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
            r = conn.getresponse()
            if file is not None and r.status == 200:
                with open(file, "wb") as f:
                    shutil.copyfileobj(r, f, 1024 * 1024)
                return {}
            data = json.loads(r.read(4 * 1024 * 1024) or b"{}")
            if r.status != 200:
                raise Failed(f"the Supervisor answered {r.status} to {path.split('/')[1]}")
            data = data.get("data") if isinstance(data, dict) else None
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError, http.client.HTTPException) as e:
            raise Failed(f"the Supervisor did not answer: {type(e).__name__}") from None
        finally:
            conn.close()

    def _find(self):
        """(slug, info) of an installed old add-on, or (None, None)."""
        for slug in OLD_SLUGS:
            try:
                info = self._request("GET", f"/addons/{slug}/info")
            except Failed:
                continue
            if info.get("version"):  # an add-on that is only in the store has no installed version
                return slug, info
        return None, None

    def _fresh(self):
        return self.store.did() is None and not any(
            (self.store.root / f).exists() for f in (robots.FILE, "setup.json"))

    def _run(self, slug):
        root = Path(self.store.root)
        stage = root / STAGE
        shutil.rmtree(stage, ignore_errors=True)
        stage.mkdir(mode=0o700)
        try:
            self.step = "backup"
            made = self._request("POST", "/backups/new/partial",
                                 {"name": "MOVA Hub: Umzug", "addons": [slug], "compressed": True}, BACKUP_TIMEOUT)
            backup = made.get("slug")
            if not isinstance(backup, str) or not backup.isalnum():
                raise Failed("the backup was not made")
            self.step = "download"
            tar, files = stage / "backup.tar", stage / "files"
            files.mkdir(mode=0o700)
            self._request("GET", f"/backups/{backup}/download", timeout=BACKUP_TIMEOUT, file=tar)
            self.step = "unpack"
            count, options = unpack(tar, slug, files)
            tar.unlink()
            if not isinstance(options.get("device_name"), str):  # else the robots would get the default name
                raise Failed("the backup does not hold the old settings")
            new_options, robot_list = split_options(options)
            if (files / DID_FILE).exists() is False and not (files / "setup.json").exists():
                log.warning("the old data names no robot yet")
            setup = json.loads((files / "setup.json").read_bytes()) if (files / "setup.json").exists() else {}
            if not robot_list[0]["ip"] and isinstance(setup, dict) and isinstance(setup.get("device_ip"), str):
                robot_list[0]["ip"] = setup["device_ip"]
            keep = (files / robots.FILE).exists()  # the old install had this page already
            robots.check(robot_list)  # a refusal leaves this install as it was
            self.step = "settings"
            if new_options:  # before the files, for the same reason
                mine = self._request("GET", "/addons/self/info").get("options")
                self._request("POST", "/addons/self/options",
                              {"options": {**(mine if isinstance(mine, dict) else {}), **new_options}})
            move_in(files, root)
            if not keep:
                robots.save(self.store, robot_list)
            self.step = "done"
            log.info("moved from the old add-on: %d files, %d robots", count, len(robot_list))
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    # ---- routes

    async def _get(self, ctx, req, body):
        slug, info = await asyncio.to_thread(self._find) if self._token() is not None else (None, None)
        found = {k: str(info.get(k) or "") for k in ("name", "version", "state")} if slug else None
        return 200, {"ok": True, "found": found, "fresh": self._fresh(), "step": self.step, "error": self.error}, {}

    async def _post(self, ctx, req, body):
        if set(body) != {"overwrite"} or type(body["overwrite"]) is not bool:
            return 400, {"ok": False, "error": "send overwrite: true or false"}, {}
        if self._task is not None and not self._task.done():
            return 409, {"ok": False, "error": "already running"}, {}
        if not self._fresh() and not body["overwrite"]:
            return 409, {"ok": False, "error": "this add-on already has its own robot or settings"}, {}
        slug, info = await asyncio.to_thread(self._find)
        if slug is None:
            return 404, {"ok": False, "error": "the old add-on was not found"}, {}
        if info.get("state") == "started":
            return 409, {"ok": False, "error": "stop the old add-on first"}, {}

        async def run():
            try:
                await asyncio.to_thread(self._run, slug)
            except (Failed, robots.Refused, config.ConfigError) as e:
                self.error = str(e)
            except Exception as e:  # never a value in the log
                self.error = f"not finished: {type(e).__name__}"
            if self.error:
                self.step = None
                log.error("moving from the old add-on failed: %s", self.error)
        self.step, self.error = "backup", None
        self._task = asyncio.get_running_loop().create_task(run())
        return 200, {"ok": True}, {}
