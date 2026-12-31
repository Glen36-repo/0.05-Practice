import { $, act, btn, get, h, kit, onFail, put, SHARP } from './common.js';
import { chordSound, Player, wake } from './sound.js';
import { chordKeys, falling, lanes, listening, range } from './stage.js';

const main = $('#main');
let S = null, stop = null, seen = 0, pressed = null, last = null, lastPlayed = 'drums', view = 'today', arg = null, player = null, run = null, marks = new Map(), shown = null, token = 0, live = null, msgTimer = 0;
const PCKEYS = { f: ['drums', 36], j: ['drums', 38], k: ['drums', 42], a: ['keys', 60], w: ['keys', 61], s: ['keys', 62], e: ['keys', 63], d: ['keys', 64], r: ['keys', 65], t: ['keys', 66], g: ['keys', 67], y: ['keys', 68], h: ['keys', 69], u: ['keys', 70], l: ['keys', 72] };

function say(t) { const m = $('#msg'); m.hidden = !t; put(m, t ?? ''); clearTimeout(msgTimer); if (t) msgTimer = setTimeout(() => { m.hidden = true; }, 9000); }
onFail(say);
const quiet = (p) => p.catch(() => {}); // the message is already on screen

// ---- moving about
const NAV = [['today', 'Today'], ['drums', 'Drums'], ['keys', 'Keyboard'], ['chords', 'Chords'], ['progress', 'Progress'], ['lessons', 'Lessons and songs'], ['setup', 'Set-up']];
$('#nav').append(...NAV.map(([id, name]) => btn(name, () => show(id), { 'data-id': id })));
function mark(id) { for (const b of $('#nav').children) if (b.dataset.id === id) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current'); }
async function show(v, a = null) {
  if (player) await leave();
  const mine = ++token; view = v; arg = a; live = null; mark(v); say();
  let nodes;
  try { nodes = await VIEWS[v](a); } catch (e) { if (!$('#msg').textContent) say(String(e.message ?? e)); return; }
  if (mine !== token) return;
  main.className = v === 'playing' ? 'play' : ''; main.replaceChildren(...[nodes].flat().filter(Boolean)); live?.(); window.scrollTo(0, 0);
}
async function leave() { player?.stop(); player = null; run = null; await quiet(act('stop')); }

// ---- playing
async function play(options) {
  try { await wake(); } catch (e) { say(e.message); return; } // here, while it's still a click
  if (player) await leave();
  try { await act('prepare', options); } catch { return; }
  await begin();
}
async function begin() {
  run = await get('run'); lastPlayed = run.instrument; last = null; marks = new Map(); shown = null; stop = null; seen = 0;
  run.shown = [...run.demo, ...run.notes]; run.faded = run.fade;
  if (run.instrument === 'keys' && run.kind !== 'lineup') run.range = range(run.notes.map((n) => n.key));
  const p = player = new Player(run, S.settings);
  view = 'playing'; mark(run.kind === 'lineup' ? 'setup' : run.options.chords ? 'chords' : run.instrument); say(); token++;
  main.className = 'play'; main.replaceChildren(...(run.kind === 'lineup' ? lineupScreen() : playScreen())); window.scrollTo(0, 0);
  if (!S.has[run.instrument] && !S.pretend) say(NOGEAR[run.instrument]);
  requestAnimationFrame(frame);
  try { await p.start((t0) => act('go', { run: run.id, t0 })); } catch { if (player === p) { player = null; await quiet(act('stop')); show('today'); } }
}
let canvas = null;
function frame() {
  if (!player || !run) return;
  const b = player.beat();
  if (run.kind === 'lineup') { put($('#count'), b < 0 ? (b < -run.count_in ? 'Get ready' : 'Count in: ' + (Math.floor(b) + run.count_in + 1)) : `Hit ${Math.min(16, Math.floor(b) + 1)} of 16`); return requestAnimationFrame(frame); }
  if (run.instrument === 'drums') lanes(canvas, run, marks, b, stop); else falling(canvas, run, marks, b, S.held, S.run ?? { group: 0 }, stop);
  const ears = listening(run, b);
  if (ears) { put($('#where'), 'Listen'); put($('#say'), run.kind === 'time' || run.kind === 'follow' ? 'Listen first. Then it counts you in.' : 'Listen first. Then it\u2019s your turn.'); } else if (run.ears) during();
  run.ears = ears;
  if (!ears && (run.kind === 'time' || run.kind === 'follow')) put($('#where'), b < 0 ? 'Count in' : `${section(b)}ar ${Math.min(run.total / run.beats, Math.floor(b / run.beats) + 1)}${run.rolls ? '' : ` of ${run.total / run.beats}`}`);
  requestAnimationFrame(frame);
}
function playScreen() {
  const o = run.options, follows = run.kind === 'follow', timed = run.kind === 'time' || follows, again = (more) => play({ ...o, ...more });
  canvas = h('canvas', { role: 'img', 'aria-label': 'What to play, moving towards the line' });
  const count = (id, cls, word) => h('span', { class: cls }, h('b', { id }, '0'), word);
  const pads = run.pads.length > 1 && run.pads;
  const pick = (label, value, choices, change) => h('label', {}, label + ' ', h('select', { onchange: (e) => change(e.target.value) }, choices.map(([v, t]) => h('option', { value: v, selected: String(v) === String(value) }, t))));
  const way = (on) => act('switch', { name: 'stop_go_' + run.instrument, on }).then(() => again({ mode: on ? 'follow' : 'time' })).catch(() => {});
  const speed = (d) => again({ bpm: Math.max(30, Math.min(240, run.bpm + d)) });
  return [
    h('div', { class: 'row between' }, h('div', {}, h('h2', { style: 'font-size:28px' }, run.title), h('p', { class: 'dim' }, run.lesson_title + (run.steps > 1 ? `, step ${o.step + 1} of ${run.steps}` : '') + (run.part ? `, part ${run.part[0]} of ${run.part[1]}` : '') + (o.riff ? `, Riff Repeater, ${o.to > o.bar ? `bars ${o.bar} to ${o.to}` : `bar ${o.bar}`}` : o.bar ? `, bar ${o.bar}` : '') + (o.only ? `, ${o.only.map((x) => ({ L: 'left hand', R: 'right hand' }[x] ?? x)).join(' and ')} only` : ''))), h('b', { id: 'where', style: 'font-size:20px' })),
    h('div', { id: 'stage' }, canvas),
    h('div', { class: 'cols' }, h('p', { class: 'say', id: 'say', 'aria-live': timed ? 'off' : 'polite' }, run.tip), timed && h('div', { class: 'panel counts', style: 'padding:12px 22px' }, run.riff && h('div', { class: 'meter' }, h('i', { style: `width:${Math.round(8 + 92 * (run.bpm - run.riff.start) / Math.max(1, run.riff.target - run.riff.start))}%;background:var(--green)` }), h('span', {}, `${run.riff.said ? run.riff.said + ' ' : ''}${Math.round(run.bpm)} bpm, heading for ${Math.round(run.riff.target)}`)), run.rolls && h('div', { class: 'meter' }, h('i', { id: 'w-bar' }), h('u', { id: 'w-need', hidden: follows, style: `left:${S.settings.pass_percent}%` }), h('span', { id: 'w-text' })), follows ? [count('n-row', 'on-t', 'in a row'), count('n-stops', 'late', 'stops')] : [count('n-on', 'on-t', 'on time'), count('n-early', 'early', 'early'), count('n-late', 'late', 'late'), count('n-missed', 'missed', 'missed')])),
    h('footer', {}, btn('Stop', finish, { class: 'stop' }), btn('Restart', () => again({})), btn('Hear it', () => again({ hear: true }), { title: 'Plays it to you, then counts you in.' }),
      run.kind !== 'chords' && btn('Riff Repeater', () => o.riff ? play({ lesson: o.lesson, step: o.step }) : play({ lesson: o.lesson, step: o.step, only: o.only, riff: true }), { 'aria-pressed': String(!!o.riff), title: 'Loops the bars you keep missing. Slow first, then faster as you get them.' }),
      run.kind !== 'chords' && !o.riff && btn('Master Mode', () => act('switch', { name: 'master', on: !S.settings.master }).then(() => again({})).catch(() => {}), { 'aria-pressed': String(S.settings.master), title: 'The notes fade out as you learn them, until you play from memory.' }),
      timed && [btn('\u2212', () => speed(-5), { 'aria-label': 'Slower' }), h('b', { style: 'min-width:92px;text-align:center;font-size:20px' }, `${Math.round(run.bpm)} bpm`), btn('+', () => speed(5), { 'aria-label': 'Faster' })],
      run.kind !== 'chords' && h('span', { class: 'row', role: 'group', 'aria-label': 'Timing' },
        run.instrument === 'keys' && btn('Wait for me', () => again({ mode: 'wait' }), { 'aria-pressed': String(!timed), title: 'No beat. Take as long as you like on each note.' }),
        btn('Stop and go', () => way(true), { 'aria-pressed': String(follows), title: 'Plays in time, stops when you stop, carries on when you hit it.' }),
        btn('Keep time', () => way(false), { 'aria-pressed': String(timed && !follows), title: 'The click never waits.' })),
      timed && pick('Leeway', S.settings.leeway, [['little', 'A little'], ['some', 'Some'], ['lots', 'Lots']], (v) => act('leeway', { how: v }).then(() => again({})).catch(() => {})),
      run.bars > 1 && !o.chords && !o.riff && pick('Bar', o.bar ?? '', [['', 'All'], ...Array.from({ length: run.bars }, (_, i) => [i + 1, `Loop ${i + 1}`])], (v) => again({ bar: v ? +v : null })),
      run.bars > 1 && o.riff && ['bar', 'to'].map((k) => pick(k === 'bar' ? 'From bar' : 'to', o[k], Array.from({ length: run.bars }, (_, i) => i + 1).filter((v) => k === 'bar' || (v >= o.bar && v < o.bar + 4)).map((v) => [v, v]), (v) => again(k === 'bar' ? { bar: +v, to: Math.max(+v, Math.min(o.to, +v + 3)) } : { to: +v }))),
      pads && pick('Pads', o.only?.length === 1 ? o.only[0] : '', [['', 'All'], ...pads.map((p) => [p, `${p} only`])], (v) => again({ only: v ? [v] : null })),
      run.instrument === 'keys' && !o.chords && pick('Hands', o.only?.[0] ?? '', [['', 'Both'], ['L', 'Left'], ['R', 'Right']], (v) => again({ only: v ? [v] : null })),
      btn('Auto', (e) => flip('auto_next', e), { 'aria-pressed': String(S.settings.auto_next), title: 'The next one starts by itself' }),
      timed && btn('Click', (e) => flip('click', e), { 'aria-pressed': String(S.settings.click), title: 'From the next go' }),
      timed && (run.bass.length + run.beat.length > 0) && btn('Backing', (e) => flip('backing', e), { 'aria-pressed': String(S.settings.backing), title: 'From the next go' })),
  ];
}
const finish = () => act('end').then((d) => { if (!d.result) home(); }).catch(() => {});
// a button on a MIDI controller (or a spare pad) was pressed
const BUTTON = {
  again: () => run && run.kind !== 'lineup' ? play({ ...run.options }) : last?.kind === 'lineup' ? lineup(last.instrument) : view === 'result' && last ? play({ ...last.options }) : BUTTON.start(),
  next: () => {
    if (view === 'result' && last?.next) return play(last.next.options);
    if (!run || run.kind === 'lineup' || run.options.chords) return run ? null : BUTTON.start();
    return run.options.step + 1 < run.steps ? play({ lesson: run.options.lesson, step: run.options.step + 1 }) : say('That\u2019s the last step of this lesson.');
  },
  hear: () => run && run.kind !== 'lineup' ? play({ ...run.options, hear: true }) : view === 'result' && last && last.kind !== 'lineup' ? play({ ...last.options, hear: true }) : null,
  stop: () => run ? (run.kind === 'lineup' ? home() : finish()) : view === 'result' && $('#roll') ? stay() : null,
  riff: () => { const o = run?.options ?? (view === 'result' ? last?.options : null); return o?.lesson ? play({ lesson: o.lesson, step: o.step, riff: true }) : null; },
  start: async () => { const t = (await get('home'))[lastPlayed]; if (t) { const x = t.items.find((i) => i.what === 'Today\u2019s step' || i.what === "Today's step") ?? t.items[0]; return play({ lesson: x.lesson, step: x.step }); } },
};
const stay = () => { const b = $('#roll'); if (b) { b.dataset.stay = 1; put(b, ''); $('#stay')?.remove(); } };
function button(p) { if (pressed === null) { pressed = p.n; return; } if (p.n === pressed) return; pressed = p.n; quiet(Promise.resolve(BUTTON[p.do]?.())); }
function flip(name, e) { quiet(act('switch', { name, on: !S.settings[name] }).then((d) => { S = d; e.target.setAttribute('aria-pressed', String(d.settings[name])); })); }
function home() { const v = run?.kind === 'lineup' ? 'setup' : run?.options.chords ? 'chords' : run?.instrument ?? 'today'; show(v); }
function during() {
  const r = S.run; if (!r || !run || r.id !== run.id) return;
  for (const m of r.marked > seen ? r.marks.slice(seen - r.marked) : []) marks.set(m[0], m);
  seen = r.marked;
  run.faded = r.fade ?? null;
  if (r.window) meter(r.window);
  if (run.ears) return;
  if (run.kind === 'follow') {
    const name = (k) => typeof k === 'string' ? k : SHARP[k % 12], held = r.held !== null;
    player.follow(r.held, r.t0);
    stop = held ? { group: r.group, want: r.want, words: r.want.map(name).join(' + ') } : null;
    put($('#n-row'), r.row); put($('#n-stops'), r.stops);
    const them = r.want.map(name).join(', ').replace(/, ([^,]*)$/, ' and $1');
    put($('#say'), !held ? run.tip : r.wrong.length ? `That was ${name(r.wrong.at(-1))}. Play ${them} to carry on.` : `Play ${them} to carry on.`);
  } else if (run.kind === 'time') { put($('#say'), run.tip); const n = { on: 0, early: 0, late: 0, missed: 0 }; for (const m of marks.values()) n[m[2]]++; for (const k in n) put($('#n-' + k), n[k]); } else if (run.kind !== 'lineup') {
    const want = run.notes.filter((n) => n.group === r.group), need = want.filter((n) => !S.held.includes(n.key)), groups = run.notes.at(-1).group + 1;
    put($('#where'), `${Math.min(r.group + 1, groups)} of ${groups}`);
    if (!want.length) return;
    const name = want[0].label ? `${want[0].label}: ` : '', list = need.map((n) => SHARP[n.key % 12] + (n.finger ? ` (${n.hand === 'L' ? 'left ' : ''}finger ${n.finger})` : '')).join(', ');
    const t = r.wrong.length ? `${name}not ${r.wrong.map((n) => SHARP[n % 12]).join(' or ')}. Look for ${list || 'the lit keys'}.` : need.length ? `${name}${need.length < want.length ? 'add ' : 'play '}${list}` : `${name}lift and play it again`;
    const hidden = r.fade && !r.wrong.length && r.fade[Math.floor(want[0].at / run.beats + 1e-6) % r.fade.length] > 2;
    put($('#say'), hidden ? 'From memory. What comes next?' : t[0].toUpperCase() + t.slice(1));
  }
}

// how close the step is to being passed
function meter(w) {
  const follows = run.kind === 'follow', secs = Math.floor(w.seconds), part = follows ? w.seconds / w.of * 100 : w.percent ?? 0, good = w.held || (!follows && (w.percent ?? 0) >= w.need && !w.weak);
  const bar = $('#w-bar'); if (!bar) return;
  bar.style.width = Math.min(100, part) + '%'; bar.style.background = good || follows ? 'var(--green)' : 'var(--orange)';
  put($('#w-text'), w.held ? 'Got it. Finish the bar.' : w.fading ? `${w.percent}%. Keep going until the notes are gone` : follows ? `${secs} of ${w.of} seconds without a stop` : w.percent === null ? `Hold ${w.need}% for ${w.of} seconds` : w.weak ? `${w.percent}%, but the ${w.weak.toLowerCase()} is behind` : secs < w.of ? `${w.percent}%, ${secs} of ${w.of} seconds` : `${w.percent}% over the last ${w.of} seconds, ${w.need}% passes`);
}
// straight on to the next thing, so nobody has to put the sticks down
function rollOn(r) {
  if (!r.roll || !r.next) return;
  const mine = token; let left = S.settings.next_seconds; const box = $('#roll');
  const go = () => { if (mine !== token || !box?.isConnected || box.dataset.stay) return; put(box, `Starts in ${left}`); if (left-- === 0) play(r.next.options); else setTimeout(go, 1000); };
  go();
}

// ---- how it went
function resultScreen(r) {
  if (r.kind === 'lineup') return h('div', { class: 'panel' }, h('h2', {}, r.ok ? 'Lined up' : 'Not enough hits to line up'), h('p', { style: 'margin:14px 0' }, r.ok ? `The click reaches you ${Math.abs(r.ms)} ms ${r.ms < 0 ? 'before' : 'after'} the PC sends it, and that's taken off from now on. Your hits varied by about ${r.spread} ms.` : `Only ${r.heard} of 16 hits were near a click. Check the click is loud enough, then go again.`), h('div', { class: 'row' }, btn('Go again', () => lineup(r.instrument), { class: r.ok ? '' : 'go' }), btn('Back to Set-up', () => show('setup'), { class: r.ok ? 'go' : '' })));
  const nxt = r.next && h('div', { class: 'panel row between', style: 'border-color:var(--yellow)' }, h('div', {}, h('h3', {}, 'Next: ' + r.next.title), h('p', { class: 'dim' }, r.next.why)), h('div', { class: 'row' }, r.roll && h('b', { id: 'roll', class: 'on-t', style: 'font-size:20px;min-width:110px' }), r.roll && btn('Stay here', stay, { id: 'stay' }), btn('Play it again', () => play({ ...r.options })), btn('Do this next', () => play(r.next.options), { class: 'go' })));
  const big = (v, t, c) => h('div', { class: 'panel' }, h('b', { class: c }, v), t), passed = r.passed && h('p', { class: 'say' }, h('b', { class: 'on-t' }, 'Step passed. '), r.kind === 'time' && r.met ? `${r.percent}% over ${r.held_for} seconds.` : 'Two good ones in a row.', r.memory && ' And all of it from memory.') || r.memory && h('p', { class: 'say' }, h('b', { class: 'on-t' }, 'From memory. '), 'There were no notes left on the screen.'), loops = riffBars(r);
  const head = (sub) => h('div', {}, h('h2', {}, r.headline), h('p', { class: 'dim', style: 'margin-top:6px' }, sub));
  if (r.silent) return [head(`${r.lesson_title}: ${r.title}`), h('div', { class: 'panel', style: 'border-color:var(--yellow)' }, h('h3', {}, S.has[r.instrument] ? `The ${kit[r.instrument].toLowerCase()} ${r.instrument === 'drums' ? 'are' : 'is'} plugged in, but nothing came through` : `This PC can\u2019t find your ${r.instrument === 'drums' ? 'kit' : 'keyboard'}`), h('p', { style: 'margin:10px 0 16px' }, S.has[r.instrument] ? 'Open Set-up and hit a pad or a key. Something should flash or show there.' : CABLE), h('div', { class: 'row' }, btn('Go to Set-up', () => show('setup'), { class: 'go' }), btn('Play it again', () => play({ ...r.options }))))];
  if (r.kind === 'follow') return [head(`${r.lesson_title}: ${r.title}, ${r.bpm} bpm, ${r.bars} bars, stop and go${r.extra ? `, ${r.extra} extra hit${r.extra > 1 ? 's' : ''}` : ''}`), h('div', { class: 'big' }, big(`${r.clean} of ${r.groups}`, 'without a stop', 'on-t'), big(r.stops, r.stops === 1 ? 'stop' : 'stops', r.stops ? 'late' : 'on-t'), big(r.best, 'most in a row', '')),
    r.trouble.length > 0 && h('div', { class: 'panel' }, h('h3', {}, 'Where it stopped'), h('ul', { style: 'margin:10px 0 0' }, r.trouble.map((t) => h('li', {}, t.text)))), loops, nxt];
  const crooked = !S.settings.lined_up && h('div', { class: 'panel row between', style: 'border-color:var(--yellow)' }, h('p', {}, h('b', {}, 'The click isn\u2019t lined up yet, '), 'so early and late could be wrong. It takes 15 seconds.'), btn('Go to Set-up', () => show('setup')));
  if (r.kind !== 'time') return [head(`${r.lesson_title}: ${r.title}`), passed, h('div', { class: 'big' }, big(`${r.clean} of ${r.groups}`, 'right first time', 'on-t'), big(`${r.seconds} s`, 'all up', '')), r.pairs.length > 0 && h('div', { class: 'panel' }, h('h3', { style: 'margin-bottom:10px' }, 'How fast you changed'), r.pairs.map(pair)), loops, nxt];
  const cls = (x) => x.avg === null ? 'missed' : Math.abs(x.avg) <= 15 ? 'on-t' : x.avg < 0 ? 'early' : 'late';
  const words = (x) => x.avg === null ? 'Not heard' : Math.abs(x.avg) <= 15 ? 'On time' : `${x.avg < 0 ? 'Early' : 'Late'}, about ${Math.abs(Math.round(x.avg))} ms`;
  const col = (d) => Math.abs(d) <= r.on_ms ? 'var(--green)' : d < 0 ? 'var(--blue)' : 'var(--orange)';
  return [head(`${r.lesson_title}: ${r.title}, ${r.bpm} bpm, ${r.bars} bar${r.bars > 1 ? 's' : ''}${r.extra ? `, ${r.extra} extra hit${r.extra > 1 ? 's' : ''} (${Object.entries(r.strays).map(([k, n]) => `${k} ${n}`).join(', ')})` : ''}`), passed, crooked,
    h('div', { class: 'big' }, big(r.on, `on time (${r.percent}%)`, 'on-t'), big(r.early, 'early', 'early'), big(r.late, 'late', 'late'), big(r.missed, 'missed', 'missed')),
    h('div', { class: 'cols' }, h('div', { class: 'panel', style: 'flex:2 1 520px' }, h('h3', { style: 'margin-bottom:10px' }, 'When each one landed'), r.rows.map((x) => h('div', { class: 'strip' }, h('b', {}, x.name), h('div', { class: 'track', style: `--edge:${50 - r.on_ms / 1.5}%`, role: 'img', 'aria-label': words(x) }, x.dots.map((d) => h('i', { style: `left:${Math.max(1, Math.min(99, 50 + d / 1.5))}%;background:${col(d)}` }))), h('span', { class: cls(x) }, words(x)))), h('p', { class: 'dim row between', style: 'font-size:14px;margin:6px 166px 0 120px' }, h('span', {}, 'Early 75 ms'), h('span', {}, 'On the click'), h('span', {}, 'Late 75 ms')), r.trouble.length > 1 && h('ul', {}, r.trouble.map((t) => h('li', {}, t.text)))),
      r.even && h('div', { class: 'panel', style: 'flex:1 1 320px' }, h('h3', {}, `How even the ${r.even.pad.toLowerCase()} was`), h('p', { class: 'dim' }, 'Taller is harder.'), h('div', { class: 'even', role: 'img', 'aria-label': r.even.text }, r.even.bars.map((b) => h('i', { class: b.weak ? 'weak' : '', style: `height:${b.vel / 1.27}%`, title: b.at }))), h('p', { style: 'margin-top:12px' }, r.even.text))), loops, nxt];
}
// which section of the song this is
function section(b) {
  const bar = Math.floor(Math.max(0, b) / run.beats) % run.bars + (run.options.bar || 1), at = run.parts.filter(([n]) => n <= bar).pop();
  return at ? `${at[1]}, b` : 'B';
}
// how often each bar goes wrong, and which ones to go round. Press a bar to start there, another to stretch it.
function riffBars(r) {
  if (!r.pattern || r.kind === 'lineup') return null;
  let [a, b] = r.riff, fresh = false; const n = r.pattern.length, word = () => n === 1 ? 'Slow it down and build it back up' : a === b ? `Loop bar ${a}` : `Loop bars ${a} to ${b}`;
  const start = btn(word(), () => play({ lesson: r.options.lesson, step: r.options.step, bar: a, to: b, riff: true }), { id: 'riff' });
  const bars = r.pattern.map((x, i) => btn(i + 1, () => { stay(); const k = i + 1; if (fresh && k > a && k < a + 4) { b = k; fresh = false; } else { a = b = k; fresh = true; } draw(); }, { class: 'bar', 'aria-label': `Bar ${i + 1}${x === null ? '' : `, wrong ${Math.round(x * 100)}% of the time`}`, style: `--bad:${x === null ? 'transparent' : x > 0.5 ? 'var(--red)' : x > 0.2 ? 'var(--orange)' : 'var(--green)'}` }));
  const draw = () => { put(start, word()); bars.forEach((x, i) => x.setAttribute('aria-pressed', String(i + 1 >= a && i + 1 <= b))); };
  draw();
  return h('div', { class: 'panel row between' }, h('div', { style: 'flex:1 1 420px' }, h('h3', {}, 'Riff Repeater'), h('p', { class: 'dim', style: 'margin:4px 0 0' }, n > 1 ? 'Slow first, then faster each time you get it. Orange and red bars go wrong the most.' : 'Slow first, then faster each time you get it.'), n > 1 && h('div', { class: 'row bars', role: 'group', 'aria-label': 'Bars' }, bars)), start);
}
const pair = (p) => h('div', { class: 'pair' }, h('b', {}, `${p.from} to ${p.to}`), h('i', { style: `--w:${Math.min(100, p.s / 4 * 100)}%;--pc:${p.s <= 1.5 ? 'var(--green)' : 'var(--orange)'}` }), h('span', { class: p.s <= 1.5 ? 'on-t' : 'late' }, `${p.s.toFixed(1)} s`));

// ---- the screens
const NOGEAR = { drums: 'No kit found. Plug it in, or try the F, J and K keys for kick, snare and hi-hat.', keys: 'No keyboard found. Plug it in, or try the A to L keys for C to C.' };
const CABLE = 'Check it\u2019s on, and that its USB cable goes straight into this PC. Some USB cables only charge, so try another one.';
const plug = (i) => !S.has[i] && !S.pretend && h('p', { class: 'dim' }, NOGEAR[i]);
const VIEWS = {
  async today() {
    const d = await get('home'), card = (i, t) => h('section', { class: 'panel today', style: `--c:var(--${i})` }, h('div', { class: 'row between' }, h('span', { class: 'c' }, kit[i]), h('span', { class: 'dim' }, `Level ${t.level} of 6`)), h('div', { class: 'bars', 'aria-hidden': 'true' }, [1, 2, 3, 4, 5, 6].map((n) => h('i', { class: n <= t.level ? 'on' : '' }))), h('div', {}, h('h3', {}, t.title), h('p', { style: 'margin-top:8px' }, t.why)),
      h('ul', { class: 'list' }, t.items.map((x) => h('li', {}, h('span', { class: 'num' }, `${x.min} min`), h('div', { class: 'grow' }, h('b', {}, x.what), h('div', { class: 'dim' }, x.title)), btn('Play', () => play({ lesson: x.lesson, step: x.step }), { 'aria-label': `Play ${x.title}` })))), plug(i), btn(`Start ${kit[i].toLowerCase()}`, () => play({ lesson: t.items[0].lesson, step: t.items[0].step }), { class: i }));
    return [h('div', { class: 'row between' }, h('div', {}, h('h2', {}, 'What do you want to play?'), h('p', { class: 'dim' }, 'Each session is about 15 minutes.')), d.streak > 1 && h('p', {}, h('b', { style: 'font-size:26px;color:var(--yellow)' }, `${d.streak} days`), ' in a row')),
      !S.settings.lined_up && h('div', { class: 'panel row between', style: 'border-color:var(--yellow)' }, h('p', {}, h('b', {}, 'Line up the click first. '), 'It takes 15 seconds, and early and late mean nothing until it\u2019s done.'), btn('Go to Set-up', () => show('setup'), { class: 'go' })),
      h('div', { class: 'cols', style: 'flex:1' }, ['drums', 'keys'].map((i) => d[i] && card(i, d[i])))];
  },
  drums: () => course('drums'), keys: () => course('keys'),
  async chords(name = 'C') {
    name = typeof name === 'string' ? name : name?.name ?? 'C'; const inv = arg?.inversion ?? 0;
    const [c, p] = await Promise.all([get('chord', { name, inversion: inv }), get('progress')]), cv = h('canvas', { role: 'img', 'aria-label': `${c.long} on the keys: ${c.names.join(', ')}`, style: 'height:270px' });
    const line = h('p', { class: 'say', 'aria-live': 'polite' }); let hide = false;
    const from = h('select', { 'aria-label': 'Change from' }, p.chords.map((x) => h('option', { selected: x.name === (name === 'C' ? 'Am' : 'C') }, x.name)));
    live = () => {
      chordKeys(cv, c, S.held, hide);
      const want = new Set(c.notes.map((n) => n % 12)), got = new Set(S.held.map((n) => n % 12)), miss = c.names.filter((_, i) => !got.has(c.notes[i] % 12)), extra = [...got].filter((n) => !want.has(n)).map((n) => SHARP[n]);
      const other = S.chord && S.chord !== c.name ? ` That's ${S.chord}.` : '';
      put(line, !got.size ? (hide ? `Play ${c.long} without looking it up.` : `Play ${c.names.join(', ')} with fingers ${c.fingers.join(', ')}.`) : !miss.length && !extra.length ? `Yes. That's ${c.long}.` : extra.length ? `Take off ${extra.join(' and ')}.${other}` : hide ? `Something's missing.${other}` : `Add ${miss.join(' and ')}.${other}`);
    };
    return [h('div', { class: 'row between' }, h('div', {}, h('h2', {}, c.long), h('p', {}, `${c.names.join(', ')}. ${c.built[0].toUpperCase()}${c.built.slice(1)}.`)), h('div', { class: 'row', role: 'group', 'aria-label': 'Inversion' }, Array.from({ length: c.inversions }, (_, i) => btn(['Root position', '1st inversion', '2nd inversion', '3rd inversion'][i], () => show('chords', { name, inversion: i }), { 'aria-pressed': String(i === inv) })))),
      cv, line,
      h('div', { class: 'row' }, btn('Hear it', () => chordSound(c.notes)), btn('Try it from memory', (e) => { hide = !hide; e.target.setAttribute('aria-pressed', String(hide)); live(); }, { 'aria-pressed': 'false' }), h('span', { style: 'margin-left:auto' }, 'Practise changing from '), from, btn(`to ${name}`, () => { if (from.value === name) say('Pick a different chord to come from.'); else play({ chords: [from.value, name] }); }, { class: 'keys' })),
      h('div', { class: 'cols' }, h('section', { class: 'panel', style: 'flex:1.4 1 480px' }, h('h3', {}, 'Your chords'), h('div', { class: 'chords' }, p.chords.map((x) => btn('', () => show('chords', x.name), { class: x.status, 'aria-pressed': String(x.name === name) })).map((b, i) => { b.append(p.chords[i].name, h('small', {}, p.chords[i].status)); return b; }))),
        h('section', { class: 'panel' }, h('h3', { style: 'margin-bottom:10px' }, 'How fast you change'), p.pairs.length ? p.pairs.slice(0, 7).map(pair) : h('p', { class: 'dim' }, 'Nothing timed yet. Pick a chord to come from and press the purple button.')))];
  },
  async progress() {
    const d = await get('progress'), top = Math.max(30, ...d.days.map((x) => x.drums + x.keys)), sum = (i) => Math.round(d.days.reduce((a, x) => a + x[i], 0));
    const path = (i) => h('section', { class: 'panel', style: `--c:var(--${i})` }, h('h3', { class: 'c' }, kit[i]), h('p', { class: 'dim', style: 'margin:4px 0 12px' }, d[i].trend ? `From the click: about ${d[i].trend.then} ms off when you started, ${d[i].trend.now} ms now` : 'Play a few more in time and this shows how your timing is going'), h('ul', { class: 'list' }, d[i].lessons.map((x) => h('li', {}, h('span', { class: `dot ${x.status === 'Done' ? 'on' : x.status === 'Now' ? 'now' : ''}` }, x.level), h('span', { class: 'grow', style: x.status === 'Now' ? 'font-weight:700' : '' }, x.title), h('span', { class: 'dim' }, x.status === 'Done' ? 'Done' : `${x.passed} of ${x.steps}`)))));
    return [h('div', { class: 'row between' }, h('h2', {}, 'Progress'), d.streak > 0 && h('p', {}, h('b', { style: 'font-size:26px;color:var(--yellow)' }, `${d.streak} day${d.streak > 1 ? 's' : ''}`), ' in a row')), h('div', { class: 'cols' }, path('drums'), path('keys')),
      h('section', { class: 'panel' }, h('div', { class: 'row between' }, h('h3', {}, 'Minutes a day, last two weeks'), h('div', { class: 'row', style: 'gap:22px' }, ['drums', 'keys'].map((i) => h('span', {}, h('i', { class: 'key', style: `background:var(--${i})` }), `${kit[i]}, ${sum(i)} min`)))), h('div', { class: 'days' }, d.days.map((x) => h('div', { title: `${x.drums} min drums, ${x.keys} min keyboard` }, h('div', { class: 'col' }, ['keys', 'drums'].map((i) => x[i] > 0 && h('i', { style: `height:${Math.max(3, x[i] / top * 116)}px;background:var(--${i})` }))), +x.day.slice(8)))))];
  },
  async lessons(sel) {
    const d = await get('lessons'), ask = typeof sel === 'string' && d.lessons.find((x) => x.id === sel), row = ask || d.lessons.find((x) => x.by !== 'Built in') || d.lessons[0], v = await get('lesson', { id: row.id });
    const when = (t) => t ? new Date(t * 1000).toLocaleDateString('en-AU', { day: 'numeric', month: 'short' }) : '';
    const change = (p) => p.then((r) => { S = r; show('lessons', row.id).then(() => say(r.said)); }).catch(() => {});
    return [h('div', { class: 'row between' }, h('h2', {}, 'Lessons and songs'), btn(`Claude can edit: ${S.settings.claude_edit ? 'on' : 'off'}`, () => act('switch', { name: 'claude_edit', on: !S.settings.claude_edit }).then((r) => { S = r; show('lessons', row.id); }).catch(() => {}), { 'aria-pressed': String(S.settings.claude_edit) })),
      S.problems.length > 0 && h('p', { class: 'say late' }, S.problems.join(' ')),
      h('div', { class: 'cols', style: 'flex:1' }, h('section', { class: 'panel scroll', style: 'flex:2 1 600px;padding:10px 12px' }, h('table', {}, h('thead', {}, h('tr', {}, ['Lesson or song', 'Instrument', 'Level', 'Last changed by', 'Status'].map((t) => h('th', { scope: 'col' }, t)))), h('tbody', {}, d.lessons.map((x) => h('tr', { class: x.id === row.id ? 'sel' : '' }, h('td', {}, btn(x.title, () => show('lessons', x.id), { 'aria-current': x.id === row.id ? 'true' : null })), h('td', { style: `color:var(--${x.instrument});font-weight:600` }, kit[x.instrument]), h('td', {}, x.level), h('td', {}, x.by === 'Built in' ? x.by : `${x.by === 'you' ? 'You' : x.by}, ${when(x.at)}`), h('td', { class: x.status }, x.status || (x.done ? 'Done' : ''))))))),
        h('section', { class: 'panel', style: 'flex:1 1 340px;display:flex;flex-direction:column;gap:14px' }, h('div', {}, h('h3', { style: 'font-size:24px' }, row.title), h('p', { class: 'dim' }, row.by === 'Built in' ? row.about : `${row.status} by ${row.by}, ${when(row.at)}`)), row.why && h('p', {}, row.why), row.changes.length > 0 && h('ul', { style: 'margin:0;padding-left:20px' }, row.changes.map((c) => h('li', {}, c))),
          h('ul', { class: 'list' }, v.progress.map((s, i) => h('li', {}, h('span', { class: 'grow' }, `${i + 1}. ${s.title}`, s.passed && h('b', { class: 'on-t' }, '  passed')), btn('Play', () => play({ lesson: row.id, step: i }), { 'aria-label': `Play ${s.title}` })))),
          h('div', { class: 'row' }, row.can_undo && btn('Undo this change', () => change(act('undo_lesson', { id: row.id }))), btn('Take off the list', () => { if (confirm(`Take ${row.title} off the list? You can put it back from here.`)) act('delete_lesson', { id: row.id }).then((r) => { S = r; show('lessons'); }).catch(() => {}); })))),
      d.deleted.length > 0 && h('section', { class: 'panel' }, h('h3', {}, 'Taken off the list'), h('ul', { class: 'list' }, d.deleted.map((x) => h('li', {}, h('span', { class: 'grow' }, x.id, h('span', { class: 'dim' }, `  by ${x.by}, ${when(x.at)}`)), btn('Put it back', () => act('undo_lesson', { id: x.id }).then((r) => { S = r; show('lessons', x.id); }).catch(() => {}))))))];
  },
  async setup() {
    const pads = (await get('format')).pads, box = h('div', { class: 'row' }), last = h('p', { class: 'say' }), list = h('ul', { class: 'list' }), knobs = h('ul', { class: 'list' }), learn = h('p', { class: 'late', 'aria-live': 'polite' }); let key = '';
    for (const p of pads) box.append(btn(p, () => quiet(act('learn_pad', { pad: S.learn_pad === p ? null : p })), { 'data-pad': p, style: 'min-width:120px' }));
    let n = S.pad?.n;
    live = () => {
      const k = JSON.stringify(S.gear);
      if (k !== key) { key = k; list.replaceChildren(...(S.gear.length ? S.gear.map((x) => h('li', {}, h('span', { class: 'grow' }, h('b', {}, x.name), x.problem && h('span', { class: 'late' }, `  ${x.problem}`)), h('select', { 'aria-label': `What ${x.name} is`, onchange: (e) => quiet(act('role', { name: x.name, role: e.target.value })) }, [['drums', 'Drums'], ['keys', 'Keyboard'], ['buttons', 'Buttons'], ['off', 'Not used']].map(([v, t]) => h('option', { value: v, selected: v === x.role }, t))))) : [h('li', {}, 'No MIDI gear found. Check the USB cable and that it\u2019s switched on.')])); }
      for (const b of box.children) b.setAttribute('aria-pressed', String(b.dataset.pad === S.learn_pad));
      const kb = JSON.stringify([S.buttons, S.learn_button]);
      if (knobs.dataset.key !== kb) { knobs.dataset.key = kb; knobs.replaceChildren(...[['again', 'Play it again'], ['next', 'Next'], ['stop', 'Stop'], ['hear', 'Hear it'], ['riff', 'Riff Repeater']].map(([id, name]) => h('li', {}, h('b', { style: 'width:130px' }, name), h('span', { class: S.learn_button === id ? 'grow late' : 'grow dim', 'aria-live': 'polite' }, S.learn_button === id ? 'Press the button or pedal now.' : said(S.buttons[id])), btn(S.learn_button === id ? 'Cancel' : 'Learn', () => quiet(act('learn_button', { name: S.learn_button === id ? null : id })), { 'aria-label': `${S.learn_button === id ? 'Cancel' : 'Learn'} ${name}` }), S.buttons[id] && btn('Clear', () => quiet(act('forget_button', { name: id })), { 'aria-label': `Clear ${name}` })))); }
      put(learn, S.learn_pad ? `Hit the ${S.learn_pad} now.` : '');
      put(last, S.pad ? `${S.pad.pad || 'Not a pad this app knows'}, strength ${S.pad.vel}` : 'Hit any pad.');
      if (S.pad && S.pad.n !== n) { n = S.pad.n; const b = [...box.children].find((x) => x.dataset.pad === S.pad.pad); if (b) { b.classList.remove('hit'); void b.offsetWidth; b.classList.add('hit'); } }
    };
    return [h('h2', {}, 'Set-up'), h('div', { class: 'cols' }, h('section', { class: 'panel' }, h('div', { class: 'row between' }, h('h3', {}, 'What\u2019s plugged in'), btn('Look again', () => quiet(act('look')))), list, h('p', { class: 'dim', style: 'margin-top:10px' }, 'Kit or keyboard not there? ' + CABLE + ' If it says another program is using it, close that program first.')),
      h('section', { class: 'panel' }, h('h3', {}, 'Line up the click'), h('p', { style: 'margin:8px 0 14px' }, 'Hit the snare, or any key, on every click: 4 to count in, then 16. This works out how late the click reaches you.'), h('p', { class: 'dim', style: 'margin-bottom:14px' }, S.settings.lined_up ? `Lined up: ${Math.round(S.settings.click_ms)} ms is taken off. Do it again if you change speakers or headphones.` : 'Not lined up yet.'), h('div', { class: 'row' }, btn('With the drums', () => lineup('drums'), { class: 'drums' }), btn('With the keyboard', () => lineup('keys'), { class: 'keys' })))),
    h('section', { class: 'panel' }, h('h3', {}, 'Pads'), h('p', { style: 'margin:8px 0 14px' }, 'Hit each pad: its button should flash. If the wrong one flashes, press the right button here, then hit the pad.'), last, h('div', { style: 'height:12px' }), box, learn, h('div', { class: 'row', style: 'margin-top:12px' }, btn('Back to the TD-17\u2019s own pads', () => quiet(act('forget_pads'))))),
    h('section', { class: 'panel' }, h('h3', {}, 'Buttons on a MIDI controller'), h('p', { style: 'margin:8px 0 14px' }, 'Set the controller to Buttons in the list above, press Learn, then press its button or pedal. A spare pad on the kit works too, but only between goes.'), knobs),
    h('section', { class: 'panel' }, h('h3', {}, 'Passing a step'), h('p', { style: 'margin:8px 0 14px' }, 'A step keeps rolling until you hold this. With Auto on, whatever is next then starts by itself, so you never have to touch the computer. It waits if you press Stop or walk away.'), h('p', { style: 'margin:0 0 14px' }, 'Mix it up varies what comes next. When it\u2019s going well you get harder ones, now and then from another lesson. After 2 minutes on one that isn\u2019t coming you get something easier, then another try.'), h('p', { style: 'margin:0 0 14px' }, 'Master Mode fades the notes out bar by bar as you get them right, and brings them back where you miss, until you play from memory. A step you\u2019ve already passed then keeps going until the notes are gone.'), h('div', { class: 'row' }, choose('On time, percent', 'pass_percent', [60, 65, 70, 75, 80, 85, 90, 95], '%'), choose('For how long', 'pass_seconds', [5, 10, 15, 20, 30, 45, 60], ' seconds'), btn('Auto', (e) => flip('auto_next', e), { 'aria-pressed': String(S.settings.auto_next) }), btn('Mix it up', (e) => flip('mix', e), { 'aria-pressed': String(S.settings.mix), title: 'Auto varies what comes next' }), btn('Master Mode', (e) => flip('master', e), { 'aria-pressed': String(S.settings.master), title: 'The notes fade out as you learn them' }), choose('Next one starts after', 'next_seconds', [3, 5, 10, 15, 20, 30], ' seconds')))];
  },
};
const said = (b) => { const m = /^(\w+) (\d+) ch (\d+)$/.exec(b ?? ''); return m ? `${{ note: 'Note', cc: 'Controller', program: 'Program change' }[m[1]]} ${m[2]}, channel ${m[3]}` : 'Not set'; };
function choose(label, name, values, unit) {
  const now = S.settings[name], all = values.includes(now) ? values : [...values, now].sort((a, b) => a - b);
  return h('label', {}, label + ' ', h('select', { onchange: (e) => { const s = name === 'next_seconds' ? { seconds: +e.target.value } : { percent: S.settings.pass_percent, seconds: S.settings.pass_seconds, [name.slice(5)]: +e.target.value }; quiet(act(name === 'next_seconds' ? name : 'passing', s).then((d) => { S = d; })); } }, all.map((v) => h('option', { value: v, selected: v === now }, v + unit))));
}
async function course(i) {
  const d = await get('lessons'), p = (await get('progress'))[i], rows = d.lessons.filter((x) => x.instrument === i), now = p.lessons.find((x) => x.status === 'Now');
  const pick = arg && rows.some((x) => x.id === arg) ? arg : now?.id ?? rows[0].id, v = await get('lesson', { id: pick }), nextStep = v.progress.findIndex((s) => !s.passed);
  return [h('div', { class: 'row between' }, h('h2', {}, kit[i]), plug(i)), h('div', { class: 'cols', style: `--c:var(--${i});flex:1` },
    h('section', { class: 'panel', style: 'flex:1 1 340px' }, h('h3', {}, 'Lessons'), h('ul', { class: 'list', style: 'margin-top:10px' }, rows.map((x) => lessonRow(x, x.id === pick, i, now)))),
    h('section', { class: 'panel', style: 'flex:1.6 1 460px' }, h('h3', { style: 'font-size:26px' }, v.lesson.title), h('p', { class: 'dim', style: 'margin:4px 0 12px' }, v.lesson.about), h('ul', { class: 'list' }, v.progress.map((s, n) => h('li', {}, h('span', { class: `dot ${s.passed ? 'on' : n === nextStep ? 'now' : ''}` }, n + 1), h('div', { class: 'grow' }, h('b', {}, s.title), h('div', { class: 'dim' }, `${v.lesson.steps[n].wait ? 'Waits for you' : `${Math.round(s.bpm)} bpm`}${s.passed ? ', passed' : ''}${s.memory ? ', from memory' : ''}`)), btn('Play', () => play({ lesson: pick, step: n }), { class: n === Math.max(0, nextStep) ? i : '', 'aria-label': `Play ${s.title}` }))))))];
}
function lessonRow(x, on, i, now) {
  const b = btn('', () => show(i, x.id), { class: 'line', style: on ? 'background:#26282f' : '' });
  b.append(h('span', { class: `dot ${x.done ? 'on' : now?.id === x.id ? 'now' : ''}` }, x.level), h('span', { class: 'grow' }, x.title, h('div', { class: 'dim', style: 'font-size:15px' }, x.kind === 'warmup' ? 'Warm-up' : x.kind === 'song' ? 'Song' : `${x.steps.length} steps`)));
  return h('li', { style: 'padding:2px 0' }, b);
}
async function lineup(instrument) { try { await wake(); } catch (e) { say(e.message); return; } if (player) await leave(); try { await act('lineup', { instrument }); } catch { return; } await begin(); }
const lineupScreen = () => [h('div', { class: 'panel', style: 'text-align:center;padding:70px 20px' }, h('h2', { id: 'count', style: 'font-size:56px', 'aria-live': 'off' }, 'Get ready'), h('p', { style: 'margin:20px 0 30px;font-size:20px' }, run.instrument === 'drums' ? 'Hit the snare on every click.' : 'Play any key on every click.'), btn('Stop', () => home(), { class: 'stop' }))];

// ---- what the app says
function heard(d) {
  S = d;
  if (d.press) button(d.press);
  const g = $('#gear'), key = JSON.stringify(d.gear);
  if (g.dataset.key !== key) { g.dataset.key = key; const used = d.gear.filter((x) => x.role !== 'off'); g.replaceChildren(...(used.length ? used.map((x) => h('span', { class: x.problem ? 'bad' : '' }, x.problem ? `${x.name}: in use elsewhere` : x.name)) : [h('span', { class: 'no' }, 'Nothing plugged in')])); }
  const u = d.update, ready = !!u.found && u.can_install; $('#updates').hidden = !u.can_install; $('#updates').classList.toggle('on', ready); put($('#updates'), ready ? `Update to ${u.found}` : 'Updates');
  put($('#upver'), u.version); put($('#uptext'), u.text); $('#upgo').hidden = !ready; $('#upgo').disabled = $('#upcheck').disabled = u.state !== 'idle';
  if (player && run) {
    during();
    if (d.result && !d.run && shown !== run.id) { shown = run.id; const r = d.result, was = run; player.stop(); player = null; run = null; if (r.straight_on) { play(r.next.options); return; } view = 'result'; token++; main.className = ''; main.replaceChildren(...[resultScreen(r)].flat().filter(Boolean)); last = r; rollOn(r); mark(was.kind === 'lineup' ? 'setup' : was.options.chords ? 'chords' : was.instrument); window.scrollTo(0, 0); }
  } else live?.();
}
function restarted() { if (player && !S.run) { player.stop(); player = null; run = null; show('today'); } } // the app was closed and opened again part-way
$('#updates').onclick = () => $('#updlg').showModal();
$('#upcheck').onclick = () => quiet(act('update_check').then(heard));
$('#upgo').onclick = () => quiet(act('update').then(heard));
addEventListener('resize', () => live?.());
for (const [type, vel] of [['keydown', 100], ['keyup', 0]]) addEventListener(type, (e) => {
  const k = PCKEYS[e.key.toLowerCase()];
  if (!k || !S || e.repeat || e.ctrlKey || e.altKey || e.metaKey || /SELECT|INPUT/.test(e.target.tagName) || (S.has[k[0]] && !S.pretend) || (k[0] === 'drums' && !vel)) return;
  quiet(act('play', { role: k[0], note: k[1], vel, ago: Math.max(0, (performance.now() - e.timeStamp) / 1000) }));
});
let first = true, back = false;
function listen() {
  const es = new EventSource('/api/events');
  es.onmessage = (e) => { heard(JSON.parse(e.data)); if (back) { back = false; say(); restarted(); } if (first) { first = false; show('today'); } };
  es.onerror = () => { es.close(); back = true; say('The app isn\u2019t answering. Trying again\u2026'); setTimeout(listen, 1500); };
}
listen();
