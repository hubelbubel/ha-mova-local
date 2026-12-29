"""Moving from another install (migrate.py) against a fake Supervisor. No real backup is in this repo: the tar is built
here in the shape the Supervisor writes ([inferred] from its public source: <slug>.tar.gz with addon.json and data/)."""
import asyncio
import io
import json
import tarfile

import pytest

from mova_local import httpd, migrate, robots
from mova_local.store import Store

OLD = migrate.OLD_SLUGS[0]
DID = "1000000001"
OPTIONS = {"device_name": "Unten", "device_model": "mova.vacuum.r9504a", "mqtt_password": "pw-placeholder",
           "map_destructive": True, "gone_option": 1,
           "extra_robots": json.dumps([{"device_name": "Oben", "device_ip": "192.0.2.6"}])}
FILES = {"data/device_id": DID, "data/options.json": "{}", "data/setup.json": '{"device_ip": "192.0.2.5"}',
         "data/uploads/a/9": "map", "data/robots/oben/device_id": "1000000002", "addon.json": json.dumps({"user": {"options": OPTIONS}})}


def add(tar, name, data, **kw):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    for k, v in kw.items():
        setattr(info, k, v)
    tar.addfile(info, io.BytesIO(data))


def backup(files=FILES, slug=OLD, extra=()):
    inner, outer = io.BytesIO(), io.BytesIO()
    with tarfile.open(fileobj=inner, mode="w:gz") as tar:
        for name, text in files.items():
            add(tar, name, text.encode())
        for name, kw in extra:
            add(tar, name, b"", **kw)
    with tarfile.open(fileobj=outer, mode="w") as tar:
        add(tar, "./backup.json", b"{}")
        add(tar, f"./{slug}.tar.gz", inner.getvalue())
    return outer.getvalue()


class Supervisor:
    def __init__(self, state="stopped", tar=None, installed=True):
        self.state, self.tar, self.installed, self.seen = state, tar or backup(), installed, []

    async def handle(self, req):
        assert req.headers["authorization"] == "Bearer token-placeholder"
        body = await req.json() if req.method == "POST" else None
        self.seen.append((req.method, req.path, body))
        if req.path == f"/addons/{OLD}/info" and self.installed:
            data = {"name": "MOVA Local", "version": "0.3.20", "state": self.state,
                    "options": {}}  # as the real one answers another add-on (_info_data in its api/apps.py)
        elif req.path == "/addons/self/info":
            data = {"options": {"log_level": "info", "map_destructive": False}}
        elif req.path == "/backups/new/partial":
            data = {"slug": "abc12345"}
        elif req.path == "/backups/abc12345/download":
            return 200, self.tar, {}
        elif req.path == "/addons/self/options":
            data = {}
        else:
            return 404, {"result": "error"}, {}
        return 200, {"result": "ok", "data": data}, {}


def drive(tmp_path, sup, overwrite=False, token="token-placeholder"):
    async def go():
        server = await httpd.serve("127.0.0.1", 0, sup.handle)
        m = migrate.Migrate(Store(tmp_path), lambda: token,
                            f"http://127.0.0.1:{server.sockets[0].getsockname()[1]}")
        try:
            before = (await m._get(None, None, None))[1]
            answer = await m._post(None, None, {"overwrite": overwrite})
            if m._task is not None:
                await m._task
            return before, answer, (await m._get(None, None, None))[1]
        finally:
            await httpd.stop(server)
    return asyncio.run(asyncio.wait_for(go(), 20))


def test_data_options_and_robots_move(tmp_path):
    sup = Supervisor()
    before, answer, after = drive(tmp_path, sup)
    assert before["found"] == {"name": "MOVA Local", "version": "0.3.20", "state": "stopped"} and before["fresh"]
    assert answer[0] == 200 and (after["step"], after["error"]) == ("done", None)
    assert Store(tmp_path).did() == DID and (tmp_path / "uploads/a/9").read_text() == "map"
    assert (tmp_path / "robots/oben/device_id").exists() and not (tmp_path / "options.json").exists()
    assert not (tmp_path / migrate.STAGE).exists()
    assert (tmp_path / "setup.json").stat().st_mode & 0o777 == 0o600
    assert [(r["id"], r["name"], r["ip"]) for r in robots.read(Store(tmp_path))] == [
        ("main", "Unten", "192.0.2.5"), ("oben", "Oben", "192.0.2.6")]
    [sent] = [b for m, p, b in sup.seen if p == "/addons/self/options"]
    assert sent == {"options": {"log_level": "info", "map_destructive": True, "mqtt_password": "pw-placeholder"}}
    assert "pw-placeholder" not in json.dumps(after)
    [(_, _, asked)] = [s for s in sup.seen if s[1] == "/backups/new/partial"]
    assert asked["addons"] == [OLD]


def test_refusals(tmp_path):
    assert drive(tmp_path / "a", Supervisor(installed=False))[1][0] == 404
    assert drive(tmp_path / "b", Supervisor(state="started"))[1][0] == 409
    store = Store(tmp_path / "c")
    store.set_did("1000000009")
    sup = Supervisor()
    assert drive(tmp_path / "c", sup)[1][0] == 409 and store.did() == "1000000009"
    assert not any("backups" in p for _, p, _ in sup.seen)
    assert drive(tmp_path / "c", Supervisor(), overwrite=True)[2]["step"] == "done" and store.did() == DID
    assert drive(tmp_path / "d", Supervisor(), token=None)[0]["found"] is None


@pytest.mark.parametrize("tar", [backup(slug="other"), backup({"addon.json": "{}"}), b"not a tar",
                                 backup({**FILES, "addon.json": "{}"})],
                         ids=["other add-on", "no data", "no tar", "no settings"])
def test_an_unusable_backup_changes_nothing(tmp_path, tar):
    sup = Supervisor(tar=tar)
    after = drive(tmp_path, sup)[2]
    assert after["step"] is None and after["error"] and after["fresh"]
    assert not any(p == "/addons/self/options" for _, p, _ in sup.seen) and not (tmp_path / migrate.STAGE).exists()


def test_links_and_paths_outside_are_never_written(tmp_path):
    tar = tmp_path / "b.tar"
    tar.write_bytes(backup({**FILES, "data/../../evil": "x", "data/x/../../../evil2": "x"}, extra=[
        ("data/link", {"type": tarfile.SYMTYPE, "linkname": "/etc"}),
        ("data/hard", {"type": tarfile.LNKTYPE, "linkname": "data/device_id"})]))
    stage = tmp_path / "in" / "stage"
    stage.mkdir(parents=True)
    count, options = migrate.unpack(tar, OLD, stage)
    assert count == 4 and options == OPTIONS
    names = {str(p.relative_to(tmp_path)) for p in tmp_path.rglob("*") if p.is_file() or p.is_symlink()}
    assert names == {"b.tar", "in/stage/device_id", "in/stage/setup.json", "in/stage/uploads/a/9",
                     "in/stage/robots/oben/device_id"}


def test_options_of_the_last_start_fill_in_what_is_not_stored(tmp_path):
    """data/options.json has the resolved secrets; a value stored later wins."""
    tar = tmp_path / "b.tar"
    tar.write_bytes(backup({**FILES, "data/options.json": json.dumps({"mqtt_password": "real", "device_name": "Alt"}),
                            "addon.json": json.dumps({"user": {"options": {"mqtt_password": "!secret mqtt",
                                                                           "device_name": "Neu"}}})}))
    assert migrate.unpack(tar, OLD, tmp_path / "stage")[1] == {"mqtt_password": "real", "device_name": "Neu"}


def test_once_more_after_a_move_without_settings(tmp_path):
    """0.4.0 to 0.4.2 took the files but not the options: one robot with the default name was saved."""
    store = Store(tmp_path)
    store.set_did(DID)
    robots.save(store, [{"id": "main", "name": "MOVA V50 Ultra", "ip": "", "model": "mova.vacuum.r2582a"}])
    before, _, after = drive(tmp_path, Supervisor(), overwrite=True)
    assert not before["fresh"] and after["step"] == "done"
    assert [r["name"] for r in robots.read(store)] == ["Unten", "Oben"]
