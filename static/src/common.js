import { at, towns, dist } from './engine.js';

export const $ = (q, el = document) => el.querySelector(q), $$ = (q, el = document) => [...el.querySelectorAll(q)];
export const el = (tag, cls = '', text = '') => { const e = document.createElement(tag); if (cls) e.className = cls; if (text !== '') e.textContent = text; return e; };
const f = (o) => new Intl.DateTimeFormat('en-GB', { timeZone: 'Africa/Lagos', ...o });
const clock = f({ hour: '2-digit', minute: '2-digit' }), day = f({ weekday: 'long' }), short = f({ weekday: 'short' }), date = f({ day: 'numeric', month: 'short' });
export const time = (t) => clock.format(t * 1000), dayTime = (t) => `${day.format(t * 1000)} ${time(t)}`, shortTime = (t) => `${short.format(t * 1000)} ${time(t)}`, fullTime = (t) => `${day.format(t * 1000)} ${date.format(t * 1000)}, ${time(t)}`;
export const long = (minutes) => { const m = Math.abs(Math.round(minutes)), h = Math.floor(m / 60); return h >= 48 ? `${Math.round(h / 24)} days` : h >= 3 ? `${Math.round(m / 60)} hours` : h ? `${h} h ${m % 60 ? `${m % 60} min` : ''}`.trim() : `${m} minute${m === 1 ? '' : 's'}`; };
export const kms = (n) => `${Math.round(n).toLocaleString('en-GB')} km`;
export const load = async (url) => (await fetch(url)).json();
export const cookie = (n) => decodeURIComponent((document.cookie.match(`(?:^|; )${n}=([^;]*)`) || [])[1] || '');
export const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': $('[name=csrfmiddlewaretoken]')?.value || cookie('csrftoken') }, body: JSON.stringify(body) });

/* The trip as one strip of road, like the one the server draws in _strip.html. */
export function strip(net, j) {
  const out = [{ kind: 'town', name: net.nodes[j.from][2], t: j.start, km: 0 }], k = j.knots; let done = 0;
  const when = (km) => { for (let i = 1; i < k.length; i++) if (km <= k[i][1] + 1e-6) return k[i][1] === k[i - 1][1] ? k[i - 1][0] : k[i - 1][0] + (k[i][0] - k[i - 1][0]) * (km - k[i - 1][1]) / (k[i][1] - k[i - 1][1]); return k[k.length - 1][0]; };
  for (const [r, f0, f1] of j.spans) { done += Math.abs(f1 - f0) * net.roads[r].km; const n = f1 === 0 || f1 === 1 ? net.nodes[f1 ? net.roads[r].b : net.roads[r].a][2] : ''; if (n) out.push({ kind: 'town', name: n, t: when(done), km: done }); }
  for (const [a, b, why] of j.stops) { const p = at(net, j, a + 1); out.push({ kind: why, name: net.near(net.point(p.road, p.f)), t: a, until: b, km: p.km }); }
  out.sort((a, b) => a.t - b.t || (a.kind === 'town' ? -1 : 1));
  const ol = el('ol', 'strip'); let was = '';
  out.forEach((s, i) => { const li = el('li', s.kind + (i === 0 || i === out.length - 1 ? ' end' : '')), d = short.format(s.t * 1000); li.append(el('time', '', d === was ? time(s.t) : shortTime(s.t)), el('b', '', s.kind === 'town' ? s.name : s.kind === 'night' ? `Sleeps near ${s.name}` : `Waits near ${s.name}`), el('span', '', s.kind === 'town' ? (i ? kms(s.km) : '') : `until ${time(s.until)}`)); was = d; ol.append(li); });
  return ol;
}
export { at, towns, dist };
