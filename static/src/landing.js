import { makeNet, startJourney, reroute, at, stoppedFor, fewestCuts, dist } from './engine.js';
import { Scene, sky, canDraw3D, color } from './scene.js';
import { $, $$, load, dayTime, shortTime, long, kms, strip, fullTime } from './common.js';

const root = $('#play'), FROM = 'Lagos', TO = 'Maiduguri', SAFE = 120;
const data = await load(root.dataset.map), net = makeNet(data), C = net.city;
quote();
if (canDraw3D()) game(); else { root.classList.add('flat'); $('#say').textContent = 'Your browser cannot draw the 3D map. The trip planner below still works.'; }

function game() {
  const wide = () => innerWidth >= 900, pad = () => (wide() ? { l: Math.min(560, innerWidth * .38), t: 60, b: 10 } : { t: 160, b: 186 });
  const scene = new Scene($('#map'), net, data, { onTap: tap, pad: pad(), labels: wide() ? 15 : 8 });
  addEventListener('resize', () => { scene.pad = { l: 0, r: 0, t: 0, b: 0, ...pad() }; scene.size(); });
  const open = (road) => [.05, .25, .5, .75, .95].some((f) => far(net.point(road, f))), far = (p) => [FROM, TO].every((c) => dist(p, net.nodes[C[c]]) > SAFE), least = fewestCuts(net, C[FROM], C[TO], open);
  const midnight = Math.floor((Date.now() / 1000 + 3600) / 86400) * 86400 - 3600; let t, star, blocks, floods, over, others = [], n = 0, bubble = 0, plan, was;
  const names = Object.keys(C).slice(0, 50), pick = () => names[Math.random() ** 1.5 * names.length | 0];
  const trip = (at0) => { let a = pick(), b = pick(); while (a === b || dist(net.nodes[C[a]], net.nodes[C[b]]) < 220) b = pick(); return { key: `o${n}`, color: color(n++), j: startJourney(net, C[a], C[b], at0, blocks) }; };
  const paint = () => scene.setTrucks([star, ...others], 'star');

  function begin() {
    t = midnight + 6.2 * 3600; blocks = new Map(); floods = []; over = false; scene.dryAll(); star = { key: 'star', color: '#ffd21f', big: true, j: startJourney(net, C[FROM], C[TO], t) }; plan = star.j.eta;
    others = Array.from({ length: wide() ? 26 : 18 }, () => trip(t - Math.random() * 40000)); paint(); scene.draw(scene.line, star.j.spans); was = 0; root.classList.remove('over'); $('#end').hidden = true; tell('');
  }
  function tap(p) {
    if (over) return; const s = net.snap(...p); if (s.away > 45) return; const spot = net.point(s.road, s.f), here = at(net, star.j, t), me = net.point(here.road, here.f);
    if (!far(spot)) return tell(`The first and last ${SAFE} km are protected. Pick a road further out.`);
    if (dist(spot, me) < 40) return tell('Too close to the truck. Give the driver a chance.');
    if (floods.some((f) => f.road === s.road && Math.abs(f.f - s.f) * net.roads[s.road].km < 40)) return;
    const f = Math.min(.97, Math.max(.03, s.f)), key = floods.length; floods.push({ road: s.road, f }); scene.flood(key, s.road, f, true); root.classList.add('started');
    blocks.set(s.road, [...(blocks.get(s.road) || []), [f, null]]);
    others.forEach((o) => { [o.j] = reroute(net, o.j, t, blocks); });
    const old = star.j, [j, what] = reroute(net, old, t, blocks); star.j = j;
    if (what) { const p2 = at(net, old, t); scene.ghostOf([[p2.road, p2.f, old.spans[p2.i][2]], ...old.spans.slice(p2.i + 1)].filter((x) => x[1] !== x[2])); if (what.did === 'stuck') return finish(false); speak(what.text); route(); tell(''); }
    else tell(`Water near ${net.near(spot)}. The driver was not going that way.`);
    if (navigator.vibrate) navigator.vibrate(18);
  }
  const route = () => { const p = at(net, star.j, t); scene.draw(scene.line, [[p.road, p.f, star.j.spans[p.i][2]], ...star.j.spans.slice(p.i + 1)].filter((s) => s[1] !== s[2])); };
  let said = ''; const tell = (x) => { said = x; clearTimeout(tell.t); if (x) tell.t = setTimeout(() => { said = ''; }, 4200); };
  const talk = $('#talk'), speak = (x) => { talk.textContent = x; talk.classList.add('on'); bubble = 4.6; };
  scene.pin = () => { if (star.pos) { const [x, y] = scene.screen(star.pos, 4), w = talk.offsetWidth / 2 + 10; talk.style.transform = `translate(${Math.min(scene.w - w, Math.max(w, x)).toFixed(1)}px,${y.toFixed(1)}px) translate(-50%,-100%)`; } };
  function finish(arrived) {
    over = true; talk.classList.remove('on'); const used = floods.length, late = (star.j.eta - plan) / 60, box = $('#end'), w = (k) => `${k} flood${k === 1 ? '' : 's'}`;
    $('h2', box).textContent = arrived ? (used ? 'It still got there.' : 'Nobody stopped it.') : 'You stopped it.';
    $('p', box).textContent = arrived ? (used ? `${w(used)}, and the driver arrived ${late > 30 ? `only ${long(late)} late` : 'on time'}. It can be stopped: from the start, ${w(least)} in the right places cut ${TO} off.` : `It drove ${kms(star.j.knots.at(-1)[1])} without trouble. Tap the roads ahead of the yellow truck to flood them.`)
      : used < least ? `${w(used)}. From the start it takes ${least}, so waiting until the truck moved paid off.` : used === least ? `${w(used)}, and that is the fewest possible from the start. Perfect.` : `It took you ${w(used)}. From the start it can be done with ${least}. Look at the rivers.`;
    $('[data-share]', box).dataset.text = arrived ? `I threw ${w(used)} at a truck going from ${FROM} to ${TO} and it still got there. Can you stop it?` : `I stopped a truck between ${FROM} and ${TO} with ${w(used)}. Can you do it with ${least}?`;
    box.hidden = false; root.classList.add('over'); hud();
  }
  function hud() {
    const p = at(net, star.j, t), why = stoppedFor(star.j, t), near = net.near(net.point(p.road, p.f)), left = star.j.knots.at(-1)[1] - p.km;
    $('#clock').textContent = shortTime(t); $('#where').textContent = over && why !== 'there' ? `Stuck near ${near}` : why === 'there' ? `In ${TO}` : why === 'night' ? `Asleep near ${near}` : `Near ${near}`;
    $('#left').textContent = star.j.eta == null ? 'No way through' : why === 'there' ? 'Delivered' : `${kms(left)} to go`; const late = star.j.eta == null ? 0 : (star.j.eta - plan) / 60;
    $('#eta').textContent = star.j.eta == null ? '' : `arrives ${dayTime(star.j.eta)}`; $('#late').textContent = late > 5 ? `+${long(late)}` : ''; $('#count').textContent = floods.length; $('#say').textContent = said || (floods.length ? 'Keep going. Can you cut it off?' : 'Tap a road ahead of the yellow truck.');
  }
  begin(); root.classList.add('ready'); let last = performance.now(), slow = 0;
  const go = (now) => {
    const dt = Math.min(.05, (now - last) / 1000); last = now; requestAnimationFrame(go); if (!scene.seen || document.hidden) return;
    const night = stoppedFor(star.j, t) === 'night'; if (!over) t += dt * (night ? 9600 : 2500); else t += dt * 500;
    others.forEach((o, i) => { if (o.j.eta == null || t > o.j.eta) { others[i] = trip(t); paint(); } });
    if (!over && star.j.eta != null && t >= star.j.eta) finish(true);
    if (bubble > 0 && (bubble -= dt) <= 0) talk.classList.remove('on');
    if ((slow += dt) > .12) { slow = 0; hud(); if (!over && t - was > 5000) { was = t; route(); } const s = sky(t); root.style.setProperty('--top', s.top); root.style.setProperty('--bottom', s.bottom); root.classList.toggle('night', s.night > .5); }
    scene.frame(t, dt);
  };
  requestAnimationFrame(go); $('[data-again]').addEventListener('click', begin); window.lt = { scene, tap, get t() { return t; }, set t(x) { t = x; }, get star() { return star; }, least, net, begin };
}

/* How long will mine take? */
function quote() {
  const a = $('#q-from'), b = $('#q-to'), out = $('#q-out');
  const show = () => {
    const say = $('#q-say'); if (a.value === b.value) { say.textContent = 'Pick two different towns.'; out.replaceChildren(); return; }
    const j = startJourney(net, C[a.value], C[b.value], Date.now() / 1000), nights = j.stops.filter((s) => s[2] === 'night' && s[0] > j.start + 60).length;
    say.textContent = `Leave now and it arrives ${fullTime(j.eta)}.`; $('#q-more').textContent = `${kms(j.knots.at(-1)[1])}${nights ? `, with ${nights} night${nights > 1 ? 's' : ''} parked on the way` : ''}.`; out.replaceChildren(strip(net, j));
  };
  a.addEventListener('change', show); b.addEventListener('change', show); show();
}
$$('[data-share]').forEach((b) => b.addEventListener('click', async () => { const d = { text: b.dataset.text, url: location.origin }; try { if (navigator.share) await navigator.share(d); else { await navigator.clipboard.writeText(`${d.text} ${d.url}`); b.textContent = 'Copied'; setTimeout(() => { b.textContent = 'Challenge a friend'; }, 1800); } } catch { /* closed the share sheet */ } }));
