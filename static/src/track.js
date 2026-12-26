import { makeNet, at } from './engine.js';
import { Scene, sky, canDraw3D } from './scene.js';
import { $, load } from './common.js';
const box = $('#one'), { trucks: [k], reports } = JSON.parse($('#map-data').textContent);
if (!canDraw3D()) box.classList.add('flat'); else {
  const raw = await load(box.dataset.map), net = makeNet(raw), small = innerWidth < 700, scene = new Scene($('#map'), net, raw, { controls: true, labels: small ? 8 : 14, pad: { t: small ? 110 : 40, b: 6 } }), t = () => Date.now() / 1000;
  scene.setTrucks([{ ...k, key: k.id, color: '#ffd21f', big: true }], k.id); reports.forEach((r) => scene.flood(r.id, r.road, r.f));
  const p = at(net, k.j, t()); if (p) { scene.draw(scene.line, [[p.road, p.f, k.j.spans[p.i][2]], ...k.j.spans.slice(p.i + 1)].filter((s) => s[1] !== s[2])); setTimeout(() => scene.goto(...net.point(p.road, p.f), 1.55), 900); }
  let last = performance.now(); const go = (n) => { const dt = Math.min(.05, (n - last) / 1000); last = n; requestAnimationFrame(go); if (document.hidden) return; scene.frame(t(), dt); }; requestAnimationFrame(go);
  const s = sky(t()); box.style.setProperty('--top', s.top); box.style.setProperty('--bottom', s.bottom); box.classList.add('ready');
}
