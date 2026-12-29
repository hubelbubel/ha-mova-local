"""The path a robot drove: the `tr` string of a map frame's tail (PROTOCOL §4.5, §7). Pure, standard library only.

`tr` is a run of tokens: `S`, `W` or `M` with an absolute position starts a new line (S sweeping, W sweeping and
mopping, M mopping), `L` with an offset continues the line, `l` with an absolute position too [T dreame/map.py: path decoding, types.py
PathType]. Robot
millimetres. Live frames carry the new piece only (forward.py joins them), an I-frame and a stored history map the
whole path so far.
"""
import math
import re

TOKEN = re.compile(r"([SWMLl])(-?\d{1,6}),(-?\d{1,6})")
TYPES = {"S": "sweep", "W": "sweep_and_mop", "M": "mop"}
MAX_POINTS = 40_000  # [inferred] a cap on what one answer holds; a whole house is a few thousand points


def join(path, tr, whole=False):
    """path with a frame's `tr` added. whole: the frame carries the whole path so far (an I-frame), which replaces
    what was collected, unless that already holds it."""
    if not tr or (whole and path.endswith(tr)):
        return path
    if whole and TOKEN.match(tr) and tr[0] not in "Ll":
        return path if tr in path else tr
    return path + tr


def cut(path, limit):
    """The end of path, at most limit characters. A token cut in half, and offsets without their start, are left to
    parse(), which skips both."""
    return path[-limit:]


def parse(tr):
    """[{"type": "sweep" | "mop" | "sweep_and_mop", "points": [[x, y], ...]}]. Tokens before the first absolute
    position are skipped (their start is unknown). Never raises."""
    out, x, y, n = [], 0, 0, 0
    for op, dx, dy in TOKEN.findall(tr if isinstance(tr, str) else ""):
        if op not in "Ll":
            x, y = int(dx), int(dy)
            out.append({"type": TYPES[op], "points": [[x, y]]})
        elif out:
            x, y = (int(dx), int(dy)) if op == "l" else (x + int(dx), y + int(dy))
            out[-1]["points"].append([x, y])
        else:
            continue
        n += 1
        if n >= MAX_POINTS:
            break
    return out


def length(segments):
    """Metres driven along the segments, one decimal."""
    return round(sum(math.dist(a, b) for s in segments for a, b in zip(s["points"], s["points"][1:])) / 1000, 1)
