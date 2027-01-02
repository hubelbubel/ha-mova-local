"""The robot list (robots.py) and robot= on the web port (#55). Names and addresses are placeholders."""
import json
from types import SimpleNamespace

import pytest
from conftest import DID, Client, http_request

from mova_local import __main__ as entry
from mova_local import robots, web
from mova_local.config import Config, robot_configs
from mova_local.store import Store
from test_main import DID_B, run, wcfg

E40, E30 = "mova.vacuum.r9504a", "mova.vacuum.r2427a"
TWO = [{"id": "main", "name": "Unten", "ip": "192.0.2.5", "model": E40},
       {"id": None, "name": "Oben", "ip": "192.0.2.6", "model": E30}]
JSON = {"Content-Type": "application/json"}


def test_options_are_the_list_until_one_is_saved(tmp_path):
    store = Store(tmp_path)
    cfg = Config(device_name="A", device_ip="192.0.2.5", device_id=DID, device_model=E40, extra_robots=json.dumps(
        [{"device_name": "B up", "device_ip": "192.0.2.6", "device_id": DID_B}]))
    assert robots.read(store) is None and robots.apply(cfg, store) is cfg
    listed = robots.from_config(cfg)
    assert [(r["id"], r["name"], r["model"]) for r in listed] == [("main", "A", E40), ("b_up", "B up", E40)]
    robots.save(store, listed)
    new = robot_configs(robots.apply(Config(), store))
    assert [(c.device_name, c.device_ip, c.device_id) for c in new] == [("A", "192.0.2.5", DID),
                                                                        ("B up", "192.0.2.6", DID_B)]


def test_a_renamed_robot_keeps_its_folder_and_hidden_values(tmp_path):
    store = Store(tmp_path)
    first = robots.merge([{"id": "main", "name": "x", "ip": "", "model": E40, "device_id": DID}], {"robots": TWO})
    assert first[0]["device_id"] == DID and first[1]["id"] == "oben"
    renamed = robots.merge(first, {"robots": [TWO[0], {**TWO[1], "id": "oben", "name": "Dachboden"}]})
    robots.save(store, renamed)
    extra = robot_configs(robots.apply(Config(), store))[1]
    assert extra.device_name == "Dachboden" and robots.folder(store, extra) == "oben"


def _bad(**kw):
    return [TWO[0], {**TWO[1], **kw}]


@pytest.mark.parametrize("items", [
    [], [TWO[1]], TWO + [dict(TWO[1])], _bad(ip=""), _bad(ip="x"), _bad(ip="192.0.2.5"), _bad(name="unten!"),
    _bad(name=" "), _bad(name="?"), _bad(model="E30"), _bad(model="a/b"), _bad(id="nobody"), _bad(id="main"),
    _bad(more=1), [dict(TWO[0], ip=""), TWO[1]], "x", [1],
])
def test_bad_lists_are_refused(items):
    with pytest.raises(robots.Refused):
        robots.merge([dict(TWO[0])], {"robots": items})


@pytest.mark.parametrize("text", ["", "[]", '{"robots": []}', '{"robots": [{"id": "main"}]}'])
def test_a_broken_file_falls_back_to_the_options(tmp_path, text):
    store, cfg = Store(tmp_path), Config(device_name="A")
    (tmp_path / robots.FILE).write_text(text)
    assert robots.apply(cfg, store) is cfg


async def ask(port, method, path, body=None):
    status, _, data = await http_request(port, method, path, b"" if body is None else json.dumps(body).encode(),
                                         JSON if body is not None else None, tls=False)
    return status, json.loads(data)


def test_page_routes_and_one_api_per_robot(tls_files, tmp_path, monkeypatch):
    monkeypatch.setattr(web, "INGRESS_PEERS", {"127.0.0.1"})
    extra = json.dumps([{"device_name": "Robot up", "device_ip": "127.0.0.1", "device_id": DID_B,
                         "device_model": E30}])

    async def go():
        app = await entry.start(wcfg(tls_files, device_name="Robot down", extra_robots=extra), tmp_path, "127.0.0.1")
        try:
            port = app.web.sockets[0].getsockname()[1]
            up = await Client.open(app.broker._server.sockets[0].getsockname()[1], f"device_{DID_B}")
            await up.publish(f"/status/{DID_B}/uid/mova.vacuum.r9999z/eu/", b"{}")
            _, names = await ask(port, "GET", "/api/robots")
            assert [(r["robot"], r["main"], r["online"]) for r in names["robots"]] == [
                ("robot_down", True, False), ("robot_up", False, True)]
            # without robot= the first robot answers, with it the named one, and an unknown name nobody
            for query, name, online in (("", "Robot down", False), ("?robot=robot_down", "Robot down", False),
                                        ("?robot=robot_up", "Robot up", True)):
                status, state = await ask(port, "GET", "/api/state" + query)
                assert status == 200 and state["robot"]["name"] == name and state["online"] is online
                assert (await ask(port, "GET", "/api/rooms" + query))[1]["robot"]["name"] == name
                assert DID not in json.dumps(state) and DID_B not in json.dumps(state)
            for query in ("?robot=nobody", "?robot=", "?robot=robot_up&robot=robot_down"):
                for method, path, body in (("GET", "/api/state", None), ("POST", "/api/mapedit/undo", {}),
                                           ("POST", "/api/command", {"get": {"siid": 2, "piid": 1}})):
                    assert (await ask(port, method, path + query, body))[0] == 404
            # what only the first robot has never runs for the other one
            for path in ("/api/command", "/api/say", "/api/setup/robots", "/api/live/start"):
                assert (await ask(port, "POST", path + "?robot=robot_up", {}))[0] == 404, path
            for path in ("/api/map", "/api/gallery", "/api/mapvault", "/api/mapedit/edits"):
                assert (await ask(port, "GET", path + "?robot=robot_up"))[0] == 200, path
            assert (await ask(port, "GET", "/api/map/path?robot=robot_up"))[0] == 404  # no path yet
            app.extra[0].forward.path = "S1,1L1000,0"
            assert (await ask(port, "GET", "/api/map/path?robot=robot_up"))[1]["length"] == 1.0
            assert (await ask(port, "GET", "/api/map/path"))[0] == 404

            status, page = await ask(port, "GET", "/api/setup/robots")
            assert page["managed"] is False and page["restart"] is False and DID_B not in json.dumps(page)
            assert page["robots"][1]["seen_model"] == "mova.vacuum.r9999z" and page["robots"][1]["seen_ip"] == "127.0.0.1"
            names = (await ask(port, "GET", "/api/robots"))[1]["robots"]
            assert [r["robot"] for r in page["robots"]] == [r["robot"] for r in names]  # the page links the map with it
            send = [{k: r[k] for k in ("id", "name", "ip", "model")} for r in page["robots"]]
            send[0]["ip"], send[1]["name"] = "192.0.2.5", "Oben"
            status, saved = await ask(port, "POST", "/api/setup/robots", {"robots": send})
            assert status == 200 and saved["managed"] and saved["restart"]
            assert robots.read(app.store)[1]["device_id"] == DID_B
            assert (await ask(port, "POST", "/api/setup/robots", {"robots": send[1:]}))[0] == 400
            up.close()
        finally:
            await entry.stop(app)
        app = await entry.start(wcfg(tls_files), tmp_path, "127.0.0.1")
        try:
            assert app.cfg.device_name == "Robot down" and app.extra[0].store.root == tmp_path / "robots" / "robot_up"
        finally:
            await entry.stop(app)
    run(go())


def test_a_robot_no_entry_fits_is_offered(tls_files, tmp_path, monkeypatch):
    monkeypatch.setattr(web, "INGRESS_PEERS", {"127.0.0.1"})

    async def go():
        app = await entry.start(wcfg(tls_files), tmp_path, "127.0.0.1")
        try:
            c = await Client.open(app.broker._server.sockets[0].getsockname()[1], f"device_{DID_B}")
            assert c.connack.return_code != 0
            _, page = await ask(app.web.sockets[0].getsockname()[1], "GET", "/api/setup/robots")
            assert [u["ip"] for u in page["unknown"]] == ["127.0.0.1"]
        finally:
            await entry.stop(app)
    run(go())


def test_the_setup_pages_address_follows_the_list(tmp_path):
    store = Store(tmp_path)
    robots.set_main_ip(store, "192.0.2.9")
    assert robots.read(store) is None  # no list: setup.json has it
    robots.save(store, robots.merge([dict(TWO[0])], {"robots": TWO}))
    robots.set_main_ip(store, "192.0.2.9")
    assert robots.read(store)[0]["ip"] == "192.0.2.9"
    robots.set_main_ip(store, "")  # two robots: the address stays
    assert robots.read(store)[0]["ip"] == "192.0.2.9"


def test_answers_name_no_robot_when_there_is_none():
    r = robots.Robots(SimpleNamespace(root=__import__("pathlib").Path("/nonexistent")),
                      lambda: robots.from_config(Config()), lambda: [])
    assert r._answer()[1]["unknown"] == []
