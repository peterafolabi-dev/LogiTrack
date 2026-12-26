/* The road brain for the browser. The same logic as shipments/services/roads.py; tests/parity checks that they agree.
   See that file for what road, span, knot and blocks mean. blocks here is a Map: road -> [[fraction, until|null]]. */
const DAY = 86400, OPEN = 5 * 3600, CLOSE = 20 * 3600, OFFSET = 3600, SPEED = { 2: 70, 1: 55, 0: 40 };
const mod = (a, b) => ((a % b) + b) % b;
export const dist = (p, q) => Math.hypot((p[0] - q[0]) * Math.cos((p[1] + q[1]) * Math.PI / 360), p[1] - q[1]) * 111.195;

export function makeNet(data) {
  const nodes = data.nodes, city = {}, roads = [], touch = nodes.map(() => []);
  nodes.forEach((n, i) => { if (n[2]) city[n[2]] = i; });
  data.roads.forEach(([a, b, km, kind, flat], i) => {
    const line = [], run = [0];
    for (let k = 0; k < flat.length; k += 2) line.push([flat[k], flat[k + 1]]);
    for (let k = 1; k < line.length; k++) run.push(run[k - 1] + dist(line[k - 1], line[k]));
    roads.push({ a, b, km, kind, secs: km / SPEED[kind] * 3600, line, run });
    touch[a].push([i, 0, 1, b]); touch[b].push([i, 1, 0, a]);
  });
  const net = { nodes, city, roads, touch };
  net.point = (road, f) => {
    const { line, run } = roads[road], want = f * run[run.length - 1];
    let i = 1; while (i < run.length - 1 && want > run[i]) i++;
    const k = (want - run[i - 1]) / ((run[i] - run[i - 1]) || 1), p = line[i - 1], q = line[i];
    return [p[0] + (q[0] - p[0]) * k, p[1] + (q[1] - p[1]) * k];
  };
  net.near = (p) => { let best = '', d = 1e9; for (const c in city) { const e = dist(p, nodes[city[c]]); if (e < d) { d = e; best = c; } } return best; };
  net.snap = (lon, lat) => {
    let best = { road: 0, f: 0, away: 1e9 }; const c = Math.cos(lat * Math.PI / 180);
    roads.forEach(({ line, run }, road) => {
      for (let j = 1; j < line.length; j++) {
        const p = line[j - 1], q = line[j], dx = (q[0] - p[0]) * c, dy = q[1] - p[1], ex = (lon - p[0]) * c, ey = lat - p[1];
        const u = Math.max(0, Math.min(1, (dx * ex + dy * ey) / ((dx * dx + dy * dy) || 1)));
        const away = dist([lon, lat], [p[0] + (q[0] - p[0]) * u, p[1] + (q[1] - p[1]) * u]);
        if (away < best.away) best = { road, f: (run[j - 1] + (run[j] - run[j - 1]) * u) / run[run.length - 1], away };
      }
    });
    return best;
  };
  return net;
}

export function drive(t, need, stops) {
  for (;;) {
    let day = mod(t + OFFSET, DAY);
    const rest = day < OPEN ? OPEN - day : day >= CLOSE ? DAY - day + OPEN : 0;
    if (rest && need > 0) { if (stops) stops.push([t, t + rest]); t += rest; day = OPEN; } else if (rest) return t;
    const left = CLOSE - day;
    if (need <= left) return t + need;
    need -= left; t += left;
  }
}
const ahead = (blocks, road, f0, f1) => (blocks.get(road) || []).filter(([f]) => (f1 > f0 ? f0 < f && f <= f1 : f1 <= f && f < f0)).sort((a, b) => Math.abs(a[0] - f0) - Math.abs(b[0] - f0));
const brake = (net, road, at, f) => { const gap = Math.min(1 / net.roads[road].km, Math.abs(f - at)); return f > at ? f - gap : f + gap; };
function cross(net, t, road, f0, f1, blocks) {
  const { secs } = net.roads[road]; let at = f0;
  for (const [f, until] of ahead(blocks, road, f0, f1)) { if (until == null) return null; const stop = brake(net, road, at, f); t = Math.max(drive(t, Math.abs(stop - at) * secs), until); at = stop; }
  return drive(t, Math.abs(f1 - at) * secs);
}

/* A small binary heap of [time, node]. */
function heap() {
  const h = [];
  return {
    get size() { return h.length; },
    push(x) { let i = h.push(x) - 1; while (i) { const p = (i - 1) >> 1; if (h[p][0] <= h[i][0]) break; [h[p], h[i]] = [h[i], h[p]]; i = p; } },
    pop() {
      const top = h[0], last = h.pop();
      if (h.length) { h[0] = last; for (let i = 0; ;) { let s = i; for (const c of [2 * i + 1, 2 * i + 2]) if (c < h.length && h[c][0] < h[s][0]) s = c; if (s === i) break; [h[s], h[i]] = [h[i], h[s]]; i = s; } }
      return top;
    },
  };
}

export function route(net, start, dest, t0, blocks) {
  const best = new Map(), came = new Map(), h = heap();
  const reach = (t, node, span, before) => { if (t != null && t < (best.get(node) ?? Infinity)) { best.set(node, t); came.set(node, [span, before]); h.push([t, node]); } };
  if (typeof start === 'number') reach(t0, start, null, null);
  else { const [road, f] = start, { a, b } = net.roads[road]; for (const [node, end] of [[a, 0], [b, 1]]) reach(cross(net, t0, road, f, end, blocks), node, [road, f, end], null); }
  while (h.size) {
    let [t, node] = h.pop();
    if (t > best.get(node)) continue;
    if (node === dest) {
      const spans = [];
      while (node != null) { const [span, before] = came.get(node); if (span && span[1] !== span[2]) spans.push(span); node = before; }
      return spans.reverse();
    }
    for (const [road, f0, f1, other] of net.touch[node]) reach(cross(net, t, road, f0, f1, blocks), other, [road, f0, f1], node);
  }
  return null;
}

export function walk(net, spans, t, km, blocks) {
  const knots = [[t, km]], stops = [];
  const go = (share, road) => {
    const rests = [], t0 = t, km0 = km, { secs, km: length } = net.roads[road]; let done = 0;
    t = drive(t, share * secs, rests);
    for (const [a, b] of rests) { const at = km0 + (a - t0 - done) / secs * length; knots.push([a, at], [b, at]); stops.push([a, b, 'night']); done += b - a; }
    km = km0 + share * length; knots.push([t, km]);
  };
  for (const [road, f0, f1] of spans) {
    let at = f0;
    for (const [f, until] of ahead(blocks, road, f0, f1)) { const stop = brake(net, road, at, f); go(Math.abs(stop - at), road); at = stop; if (until && until > t) { stops.push([t, until, 'wait']); t = until; knots.push([t, km]); } }
    go(Math.abs(f1 - at), road);
  }
  return { knots, stops, eta: t };
}

function extend(net, j, spans, t, km, blocks) { const w = walk(net, spans, t, km, blocks); j.spans.push(...spans); j.knots.push(...w.knots.slice(1)); j.stops.push(...w.stops); j.eta = w.eta; }

export function startJourney(net, from, to, t0, blocks = new Map()) {
  const j = { from, to, start: t0, spans: [], knots: [[t0, 0]], stops: [], eta: null }, spans = route(net, from, to, t0, blocks);
  if (spans) extend(net, j, spans, t0, 0, blocks);
  j.first_eta = j.eta; return j;
}

/* Where a journey is at time t: { i, road, f, km, dir }. dir is 1 going from end A to end B. */
export function at(net, j, t) {
  const k = j.knots; let km = k[k.length - 1][1];
  if (t <= k[0][0]) km = 0;
  else for (let i = 1; i < k.length; i++) if (t <= k[i][0]) { km = k[i - 1][1] + (k[i][1] - k[i - 1][1]) * ((t - k[i - 1][0]) / ((k[i][0] - k[i - 1][0]) || 1)); break; }
  let done = 0;
  for (let i = 0; i < j.spans.length; i++) {
    const [road, f0, f1] = j.spans[i], length = Math.abs(f1 - f0) * net.roads[road].km;
    if (km <= done + length || i === j.spans.length - 1) return { i, road, f: f0 + (f1 - f0) * Math.min(1, (km - done) / (length || 1)), km, dir: f1 > f0 ? 1 : -1 };
    done += length;
  }
  return null;
}
export const stoppedFor = (j, t) => { const s = j.stops.find(([a, b]) => t >= a && t < b); return s ? s[2] : j.eta == null ? 'stuck' : t >= j.eta ? 'there' : t < j.start ? 'soon' : ''; };

export function towns(net, spans) {
  const out = [];
  for (const [road, f0, f1] of spans) for (const f of [f0, f1]) if (f === 0 || f === 1) { const n = net.nodes[f === 0 ? net.roads[road].a : net.roads[road].b][2]; if (n && n !== out[out.length - 1]) out.push(n); }
  return out;
}

export function reroute(net, j, t, blocks) {
  if (j.eta != null && t >= j.eta) return [j, null];
  const here = t > j.start ? at(net, j, t) : null, next = { ...j, spans: [], knots: [[j.start, 0]], stops: [] };
  let km = 0, begin = j.from, old = j.spans, where = net.nodes[j.from][2];
  if (here) {
    const { i, road, f } = here, s = j.spans[i]; km = here.km;
    next.spans = [...j.spans.slice(0, i), ...(f !== s[1] ? [[road, s[1], f]] : [])];
    next.knots = [...j.knots.filter((k) => k[0] < t), [t, km]];
    next.stops = j.stops.filter((x) => x[0] < t).map(([a, b, why]) => [a, Math.min(b, t), why]);
    begin = f > 0 && f < 1 ? [road, f] : f === 0 ? net.roads[road].a : net.roads[road].b;
    old = [[road, f, s[2]], ...j.spans.slice(i + 1)]; where = net.near(net.point(road, f));
  } else { t = Math.max(t, j.start); if (t > j.start) next.knots.push([t, 0]); }
  const spans = route(net, begin, j.to, t, blocks);
  if (!spans) { next.eta = null; return j.eta == null ? [j, null] : [next, { did: 'stuck', where, text: `Every road is shut. Waiting near ${where}.`, minutes: null }]; }
  extend(net, next, spans, t, km, blocks);
  const minutes = j.eta == null ? null : Math.round((next.eta - j.eta) / 60), rest = old.filter((s) => s[1] !== s[2]);
  const same = spans.length === rest.length && spans.every((s, i) => s[0] === rest[i][0]);
  if (same && minutes != null && Math.abs(minutes) < 1) return [j, null];
  const had = towns(net, old), fresh = towns(net, spans).slice(0, -1).filter((c) => !had.includes(c)), via = fresh.length ? `through ${fresh[fresh.length >> 1]}` : 'by another road';
  const back = here && spans.length && old.length && spans[0][0] === old[0][0] && (spans[0][2] > spans[0][1]) !== (old[0][2] > old[0][1]);
  const what = j.eta == null ? { did: 'moving', text: `A road is open again. Moving from ${where}.` }
    : next.stops.some((s) => s[2] === 'wait' && s[1] > t) ? { did: 'wait', text: 'Waiting for the road to open. That is quicker than going round.' }
      : same ? { did: 'clear', text: 'The road ahead is clear.' }
        : back ? { did: 'back', text: `Turned back near ${where}. Now going ${via}.` } : { did: 'round', text: `Now going ${via}.` };
  return [next, { ...what, minutes, where, via }];
}

/* The fewest roads that must be shut to cut one place off from another. `open(road)` says which roads may be shut;
   the others count as unbreakable. By the max-flow min-cut theorem this is the number of ways through that share no road. */
export function fewestCuts(net, from, to, can = () => true) {
  const flow = new Map(), key = (r, d) => r * 2 + d; let cuts = 0;
  const room = (r, d) => (can(r) ? 1 : 99) - (flow.get(key(r, d)) || 0) + (flow.get(key(r, 1 - d)) || 0);
  for (;;) {
    const came = new Map([[from, null]]), line = [from];
    while (line.length && !came.has(to)) { const n = line.shift(); for (const [r, f0, , o] of net.touch[n]) if (!came.has(o) && room(r, f0) > 0) { came.set(o, [r, f0, n]); line.push(o); } }
    if (!came.has(to)) return cuts;
    let push = 99; for (let n = to; came.get(n); n = came.get(n)[2]) push = Math.min(push, room(came.get(n)[0], came.get(n)[1]));
    if (push >= 99) return Infinity;
    for (let n = to; came.get(n); n = came.get(n)[2]) { const [r, d] = came.get(n), back = flow.get(key(r, 1 - d)) || 0, undo = Math.min(back, push); flow.set(key(r, 1 - d), back - undo); flow.set(key(r, d), (flow.get(key(r, d)) || 0) + push - undo); }
    cuts += push;
  }
}
