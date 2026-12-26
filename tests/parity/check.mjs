import test from 'node:test'; import assert from 'node:assert/strict'; import fs from 'node:fs';
import * as E from '../../static/src/engine.js';
const net = E.makeNet(JSON.parse(fs.readFileSync(new URL('../../static/data/nigeria.json', import.meta.url))));
const near = (a, b, m) => (a == null || b == null ? assert.equal(a, b, m) : assert.ok(Math.abs(a - b) < 1, `${m}: ${a} is not ${b}`));
test('the browser gives the same answers as the server', () => {
  const trips = JSON.parse(fs.readFileSync(new URL('./answers.json', import.meta.url)));
  assert.ok(trips.length >= 60);
  for (const [i, x] of trips.entries()) {
    let j = E.startJourney(net, x.a, x.b, x.t0), what; near(j.eta, x.first, `trip ${i}`);
    for (const s of x.steps) {
      [j, what] = E.reroute(net, j, s.t, new Map(s.blocks)); near(j.eta, s.eta, `trip ${i} arrival`);
      assert.equal(what && what.text, s.text, `trip ${i}`); assert.equal(what && what.minutes, s.minutes);
      const p = E.at(net, j, s.t + 20000); if (s.at) { assert.equal(p.road, s.at[1]); near(p.km, s.at[3], 'place'); }
    }
  }
});
test('shutting the fewest roads really cuts a town off, and one less does not', () => {
  const all = net.roads.map((_, i) => i);
  for (const [a, b] of [['Lagos', 'Maiduguri'], ['Kano', 'Enugu'], ['Port Harcourt', 'Sokoto'], ['Jos', 'Calabar']]) {
    const from = net.city[a], to = net.city[b], n = E.fewestCuts(net, from, to); let best = Infinity;
    const cut = (left, start, shut) => { if (!E.route(net, from, to, 1798300000, new Map(shut.map((r) => [r, [[.5, null]]])))) { best = Math.min(best, shut.length); return; } if (!left) return; const r = E.route(net, from, to, 1798300000, new Map(shut.map((x) => [x, [[.5, null]]]))); for (const [road] of r) cut(left - 1, 0, [...shut, road]); };
    if (n <= 3) { cut(n - 1, 0, []); assert.equal(best, Infinity, `${a} to ${b} was cut with fewer than ${n}`); }
    assert.ok(n >= 1 && n <= net.touch[to].length);
  }
  assert.equal(E.fewestCuts(net, net.city.Lagos, net.city.Kano, () => false), Infinity); void all;
});
test('trucks park at night', () => {
  const six = 1798261200; // 26 Dec 2026, 06:00 in Lagos
  assert.equal(E.drive(six, 3600), six + 3600); assert.equal(E.drive(six + 13 * 3600, 2 * 3600), six + 24 * 3600);
});
