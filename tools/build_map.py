"""Builds shipments/data/nigeria.json (and the static copy) from Natural Earth, which is public domain.

    python tools/build_map.py <folder holding the ne_10m_*.json files> <earth-topology.png>

The road file is a set of drawn lines, not a network. This cuts the lines where they cross, joins ends
that nearly touch, puts every city on its nearest road and keeps the one connected network."""
import json, math, sys
from pathlib import Path
import networkx as nx
from shapely.geometry import LineString, Point, shape, box
from shapely.ops import substring, unary_union
from shapely import STRtree

SRC, TOPO = Path(sys.argv[1]), sys.argv[2]
OUT = Path(__file__).resolve().parent.parent
# Cities Natural Earth leaves out, or puts under another name. lon, lat, people (rough, only used to rank labels)
EXTRA = {"Asaba": (6.73, 6.20, 150000), "Yenagoa": (6.27, 4.93, 350000), "Abakaliki": (8.11, 6.32, 300000), "Okene": (6.24, 7.55, 320000),
         "Mokwa": (5.05, 9.29, 60000), "Jebba": (4.83, 9.12, 40000), "Shagamu": (3.65, 6.84, 250000), "Ore": (4.88, 6.75, 60000), "Gboko": (9.00, 7.32, 300000),
         "Hadejia": (10.04, 12.45, 110000), "New Bussa": (4.51, 9.89, 30000), "Ogoja": (8.80, 6.66, 60000), "Auchi": (6.27, 7.07, 100000), "Ikom": (8.71, 5.96, 60000), "Suleja": (7.18, 9.18, 260000)}
RENAME = {"Oshogbo": "Osogbo", "Oturkpo": "Otukpo", "Ife": "Ile-Ife", "Ikare": "Ikare"}
SKIP = {"Kumo", "Opobo", "Koko", "Iwo", "Owo", "Orlu", "Bama", "Ikare"}

# Real highways the road file has no line for. Drawn straight between towns, so only roughly placed.
BY_HAND = [[(7.35, 5.12), (7.71, 5.18), (7.92, 5.03), (8.32, 4.96)],                          # A342/A4: Aba, Ikot Ekpene, Uyo, Calabar
           [(8.32, 4.96), (8.35, 5.45), (8.71, 5.96), (8.80, 6.66)],                          # A4: Calabar, Ikom, Ogoja
           [(7.18, 9.18), (7.33, 9.65), (7.42, 10.1), (7.44, 10.52)]]                         # A2: Suleja, Kaduna
KIND = {"Major Highway": 2, "Road": 1, "Unknown": 0}

def load(n): return json.load(open(SRC / f"{n}.json"))["features"]
def km(a, b):
    p = math.pi / 180; k = math.cos((a[1] + b[1]) / 2 * p)
    return math.hypot((a[0] - b[0]) * k, a[1] - b[1]) * 111.195
def length(c): return sum(km(a, b) for a, b in zip(c, c[1:]))
def lines(g): return [] if g.is_empty else [g] if g.geom_type == "LineString" else [l for p in g.geoms for l in lines(p)] if hasattr(g, "geoms") else []

land = shape(next(f for f in load("ne_10m_admin_0_countries") if f["properties"]["ADMIN"] == "Nigeria")["geometry"])
main = max(land.geoms, key=lambda p: p.area) if land.geom_type == "MultiPolygon" else land
room = land.buffer(0.03)

# 1. cut where lines cross, 2. join ends that nearly touch
raw = []
for f in load("ne_10m_roads"):
    g = shape(f["geometry"])
    if g.intersects(room):
        for l in lines(g.intersection(room)): raw.append((LineString([c[:2] for c in l.coords]), KIND.get(f["properties"]["type"], 0)))
raw += [(LineString(c), 1) for c in BY_HAND]
band = {k: unary_union([l for l, m in raw if m == k]).buffer(0.01) for k in (2, 1)}
def kind(p): return next((k for k in (2, 1) if band[k].contains(p)), 0)
pieces = lines(unary_union([l for l, _ in raw]))
TOL = 0.035
ends = [Point(p.coords[i]) for p in pieces for i in (0, -1)]; tree = STRtree(pieces)
cuts = {}
for e in ends:
    for j in tree.query(e.buffer(TOL)):
        p = pieces[j]; d = p.project(e)
        if p.distance(e) < TOL and 0.02 < d < p.length - 0.02: cuts.setdefault(int(j), set()).add(round(d, 4))
done = []
for j, p in enumerate(pieces):
    at = [0, *sorted(cuts.get(j, ())), p.length]
    done += [substring(p, a, b) for a, b in zip(at, at[1:]) if b - a > 1e-6]
nodes = []
def node(c, tol=TOL):
    best = min(range(len(nodes)), key=lambda i: km(nodes[i], c), default=None)
    if best is not None and km(nodes[best], c) < tol * 111: return best
    nodes.append(c); return len(nodes) - 1
G = nx.MultiGraph()
def add(coords, fast):
    a, b = node(coords[0]), node(coords[-1])
    coords = [nodes[a], *coords[1:-1], nodes[b]]
    if a == b: return
    G.add_edge(a, b, c=coords, start=a, fast=fast)
for l in done: add([tuple(c) for c in l.coords], kind(l.interpolate(0.5, normalized=True)))

# 3. cities
cities = {}
for f in load("ne_10m_populated_places"):
    q = f["properties"]
    if q["ADM0NAME"] == "Nigeria" and q["NAME"] not in SKIP: cities[RENAME.get(q["NAME"], q["NAME"])] = (*f["geometry"]["coordinates"][:2], q["POP_MAX"])
cities.update(EXTRA)
where = {}
G.remove_nodes_from([n for c in list(nx.connected_components(G)) if len(c) < 12 for n in c])
for name, (x, y, pop) in sorted(cities.items(), key=lambda c: -c[1][2]):
    p = Point(x, y); u, v, k, d = min(G.edges(keys=True, data=True), key=lambda e: LineString(e[3]["c"]).distance(p))
    l = LineString(d["c"]); at = l.project(p); away = km((x, y), l.interpolate(at).coords[0])
    if away > 22: print("too far from a road:", name, round(away)); continue
    if at * 105 < 6: n = d["start"]
    elif (l.length - at) * 105 < 6: n = v if d["start"] == u else u
    else:
        a, b = substring(l, 0, at), substring(l, at, l.length); n = len(nodes); nodes.append(b.coords[0])
        far = v if d["start"] == u else u; G.remove_edge(u, v, k)
        G.add_edge(d["start"], n, c=list(a.coords), start=d["start"], fast=d["fast"]); G.add_edge(n, far, c=list(b.coords), start=n, fast=d["fast"])
    if n in where: print("shares a junction:", name, where[n]); continue
    where[n] = name
main_net = max(nx.connected_components(G), key=len); G = G.subgraph(main_net).copy()

# 4. drop dead ends and merge road pieces that only pass through
def tidy():
    again = True
    while again:
        again = False
        for n in list(G.nodes):
            if n in where: continue
            if G.degree(n) <= 1: G.remove_node(n); again = True
            elif G.degree(n) == 2:
                es = list(G.edges(n, keys=True, data=True))
                if len(es) < 2 or es[0][1] == n: continue
                (_, a, k1, d1), (_, b, k2, d2) = es
                if a == b: continue
                c1 = d1["c"] if d1["start"] != n else d1["c"][::-1]; c2 = d2["c"] if d2["start"] == n else d2["c"][::-1]
                G.remove_node(n); G.add_edge(a, b, c=c1 + c2[1:], start=a, fast=round((length(c1) * d1["fast"] + length(c2) * d2["fast"]) / (length(c1) + length(c2)))); again = True
tidy()
for u, v in {(min(u, v), max(u, v)) for u, v in G.edges()}:      # keep only the shorter of two almost equal twins
    ks = sorted(G[u][v], key=lambda k: length(G[u][v][k]["c"]))
    for k in ks[1:]:
        if length(G[u][v][k]["c"]) < 1.25 * length(G[u][v][ks[0]]["c"]): G.remove_edge(u, v, k)
tidy()

order = sorted(G.nodes, key=lambda n: (-(cities[where[n]][2] if n in where else 0), n)); idx = {n: i for i, n in enumerate(order)}
r = lambda c: [round(c[0], 3), round(c[1], 3)]
out = {"nodes": [[*r(nodes[n]), where.get(n, "")] for n in order], "roads": []}
for u, v, d in G.edges(data=True):
    s = LineString(d["c"]).simplify(0.006); e = v if d["start"] == u else u
    out["roads"].append([idx[d["start"]], idx[e], round(length(d["c"]) * 1.07, 1), int(d["fast"]), [x for c in s.coords for x in r(c)]])
out["roads"].sort()
ring = lambda p, t=0.01: [x for c in p.simplify(t).exterior.coords for x in r(c)]
out["land"] = ring(main)
out["states"] = [[f["properties"]["name"].replace("Nassarawa", "Nasarawa"), *[ring(p) for p in (shape(f["geometry"]).geoms if f["geometry"]["type"] == "MultiPolygon" else [shape(f["geometry"])]) if p.area > .02]] for f in load("ne_10m_admin_1_states_provinces") if f["properties"]["admin"] == "Nigeria"]
rivers = []
for f in load("ne_10m_rivers_lake_centerlines"):
    g = shape(f["geometry"]) if f["geometry"] else None
    if g is not None and g.intersects(land):
        for l in lines(g.intersection(main)):
            if l.length > .15: rivers.append([1 if f["properties"]["name"] in ("Niger", "Benue") else 0, [x for c in l.simplify(.008).coords for x in r(c)]])
out["rivers"] = rivers
from PIL import Image
im = Image.open(TOPO).convert("L"); W, H = im.size; x0, x1, y0, y1 = 2.4, 14.9, 4.0, 14.1; gw, gh = 100, 81
t = im.crop((int((x0 + 180) / 360 * W), int((90 - y1) / 180 * H), int((x1 + 180) / 360 * W), int((90 - y0) / 180 * H))).resize((gw, gh), Image.BICUBIC)
out["height"] = {"box": [x0, y0, x1, y1], "w": gw, "h": gh, "d": list(t.tobytes())}
for p in ("shipments/data", "static/data"): (OUT / p).mkdir(parents=True, exist_ok=True); (OUT / p / "nigeria.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
print(len(out["nodes"]), "nodes", len(where), "cities", len(out["roads"]), "roads", (OUT / "static/data/nigeria.json").stat().st_size, "bytes; height", max(out["height"]["d"]))
S = nx.Graph()
for a, b, k, f, _ in out["roads"]: S.add_edge(a, b, w=min(k, S[a][b]["w"]) if S.has_edge(a, b) else k)
N = {n[2]: i for i, n in enumerate(out["nodes"]) if n[2]}
for a, b, real in [("Lagos", "Ibadan", 130), ("Lagos", "Benin City", 320), ("Lagos", "Abuja", 750), ("Abuja", "Kano", 420), ("Lagos", "Kano", 1000), ("Port Harcourt", "Enugu", 240), ("Kano", "Maiduguri", 590), ("Jos", "Abuja", 290), ("Calabar", "Abuja", 760), ("Onitsha", "Lagos", 460), ("Lagos", "Maiduguri", 1650), ("Makurdi", "Abuja", 320), ("Abuja", "Kaduna", 200), ("Calabar", "Uyo", 100), ("Sokoto", "Abuja", 730)]:
    if a in N and b in N:
        d, p = nx.single_source_dijkstra(S, N[a], N[b], weight="w"); print(f"{a}-{b}: {d:.0f} km (real about {real})", [out["nodes"][i][2] for i in p if out["nodes"][i][2]])
