// Draws what to play: lanes for drums, falling notes for keys.
import { BLACK, COLOUR, SHARP } from './common.js';

const MARK = { on: '#3ddc84', early: '#6db3ff', late: '#ffa033', missed: '#ff6b6b', wrong: '#ffa033', waited: '#ffa033' }, WORD = { waited: 'WAITED', early: 'EARLY', late: 'LATE', missed: 'MISSED' };
const FONT = "Inter,'Segoe UI',system-ui,sans-serif", L = '#ffa033', R = '#b394ff';
const ORDER = ['Crash 1', 'Crash 2', 'Ride', 'Open hi-hat', 'Hi-hat', 'Tom 1', 'Tom 2', 'Snare', 'Tom 3', 'Kick', 'Hi-hat pedal', 'Aux'];

function begin(c) {
  const u = devicePixelRatio || 1, w = c.clientWidth, hh = c.clientHeight, g = c.getContext('2d');
  if (c.width !== Math.round(w * u) || c.height !== Math.round(hh * u)) { c.width = Math.round(w * u); c.height = Math.round(hh * u); }
  g.setTransform(u, 0, 0, u, 0, 0); g.clearRect(0, 0, w, hh);
  return [g, w, hh];
}
const text = (g, t, x, y, size, col, align = 'left', weight = 700) => { g.font = `${weight} ${size}px ${FONT}`; g.fillStyle = col; g.textAlign = align; g.fillText(t, x, y); };

const LISTEN = '#6db3ff', HOLD = '#ffa033', BAR = '#c9a62e', BEAT = '#474b57';
// Stop and go has stopped: say what for, big enough to read from the stool.
function waiting(g, t, x, y, w, fill = HOLD) { g.font = `800 28px ${FONT}`; const tw = Math.min(w, g.measureText(t).width + 36); g.beginPath(); g.roundRect(x - tw / 2, y, tw, 42, 8); g.fillStyle = fill; g.fill(); g.font = `800 28px ${FONT}`; g.fillStyle = '#101114'; g.textAlign = 'center'; g.fillText(t, x, y + 31, w - 20); }

// Master Mode: how much of a note is left to see. One that's been played, or that it's waiting for, is always there.
const LEFT = [1, 0.62, 0.34, 0.14, 0];
const seen = (run, n, marks, stop) => !run.faded || n.i < 0 || marks.has(n.i) || (stop && n.group === stop.group) ? 1 : LEFT[run.faded[Math.floor(n.at / run.beats + 1e-6) % run.faded.length]];

// playing it to you, before the count-in
export const listening = (run, beat) => run.demo_beats > 0 && beat < run.demo_beats - run.count_in;

export function lanes(c, run, marks, beat, stop) {
  const [g, w, hh] = begin(c), pads = ORDER.filter((p) => run.notes.some((n) => n.key === p));
  const top = 46, side = 128, now = side + (w - side) * 0.2, rh = (hh - top) / pads.length, near = Math.min(...run.notes.slice(1).map((n, i) => n.at - run.notes[i].at).filter((d) => d > 0), 1);
  const bw = Math.max(110, Math.min(190, 64 / near)), size = Math.min(58, rh * 0.62, bw * near * 0.86), X = (at) => now + (at - beat) * bw;
  const first = Math.floor(beat - (now - side) / bw) - 1, last = Math.min(run.total, beat + (w - now) / bw + 1);
  for (let b = Math.max(-run.count_in, first); b < last; b++) {
    const in_bar = ((b % run.beats) + run.beats) % run.beats;
    g.fillStyle = in_bar === 0 ? BAR : BEAT; g.fillRect(X(b) - 1, top, 2, hh - top);
    text(g, in_bar + 1, X(b), 31, 23, b < 0 && b >= run.demo_beats - run.count_in ? '#ffd23a' : '#fff', 'center'); if (near < 1) for (const [t, at] of run.threes ? [['&', 1 / 3], ['a', 2 / 3]] : [['&', 0.5]]) text(g, t, X(b + at), 30, 17, '#b4b8c2', 'center', 400);
  }
  pads.forEach((p, i) => {
    const y = top + rh * (i + 0.5); g.fillStyle = '#2a2c34'; g.fillRect(0, top + rh * i, w, 1);
    for (const n of run.shown) {
      if (n.key !== p || n.at < first || n.at > last) continue;
      const left = seen(run, n, marks, stop); if (!left) continue;
      const m = marks.get(n.i), x = X(n.at), s = size * (n.mark === 'g' ? 0.6 : n.mark === 'X' ? 1.12 : 1), col = m ? MARK[m[2]] : COLOUR[p] ?? '#d8dde8';
      g.globalAlpha = n.i < 0 && (beat < n.at || beat > n.at + 0.3) ? 0.4 : left; // one that's played to you lights up as it sounds
      // the left edge is the moment to hit, like notes in a MIDI editor; cymbals are round on the right
      g.beginPath(); g.roundRect(x, y - s / 2, s, s, /hat|Crash|Ride/.test(p) ? [4, s / 2, s / 2, 4] : [4, s * 0.2, s * 0.2, 4]);
      if (m) { g.lineWidth = 4; g.strokeStyle = col; g.stroke(); if (m[2] === 'on') { g.globalAlpha = 0.28; g.fillStyle = col; g.fill(); g.globalAlpha = 1; } } else { g.fillStyle = col; g.fill(); if (n.mark === 'X') { g.lineWidth = 3; g.strokeStyle = '#fff'; g.stroke(); } }
      if (stop && n.group === stop.group && stop.want.includes(n.key)) { g.beginPath(); g.roundRect(x - 7, y - s / 2 - 7, s + 14, s + 14, s * 0.25); g.lineWidth = 6; g.strokeStyle = '#fff'; g.stroke(); }
      g.globalAlpha = 1;
      if (m && WORD[m[2]]) text(g, WORD[m[2]], x, y + s / 2 + 15, 12, col);
    }
    g.fillStyle = '#17181d'; g.fillRect(0, top + rh * i + 1, side, rh - 1); text(g, p, 18, y + 7, 19, COLOUR[p] ?? '#d8dde8');
  });
  g.fillStyle = '#17181d'; g.fillRect(0, 0, side, top); text(g, 'Count', 18, 30, 16, '#b4b8c2', 'left', 500);
  g.fillStyle = stop ? HOLD : '#fff'; g.fillRect(now - (stop ? 4 : 2), top, stop ? 8 : 4, hh - top);
  if (stop) waiting(g, 'WAITING: ' + stop.words, side + (w - side) / 2, 2, w - side); else if (listening(run, beat)) waiting(g, 'LISTEN', side + (w - side) / 2, 2, w - side, LISTEN);
}

// White keys side by side; each black key sits over the join.
export function range(notes, min = 14) {
  let a = Math.min(...notes), b = Math.max(...notes);
  a -= a % 12 >= 5 ? (a % 12) - 5 : a % 12; b += b % 12 <= 4 ? 4 - (b % 12) : 11 - (b % 12);
  const whites = () => { let n = 0; for (let i = a; i <= b; i++) if (!BLACK.has(i % 12)) n++; return n; };
  while (whites() < min) { if (b < 91) b += b % 12 === 4 ? 7 : 5; if (whites() < min && a > 36) a -= a % 12 === 5 ? 5 : 7; }
  return [a, b];
}
function layout([a, b], w) {
  const whites = []; for (let i = a; i <= b; i++) if (!BLACK.has(i % 12)) whites.push(i);
  const ww = w / whites.length, at = new Map(whites.map((n, i) => [n, [i * ww, ww]]));
  for (let i = a; i <= b; i++) if (BLACK.has(i % 12)) at.set(i, [(at.get(i - 1)?.[0] ?? -ww) + ww * 0.69, ww * 0.62]);
  return at;
}
// paint: note -> {fill, ring, finger, what, name}
export function keyboard(g, at, y, hh, paint) {
  for (const black of [false, true]) for (const [n, [x, kw]] of at) {
    if (BLACK.has(n % 12) !== black) continue;
    const p = paint(n) ?? {}, kh = black ? hh * 0.6 : hh;
    g.beginPath(); g.roundRect(x + 0.5, y, kw - 1, kh - 1, [0, 0, 7, 7]); g.fillStyle = p.fill ?? (black ? '#17181d' : '#f1f2f5'); g.fill(); g.lineWidth = 1; g.strokeStyle = '#3a3d46'; g.stroke();
    if (p.ring) { g.beginPath(); g.roundRect(x + 3.5, y + 1, kw - 7, kh - 5, [0, 0, 5, 5]); g.lineWidth = 6; g.strokeStyle = p.ring; g.stroke(); }
    const dark = black && !p.fill, col = dark ? '#d8dde8' : '#16181d', bottom = y + kh - 14;
    if (p.name || !black) text(g, p.name ?? SHARP[n % 12] + (n % 12 === 0 ? n / 12 - 1 : ''), x + kw / 2, bottom, p.finger ? Math.min(22, kw * 0.42) : Math.min(16, kw * 0.36), col, 'center');
    if (p.what && kw > 44) text(g, p.what, x + kw / 2, bottom - 26, 13, col, 'center', 600);
    if (p.finger) { const r = Math.min(21, kw * 0.34), cy = bottom - (p.what ? 66 : 44); g.beginPath(); g.arc(x + kw / 2, cy, r, 0, 7); g.fillStyle = '#101114'; g.fill(); text(g, p.finger, x + kw / 2, cy + r * 0.36, r, '#fff', 'center'); }
  }
}
export function chordKeys(c, chord, held, hide) {
  const [g, w, hh] = begin(c), want = new Map(chord.notes.map((n, i) => [n, i])), at = layout(range([...chord.notes, 60], 15), w);
  keyboard(g, at, 0, hh, (n) => {
    const i = want.get(n), down = held.includes(n);
    if (i === undefined) return down ? { fill: '#ffa033' } : null;
    if (hide) return down ? { fill: '#3ddc84' } : null;
    return { fill: down ? '#3ddc84' : R, finger: chord.fingers[i], what: chord.what[i], name: chord.names[i] };
  });
}

export function falling(c, run, marks, beat, held, state, stop) {
  const [g, w, hh] = begin(c), at = layout(run.range, w), kh = Math.min(190, hh * 0.34), floor = hh - kh - 5, demo = listening(run, beat), waits = run.kind !== 'time' && run.kind !== 'follow' && !demo;
  const row = 84, bh = waits ? row : Math.max(56, Math.min(110, floor / 5));
  const from = waits ? state.group : 0;
  const Y = (n) => waits ? floor - (n.group - from) * row - 10 : floor - (n.at - beat) * bh;
  const tall = (n) => waits ? 60 : Math.max(26, n.len * bh - 6);
  if (!waits) for (let b = Math.max(-run.count_in, Math.floor(beat)); b < Math.min(run.total, beat + floor / bh + 1); b++) { g.fillStyle = b % run.beats === 0 ? BAR : BEAT; g.fillRect(0, floor - (b - beat) * bh - 1, w, 2); }
  let label = -1;
  for (const n of waits ? run.notes : run.shown) {
    const y = Y(n), t = tall(n); if (n.group < from || y - t > floor + 60 || y < -20 || !at.has(n.key)) continue;
    const left = waits && state.wrong?.length && n.group === from ? 1 : seen(run, n, marks, stop); if (!left) continue;
    const [x, kw] = at.get(n.key), m = marks.get(n.i), col = m && !waits ? MARK[m[2]] : n.hand === 'L' ? L : R, y0 = Math.min(y, floor);
    if (y - t < floor) { g.globalAlpha = (waits && n.group > from ? 0.75 : 1) * left; g.beginPath(); g.roundRect(x + kw * 0.07, y - t, kw * 0.86, Math.max(4, y0 - y + t), 7); g.fillStyle = col; g.fill(); g.globalAlpha = 1; if (n.finger && y0 - (y - t) > 24) text(g, n.finger, x + kw / 2, y0 - 7, Math.min(19, kw * 0.6), '#101114', 'center', 800); }
    if (m && WORD[m[2]] && !waits && y > floor - 30 && y < floor + 50) text(g, WORD[m[2]], x + kw / 2, floor - 34, 12, MARK[m[2]], 'center');
    if (n.label && n.group !== label && y < floor + 10 && y > 24) { label = n.group; g.globalAlpha = left; text(g, n.label, 16, y - 14, 25, waits ? (n.group === from ? '#fff' : '#b4b8c2') : '#fff'); g.globalAlpha = 1; }
  }
  g.fillStyle = stop ? HOLD : '#fff'; g.fillRect(0, floor - (stop ? 4 : 0), w, stop ? 9 : 5);
  if (stop) waiting(g, 'WAITING: ' + stop.words, w / 2, 12, w); else if (demo) waiting(g, 'LISTEN', w / 2, 12, w, LISTEN);
  const target = new Map((demo ? run.demo : run.notes).filter((n) => waits ? n.group === from : stop ? n.group === stop.group : beat >= n.at - 0.05 && beat < n.at + n.len).filter((n) => (waits && state.wrong?.length) || seen(run, n, marks, stop) > 0.2).map((n) => [n.key, n]));
  keyboard(g, at, floor + 5, kh, (n) => { const t = target.get(n), down = held.includes(n); return t ? (demo ? { fill: LISTEN } : down ? { fill: '#3ddc84' } : { ring: t.hand === 'L' ? L : R }) : down ? { fill: waits ? '#ffa033' : '#9aa0ad' } : null; });
}
