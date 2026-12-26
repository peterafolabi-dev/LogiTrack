"""The road brain: where a truck is, when it arrives, and what it does when a road is blocked.

Everything runs on a real map of Nigeria's main roads (shipments/data/nigeria.json, built by tools/build_map.py).
static/src/engine.js is the same logic for the browser. tests/parity checks that both give the same answers,
so change them together.

Words used here
  road    an index into the map's list of roads. A place on it is a fraction, 0 at end A and 1 at end B.
  span    a piece of one road in the direction driven: (road, from fraction, to fraction)
  knot    (time, km driven so far). Between two knots a truck moves steadily, or stands still if km is equal.
  blocks  {road: [(fraction, open again at, or None if nobody knows)]}
Times are Unix seconds. A truck only drives between 05:00 and 20:00 Lagos time, as careful drivers do."""
import heapq
import json
import math
import re
from datetime import datetime, timedelta, timezone as tz
from functools import lru_cache
from pathlib import Path

LAGOS = tz(timedelta(hours=1))
DAY, OPEN, CLOSE, OFFSET = 86400, 5 * 3600, 20 * 3600, 3600
SPEED = {2: 70, 1: 55, 0: 40}  # km an hour: expressway, main road, small road

ALIAS = {
    "ph": "Port Harcourt", "phc": "Port Harcourt", "port-harcourt": "Port Harcourt", "fct": "Abuja", "wuse": "Abuja", "garki": "Abuja",
    "gwagwalada": "Abuja", "kubwa": "Abuja", "ikeja": "Lagos", "lekki": "Lagos", "yaba": "Lagos", "surulere": "Lagos", "apapa": "Lagos",
    "victoria island": "Lagos", "ikorodu": "Lagos", "oshogbo": "Osogbo", "ife": "Ile-Ife", "nnewi": "Onitsha", "oturkpo": "Otukpo",
    "benin": "Benin City", "sagamu": "Shagamu", "ado-ekiti": "Ado Ekiti", "ijebu-ode": "Ijebu Ode",
}


class Net:
    def __init__(self, data):
        self.nodes = data["nodes"]
        self.city = {n[2]: i for i, n in enumerate(self.nodes) if n[2]}
        self.roads, self.touch = [], [[] for _ in self.nodes]
        for i, (a, b, km, kind, flat) in enumerate(data["roads"]):
            line = list(zip(flat[::2], flat[1::2]))
            run = [0.0]
            for p, q in zip(line, line[1:]):
                run.append(run[-1] + dist(p, q))
            self.roads.append((a, b, km, km / SPEED[kind] * 3600, line, run))
            self.touch[a].append((i, 0, 1, b))
            self.touch[b].append((i, 1, 0, a))
        names = {n.lower(): n for n in self.city} | {k: v for k, v in ALIAS.items() if v in self.city}
        self.names = names
        self.pattern = re.compile(r"(?<![\w-])(" + "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True)) + r")(?![\w-])", re.I)

    def point(self, road, f):
        line, run = self.roads[road][4:]
        want = f * run[-1]
        for i in range(1, len(run)):
            if want <= run[i] or i == len(run) - 1:
                k = (want - run[i - 1]) / ((run[i] - run[i - 1]) or 1)
                (x0, y0), (x1, y1) = line[i - 1], line[i]
                return x0 + (x1 - x0) * k, y0 + (y1 - y0) * k

    def near(self, road, f):
        """The town closest to a place on a road."""
        p = self.point(road, f)
        return min(self.city, key=lambda c: dist(p, self.nodes[self.city[c]]))

    def snap(self, lon, lat):
        """The place on a road closest to a point: (road, fraction, km away)."""
        best = (0, 0, 1e9)
        for i, (_, _, _, _, line, run) in enumerate(self.roads):
            for j, (p, q) in enumerate(zip(line, line[1:])):
                k = math.cos(math.radians(lat))
                dx, dy, ex, ey = (q[0] - p[0]) * k, q[1] - p[1], (lon - p[0]) * k, lat - p[1]
                u = max(0, min(1, (dx * ex + dy * ey) / ((dx * dx + dy * dy) or 1)))
                d = dist((lon, lat), (p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u))
                if d < best[2]:
                    best = (i, (run[j] + (run[j + 1] - run[j]) * u) / run[-1], d)
        return best


def dist(p, q):
    k = math.cos(math.radians((p[1] + q[1]) / 2))
    return math.hypot((p[0] - q[0]) * k, p[1] - q[1]) * 111.195


@lru_cache(maxsize=1)
def net():
    return Net(json.loads((Path(__file__).resolve().parent.parent / "data" / "nigeria.json").read_text()))


def place(text):
    """The town an address is in, or None. The last town named wins, because addresses end with it."""
    found = net().pattern.findall(text or "")
    return net().names[found[-1].lower()] if found else None


# --- driving ---------------------------------------------------------------------------------------------

def drive(t, need, stops=None):
    """The time after `need` seconds behind the wheel, starting at t, with every night spent parked."""
    while True:
        day = (t + OFFSET) % DAY
        rest = OPEN - day if day < OPEN else DAY - day + OPEN if day >= CLOSE else 0
        if rest and need > 0:
            if stops is not None:
                stops.append((t, t + rest))
            t += rest
            day = OPEN
        elif rest:
            return t
        left = CLOSE - day
        if need <= left:
            return t + need
        need -= left
        t += left


def ahead(blocks, road, f0, f1):
    """Blocks a truck meets going from f0 to f1, in the order it meets them."""
    return sorted((b for b in blocks.get(road, ()) if (f0 < b[0] <= f1 if f1 > f0 else f1 <= b[0] < f0)), key=lambda b: abs(b[0] - f0))


def brake(road, at, f):
    """Where a truck stops for a block at f: a kilometre before it, so that it is still in front of the truck."""
    gap = min(1 / net().roads[road][2], abs(f - at))
    return f - gap if f > at else f + gap


def cross(t, road, f0, f1, blocks):
    secs = net().roads[road][3]
    at = f0
    for f, until in ahead(blocks, road, f0, f1):
        if until is None:
            return None
        stop = brake(road, at, f)
        t = max(drive(t, abs(stop - at) * secs), until)
        at = stop
    return drive(t, abs(f1 - at) * secs)


def route(start, dest, t0, blocks):
    """The quickest way there, as spans, or None when every way is shut. start is a town's number or (road, fraction)."""
    n, best, came, heap = net(), {}, {}, []

    def reach(t, node, span, before):
        if t is not None and t < best.get(node, math.inf):
            best[node] = t
            came[node] = (span, before)
            heapq.heappush(heap, (t, node))

    if isinstance(start, int):
        reach(t0, start, None, None)
    else:
        road, f = start
        a, b = n.roads[road][:2]
        for node, end in ((a, 0), (b, 1)):
            reach(cross(t0, road, f, end, blocks), node, (road, f, end), None)
    while heap:
        t, node = heapq.heappop(heap)
        if t > best[node]:
            continue
        if node == dest:
            spans = []
            while node is not None:
                span, node = came[node]
                if span and span[1] != span[2]:
                    spans.append(span)
            return spans[::-1]
        for road, f0, f1, other in n.touch[node]:
            reach(cross(t, road, f0, f1, blocks), other, (road, f0, f1), node)
    return None


def walk(spans, t, km, blocks):
    """Drives the spans and writes down when the truck was where: (knots, stops, arrival)."""
    n, knots, stops = net(), [[t, km]], []

    def go(share, road):
        nonlocal t, km
        rests, t0, km0 = [], t, km
        secs, length = n.roads[road][3], n.roads[road][2]
        t = drive(t, share * secs, rests)
        done = 0
        for a, b in rests:
            at = km0 + ((a - t0 - done) / secs) * length
            knots.extend([[a, at], [b, at]])
            stops.append([a, b, "night"])
            done += b - a
        km = km0 + share * length
        knots.append([t, km])

    for road, f0, f1 in spans:
        at = f0
        for f, until in ahead(blocks, road, f0, f1):
            stop = brake(road, at, f)
            go(abs(stop - at), road)
            at = stop
            if until and until > t:
                stops.append([t, until, "wait"])
                t = until
                knots.append([t, km])
        go(abs(f1 - at), road)
    return knots, stops, t


# --- journeys --------------------------------------------------------------------------------------------

def start_journey(origin, dest, t0, blocks=None):
    blocks = blocks or {}
    spans = route(origin, dest, t0, blocks)
    j = {"from": origin, "to": dest, "start": t0, "spans": [], "knots": [[t0, 0]], "stops": [], "eta": None, "log": []}
    if spans is not None:
        _extend(j, spans, t0, 0, blocks)
    j["first_eta"] = j["eta"]
    return j


def _extend(j, spans, t, km, blocks):
    knots, stops, eta = walk(spans, t, km, blocks)
    j["spans"] += [list(s) for s in spans]
    j["knots"] += knots[1:]
    j["stops"] += stops
    j["eta"] = eta


def at(j, t):
    """Where a journey is at time t: (span number, road, fraction, km). None before a road was ever found."""
    knots = j["knots"]
    km = knots[-1][1]
    if t <= knots[0][0]:
        km = 0
    else:
        for (t0, k0), (t1, k1) in zip(knots, knots[1:]):
            if t <= t1:
                km = k0 + (k1 - k0) * ((t - t0) / ((t1 - t0) or 1))
                break
    done, n = 0, net()
    for i, (road, f0, f1) in enumerate(j["spans"]):
        length = abs(f1 - f0) * n.roads[road][2]
        if km <= done + length or i == len(j["spans"]) - 1:
            return i, road, f0 + (f1 - f0) * min(1, (km - done) / (length or 1)), km
        done += length
    return None


def towns(spans):
    """Named towns a list of spans passes through."""
    n, out = net(), []
    for road, f0, f1 in spans:
        for f in (f0, f1):
            if f in (0, 1):
                name = n.nodes[n.roads[road][0 if f == 0 else 1]][2]
                if name and name not in out[-1:]:
                    out.append(name)
    return out


def reroute(j, t, blocks):
    """The journey after the roads change at time t. Returns (new journey, what the driver did or None)."""
    if j["eta"] is not None and t >= j["eta"]:
        return j, None
    here = at(j, t) if t > j["start"] else None
    new = {**j, "spans": [], "knots": [[j["start"], 0]], "stops": [], "log": list(j["log"])}
    if here:
        i, road, f, km = here
        new["spans"] = [list(s) for s in j["spans"][:i]] + ([[road, j["spans"][i][1], f]] if f != j["spans"][i][1] else [])
        new["knots"] = [k for k in j["knots"] if k[0] < t] + [[t, km]]
        new["stops"] = [[a, min(b, t), why] for a, b, why in j["stops"] if a < t]
        begin, old_rest = ((road, f) if 0 < f < 1 else net().roads[road][int(f)]), [[road, f, j["spans"][i][2]]] + j["spans"][i + 1:]
        if not 0 < f < 1:
            begin = net().roads[road][0 if f == 0 else 1]
        where = net().near(road, f)
    else:
        km, begin, old_rest, where = 0, j["from"], j["spans"], net().nodes[j["from"]][2]
        t = max(t, j["start"])
        new["knots"] = [[j["start"], 0], [t, 0]] if t > j["start"] else [[j["start"], 0]]
    spans = route(begin, j["to"], t, blocks)
    if spans is None:
        new["eta"] = None
        if j["eta"] is None:
            return j, None
        what = {"did": "stuck", "text": f"Every road is shut. Waiting near {where}.", "minutes": None}
    else:
        _extend(new, spans, t, km, blocks)
        minutes = None if j["eta"] is None else round((new["eta"] - j["eta"]) / 60)
        same = [s[0] for s in spans] == [s[0] for s in old_rest if s[1] != s[2]]
        if same and minutes is not None and abs(minutes) < 1:
            return j, None
        waits = [s for s in new["stops"] if s[2] == "wait" and s[1] > t]
        fresh = [c for c in towns(spans)[:-1] if c not in towns(old_rest)]
        via = f"through {fresh[len(fresh) // 2]}" if fresh else "by another road"
        back = here and old_rest and spans and spans[0][0] == old_rest[0][0] and (spans[0][2] > spans[0][1]) != (old_rest[0][2] > old_rest[0][1])
        if j["eta"] is None:
            what = {"did": "moving", "text": f"A road is open again. Moving from {where}."}
        elif waits:
            what = {"did": "wait", "text": f"Waiting for the road to open. That is quicker than going round."}
        elif same:
            what = {"did": "clear", "text": "The road ahead is clear."}
        elif back:
            what = {"did": "back", "text": f"Turned back near {where}. Now going {via}."}
        else:
            what = {"did": "round", "text": f"Now going {via}."}
        what["minutes"] = minutes
    new["log"].append([t, what["text"], what["minutes"]])
    return new, what


def check_in(j, town, t, blocks):
    """The driver says they are in a town now. The past is redrawn to end there and the rest is worked out again."""
    n = net()
    start = min(j["start"], t - 1)
    new = {**j, "start": start, "spans": [], "stops": [], "knots": [[start, 0]], "log": list(j["log"])}
    gone = [] if town == j["from"] else route(j["from"], town, j["start"], {}) or []
    km = sum(abs(f1 - f0) * n.roads[r][2] for r, f0, f1 in gone)
    new["spans"] = [list(s) for s in gone]
    new["knots"].append([t, km])
    rest = [] if town == j["to"] else route(town, j["to"], t, blocks)
    new["eta"] = None
    if rest is not None:
        _extend(new, rest, t, km, blocks)
    new["log"].append([t, f"Checked in at {n.nodes[town][2]}.", None if new["eta"] is None or j["eta"] is None else round((new["eta"] - j["eta"]) / 60)])
    return new


# --- planning --------------------------------------------------------------------------------------------

def km_of(spans):
    return sum(abs(f1 - f0) * net().roads[r][2] for r, f0, f1 in spans)


@lru_cache(maxsize=4096)
def distance(a, b):
    """Km between two towns with every road open."""
    best, heap = {a: 0}, [(0, a)]
    while heap:
        d, node = heapq.heappop(heap)
        if node == b:
            return d
        if d > best[node]:
            continue
        for road, _, _, other in net().touch[node]:
            e = d + net().roads[road][2]
            if e < best.get(other, math.inf):
                best[other] = e
                heapq.heappush(heap, (e, other))
    return math.inf


def leave_by(origin, dest, due, blocks=None):
    """The latest a truck can leave and still be there by `due`, to the minute, or None if ten days is not enough."""
    def arrives(t):
        spans = route(origin, dest, t, blocks or {})
        return math.inf if spans is None else walk(spans, t, 0, blocks or {})[2]

    low, high = due - 10 * DAY, due
    if arrives(low) > due:
        return None
    while high - low > 60:
        mid = (low + high) / 2
        low, high = (mid, high) if arrives(mid) <= due else (low, mid)
    return int(low)


def share_trucks(parcels, slack=1.15):
    """Groups waiting parcels that can ride together. parcels: [(key, from, to)]. One truck visits the towns in order
    of distance; a parcel joins only while that trip stays within 15% of the drive to its furthest town."""
    out, left = [], {}
    for key, a, b in parcels:
        if a != b:
            left.setdefault(a, []).append((distance(a, b), key, b))
    for a, items in left.items():
        items.sort(reverse=True)
        while items:
            far = items.pop(0)
            group, trip = [far], [far[2]]
            for item in list(items):
                stops = sorted({*trip, item[2]}, key=lambda c: distance(a, c))
                if sum(distance(p, q) for p, q in zip([a, *stops], stops)) <= far[0] * slack:
                    trip = stops
                    group.append(item)
                    items.remove(item)
            if len(group) > 1:
                km = sum(distance(p, q) for p, q in zip([a, *trip], trip))
                out.append({"keys": [g[1] for g in group], "from": a, "stops": trip, "km": round(km), "apart": round(sum(g[0] for g in group))})
    return sorted(out, key=lambda g: g["km"] - g["apart"])


def say_time(t):
    d = datetime.fromtimestamp(t, LAGOS)
    return f"{d:%A} {d.day} {d:%b}, {d:%H:%M}"
