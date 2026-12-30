// The click, the backing and the clock. The app stamps hits with its own clock; this works out when each click really
// leaves the PC, in that clock, so the two can be compared.
import { get } from './common.js';

let ctx = null, offset = null, best = 1e9;
export async function wake() { ctx ??= new AudioContext({ latencyHint: 'interactive' }); const ok = await Promise.race([ctx.resume().then(() => true), sleep(1500)]); if (!ok) throw new Error('Click anywhere in this window once, so Windows lets it make sound. Then press it again.'); }

// app clock (s) = performance.now() / 1000 + offset. The quickest there-and-back is the truest.
async function sync(times) {
  let b = 1e9, o = null;
  for (let i = 0; i < times; i++) {
    const a = performance.now(), { t } = await get('clock'), z = performance.now();
    if (z - a < b) { b = z - a; o = t - (a + z) / 2000; }
  }
  if (offset === null || b <= best * 1.5 || b < 4) { offset = o; best = b; }
}
export const appTime = (perf = performance.now()) => perf / 1000 + offset;
const median = (a) => a.sort((x, y) => x - y)[a.length >> 1];
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// ms to add to a sound's own time to get performance.now() as it leaves the PC
function gap() {
  const o = ctx.getOutputTimestamp?.() ?? {};
  return o.performanceTime ? o.performanceTime - o.contextTime * 1000 : performance.now() - ctx.currentTime * 1000 + (ctx.outputLatency || 0) * 1000;
}

function tone(t, freq, len, { type = 'triangle', vol = 0.3 } = {}, into) {
  const o = ctx.createOscillator(), g = ctx.createGain();
  o.type = type; o.frequency.value = freq;
  g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(vol, t + 0.004); g.gain.setValueAtTime(vol, t + Math.max(0.005, len - 0.03)); g.gain.linearRampToValueAtTime(0.0001, t + Math.max(0.03, len));
  o.connect(g).connect(into ?? ctx.destination); o.start(t); o.stop(t + len + 0.05);
}
const hz = (n) => 440 * 2 ** ((n - 69) / 12);
let hiss = null;
function noise(t, len, vol, cut, into) {
  if (!hiss) { hiss = ctx.createBuffer(1, ctx.sampleRate, ctx.sampleRate); const d = hiss.getChannelData(0); for (let i = 0; i < d.length; i++) d[i] = Math.random() * 2 - 1; }
  const s = ctx.createBufferSource(), f = ctx.createBiquadFilter(), g = ctx.createGain();
  s.buffer = hiss; f.type = 'highpass'; f.frequency.value = cut; g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.001, t + len);
  s.connect(f).connect(g).connect(into); s.start(t); s.stop(t + len);
}
function drum(t, pad, into) {
  if (pad === 'Kick') { const o = ctx.createOscillator(), g = ctx.createGain(); o.frequency.setValueAtTime(130, t); o.frequency.exponentialRampToValueAtTime(45, t + 0.12); g.gain.setValueAtTime(0.7, t); g.gain.exponentialRampToValueAtTime(0.001, t + 0.22); o.connect(g).connect(into); o.start(t); o.stop(t + 0.25); }
  else if (pad === 'Snare') { noise(t, 0.16, 0.35, 1500, into); tone(t, 190, 0.08, { vol: 0.2 }, into); } else if (pad.startsWith('Tom')) tone(t, 110, 0.2, { type: 'sine', vol: 0.4 }, into);
  else noise(t, pad === 'Hi-hat' ? 0.05 : 0.5, pad === 'Hi-hat' ? 0.12 : 0.18, 7000, into);
}
// a plain sound for "Show me"
export async function chordSound(notes) { await wake(); notes.forEach((n, i) => tone(ctx.currentTime + 0.05 + i * 0.35, hz(n), 0.5, { vol: 0.2 })); notes.forEach((n) => tone(ctx.currentTime + 0.05 + notes.length * 0.35, hz(n), 1.6, { vol: 0.15 })); }

// Plays one run. `beat()` is where the music is now, as heard.
export class Player {
  constructor(run, { click = true, backing = true } = {}) { this.run = run; this.spb = 60 / run.bpm; this.click = click; this.backing = backing; this.dead = false; this.held = null; }
  async start(go) {
    await wake();
    const s = []; await sync(6);
    for (let i = 0; i < 9; i++) { s.push(gap()); await sleep(25); }
    if (this.dead) return;
    this.gap = median(s);
    this.t0 = ctx.currentTime + 0.35 + this.run.count_in * this.spb;
    const all = this.all = [];
    const beats = this.run.kind === 'time' || this.run.kind === 'follow' || this.run.kind === 'lineup';
    if (beats || this.run.demo_beats) {
      for (let b = -this.run.count_in; b < (beats ? this.run.total : 0); b++) if (this.click || b < 0) all.push([b, 'click', ((b % this.run.beats) + this.run.beats) % this.run.beats === 0]);
      if (this.backing) { for (const n of this.run.bass) all.push([n.at, 'bass', n]); for (const n of this.run.beat) all.push([n.at, 'drum', n.pad]); }
      for (const n of this.run.demo ?? []) all.push([n.at, 'hear', n]);
      all.sort((a, b) => a[0] - b[0]);
    }
    this.sound(all);
    this.app0 = appTime(this.t0 * 1000 + this.gap);
    // with no beat to keep, your turn starts once it has been played to you
    if (!beats) { await sleep(Math.max(0, -this.beat() * this.spb * 1000)); if (this.dead) return; }
    await go(this.app0);
  }
  sound(todo) { this.hush(); this.out = ctx.createGain(); this.out.connect(ctx.destination); this.todo = todo.slice(); this.feed(); this.timer = setInterval(() => this.feed(), 100); }
  // sounds are lined up over a second ahead, so stopping has to throw those away
  hush() { clearInterval(this.timer); const o = this.out; if (!o) return; this.out = null; o.gain.setTargetAtTime(0, ctx.currentTime, 0.006); setTimeout(() => o.disconnect(), 60); }
  // Stop and go: the app says when the music stops (held = the beat it waits at) and, once that's played, when beat 0 now is.
  follow(held, t0) {
    if (this.app0 === undefined || this.dead || t0 === null) return;
    if (held !== null) { if (this.held === null) { this.from = this.beat(); this.held = held; this.heldSince = performance.now(); this.hush(); } return; }
    if (this.held === null && t0 === this.app0) return;
    const same = t0 === this.app0, at = this.held !== null && !same ? this.held : ((performance.now() - this.gap) / 1000 - this.ctxTime(t0)) / this.spb;
    this.held = null; this.app0 = t0; this.t0 = this.ctxTime(t0);
    const ringing = this.all.filter(([b, what, n]) => what === 'bass' && b <= at + 1e-6 && b + n.len > at + 0.05).map(([b, what, n]) => [at, what, { ...n, len: b + n.len - at }]);
    this.sound([...ringing, ...this.all.filter(([b]) => b > at + 1e-6)]);
  }
  ctxTime(t0) { return ((t0 - offset) * 1000 - this.gap) / 1000; }
  feed() {
    while (this.todo.length && this.t0 + this.todo[0][0] * this.spb < ctx.currentTime + 1.2) {
      const [at, what, x] = this.todo.shift(), t = Math.max(ctx.currentTime, this.t0 + at * this.spb);
      if (what === 'click') tone(t, x ? 1600 : 1050, 0.045, { type: 'sine', vol: 0.45 }, this.out);
      else if (what === 'hear') { if (typeof x.key === 'string') drum(t, x.key, this.out); else tone(t, hz(x.key), Math.max(0.15, x.len * this.spb * 0.95), { vol: 0.16 }, this.out); }
      else if (what === 'bass') tone(t, hz(x.note), x.len * this.spb, { vol: 0.32 }, this.out); else drum(t, x, this.out);
    }
  }
  beat() {
    if (this.held !== null) { const k = Math.min(1, (performance.now() - this.heldSince) / 120); return this.from + (this.held - this.from) * k; } // eases back to the note it waits at
    return this.t0 === undefined ? -this.run.count_in - 1 : ((performance.now() - this.gap) / 1000 - this.t0) / this.spb;
  }
  stop() { this.dead = true; clearInterval(this.timer); this.out?.disconnect(); }
}
