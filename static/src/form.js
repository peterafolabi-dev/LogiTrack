import { makeNet } from './engine.js';
import { $, load, strip, fullTime, kms } from './common.js';
const form = $('#new'), a = $('#id_origin'), b = $('#id_destination'), due = $('#id_sla_due_at'), say = $('#q-say'), leave = $('#q-leave'), out = $('#q-out'); let net, wait, turn = 0;
const show = async () => {
  if (!a.value.trim() || !b.value.trim()) return; const mine = ++turn, q = new URLSearchParams({ from: a.value, to: b.value, due: due.value }), r = await fetch(`${form.dataset.quote}?${q}`).catch(() => null); if (!r || !r.ok || mine !== turn) return; const d = await r.json(); leave.hidden = true;
  if (!d.ok) { say.textContent = `End the ${d.missing === 'origin' ? '"From"' : '"To"'} address with a town, like "Kano", to see the trip.`; out.replaceChildren(); return; }
  net ||= makeNet(await load(form.dataset.map)); if (d.journey.eta == null) { say.textContent = 'Every road between them is blocked right now.'; out.replaceChildren(); return; }
  say.textContent = `${kms(d.journey.knots.at(-1)[1])}. If it leaves now it arrives ${fullTime(d.journey.eta)}.`; out.replaceChildren(strip(net, d.journey));
  if (due.value) { leave.hidden = false; const late = d.leave_by == null || d.leave_by < Date.now() / 1000; leave.className = late ? 'warn' : 'good'; leave.textContent = late ? 'It is already too late to arrive by the promised time.' : `Leave by ${fullTime(d.leave_by)} to keep your promise.`; }
};
for (const i of [a, b, due]) i.addEventListener('input', () => { clearTimeout(wait); wait = setTimeout(show, 350); }); show();
