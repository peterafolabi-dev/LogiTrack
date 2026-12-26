import { makeNet, at, stoppedFor } from './engine.js';
import { Scene, sky, canDraw3D, color } from './scene.js';
import { $, $$, el, load, post, time, dayTime, long, kms } from './common.js';

const desk = $('#desk'); if (desk && !desk.hidden) run();
async function run() {
  const raw = await load(desk.dataset.map), net = makeNet(raw); let data = JSON.parse($('#map-data').textContent), trucks = [], star = null, picking = false, spot = null, playing = false, scene = null;
  const range = $('#ahead'), now = () => Date.now() / 1000, t = () => now() + range.value * 3600;
  const say = (j, at0) => { const p = at(net, j, at0), why = stoppedFor(j, at0); if (!p) return 'No road found'; const near = net.near(net.point(p.road, p.f)); return { night: `Parked for the night near ${near}`, wait: `Waiting near ${near} for the road to open`, stuck: `Every road is shut. Waiting near ${near}`, there: `Reaches ${net.nodes[j.to][2]} by ${dayTime(j.eta)}`, soon: `Leaves ${near} soon` }[why] || `Near ${near}, moving`; };
  if (canDraw3D()) scene = new Scene($('#map'), net, raw, { controls: true, onTap, labels: innerWidth < 700 ? 8 : 16, pad: innerWidth < 700 ? { t: 96, b: 4 } : { t: 40, b: 10 } }); else desk.classList.add('flat');
  function fresh() {
    trucks = data.trucks.map((k, i) => ({ ...k, key: k.id, color: color(i), face: trucks.find((o) => o.id === k.id)?.face })); if (scene) { scene.setTrucks(trucks, star); const live = new Set(data.reports.map((r) => r.id)); for (const k of [...scene.floods.keys()]) if (!live.has(k)) scene.dry(k); data.reports.forEach((r) => scene.flood(r.id, r.road, r.f, r.fresh)); }
    const late = trucks.filter((k) => k.late).length; $('#sum').textContent = `${trucks.length} on the road`; $('#sub').textContent = trucks.length ? (late ? `${late} will miss ${late > 1 ? 'their' : 'its'} promised time.` : 'All will arrive when promised.') : 'Mark a parcel as on the road and its truck appears here.';
    const box = $('#reports'), ul = $('ul', box); box.hidden = !data.reports.length; ul.replaceChildren(...data.reports.map((r) => { const li = el('li'), b = el('button', 'btn line', 'Open again'); b.type = 'button'; b.onclick = async () => { b.disabled = true; const res = await post(desk.dataset.open.replace('/0/', `/${r.id}/`), {}); if (res.ok) changed(await res.json(), 'The road is open again'); else b.disabled = false; }; li.append(el('div'), b); li.firstChild.append(el('b', '', r.name), el('span', '', r.until ? `Should open ${dayTime(r.until)}` : 'Nobody knows when it opens')); return li; }));
    words();
  }
  function words() { trucks.forEach((k) => { const li = $(`[data-truck="${k.id}"] [data-say]`); if (li) li.textContent = `${say(k.j, now())}. ${k.j.eta ? `Arrives ${dayTime(k.j.eta)}.` : ''}`; }); }
  function changed(res, title) {
    const old = new Set(data.reports.map((r) => r.id)), sel = trucks.find((k) => k.id === star); data = res.map; data.reports.forEach((r) => { r.fresh = !old.has(r.id) && r.kind === 'flood'; });
    if (sel && scene) scene.ghostOf(rest(sel.j)); fresh(); if (star) select(star, false);
    const box = $('#did'), n = res.did.length; box.hidden = false; $('h2', box).textContent = n ? `${title}. ${n} driver${n > 1 ? 's' : ''} changed plans.` : `${title}. Nobody had to change.`;
    $('ol', box).replaceChildren(...res.did.map((d) => { const li = el('li'), k = trucks.find((x) => x.id === d.id), a = el('a', '', ''); a.href = k ? k.url : '#'; a.append(el('b', '', d.driver || d.tracking_number), el('span', '', d.text), el('em', d.late ? 'late' : '', d.minutes == null ? 'No arrival time' : d.minutes > 4 ? `${long(d.minutes)} later` : d.minutes < -4 ? `${long(d.minutes)} earlier` : 'Same time')); li.append(a); return li; }));
    box.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  }
  const rest = (j) => { const p = at(net, j, now()); return p ? [[p.road, p.f, j.spans[p.i][2]], ...j.spans.slice(p.i + 1)].filter((s) => s[1] !== s[2]) : []; };
  function select(id, fly = true) {
    star = id; const k = trucks.find((x) => x.id === id), tag = $('#tag'); if (!k) { star = null; tag.hidden = true; scene.star = null; scene.draw(scene.line, []); return; }
    scene.star = id; scene.draw(scene.line, rest(k.j)); tag.hidden = false; const a = el('a', '', 'Open'); a.href = k.url; const x = el('button', '', '×'); x.type = 'button'; x.setAttribute('aria-label', 'Close'); x.onclick = () => select(null);
    tag.replaceChildren(el('b', '', `${k.driver ? `${k.driver} with ` : ''}${k.who}'s parcel`), el('span', '', ''), a, x); told(); if (fly) { const p = at(net, k.j, t()); if (p) scene.goto(...net.point(p.road, p.f), 2); }
  }
  const told = () => { const k = trucks.find((x) => x.id === star); if (k) $('#tag span').textContent = `${say(k.j, t())}. ${k.j.eta && t() < k.j.eta ? `Arrives ${dayTime(k.j.eta)}.` : ''}`; };
  function onTap(p, truck) {
    if (picking) { const s = net.snap(...p); if (s.away > 38) return; spot = net.point(s.road, s.f); $('#sheet-name').textContent = `The road near ${net.near(spot)}`; $('#sheet').hidden = false; pick(false); scene.dry('new'); scene.flood('new', s.road, s.f); scene.goto(...spot, 2.4); $('#sheet').scrollIntoView({ block: 'nearest', behavior: 'smooth' }); return; }
    select(truck ? truck.id : null, !!truck);
  }
  const pick = (on) => { picking = on; $('#hint').hidden = !on; desk.classList.toggle('picking', on); $('#block').textContent = on ? 'Cancel' : 'Report a road'; };
  $('#block').addEventListener('click', () => { $('#sheet').hidden = true; scene?.dry('new'); pick(!picking); if (picking) $('.sky').scrollIntoView({ block: 'start', behavior: 'smooth' }); });
  $('#cancel').addEventListener('click', () => { $('#sheet').hidden = true; scene.dry('new'); });
  $('#sheet').addEventListener('submit', async (e) => { e.preventDefault(); const f = new FormData(e.target), b = $('.btn', e.target); b.disabled = true; const res = await post(desk.dataset.report, { lon: spot[0], lat: spot[1], kind: f.get('kind'), hours: f.get('hours') || null }).catch(() => null); b.disabled = false; if (!res || !res.ok) { $('#sheet-name').textContent = 'That did not save. Try again.'; return; } const j = await res.json(); $('#sheet').hidden = true; scene.dry('new'); changed(j, j.report.name); $('.sky').scrollIntoView({ block: 'start', behavior: 'smooth' }); });
  $$('#moving [data-truck]').forEach((li) => li.addEventListener('pointerenter', (e) => { if (e.pointerType === 'mouse' && scene) select(+li.dataset.truck); }));
  $('#play').addEventListener('click', () => { playing = !playing; if (playing && +range.value >= 71.9) range.value = 0; desk.classList.toggle('playing', playing); $('#play').setAttribute('aria-label', playing ? 'Stop' : 'Play the next three days'); });
  range.addEventListener('input', () => { playing = false; desk.classList.remove('playing'); });
  const when = () => { $('#when').textContent = range.value < .05 ? `Now, ${time(now())}` : `${dayTime(t())}`; range.style.setProperty('--at', `${range.value / 72 * 100}%`); told(); };
  fresh(); when(); if (!scene) return; let last = performance.now(), slow = 1, minute = 0;
  const go = (n) => { const dt = Math.min(.05, (n - last) / 1000); last = n; requestAnimationFrame(go); if (document.hidden || !scene.seen) return; if (playing) { range.value = +range.value + dt * 2.2; if (range.value >= 72) { playing = false; desk.classList.remove('playing'); } } if ((slow += dt) > .12) { slow = 0; when(); const s = sky(t()); desk.style.setProperty('--top', s.top); desk.style.setProperty('--bottom', s.bottom); } if ((minute += dt) > 30) { minute = 0; words(); } scene.frame(t(), dt); };
  requestAnimationFrame(go); desk.classList.add('ready'); window.dp = { scene, net, onTap, pick, select, get data() { return data; } }; void kms;
}
