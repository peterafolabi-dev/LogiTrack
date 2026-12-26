/* Scan many labels, then save them all at once. */
(() => {
  const root = document.getElementById('scan'); if (!root) return; const $ = (id) => document.getElementById(id), codes = []; let cam = null, on = false, sound;
  const beep = () => { try { sound ||= new AudioContext(); const o = sound.createOscillator(), v = sound.createGain(); o.frequency.value = 1500; v.gain.setValueAtTime(.12, sound.currentTime); v.gain.exponentialRampToValueAtTime(.001, sound.currentTime + .09); o.connect(v).connect(sound.destination); o.start(); o.stop(sound.currentTime + .1); } catch { /* no sound */ } };
  const draw = () => { $('n').textContent = codes.length ? `${codes.length} parcel${codes.length > 1 ? 's' : ''} scanned` : 'Nothing scanned yet'; $('go').querySelector('button').disabled = !codes.length; $('codes').replaceChildren(...codes.map((c) => { const li = document.createElement('li'), b = document.createElement('button'); li.append(c, b); b.type = 'button'; b.textContent = '×'; b.setAttribute('aria-label', `Remove ${c}`); b.onclick = () => { codes.splice(codes.indexOf(c), 1); draw(); }; return li; })); };
  const add = (text) => { let c = String(text).trim(); try { const u = new URL(c); c = u.searchParams.get('tracking_number') || c; } catch { /* a plain number */ } c = c.toUpperCase().replace(/[^A-Z0-9-]/g, ''); if (!c || codes.includes(c)) return; codes.unshift(c); beep(); if (navigator.vibrate) navigator.vibrate(30); draw(); };
  const stop = async () => { if (on) { on = false; await cam.stop(); } $('cam').textContent = 'Start the camera'; };
  const start = async () => {
    if (!isSecureContext || !navigator.mediaDevices || !window.Html5Qrcode) { $('cam-say').textContent = 'The camera only works on a secure page. Type the numbers instead.'; return; }
    try { cam ||= new Html5Qrcode('reader'); await cam.start($('cams').value || { facingMode: 'environment' }, { fps: 12, qrbox: (w, h) => ({ width: Math.round(w * .82), height: Math.round(h * .6) }) }, add, () => {}); on = true; $('cam').textContent = 'Stop the camera'; $('cam-say').textContent = 'Scanning. Each label is added by itself.'; const all = await Html5Qrcode.getCameras(), s = $('cams'); if (all.length > 1 && !s.options.length) { s.replaceChildren(...all.map((d, i) => new Option(d.label || `Camera ${i + 1}`, d.id))); s.hidden = false; } }
    catch (e) { const n = String(e); $('cam-say').textContent = /NotAllowed|denied/i.test(n) ? 'The camera is blocked. Allow it for this site in your browser settings, then try again.' : /NotFound/i.test(n) ? 'No camera was found. Type the numbers instead.' : 'The camera did not start. Close other apps that use it and try again.'; }
  };
  $('cam').addEventListener('click', () => (on ? stop() : start())); $('cams').addEventListener('change', async () => { await stop(); start(); });
  $('typed').addEventListener('submit', (e) => { e.preventDefault(); add($('code').value); $('code').value = ''; });
  $('go').addEventListener('submit', async (e) => {
    e.preventDefault(); const f = new FormData(e.target), out = $('result'), line = (t, c) => { const p = document.createElement('p'); p.textContent = t; if (c) p.className = c; return p; };
    let d; try { const r = await fetch(root.dataset.url, { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-CSRFToken': root.querySelector('[name=csrfmiddlewaretoken]').value }, body: JSON.stringify({ tracking_numbers: codes, status: f.get('status'), location: f.get('location'), note: '' }) }); d = await r.json(); } catch { out.replaceChildren(line('That did not save. Check your network and try again.', 'err')); return; }
    if (!d.success) { out.replaceChildren(line(d.message, 'err')); return; }
    out.replaceChildren(line(`${d.updated_count} saved.`), ...d.failed.map((x) => line(`${x.tracking_number}: ${x.reason}`, 'err'))); codes.length = 0; codes.push(...d.failed.map((x) => x.tracking_number)); draw();
  });
  draw();
})();
