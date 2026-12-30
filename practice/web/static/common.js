// Shared by every screen.
export const $ = (q, el = document) => el.querySelector(q);
export const h = (tag, a = {}, ...kids) => {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(a ?? {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith('on')) e[k] = v; else if (k === 'class') e.className = v; else if (k === 'style') e.style.cssText = v; else e.setAttribute(k, v === true ? '' : v);
  }
  e.append(...kids.flat().filter((x) => x !== null && x !== undefined && x !== false));
  return e;
};
export const btn = (text, onclick, a = {}) => h('button', { type: 'button', onclick, ...a }, text);
export const put = (e, t) => { if (e && e.textContent !== String(t)) e.textContent = t; };
export const COLOUR = { 'Hi-hat': '#ffd23a', 'Open hi-hat': '#fff0a8', Snare: '#35d0c8', Kick: '#ff8fc7', 'Tom 1': '#8fb8ff', 'Tom 2': '#7fd6a0', 'Tom 3': '#c9a3ff', 'Crash 1': '#ffb070', 'Crash 2': '#ffb070', Ride: '#d8dde8' };
export const SHARP = ['C', 'C#', 'D', 'D#', 'E', 'F', 'F#', 'G', 'G#', 'A', 'A#', 'B'];
export const BLACK = new Set([1, 3, 6, 8, 10]);
export const kit = { drums: 'Drums', keys: 'Keyboard' };
let fail = () => {};
export const onFail = (f) => { fail = f; };
async function answer(p) {
  let r, d;
  try { r = await p; d = await r.json(); } catch { fail('The app isn\u2019t answering.'); throw new Error('no answer'); }
  if (!r.ok) { fail(d.error); throw new Error(d.error); }
  return d;
}
export const get = (what, q = {}) => answer(fetch('/api/' + what + '?' + new URLSearchParams(q)));
export const act = (name, body = {}) => answer(fetch('/api/do/' + name, { method: 'POST', headers: { 'X-Practice': '1', 'Content-Type': 'application/json' }, body: JSON.stringify(body) }));
