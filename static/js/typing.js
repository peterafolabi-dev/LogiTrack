/* Typing animation.
   data-type="One|Two"  types those lines into an element, one after another. A single line is typed once.
   data-hint="One|Two"  types them as the hint inside an empty box, and stops when someone uses it. */
(() => {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const awake = async () => { while (document.hidden) await wait(400); };
  async function play(lines, write, going, loop) {
    for (let n = 0; ; n = (n + 1) % lines.length) {
      const line = [...lines[n]];
      for (let i = 1; i <= line.length; i++) { await awake(); if (!going()) return; write(line.slice(0, i).join('')); await wait(line[i - 1] === ',' ? 260 : 38 + Math.random() * 50); }
      if (!loop) return;
      await wait(2300);
      for (let i = line.length - 1; i >= 0; i--) { await awake(); if (!going()) return; write(line.slice(0, i).join('')); await wait(17); }
      await wait(260);
    }
  }
  document.querySelectorAll('[data-type]').forEach((el) => {
    const lines = el.dataset.type.split('|'), longest = lines.reduce((a, b) => (b.length > a.length ? b : a));
    // screen readers get the first line once; the space for the longest line is kept so nothing jumps
    const say = Object.assign(document.createElement('span'), { className: 'sr', textContent: lines[0] });
    const room = Object.assign(document.createElement('span'), { className: 'typed', ariaHidden: 'true' }), live = document.createElement('span'), keep = Object.assign(document.createElement('span'), { className: 'keep', textContent: longest });
    live.className = 'live-type'; room.append(keep, live); el.replaceChildren(say, room);
    play(lines, (t) => { live.textContent = t; }, () => el.isConnected, lines.length > 1).then(() => setTimeout(() => live.classList.add('still'), 1600));
  });
  document.querySelectorAll('[data-hint]').forEach((box) => {
    const lines = box.dataset.hint.split('|'), first = box.placeholder; let on = false;
    const free = () => document.activeElement !== box && !box.value;
    const start = async () => { if (on || !free()) return; on = true; await play(lines, (t) => { box.placeholder = t + '|'; }, () => free() && box.offsetParent, true); box.placeholder = first; on = false; };
    box.addEventListener('blur', () => setTimeout(start, 900));
    new IntersectionObserver((seen) => { if (seen.some((s) => s.isIntersecting)) start(); }).observe(box);
  });
})();
