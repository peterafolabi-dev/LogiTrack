/* Saving what happened to a parcel: PIN, signature, photo and place. */
(() => {
  const form = document.getElementById('handover'); if (!form) return; const $ = (id) => document.getElementById(id);
  const pad = $('sign'), g = pad.getContext('2d'), data = form.elements.recipient_signature_data; let drawn = false, down = false;
  const fit = () => { if (drawn || !pad.clientWidth) return; const r = Math.min(devicePixelRatio || 1, 2); pad.width = pad.clientWidth * r; pad.height = 150 * r; g.scale(r, r); g.lineWidth = 2.6; g.lineCap = g.lineJoin = 'round'; g.strokeStyle = '#10201b'; };
  const show = () => { const v = form.elements.status.value; form.querySelectorAll('[data-for]').forEach((d) => { d.hidden = d.dataset.for !== v; }); if (v === 'delivered') fit(); };
  const at = (e) => { const b = pad.getBoundingClientRect(); return [e.clientX - b.left, e.clientY - b.top]; };
  pad.addEventListener('pointerdown', (e) => { down = drawn = true; pad.setPointerCapture(e.pointerId); g.beginPath(); g.moveTo(...at(e)); });
  pad.addEventListener('pointermove', (e) => { if (down) { g.lineTo(...at(e)); g.stroke(); } });
  pad.addEventListener('pointerup', () => { down = false; data.value = pad.toDataURL('image/png'); });
  $('wipe').addEventListener('click', () => { drawn = false; data.value = ''; g.clearRect(0, 0, 9999, 9999); });
  $('id_delivery_photo').addEventListener('change', (e) => { const f = e.target.files[0], i = $('shot'); i.hidden = !f; if (f) i.src = URL.createObjectURL(f); });
  $('gps').addEventListener('click', () => { const say = $('gps-say'); if (!navigator.geolocation) { say.textContent = 'This phone cannot share its location.'; return; } say.textContent = 'Finding you'; navigator.geolocation.getCurrentPosition((p) => { form.elements.delivery_lat.value = p.coords.latitude.toFixed(6); form.elements.delivery_lng.value = p.coords.longitude.toFixed(6); say.textContent = `Location added, within ${Math.round(p.coords.accuracy)} metres.`; }, () => { say.textContent = 'Location is off or blocked. You can save without it.'; }, { enableHighAccuracy: true, timeout: 10000 }); });
  form.addEventListener('change', show); show();
})();
