"""The robot's path (#54): the `tr` text, collecting it per task, GET /api/map/path. All paths are made up."""
import dataclasses
import itertools
import json
import os
import time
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
    assert p == "S1,2L3,4" and path.join(p, "L3,4") == p + "L3,4"  # a straight drive repeats its step
    assert path.join(p, "S1,2L3,4L5,6", whole=True) == "S1,2L3,4L5,6"  # an I-frame holds it all
    assert path.join(p, "S1,2", whole=True) == p  # and an older one takes nothing away
    assert path.join(p, "L9,9", whole=True) == p + "L9,9"


def forward(tmp_path, cache=None):
    broker = SimpleNamespace(did=DID, on_robot_publish=lambda cb: None, send_to_subscribers=lambda t, p: 0)
    return Forward(broker, Store(tmp_path), "", "mova.vacuum.r9504a", "eu", cache)


def push(f, *items):
    f.transform(json.dumps({"data": {"method": "properties_changed", "params": [
        {"siid": s, "piid": p, "value": v} for s, p, v in items]}}).encode())


_ids = itertools.count(1)


def live(tr, kind="P", frame_id=None):
    n = next(_ids) if frame_id is None else frame_id
    return 6, 1, frames.encode(dataclasses.replace(frame(kind=kind, tail={"tr": tr}), frame_id=n))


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
    assert status == 200 and (body["source"], body["map_id"], len(body["segments"])) == ("live", None, 2)
    g._live_path = lambda: (TR, frame(map_id=1, tail={"curid": "7"}))  # the header id 1 is a session counter
    assert get(g, ctx, "/api/map/path")[1]["map_id"] == 7

    put(store, "ali_dreame/x/1", frames.encode(frame(map_id=1, tail={"tr": TR, "curid": 5})))
    put(store, "ali_dreame/x/2", frames.encode(frame(map_id=5)))
    for t, name in ((100, "ali_dreame/x/2"), (200, "ali_dreame/x/1"), (300, "gone")):
        store.append_event(4, 1, [{"piid": 9, "value": name}], t=t)
    index = get(g, ctx, "/api/gallery")[1]["history_maps"]
    assert [(h["available"], h["path"]) for h in index] == [(False, False), (True, True), (True, False)]
    status, body, _ = get(g, ctx, "/api/map/path", "history=1")
    assert status == 200 and (body["source"], body["time"], body["length"]) == ("history", 200, 0.0) and body["map_id"] == 5
    assert body["segments"] == path.parse(TR)
    for query, reason in (("history=0", "not stored"), ("history=2", "no path in this map"), ("history=9", "no map"),
                          ("history=x", "no map"), ("history=", "no map")):
        assert get(g, ctx, "/api/map/path", query)[:2] == (404, {"available": False, "reason": reason}), query


def test_an_absolute_point_can_continue_a_line():
    assert path.parse("S1,1l5,5L1,1") == [{"type": "sweep", "points": [[1, 1], [5, 5], [6, 6]]}]


def test_the_same_frame_counts_once_and_a_repeated_step_every_time(tmp_path):
    f = forward(tmp_path)
    push(f, live("S1,1"))
    push(f, live("L5,0", frame_id=900))
    push(f, live("L5,0", frame_id=900))  # sent twice
    push(f, live("L5,0", frame_id=901))  # straight on
    assert f.path == "S1,1L5,0L5,0"


DOCK = {(3, 2): (1,), (4, 23): (3,)}  # on the dock, mopping after sweeping


def sweep_then(tmp_path, done=1, cache=DOCK):
    f = forward(tmp_path, dict(cache))
    push(f, (4, 7, 0))
    push(f, (4, 7, 1), live("S1,1L1,1"))
    f.on_event(4, 1, [{"piid": 13, "value": done}])
    push(f, (4, 7, 0))
    return f


def test_the_mop_pass_goes_on_with_the_sweeps_path(tmp_path):
    f = sweep_then(tmp_path)
    push(f, (4, 7, 1))
    push(f, (4, 7, 0))  # the state goes back and forth before the first point
    push(f, (4, 7, 1), live("M9,9"))
    assert f.path == "S1,1L1,1M9,9"
    push(f, live("M9,9L1,1", "I"))  # an I-frame with the mop pass alone keeps the sweep
    assert f.path == "S1,1L1,1M9,9L1,1"
    f.on_event(4, 1, [{"piid": 13, "value": 1}])
    push(f, (4, 7, 0))
    push(f, (4, 7, 1))  # one mop pass per job: this is a new clean
    assert f.path == ""


@pytest.mark.parametrize("done, cache", [(0, DOCK), (1, {**DOCK, (4, 23): (2,)}), (1, {**DOCK, (3, 2): (2,)})])
def test_any_other_task_after_a_sweep_starts_again(tmp_path, done, cache):
    f = sweep_then(tmp_path, done, cache)
    push(f, (4, 7, 1))
    assert f.path == ""


def test_a_task_long_after_the_sweep_is_a_new_clean(tmp_path):
    f = sweep_then(tmp_path)
    f._completed -= 301
    push(f, (4, 7, 1))
    assert f.path == ""


def test_an_old_path_goes_when_a_task_is_open_after_a_restart(tmp_path):
    for age, kept in ((3600, ""), (300, "S1,1L2,2")):
        push(forward(tmp_path), live("S1,1"))
        f0 = forward(tmp_path)
        f0._set_path("S1,1L2,2")
        stamp = time.time() - age
        os.utime(tmp_path / "map_path.txt", (stamp, stamp))
        f = forward(tmp_path)
        push(f, (4, 7, 1))
        assert f.path == "S1,1L2,2"  # the cleaning time is not known yet
        push(f, live("S7,7"), (4, 2, 5))
        assert f.path == kept + "S7,7"


def test_resuming_through_the_integration_keeps_the_path(tmp_path):
    f = forward(tmp_path)
    push(f, live("S1,1"), (4, 7, 1))
    f.start_sent()
    assert f.path == "S1,1"
    push(f, (4, 7, 0))
    f.start_sent()
    assert f.path == ""
