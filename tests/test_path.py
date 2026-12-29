"""The robot's path (#54): the `tr` text, collecting it per task, GET /api/map/path. All paths are made up."""
import json
from types import SimpleNamespace

import pytest

from mova_local import frames, path
from mova_local.forward import Forward
from mova_local.store import Store
from test_gallery import DID, frame, get, make, put

TR = "S100,200L10,0L0,-20M500,500L-5,5"


def test_parse_lines_types_and_offsets():
    assert path.parse(TR) == [{"type": "sweep", "points": [[100, 200], [110, 200], [110, 180]]},
                              {"type": "mop", "points": [[500, 500], [495, 505]]}]
    assert path.parse("W1,2")[0]["type"] == "sweep_and_mop"
    assert path.length(path.parse("S0,0L3000,4000L0,1000")) == 6.0


@pytest.mark.parametrize("tr", ["", None, 5, "L1,2L3,4", "junk", "S,L", {"a": 1}])
def test_parse_without_a_start_is_empty(tr):
    assert path.parse(tr) == []


def test_a_cut_path_starts_at_its_first_whole_line():
    assert path.parse(path.cut("S100,200L10,10M7,8L1,1", 12)) == [{"type": "mop", "points": [[7, 8], [8, 9]]}]


def test_join_adds_pieces_and_takes_a_whole_path():
    p = path.join(path.join("", "S1,2"), "L3,4")
    assert p == "S1,2L3,4" and path.join(p, "L3,4") == p  # a resend
    assert path.join(p, "S1,2L3,4L5,6", whole=True) == "S1,2L3,4L5,6"  # an I-frame holds it all
    assert path.join(p, "S1,2", whole=True) == p  # and an older one takes nothing away
    assert path.join(p, "L9,9", whole=True) == p + "L9,9"


def forward(tmp_path):
    broker = SimpleNamespace(did=DID, on_robot_publish=lambda cb: None, send_to_subscribers=lambda t, p: 0)
    return Forward(broker, Store(tmp_path), "", "mova.vacuum.r9504a", "eu")


def push(f, *items):
    f.transform(json.dumps({"data": {"method": "properties_changed", "params": [
        {"siid": s, "piid": p, "value": v} for s, p, v in items]}}).encode())


def live(tr, kind="P"):
    return 6, 1, frames.encode(frame(kind=kind, tail={"tr": tr}))


def test_every_new_task_starts_a_new_path_whoever_started_it(tmp_path):
    f = forward(tmp_path)
    push(f, live("S1,1L1,1"))
    push(f, (4, 7, 1))  # the first value seen says nothing about a start: the add-on may have restarted mid-task
    assert f.path == "S1,1L1,1"
    push(f, live("L2,2"))
    push(f, (4, 7, 6))  # another open task state (charging in between, for example): the same path
    assert f.path == "S1,1L1,1L2,2"
    push(f, (4, 7, 0))
    assert f.path == "S1,1L1,1L2,2"  # the last clean stays until the next one
    push(f, live("S9,9"), (4, 7, 1))  # start and first piece in one push
    assert f.path == "S9,9"
    f.push_properties([{"siid": 4, "piid": 7, "value": 0, "code": 0}])  # polled values count too
    f.push_properties([{"siid": 4, "piid": 7, "value": 3, "code": 0}])
    assert f.path == "" and (tmp_path / "map_path.txt").read_text() == ""


def test_the_path_file_is_what_a_restart_reads(tmp_path):
    f = forward(tmp_path)
    for tr in ("S1,1", "L2,2", "L3,3"):
        push(f, live(tr))
    assert forward(tmp_path).path == "S1,1L2,2L3,3"


def test_route_live_and_history(tmp_path):
    g, ctx, store = make(tmp_path)
    status, body, _ = get(g, ctx, "/api/map/path")
    assert status == 404 and body == {"available": False, "reason": "no path yet"}
    g._live_path = lambda: (TR, frame(map_id=7))
    status, body, _ = get(g, ctx, "/api/map/path")
    assert status == 200 and (body["source"], body["map_id"], len(body["segments"])) == ("live", 7, 2)

    put(store, "ali_dreame/x/1", frames.encode(frame(map_id=5, tail={"tr": TR})))
    put(store, "ali_dreame/x/2", frames.encode(frame(map_id=5)))
    for t, name in ((100, "ali_dreame/x/2"), (200, "ali_dreame/x/1"), (300, "gone")):
        store.append_event(4, 1, [{"piid": 9, "value": name}], t=t)
    index = get(g, ctx, "/api/gallery")[1]["history_maps"]
    assert [(h["available"], h["path"]) for h in index] == [(False, False), (True, True), (True, False)]
    status, body, _ = get(g, ctx, "/api/map/path", "history=1")
    assert status == 200 and (body["source"], body["time"], body["length"]) == ("history", 200, 0.0)
    assert body["segments"] == path.parse(TR)
    for query, reason in (("history=0", "not stored"), ("history=2", "no path in this map"), ("history=9", "no map"),
                          ("history=x", "no map"), ("history=", "no map")):
        assert get(g, ctx, "/api/map/path", query)[:2] == (404, {"available": False, "reason": reason}), query


