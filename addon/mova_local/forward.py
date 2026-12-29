"""Robot `/status/` pushes to the integration's status topic (PROTOCOL §4.4 step 6, §4.5): uid rewrite,
map-id rewrite of live frames (6.1), and path collection for the synthetic I-frame.

No generic fan-out (PLAN §1), so this is the only path a robot push takes to the integration: every
`/status/<DID>/...` publish from the robot session is copied to `/status/<DID>/<UID>/<MODEL>/<REGION>/`,
also when the robot's own topic already equals it (§4.5 step 2 assumed fan-out covered that case).
"""
import dataclasses
import itertools
import json
import logging
import time

from . import entities, frames, path as path_mod

log = logging.getLogger(__name__)

PATH_FILE = "map_path.txt"  # RULES §2
PATH_MAX = 200_000  # characters kept: a long clean of a whole floor stays complete (/api/map/path)
SYNTHETIC_PATH_MAX = 30000  # PROTOCOL §4.5 step 4: what the synthetic I-frame carries
PASS_GAP = 300.0  # s: the mop pass of "mopping after sweeping" opens about 20 s after the sweep pass [upstream #60]
TASK_STATUS = (4, 7)  # 0 or 11 = no task (entities.task_open): a task that opens starts a new path

# inferred (stub): saved-map pixel -> frame-map pixel. The spec gives only "the low 6 bits are the room id"
# for saved maps [unverified] (PROTOCOL §7) and p >> 2 = room 1..60, 61 unknown, 62 floor, 63 wall for frame
# maps (HA-INTEGRATION §5.2). So room ids 1..60 move to p >> 2 (rooms 7 and up included); the low-6-bit values
# 0 and 61..63 are carried over the same way, which is right only if saved maps use the same codes there;
# carpet and any upper-bit meaning are dropped. Replace once the saved-map encoding is known (PLAN §8 item 6).
_SAVED_TO_FRAME = bytes((p & 0x3F) << 2 for p in range(256))


class Forward:
    def __init__(self, broker, store, uid, model, region, cache=None):
        self.broker, self.store, self.uid, self.model, self.region = broker, store, uid, model, region
        self._ids = itertools.count(1)  # inferred: ids of synthetic pushes; the integration does not match them
        self._saved = (None, None)  # (stat key of upload /9, saved map Frame or None)
        self._task = None  # last 4.7 seen: a task is open (True), none is (False), not seen since start (None)
        self.live = None  # latest decodable live frame (header source for the synthetic I-frame)
        self._tails = set()  # (frame type, tail key names) already logged (#12)
        file = store.root / PATH_FILE
        self.path = file.read_text(errors="replace")[-PATH_MAX:] if file.exists() else ""
        self.cache = {} if cache is None else cache  # the robot's property cache
        self._stored = (file.stat().st_mtime, self.path) if self.path else None  # until _check_stored judged it
        self._last = None  # (frame id, tr) of the newest live frame with a path
        self._after = False  # a task of this path ran in the mode "mopping after sweeping"
        self._completed = None  # when the last cleaning record said completed
        self._pass, self._pass_at = None, 0.0  # the sweep pass's path while its mop pass runs, last seen open
        broker.on_robot_publish(self._on_publish)

    def topic(self):
        """The integration's one subscription (PROTOCOL §4.2). uid from config only (R7)."""
        did = self.broker.did
        return None if did is None else f"/status/{did}/{self.uid}/{self.model}/{self.region}/"

    def _on_publish(self, topic, payload):
        parts = topic.split("/")
        # Match by prefix and DID, never by uid (PROTOCOL §4.2).
        if len(parts) < 3 or parts[0] or parts[1] != "status" or parts[2] != self.broker.did:
            return
        # inferred: copied even when the robot's topic equals the integration's (no fan-out delivers it otherwise)
        self.broker.send_to_subscribers(self.topic(), self.transform(payload))

    def transform(self, payload):
        """Map-id rewrite of every 6.1 value in a properties_changed push; anything else passes as it came."""
        try:
            msg = json.loads(payload)
        except (ValueError, UnicodeDecodeError):
            return payload
        data = msg.get("data") if isinstance(msg, dict) else None
        params = data.get("params") if isinstance(data, dict) else None
        if data is None or data.get("method") != "properties_changed" or not isinstance(params, list):
            return payload
        changed = False
        self._task_state(params)  # before the frames of the same push: they belong to the new task
        for it in params:
            if not (isinstance(it, dict) and it.get("siid") == 6 and it.get("piid") == 1
                    and isinstance(it.get("value"), str)):
                continue
            self._collect(it["value"])
            new = self.with_saved_map_id(it["value"])
            if new != it["value"]:
                it["value"], changed = new, True
        return json.dumps(msg, separators=(",", ":")).encode() if changed else payload

    def with_saved_map_id(self, text):
        """A live frame carrying the saved map's id (PROTOCOL §4.5 step 3). Unchanged while there is no saved map
        and when the frame does not decode: forwarded as it came, never dropped."""
        saved = self.saved_map()
        if saved is None:
            return text
        try:
            return frames.with_map_id(text, saved.map_id)
        except ValueError:
            return text

    def saved_map_file(self):
        """Path of the stored upload /9, or None while the DID is unknown."""
        if self.broker.did is None:
            return None
        try:
            return self.store.resolve_upload(f"ali_dreame/{self.uid}/{self.broker.did}/9")
        except ValueError:
            return None

    def saved_map(self):
        """The robot's current map in upload /9 as a Frame: the decodable mapstr[].map whose map id is curr_id (as
        mapdata.saved_maps selects it), else the first decodable one (ENTITIES §6.1), or None (PROTOCOL §4.5 step 3).
        Issue #10: with several saved maps the first entry need not be the current one."""
        file = self.saved_map_file()
        try:
            st = file.stat() if file else None
        except OSError:
            st = None
        if st is None:
            return None
        # inferred: re-read when /9 changes (a new or edited map), not only until first found
        key = (st.st_mtime_ns, st.st_size)
        if self._saved[0] == key:
            return self._saved[1]
        found = None
        try:
            doc = json.loads(file.read_bytes())
        except (OSError, ValueError):
            doc = None
        maps = doc.get("mapstr") if isinstance(doc, dict) else None
        current = doc.get("curr_id") if isinstance(doc, dict) else None
        first = None
        for entry in maps if isinstance(maps, list) else []:
            blob = entry.get("map") if isinstance(entry, dict) else None
            try:
                frame = frames.decode(blob) if isinstance(blob, str) else None
            except ValueError:
                continue  # inferred: "decodable" = a full frame (header and pixels), as the synthetic frame needs
            if frame is None:
                continue
            first = first or frame
            if current is not None and str(frame.map_id) == str(current):
                found = frame
                break
        matched = found is not None
        found = found or first
        self._saved = (key, found)
        if found is None:
            log.info("saved map not found in upload /9")
        else:
            log.info("saved map %s (%s)", found.map_id, "curr_id" if matched else "first entry, no curr_id match")
        return found

    def _collect(self, text):
        """PROTOCOL §4.5 step 4: append the frame tail's `tr` to the persisted path unless it already ends with it."""
        try:
            frame = frames.decode(text)
        except ValueError:
            return
        self.live = frame
        sig = (frame.frame_type, tuple(sorted(k[:40] for k in _tail(frame))))
        if sig not in self._tails and len(self._tails) < 64:  # #12: which keys carry the room progress; names only
            self._tails.add(sig)
            log.info("live frame type %s, tail keys %r", sig[0], ",".join(sig[1])[:600])
        tr = _tail(frame).get("tr")  # inferred: padding around the JSON tail is tolerated
        if not (isinstance(tr, str) and tr) or (frame.frame_id, tr) == self._last:
            return  # the same frame again; a straight drive repeats its step in new frames, and those count [#60]
        self._last = frame.frame_id, tr
        done, path, whole = self._pass or "", self.path, frame.frame_type == ord("I")
        if done and path.startswith(done) and not tr.startswith(done):  # an I-frame of the mop pass replaces only that
            new = done + path_mod.join(path[len(done):], tr, whole)
        else:
            new = path_mod.join(path, tr, whole)
        new = path_mod.cut(new, PATH_MAX)
        if new != path:
            self._set_path(new)

    def _task_state(self, items):
        """A task that opens starts a new path, whoever started it (this add-on, a schedule on the robot, its buttons).
        A pause for charging keeps 4.7 open, so the path goes on after it. "Mopping after sweeping" runs as two tasks:
        the mop task opens on the dock shortly after the sweep's completed record and goes on with its path
        [observed upstream, MOVA S70: JustAnotherPU/mova-local-ha#60]."""
        seen = {(it.get("siid"), it.get("piid")): it.get("value") for it in items
                if isinstance(it, dict) and it.get("code", 0) == 0}
        value, now = seen.get(TASK_STATUS), time.time()
        if type(value) is int:
            was, self._task = self._task, value not in (0, 11)
            if self._task and was is False:
                self._opens(now)
        if self._task and self._pass is not None:
            self._pass_at = now
        if self._task and self._mode(seen) == "mopping_after_sweeping":
            self._after = True
        self._check_stored(seen, now)

    def _mode(self, seen):
        return entities.mode({(4, 23): (seen[(4, 23)],)} if (4, 23) in seen else self.cache)

    def _opens(self, now):
        if self._pass is not None:  # the state may go back and forth before the first point of the mop pass
            if self.path == self._pass and abs(now - self._pass_at) < PASS_GAP:
                return
        elif self.path and self._after and self._completed is not None and 0 <= now - self._completed < PASS_GAP \
                and entities.on_dock(self.cache):
            self._pass, self._pass_at = self.path, now  # one mop pass per job
            return
        self.clear_path()

    def _check_stored(self, seen, now):
        """The path an earlier run left is kept while no task is open. With a task open it stays only when it can be
        that task's: last written after the task began (cleaning time 4.2), with 10 minutes to spare."""
        if self._stored is None or self._task is None:
            return
        if self._task:
            minutes = seen.get((4, 2), entities.num(self.cache, (4, 2)))
            if type(minutes) is not int:
                return  # not known yet: a later push decides
            written, old = self._stored
            if now - written > 60 * minutes + 600 and self.path.startswith(old):
                self._set_path(self.path[len(old):])  # what came since the start is this task's
        self._stored = None

    def on_event(self, siid, eiid, arguments):
        """A cleaning record (event 4.1) that says completed: the next task may be the mop pass of the same job."""
        if (siid, eiid) == (4, 1):
            done = any(isinstance(a, dict) and a.get("piid") == 13 and a.get("value") in (1, True) for a in arguments)
            self._completed = time.time() if done else None

    def start_sent(self):
        """The integration's start (2/1) was answered: a new clean, unless a task is open (then it resumed one)."""
        if self._task is not True:
            self.clear_path()

    def synthetic_iframe(self, now=None):
        """A saved-map I-frame the integration accepts as the current map (HA-INTEGRATION §5.2), or None.

        Saved map id and geometry kept; frame id and robot pose from the latest live frame, so the next
        P-frame (frame id + 1) fits; tail ris=2, fsm=1, rpur=1, tr = collected path.
        """
        saved = self.saved_map()
        if saved is None:
            return None
        live = self.live
        tail = _tail(saved)
        tail.update({"ris": 2, "fsm": 1, "rpur": 1, "tr": path_mod.cut(self.path, SYNTHETIC_PATH_MAX)})
        stamp = _tail(live).get("timestamp_ms") if live else None
        # inferred: with no live frame since start (the usual docked case) the header keeps the saved map's
        # own frame id and pose, and timestamp_ms is now; the spec names no source for that case.
        tail["timestamp_ms"] = stamp if type(stamp) is int else int((time.time() if now is None else now) * 1000)
        src = live or saved
        frame = dataclasses.replace(saved, frame_id=src.frame_id, frame_type=ord("I"), robot_x=src.robot_x,
                                    robot_y=src.robot_y, robot_angle=src.robot_angle,
                                    pixels=saved.pixels.translate(_SAVED_TO_FRAME),
                                    tail=json.dumps(tail, separators=(",", ":")).encode())
        return frames.encode(frame)

    def clear_path(self):
        """A new clean starts (a task seen opening)."""
        self._after, self._completed, self._pass, self._stored = False, None, None, None
        self._set_path("")

    def _set_path(self, path):
        old, self.path = self.path, path
        try:
            if old and path.startswith(old):  # the usual case, a live frame every few seconds: add its piece only
                with open(self.store.root / PATH_FILE, "a") as f:
                    f.write(path[len(old):])
            else:
                self.store.write_atomic(PATH_FILE, path.encode())
        except OSError as e:  # never let a disk error stop the push itself
            log.warning("map path not saved: %s", type(e).__name__)

    def push_properties(self, items):
        """PROTOCOL §4.4 step 6: valid get_properties values (code 0, siid not 6) as one properties_changed push."""
        self._task_state(items)
        did = self.broker.did
        params = [{"did": did, "siid": it["siid"], "piid": it["piid"], "value": it["value"]}
                  for it in items if isinstance(it, dict) and it.get("code") == 0 and "value" in it
                  and type(it.get("siid")) is int and type(it.get("piid")) is int and it["siid"] != 6]
        if did is None or not params:
            return
        n = next(self._ids)
        # Envelope as the robot's own pushes (PROTOCOL §4.3): numeric did at the top, string did in params.
        msg = {"id": n, "did": int(did), "data": {"id": n, "method": "properties_changed", "params": params}}
        self.broker.send_to_subscribers(self.topic(), json.dumps(msg, separators=(",", ":")).encode())


def _tail(frame):
    try:
        tail = json.loads(frame.tail.decode("utf-8").strip(" \t\r\n\x00"))
    except (ValueError, UnicodeDecodeError):
        return {}
    return tail if isinstance(tail, dict) else {}
