/* Small things every page uses. */
document.addEventListener('click', async (e) => {
  const b = e.target.closest('button'); if (!b) return;
  if ('close' in b.dataset) b.parentElement.remove();
  if (b.dataset.show) { const i = document.getElementById(b.dataset.show), on = i.type === 'password'; i.type = on ? 'text' : 'password'; b.textContent = on ? 'Hide' : 'Show'; }
  if (b.dataset.copy) { const was = b.textContent; try { await navigator.clipboard.writeText(b.dataset.copy); b.textContent = 'Copied'; } catch { b.textContent = 'Could not copy'; } setTimeout(() => { b.textContent = was; }, 1600); }
});
document.querySelectorAll('.toasts p:not(.error)').forEach((p) => setTimeout(() => p.remove(), 6000));
document.querySelectorAll('form[data-auto] select').forEach((s) => s.addEventListener('change', () => s.form.requestSubmit()));
document.querySelectorAll('form').forEach((f) => f.addEventListener('submit', (e) => { if (e.defaultPrevented || f.method === 'get') return; const b = e.submitter; if (b) setTimeout(() => { b.disabled = true; setTimeout(() => { b.disabled = false; }, 8000); }); }));
