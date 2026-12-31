"""Joins it all up: listens, runs a lesson, scores it, remembers it, and works out what's next."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

from . import music
from .lessons import Bad, Library
from .master import Fade
from .midi import gear
from .mix import Mix
from .riff import Riff
from .score import LEEWAY, ON_MS, Follow, Judge, Note, Plan, alike, headline, plan, report, verdict
from .settings import History, Store
from .update import Updater

log = logging.getLogger(__name__)
DOUBLE_S = 0.025  # the same pad twice this close is one stroke read twice
CLEAN = 92  # percent on time that speeds it up
STUCK_S = 300  # this long on a step without passing it, and it's broken into parts
TURN_S = 120  # when Auto mixes things up, this long on one that isn't coming, then something easier
PART_S = 180  # and this long on one part of a step
ROLL_S = 360  # a step rolls on until it's passed or stopped, for this long at most
IDLE_S = 15  # nothing played for this long: whoever it was has gone
BACK_DAYS = (1, 3, 7, 16, 35)  # a passed step comes back after this long, longer each time it still goes well
BACK_EVERY = 2  # and in between, after this many new ones
FEW = 8  # notes: stopped before this many, there's nothing to say about it
EACH = 60  # and no pad or hand under this, or a snare that's always late would hide behind the hi-hat
ROUNDS = 2  # good runs in a row to pass a step that waits: it has no time to hold
SOLID_HITS, SOLID_S = 10, 1.5  # a chord is solid after this many, if changes into it are this quick
LINEUP_BPM, LINEUP_HITS = 80, 16
REST_S = 10.0  # a stop longer than this isn't practice time
BUTTONS = ("again", "next", "stop", "hear", "riff")  # what a button on a MIDI controller can do
MODES = ("time", "follow", "wait")  # keeps time | stops when you stop | no beat at all, only the right notes


class Refused(Exception):
    """Can't be done just now. The text is for the screen."""


class Run:
    def __init__(self, ident: int, kind: str, instrument: str, title: str, bpm: float, p: Plan, leeway: str = "some") -> None:
        self.id, self.kind, self.instrument, self.title, self.bpm, self.plan = ident, kind, instrument, title, bpm, p
        self.lesson: dict[str, Any] | None = None
        self.step: dict[str, Any] | None = None
        self.partial = False  # one bar or some pads only: doesn't count towards moving on
        self.options: dict[str, Any] = {}
        self.t0: float | None = None  # time.perf_counter() at beat 0, once the screen has started the click
        self.state = "ready"  # ready | playing | done | stopped
        self.judge = Judge(p.notes, bpm)
        self.marks: list[list[Any]] = []  # [note, ms or None, verdict]
        self.follow = Follow(p.notes, bpm, leeway) if kind == "follow" else None
        self.held_at, self.rested = 0.0, 0.0
        self.wait = kind in ("wait", "chords")
        self.group, self.group_at, self.began = 0, 0.0, 0.0
        self.groups: list[list[Note]] = []
        for n in p.notes:
            if n.group == len(self.groups):
                self.groups.append([])
            self.groups[n.group].append(n)
        self.wrong: list[int] = []  # wrong keys in the group being waited for
        self.wrong_groups = 0
        self.changes: list[tuple[str, str, float]] = []
        self.raw: list[float] = []
        self.rolls = False
        self.demo = 0.0  # beats played to you first
        self.last_hit = 0.0
        self.end: float | None = None  # ms: this run is over at the end of that bar
        self.met = self.stuck = False  # because it was held for long enough, or because it's time to break it up
        self.turn = False  # or because something easier will do more good right now
        self.left = False  # Stop was pressed, or nobody's playing: don't start anything by itself
        self.fade: Fade | None = None  # Master Mode
        self.memory = False  # it has been passed before, so now it's held with nothing to look at
        self.scored: list[Note] | None = None  # what the result is about, if not all of it
        self.extra = 0

    def ms(self, t: float) -> float:
        return (t - (self.t0 or 0)) * 1000

    def verdicts(self) -> dict[int, str]:
        return {i: v for i, _, v in self.marks}


def good_run(rep: dict[str, Any], need: float) -> bool:
    return rep["percent"] >= need and all(100 * x["on"] >= min(EACH, need) * x["notes"] for x in rep.get("rows", []))


class Practice:
    def __init__(self, folder: Path, pretend: bool = False) -> None:
        self.folder, self.pretend = folder, pretend
        self.lock = threading.RLock()
        self.changed = threading.Condition(self.lock)
        self.rev = 0
        self.library = Library(folder)
        self.settings = Store(folder / "settings.json", {"roles": {}, "pads": {}, "click_ms": 0.0, "lined_up": False, "claude_edit": True,
                                                         "click": True, "backing": True, "order": {}, "stop_go_drums": False, "stop_go_keys": False,
                                                         "leeway": "some", "pass_percent": 80, "pass_seconds": 10, "auto_next": True, "mix": True, "master": False,
                                                         "next_seconds": 10, "buttons": {}})
        self.progress = Store(folder / "progress.json", {"passed": {}, "good": {}, "bpm": {}, "chords": {}, "pairs": {}, "heard": {}, "back": {}, "aside": {},
                                                         "bars": {}, "fade": {}, "memory": {}})
        self.tries: dict[str, float] = {}  # seconds spent on each step since it was last passed or broken up
        self.parts: list[dict[str, Any]] = []  # a step that's been broken up: what to play, in order
        self.mix = Mix(self)
        self.riff = Riff(self)
        self.new_ones = 0  # steps passed since an old one came back
        self.history = History(folder / "history.jsonl")
        self.gear = gear(self.hear, self.settings.data["roles"], pretend)
        self.gear.on_change = self._gear_changed
        self.gear.on_control = self.control
        self.learn_button: str | None = None
        self.press: dict[str, Any] = {"n": 0, "do": ""}  # the last button pressed: the screen acts on it
        self.value: dict[str, tuple[int, float]] = {}
        self.finished = -9.0
        self.run: Run | None = None
        self.result: dict[str, Any] | None = None
        self.runs = 0
        self.held: dict[int, float] = {}
        self.last_hit: dict[str | int, float] = {}
        self.pad_seen: dict[str, Any] | None = None  # the last pad hit, for Set-up
        self.learn_pad: str | None = None
        self.updater = Updater(folder, self.blocked)
        self.today: Callable[[], datetime] = datetime.now
        self._alive = True

    def start(self) -> None:
        self.gear.start()
        threading.Thread(target=self._tick, name="run", daemon=True).start()

    def stop_app(self) -> None:
        self._alive = False
        self.gear.stop()

    def bump(self) -> None:
        with self.lock:
            self.rev += 1
            self.changed.notify_all()

    def _gear_changed(self) -> None:
        with self.lock:
            if not self.gear.has("keys"):
                self.held.clear()  # unplugged with a key down: it will never say it was let go
            self.bump()

    def blocked(self) -> str:
        return "Finish or stop what you're playing first." if self.run and self.run.state in ("ready", "playing") else ""

    # ---- playing

    def hear(self, role: str, note: int, vel: int, t: float) -> None:
        with self.lock:
            if role == "drums":
                if vel:
                    self._drum(note, vel, t)
            elif role == "keys":
                self._key(note, vel, t)
            self.bump()

    def control(self, role: str, what: str, value: int) -> None:
        """A message that a button could have sent, from any gear in use."""
        if role == "off" or role == "drums" and what.startswith("cc "):  # the hi-hat pedal never stops talking
            return
        with self.lock:
            now = time.perf_counter()
            was, at = self.value.get(what, (0, -9.0))
            self.value[what] = value, now
            # some send 127 then 0, some only ever 127
            if not value or (what.startswith("cc ") and value < 64) or (was and now - at < 0.25):
                return
            buttons: dict[str, str] = self.settings.data["buttons"]
            if self.learn_button:
                for k in [k for k, v in buttons.items() if v == what]:
                    del buttons[k]
                buttons[self.learn_button], self.learn_button = what, None
                self.settings.save()
                self.bump()
                return
            do = next((k for k, v in buttons.items() if v == what), None)
            if not do:
                return
            if role != "buttons" and (self.run or now - self.finished < 1):
                return  # a pad or a key only counts between goes, or playing it would set it off
            self.press = {"n": self.press["n"] + 1, "do": do}
            self.bump()

    def set_learn_button(self, name: str | None) -> None:
        with self.lock:
            if name is not None and name not in BUTTONS:
                raise Refused("There is no such button.")
            self.learn_button = name
            self.bump()

    def forget_button(self, name: str) -> None:
        with self.lock:
            self.settings.data["buttons"].pop(name, None)
            self.settings.save()
            self.bump()

    def pad(self, note: int) -> str:
        return self.settings.data["pads"].get(str(note)) or music.TD17.get(note, "")

    def _drum(self, note: int, vel: int, t: float) -> None:
        if self.learn_pad:
            self.settings.data["pads"][str(note)] = self.learn_pad
            self.settings.save()
            self.learn_pad = None
        pad = self.pad(note)
        self.pad_seen = {"note": note, "pad": pad, "vel": vel, "n": (self.pad_seen or {"n": 0})["n"] + 1}
        name: str | int = pad or note
        if abs(t - self.last_hit.get(name, -9.0)) < DOUBLE_S:
            return
        self.last_hit[name] = t
        r = self.run
        if not r or r.state != "playing" or r.instrument != "drums" or not pad:
            return
        if r.kind == "lineup":
            r.raw.append(r.ms(t))
            return
        keys: list[str | int] = [pad, "Hi-hat"] if pad == "Open hi-hat" else [pad]
        if pad == "Hi-hat pedal" and not any(n.key == pad for n in r.plan.notes):
            return  # closing the hi-hat with your foot isn't a mistake
        self._timed(r, keys, t, vel)

    def _followed(self, r: Run, f: Follow, keys: list[str | int], t: float, vel: int) -> None:
        was, stops = f.held, len(f.stopped)
        notes, move = f.hit(keys, r.ms(t) - self.settings.data["click_ms"], vel)
        if not notes:
            return
        late = {n.i for n in f.stopped[-1]} if len(f.stopped) > stops else set()
        r.marks += [[n.i, None if n.i in late else round(n.got or 0), "waited" if n.i in late else "on"] for n in notes]
        r.t0 = (r.t0 or 0) + move / 1000  # the beat it stopped at is now
        if was:
            r.rested += max(0.0, time.perf_counter() - r.held_at - REST_S)
        self._held_it(r)

    def _timed(self, r: Run, keys: list[str | int], t: float, vel: int) -> None:
        if r.follow:
            return self._followed(r, r.follow, keys, t, vel)
        ms = r.ms(t) - self.settings.data["click_ms"]
        if ms < -200:
            return  # the count-in
        n = r.judge.hit(keys, ms, vel)
        r.last_hit = ms
        if n and n.got is not None:
            r.marks.append([n.i, round(n.got), verdict(n.got, self.on_ms)])
            self._held_it(r)

    @property
    def on_ms(self) -> float:
        return ON_MS[self.settings.data["leeway"]]

    def _window(self, r: Run) -> tuple[list[Note], dict[str, Any]]:
        """The last so many seconds of playing: its notes, and how it's going."""
        need, secs = self.settings.data["pass_percent"], self._long_enough(r)
        if r.follow:
            clean = min(secs, r.follow.clean_ms() / 1000)
            return [], {"percent": None, "seconds": clean, "of": secs, "need": need, "weak": "", "ok": clean >= secs - 0.001}
        known = [n for n in r.plan.notes if n.got is not None or n.missed]
        if not known:
            return [], {"percent": None, "seconds": 0, "of": secs, "need": need, "weak": "", "ok": False}
        last = known[-1].at * r.judge.ms
        notes = [n for n in known if n.at * r.judge.ms > last - secs * 1000 + 1e-6]
        rep = report(notes, 0, r.plan.beats, self.on_ms)
        weak = next((x["name"] for x in rep["rows"] if 100 * x["on"] < min(EACH, need) * x["notes"]), "")
        long = min(secs, (last + r.judge.ms) / 1000)
        held = long >= secs - 0.001 and good_run(rep, need)
        fading = held and r.memory and r.fade is not None and not r.fade.gone
        return notes, {"percent": rep["percent"], "seconds": long, "of": secs, "need": need, "weak": weak if rep["percent"] >= need else "",
                       "ok": held and not fading, "fading": fading}

    def _long_enough(self, r: Run) -> float:
        """The seconds from Set-up, or once through the pattern when it has a bar that's different, or a fill would never be heard."""
        secs: float = self.settings.data["pass_seconds"]
        if r.step and not r.options["bar"] and (1 < r.step["bars"] <= 4 and not alike(r.step) or r.step.get("section")):
            secs = max(secs, round(r.step["bars"] * r.plan.beats * 60 / r.bpm))
        return secs

    def _faded(self, r: Run) -> None:
        if r.fade and r.fade.look(r.verdicts()):
            self.bump()

    def _held_it(self, r: Run) -> None:
        """Good for long enough? Then this bar is the last."""
        self._faded(r)
        if not r.rolls or r.end is not None:
            return
        notes, w = self._window(r)
        if w["ok"]:
            bar = r.plan.beats * 60000 / r.bpm
            now = r.ms(time.perf_counter()) - self.settings.data["click_ms"]
            r.end, r.met = (now // bar + 1) * bar, True
            if not r.follow:
                r.scored, r.extra = notes, sum(t >= notes[0].at * r.judge.ms for t, _ in r.judge.extra)

    def _key(self, note: int, vel: int, t: float) -> None:
        if not vel:
            self.held.pop(note, None)
            return
        self.held[note] = t
        r = self.run
        if not r or r.state != "playing" or r.instrument != "keys":
            return
        if r.kind == "lineup":
            r.raw.append(r.ms(t))
        elif r.wait:
            self._waited(r, note, t)
        else:
            self._timed(r, [note], t, vel)

    def _waited(self, r: Run, note: int, t: float) -> None:
        """Moves on once every wanted key is down together. A key held over from the last chord counts, if it's in both."""
        want = {int(n.key) for n in r.groups[r.group]}
        if note not in want:
            if note not in r.wrong:
                r.wrong.append(note)
            return
        before = {int(n.key) for n in r.groups[r.group - 1]} if r.group else set()
        fresh = {n for n in want if self.held.get(n, -1.0) > r.group_at}
        if not want <= self.held.keys() or not fresh or (want == before and fresh != want):
            return
        for n in r.groups[r.group]:
            n.got = 0.0
            r.marks.append([n.i, 0, "wrong" if r.wrong else "on"])
        if r.wrong:
            r.wrong_groups += 1
        now, prev = r.groups[r.group][0].label, r.groups[r.group - 1][0].label if r.group else ""
        if r.kind == "chords":
            seen = self.progress.data["chords"].setdefault(now, {"hits": 0})
            seen["hits"] += 0 if r.wrong else 1
            if prev:
                r.changes.append((prev, now, t - r.group_at))
        r.group_at, r.wrong = t, []
        r.group += 1
        self._faded(r)
        if r.group == len(r.groups):
            self._finish(r)

    def prepare(self, lesson: str = "", step: int = 0, bpm: float | None = None, bar: int | None = None, only: list[str] | None = None,
                mode: str | None = None, chords: list[str] | None = None, hear: bool | None = None, part: int | None = None,
                to: int | None = None, riff: bool = False) -> None:
        """Get a run ready. The screen starts it with `go`, so the click and the clock agree. `hear` plays it to you first; left out,
        that's only for a step with a beat you haven't come across yet. `riff` goes round some bars, getting faster."""
        with self.lock:
            if mode is not None and mode not in MODES:
                raise Refused("There is no such way to play.")
            if chords:
                for c in chords:
                    music.split_chord(c)
                if len(chords) < 2:
                    raise Refused("Pick two chords to change between.")
                x: dict[str, Any] = {"title": f"{' to '.join(chords)}", "id": "chords", "chords": chords, "inversion": 0, "beats": 4, "bars": len(chords),
                                     "repeat": 6, "bpm": 60, "top_bpm": 60, "wait": True, "tip": "Move all your fingers at once.", "fun": False, "per_beat": 2}
                les: dict[str, Any] | None = None
                instrument = "keys"
            else:
                les = self.library.get(lesson)
                if not 0 <= step < len(les["steps"]):
                    raise Refused("There is no such step.")
                x, instrument = les["steps"][step], les["instrument"]
            if riff and mode != "follow" and les:
                if "chords" in x:
                    raise Refused("Riff Repeater needs a step with bars in it. This one is chord changes.")
                f = self.riff.prepare(les, step, bpm, bar, to, only)
                bpm, bar, to, mode = f["bpm"], f["bar"], f["to"], "time"
                hear = f["new"] if hear is None else hear
            else:
                self.riff.now, riff, to = None, False, None
            if "chords" in x:
                mode = "wait"
            elif mode is None:
                mode = "wait" if x.get("wait") else "follow" if self.settings.data[f"stop_go_{instrument}"] else "time"
            elif mode == "wait" and instrument == "drums":
                mode = "follow"
            speed = float(bpm or (self.speed(les, x) if les else x["bpm"]))
            if not 30 <= speed <= 240:
                raise Refused("The speed has to be from 30 to 240 bpm.")
            ends = x["fun"] and not bar and not only or les and les["kind"] == "song" and not x.get("section")  # a song has an end
            rolls = mode != "wait" and not riff and not ends
            try:
                p = plan(x, bar, only, ROLL_S * speed / 60 if rolls else 0, to)
            except ValueError as e:
                raise Refused(str(e)) from None
            if part is None or not 0 <= part < len(self.parts):
                self.parts, part = [], None  # gone on to something else
            self.runs += 1
            r = Run(self.runs, "chords" if "chords" in x else mode, instrument, x["title"], speed, p, self.settings.data["leeway"])
            r.lesson, r.step, r.partial, r.rolls = les, x, bool(bar or only), rolls
            r.options = {"lesson": lesson, "step": step, "bpm": speed, "bar": bar, "only": only, "mode": mode, "chords": chords, "part": part,
                         "to": to, "riff": riff}
            key = f"{lesson}#{x['id']}"
            if hear is None:
                hear = mode != "wait" and not r.partial and key not in self.progress.data["heard"] and key not in self.progress.data["passed"]
            if hear:
                bars = max(2, (to or bar) - bar + 1 if bar else min(x["bars"], 4 if instrument == "keys" else 2))
                r.demo = min(p.total, bars * p.beats)
                if les and not r.partial:
                    self.progress.data["heard"][key] = True
                    self.progress.save()
            if self.settings.data["master"] and les and not r.partial and "chords" not in x:
                r.fade = Fade(r, self.progress.data["fade"].get(key), self.today().toordinal(), self.settings.data["pass_percent"])
                r.memory = rolls and self.is_passed(les, x)
            self.run, self.result = r, None
            self.bump()

    def lineup(self, instrument: str) -> None:
        with self.lock:
            if instrument not in ("drums", "keys"):
                raise Refused("Line up with the drums or the keyboard.")
            self.runs += 1
            key: str | int = "Snare" if instrument == "drums" else 60
            p = Plan([Note(i, key, float(i), group=i) for i in range(LINEUP_HITS)], 4, float(LINEUP_HITS))
            self.run, self.result = Run(self.runs, "lineup", instrument, "Line up the click", LINEUP_BPM, p), None
            self.bump()

    def go(self, run: int, t0: float) -> None:
        with self.lock:
            r = self.run
            if not r or r.id != run or r.state != "ready":
                raise Refused("That run is gone. Start again.")
            if not r.wait and abs(t0 - time.perf_counter()) > 90:
                raise Refused("The clocks don't agree. Start again.")
            now = time.perf_counter()
            r.t0 = now if r.wait else t0
            r.state, r.began, r.group_at = "playing", max(now, r.t0), now
            self.bump()

    def stop(self) -> None:
        with self.lock:
            r = self.run
            if r and r.state in ("ready", "playing"):
                began = r.state == "playing"
                r.state = "stopped"
                if began and r.kind != "lineup":
                    self._remember(r, None)
            self.run = None
            self.bump()

    def end(self) -> None:
        """Stop was pressed: say how it went, if there's enough to go on."""
        with self.lock:
            r = self.run
            if not r or r.state != "playing" or r.wait or r.kind == "lineup":
                return self.stop()
            known = [n for n in r.plan.notes if n.got is not None or n.missed]
            if (r.follow.g if r.follow else len(known)) < FEW or not r.marks or all(m[2] == "missed" for m in r.marks):
                return self.stop()
            if r.scored is None and not r.follow:
                r.scored, r.extra = known, len(r.judge.extra)
            r.left = True
            self._finish(r)
            self.bump()

    def _tick(self) -> None:
        while self._alive:
            time.sleep(0.01 if self.run and self.run.follow else 0.04)  # a stop has to be heard straight away
            with self.lock:
                r = self.run
                if not r or r.state != "playing" or r.wait:
                    continue
                now = r.ms(time.perf_counter())
                if r.follow:
                    if r.follow.hold(now - self.settings.data["click_ms"]):
                        r.held_at = time.perf_counter()
                        self.bump()
                    if r.end is not None and (r.follow.held or now >= r.end):
                        self._finish(r)
                        self.bump()
                        continue
                    self._stuck(r, now)
                    if not r.follow.done:
                        continue
                elif r.kind != "lineup":
                    gone = r.judge.sweep(now - self.settings.data["click_ms"] - 60)  # 60: a hit still on its way here
                    if gone:
                        r.marks += [[n.i, None, "missed"] for n in gone]
                        self._held_it(r)
                        self.bump()
                    self._stuck(r, now)
                    if r.rolls and r.end is None and now - max(0.0, r.last_hit) > IDLE_S * 1000:
                        r.scored, r.extra = [n for n in r.plan.notes if n.at * r.judge.ms <= (r.last_hit or now)], len(r.judge.extra)
                        r.end, r.left = now, True
                    if r.end is not None and now >= r.end:
                        self._finish(r)
                        self.bump()
                        continue
                if now > r.plan.total * 60000 / r.bpm + 400 + max(0.0, self.settings.data["click_ms"]):
                    self._finish(r)
                    self.bump()

    def _played(self, r: Run) -> float:
        """Seconds of playing, without the long rests."""
        resting = max(0.0, time.perf_counter() - r.held_at - REST_S) if r.follow and r.follow.held else 0.0
        return max(0.0, time.perf_counter() - r.began - r.rested - resting)

    def _stuck(self, r: Run, now: float) -> None:
        """Too long on this without getting it: finish the bar, then learn it in parts, or go to something easier first."""
        if not r.rolls or r.end is not None or not r.lesson or not r.step:
            return
        spent, part = self._played(r), r.options["part"] is not None
        whole = not r.partial and not part and not self.is_passed(r.lesson, r.step)
        stuck = whole and self.tries.get(f"{r.lesson['id']}#{r.step['id']}", 0.0) + spent >= STUCK_S
        if not stuck and not (self.mixing and spent >= (PART_S if part else TURN_S)):
            return
        w = self._window(r)[1]
        if not r.follow and (w["percent"] is None or w["percent"] >= w["need"] and not w["weak"]):
            return  # it's just about to come good
        bar = r.plan.beats * 60000 / r.bpm
        r.end, r.stuck, r.turn = (now // bar + 1) * bar, stuck, not stuck
        if not r.follow:
            r.scored = [n for n in r.plan.notes if (n.got is not None or n.missed) and n.at * r.judge.ms > now - 60000]
            r.extra = sum(t > now - 60000 for t, _ in r.judge.extra)

    def _break_up(self, r: Run) -> list[dict[str, Any]]:
        """The step in parts: the pad, hand or bar that goes wrong most, then more of it, then all of it slower, then all of it."""
        assert r.step
        if r.follow:
            judged = [n for g in r.follow.groups[:r.follow.g] for n in g]
            bad = {n.i for g in r.follow.stopped for n in g}
        else:
            judged = r.scored or []
            bad = {n.i for n in judged if n.got is None or verdict(n.got, self.on_ms) != "on"}

        def worst(name: Callable[[Note], Any]) -> list[Any]:
            sums: dict[Any, list[int]] = {}
            for n in judged:
                s = sums.setdefault(name(n), [0, 0])
                s[0], s[1] = s[0] + (n.i in bad), s[1] + 1
            return sorted(sums, key=lambda k: -sums[k][0] / sums[k][1])

        same: dict[str, Any] = {k: r.options[k] for k in ("lesson", "step", "mode")} | {"bpm": min(r.bpm, r.step["bpm"]), "hear": True}
        slow = max(40, round(same["bpm"]) - 15)
        lanes = worst(lambda n: n.key if isinstance(n.key, str) else n.hand)
        names = {"L": "Left hand", "R": "Right hand"}
        out: list[dict[str, Any]] = []
        if len(lanes) > 1:
            first = lanes[0]
            out.append({"title": f"{names.get(first, first)} on its own", "options": same | {"only": [first]}})
            if len(lanes) > 2:
                count = {k: sum((n.key if isinstance(n.key, str) else n.hand) == k for n in judged) for k in lanes[1:]}
                other = max(count, key=lambda k: count[k])  # the one that keeps the time, nearly always the hi-hat
                out.append({"title": f"{first} and {other}", "options": same | {"only": [first, other]}})
        size = r.step["bars"]
        if size > 1:
            bar = worst(lambda n: int(n.at % (size * r.plan.beats) // r.plan.beats))[0] + 1
            out.append({"title": f"Bar {bar}, over and over", "options": same | {"bar": bar}})
        if slow < same["bpm"]:
            out.append({"title": f"All of it, at {slow:g} bpm", "options": same | {"bpm": slow}})
        out.append({"title": "The whole thing again", "options": same | {"hear": False}})
        for i, x in enumerate(out):
            x["options"]["part"] = i
        return out

    def _next_part(self, r: Run) -> dict[str, Any] | None:
        """What's next while a step is being learnt in parts. None when it isn't, or this part isn't there yet."""
        if r.stuck:
            self.parts, i = self._break_up(r), 0
            if r.lesson and r.step:
                self.tries.pop(f"{r.lesson['id']}#{r.step['id']}", None)
            why = f"{STUCK_S // 60} minutes on this one, so here it is in {len(self.parts)} parts."
        elif r.met and r.options["part"] is not None and r.options["part"] + 1 < len(self.parts):
            i = r.options["part"] + 1
            why = "Now back to all of it, at full speed." if i == len(self.parts) - 1 else f"That part's good. This is {i + 1} of {len(self.parts)}."
        else:
            return None
        return self.parts[i] | {"why": why}

    # ---- after playing

    def _finish(self, r: Run) -> None:
        r.state, self.finished = "done", time.perf_counter()
        if r.kind == "lineup":
            self._lined_up(r)
        elif r.wait:
            self._waited_result(r)
        elif r.follow:
            rep = r.follow.report(r.plan.beats)
            self.result = {"kind": "follow", **rep, **self._about(r)}
            self._remember(r, rep | {"error": None, "total": rep["groups"], "on": rep["clean"], "early": 0, "late": 0, "missed": 0})
            self.result["next"] = self._next_part(r) or self._onto(r, rep, r.met)
        else:
            if r.scored is None:
                r.judge.sweep(1e12)
                r.scored, r.extra = r.plan.notes, len(r.judge.extra)
            rep = report(r.scored, r.extra, r.plan.beats, self.on_ms)
            strays: dict[str, int] = {}
            for t, key in r.judge.extra:
                if r.extra == len(r.judge.extra) or r.scored and t >= r.scored[0].at * r.judge.ms:
                    name = key if isinstance(key, str) else music.SHARP[key % 12]
                    strays[name] = strays.get(name, 0) + 1
            rep["strays"] = dict(sorted(strays.items(), key=lambda x: -x[1]))
            self.result = {"kind": "time", **rep, "headline": headline(rep), **self._about(r)}
            if rep["on"] + rep["early"] + rep["late"]:
                self._remember(r, rep)
            if rep["on"] + rep["early"] + rep["late"] + rep["extra"] == 0:
                self.result |= {"next": None, "silent": True}  # a cable, not a player: slowing down won't help
            elif r.options["riff"]:
                self.result["next"] = {}  # worked out below, as the loop goes on
            else:
                self.result["next"] = self._next_part(r) or self._onto(r, rep, r.met if r.rolls else good_run(rep, self.settings.data["pass_percent"]))
        if r.options.get("riff") and self.result and self.result["next"] is not None and self.riff.now:
            good, target = good_run(self.result, self.settings.data["pass_percent"]), self.riff.now["target"]
            self.result["next"], self.result["straight_on"] = self.riff.next(r, self.result["percent"], good)
            if good and r.bpm >= target and not r.left:
                self.result["headline"] = "Up to speed"
        if r.stuck and self.result:
            self.result["headline"] = "Let's break this one up"
        elif r.turn and self.result:
            self.result["headline"] = "Let's make it easier for a bit"
        if self.result and r.kind != "lineup":
            self.result["roll"] = bool(self.settings.data["auto_next"] and self.result["next"] and not r.left)
            self.result["memory"] = bool(r.fade and r.fade.gone and (r.met if r.rolls else not r.left))
            if self.result["memory"] and r.lesson and r.step:
                self.progress.data["memory"][f"{r.lesson['id']}#{r.step['id']}"] = time.time()
                self.progress.save()
            if r.lesson and r.step and "chords" not in r.step:
                self.result["pattern"] = self.riff.bars(r.lesson, r.step)
                self.result["riff"] = list(self.riff.pick(r.lesson, r.step))
        self.run = None

    def _about(self, r: Run) -> dict[str, Any]:
        return {"instrument": r.instrument, "title": r.title, "bpm": round(r.bpm), "options": r.options, "bars": self._bars(r),
                "lesson_title": r.lesson["title"] if r.lesson else "Chords", "passed": False,
                "met": r.met, "held_for": self._long_enough(r)}

    @staticmethod
    def _bars(r: Run) -> int:
        beats = r.plan.total
        if r.follow and r.follow.g:
            beats = r.follow.groups[r.follow.g - 1][0].at + 1
        elif r.scored:
            beats = r.scored[-1].at - r.scored[0].at + 1
        return max(1, round(beats / r.plan.beats))

    def _lined_up(self, r: Run) -> None:
        ms, errors = r.judge.ms, []
        for i in range(LINEUP_HITS):
            near = sorted((t - i * ms for t in r.raw if -250 < t - i * ms < 350), key=abs)
            if near:
                errors.append(near[0])
        mid = median(errors) if errors else 0.0
        close = [e for e in errors if abs(e - mid) < 90]
        ok = len(close) >= 10
        if ok:
            self.settings.data |= {"click_ms": round(median(close), 1), "lined_up": True}
            self.settings.save()
        self.result = {"kind": "lineup", "ok": ok, "heard": len(errors), "ms": round(median(close)) if ok else None, "instrument": r.instrument,
                       "spread": round(median([abs(e - median(close)) for e in close])) if ok else None}

    def _waited_result(self, r: Run) -> None:
        n = len(r.groups)
        took = time.perf_counter() - r.began
        clean = n - r.wrong_groups
        res: dict[str, Any] = {"kind": r.kind, "groups": n, "clean": clean, "percent": round(100 * clean / n), "seconds": round(took), **self._about(r)}
        pairs: dict[str, list[float]] = {}
        for a, b, s in r.changes:
            pairs.setdefault(f"{a}>{b}", []).append(s)
        for k, v in pairs.items():
            kept = self.progress.data["pairs"].setdefault(k, [])
            kept += [round(s, 2) for s in v]
            del kept[:-12]
        res["pairs"] = sorted(({"from": k.split(">")[0], "to": k.split(">")[1], "s": round(median(v), 1)} for k, v in pairs.items()),
                              key=lambda x: -x["s"])
        slow = res["pairs"][0] if res["pairs"] else None
        res["headline"] = ("Every one clean" if clean == n else f"{clean} of {n} clean first time") + (
            f". {slow['from']} to {slow['to']} is the slow one" if slow and slow["s"] > SOLID_S else "")
        self.result = res
        self._remember(r, {"percent": res["percent"], "error": None, "trouble": [], "total": n, "on": clean, "early": 0, "late": 0, "missed": 0,
                           "extra": r.wrong_groups})
        res["next"] = self._onto(r, res, good_run(res, self.settings.data["pass_percent"]))

    def _remember(self, r: Run, rep: dict[str, Any] | None) -> None:
        self.riff.seen(r)
        if r.fade and r.lesson and r.step:
            r.fade.look(r.verdicts())
            self.progress.data["fade"][f"{r.lesson['id']}#{r.step['id']}"] = r.fade.keep()
        seconds = self._played(r)
        if r.lesson and r.step and not r.partial and r.options["part"] is None and not r.wait:
            key = f"{r.lesson['id']}#{r.step['id']}"
            self.tries[key] = self.tries.get(key, 0.0) + seconds
        if rep is None and seconds < 5:
            self.progress.save()
            return
        self.history.add({"at": time.time(), "instrument": r.instrument, "seconds": round(min(seconds, 1800), 1),
                          "lesson": r.lesson["id"] if r.lesson else "chords", "step": r.step["id"] if r.step else "", "title": r.title,
                          "bpm": round(r.bpm), "kind": r.kind, "partial": r.partial, "finished": rep is not None}
                         | ({k: rep[k] for k in ("percent", "error", "total", "on", "early", "late", "missed", "extra")}
                            | {"trouble": [t["text"] for t in rep["trouble"]], "pairs": [[a, b, round(s, 2)] for a, b, s in r.changes]} if rep else {})
                         | ({"stops": rep["stops"]} if rep and r.follow else {}) | ({"strays": rep["strays"]} if rep and rep.get("strays") else {}))
        if rep is not None and r.lesson and r.step and not r.partial and not r.follow:  # only keeping time passes a step that has a beat
            key, p, step = f"{r.lesson['id']}#{r.step['id']}", self.progress.data, r.step
            good = good_run(rep, self.settings.data["pass_percent"]) and (r.wait or r.bpm >= step["bpm"]) and (r.met if r.rolls else not r.left)
            p["good"][key] = p["good"].get(key, 0) + 1 if good else 0
            if p["good"][key] >= (ROUNDS if r.wait else 1) and key not in p["passed"]:
                p["passed"][key] = time.time()
                self.new_ones += 1
                if self.result:
                    self.result["passed"] = True
            self._came_back(key, good, rep["percent"])
            if not r.wait and (not r.rolls or seconds >= self.settings.data["pass_seconds"]):
                if rep["percent"] >= CLEAN and good_run(rep, 0):
                    p["bpm"][key] = min(step["top_bpm"], round(r.bpm) + 5)
                elif rep["percent"] < 60:
                    p["bpm"][key] = max(40, round(r.bpm) - 10)
                else:
                    p["bpm"][key] = round(r.bpm)
        self.progress.save()

    def _came_back(self, key: str, good: bool, percent: float) -> None:
        """A step that still goes well comes back later and later. One that doesn't is back tomorrow, and stays passed."""
        p, now = self.progress.data, time.time()
        if key not in p["passed"]:
            return
        was = p["back"].get(key)
        if was is None:
            n = 0
        elif good:
            n = was["n"] + 1 if now >= was["due"] else was["n"]
        elif percent < self.settings.data["pass_percent"]:
            n = 0
        else:
            return
        if was and good and now < was["due"]:
            return  # playing it again the same day proves nothing yet
        if was and now >= was["due"]:
            self.new_ones = 0
        p["back"][key] = {"n": n, "due": now + BACK_DAYS[min(n, len(BACK_DAYS) - 1)] * 86400 - 6 * 3600}  # the same time tomorrow counts

    def due(self, instrument: str) -> tuple[dict[str, Any], int] | None:
        """The passed step that has waited longest to come back, if any is due."""
        p, found = self.progress.data, []
        for row in self.library.every():
            if row["instrument"] != instrument or row["kind"] == "warmup":
                continue
            lesson = self.library.get(row["id"])
            for i, s in enumerate(lesson["steps"]):
                key = f"{lesson['id']}#{s['id']}"
                if key in p["passed"] and not s["fun"]:
                    due = p["back"].get(key, {}).get("due", p["passed"][key] + 18 * 3600)
                    if due <= time.time():
                        found.append((due, lesson["id"], i))
        if not found:
            return None
        _, ident, i = min(found)
        return self.library.get(ident), i

    def speed(self, lesson: dict[str, Any], step: dict[str, Any]) -> float:
        kept = self.progress.data["bpm"].get(f"{lesson['id']}#{step['id']}")
        return min(step["top_bpm"], kept) if kept else step["bpm"]

    @property
    def mixing(self) -> bool:
        return bool(self.settings.data["auto_next"] and self.settings.data["mix"])

    def _onto(self, r: Run, rep: dict[str, Any], good: bool) -> dict[str, Any]:
        if self.mixing and not r.left:
            return self.mix.next(r, rep, good)
        return self._next_follow(r, rep) if r.follow else self._next(r, rep)

    def set_aside(self, lesson: dict[str, Any], step: dict[str, Any]) -> None:
        """Enough of this one for today."""
        self.progress.data["aside"][f"{lesson['id']}#{step['id']}"] = self.today().toordinal()
        self.progress.save()

    def open_step(self, lesson: dict[str, Any]) -> int | None:
        """The next step to learn in a lesson, or None when they're all passed or it's been put aside for today."""
        i = self.next_step(lesson)
        s = lesson["steps"][i]
        if s["fun"] or self.is_passed(lesson, s) or self.progress.data["aside"].get(f"{lesson['id']}#{s['id']}") == self.today().toordinal():
            return None
        return i

    def _next(self, r: Run, rep: dict[str, Any]) -> dict[str, Any]:
        """The one thing to do next, and why."""
        again = {**r.options, "bpm": None}
        if not r.lesson or not r.step:
            slow = rep.get("pairs") or []
            if slow and slow[0]["s"] > SOLID_S:
                return {"title": f"{slow[0]['from']} to {slow[0]['to']} on its own", "why": "Only the slow change, over and over.",
                        "options": {"chords": [slow[0]["from"], slow[0]["to"]]}}
            return {"title": "The same again", "why": "See if you can beat it.", "options": again}
        need, secs = self.settings.data["pass_percent"], self._long_enough(r)
        i, steps, slower = r.options["step"], r.lesson["steps"], max(40, round(r.bpm) - 10)
        if not good_run(rep, need) and not r.wait:
            t = rep["trouble"][0] if rep["trouble"] else None
            lanes = {n.key if isinstance(n.key, str) else n.hand for n in r.plan.notes}
            if t and len(lanes) > 1 and not r.partial:
                only = {"Left hand": "L", "Right hand": "R"}.get(t["lane"], t["lane"])
                return {"title": f"{t['lane']} on its own, {slower} bpm", "why": f"{t['text']}. Get that right, then put it back together.",
                        "options": {**r.options, "only": [only], "bpm": slower}}
            if not r.partial:
                return {"title": f"The same again at {slower} bpm", "why": "Slower and right beats faster and rough.", "options": {**r.options, "bpm": slower}}
            return {"title": "The same bit again", "why": "It isn't there yet.", "options": {**r.options}}
        if r.partial:
            return {"title": "Put it back together", "why": "That bit is good. Now everything.", "options": {"lesson": r.lesson["id"], "step": i}}
        if not r.wait and r.bpm < r.step["bpm"] and rep["percent"] >= need:
            up = min(r.step["bpm"], round(r.bpm) + 10)
            return {"title": f"The same again at {up:g} bpm", "why": "You've got it slower. Bring it up.", "options": {**r.options, "bpm": up}}
        if self.is_passed(r.lesson, r.step):
            old = self.due(r.instrument) if self.new_ones >= BACK_EVERY or r.lesson["kind"] == "warmup" else None
            if old:
                return {"title": old[0]["steps"][old[1]]["title"], "why": f"One from before, in {old[0]['title']}. See if you've still got it.",
                        "options": {"lesson": old[0]["id"], "step": old[1]}}
            for j in [*range(i + 1, len(steps)), *range(i)]:
                if not self.is_passed(r.lesson, steps[j]):
                    return {"title": steps[j]["title"], "why": "You've got this step. Here's the next one.", "options": {"lesson": r.lesson["id"], "step": j}}
            new = self.current(r.instrument)
            if new and new["id"] != r.lesson["id"]:
                return {"title": new["title"], "why": f"{r.lesson['title']} is done.", "options": {"lesson": new["id"], "step": self.next_step(new)}}
        if rep["percent"] < need:
            return {"title": "The same again", "why": "Look for the right keys before you press.", "options": again}
        speed = self.speed(r.lesson, r.step)
        why = "One more good one and you move on." if r.wait or not r.rolls else f"Hold {need}% for {secs} seconds and you move on."
        return {"title": "The same again" + (f" at {speed:g} bpm" if not r.wait else ""), "options": again,
                "why": why if not self.is_passed(r.lesson, r.step) else "It's yours. Push the speed."}

    def _next_follow(self, r: Run, rep: dict[str, Any]) -> dict[str, Any]:
        slower = max(40, round(r.bpm) - 10)
        if r.met and not r.partial:
            return {"title": "The same again, keeping time", "why": f"{self._long_enough(r)} seconds without a stop. Now the click doesn't wait: "
                    "that's what passes the step.", "options": {**r.options, "mode": "time"}}
        if rep["percent"] < self.settings.data["pass_percent"] and not r.met:
            lanes = {n.key if isinstance(n.key, str) else n.hand for n in r.plan.notes}
            if len(lanes) > 1 and not r.partial:
                lane = rep["trouble"][0]["lane"]
                return {"title": f"{lane} on its own", "why": f"{rep['trouble'][0]['text']}. Get that right, then put it back together.",
                        "options": {**r.options, "only": [{"Left hand": "L", "Right hand": "R"}.get(lane, lane)]}}
            if slower < r.bpm:
                return {"title": f"The same again at {slower} bpm", "why": "Slower, so it has less to wait for.", "options": {**r.options, "bpm": slower}}
        if rep["stops"] and not r.met:
            return {"title": "The same again", "why": "See if you can get right through without a stop.", "options": {**r.options}}
        if r.partial:
            return {"title": "Put it back together", "why": "That bit is good. Now everything.", "options": {**r.options, "bar": None, "only": None}}
        return {"title": "The same again, keeping time", "why": "No stops. Now play it where the click doesn't wait: that's what passes the step.",
                "options": {**r.options, "mode": "time"}}

    # ---- what to play

    def is_passed(self, lesson: dict[str, Any], step: dict[str, Any]) -> bool:
        return f"{lesson['id']}#{step['id']}" in self.progress.data["passed"]

    def done(self, lesson: dict[str, Any]) -> bool:
        return all(self.is_passed(lesson, s) for s in lesson["steps"] if not s["fun"])

    def ordered(self, instrument: str) -> list[dict[str, Any]]:
        """Lessons and songs in the order they're taught. Claude can set the order; anything it left out follows by level."""
        rows = [self.library.get(x["id"]) for x in self.library.every() if x["instrument"] == instrument and x["kind"] != "warmup"]
        order = {k: i for i, k in enumerate(self.settings.data["order"].get(instrument, []))}
        return sorted(rows, key=lambda x: (order.get(x["id"], 10_000), x["level"], x["kind"] == "song", x.get("n", 9_999)))

    def current(self, instrument: str) -> dict[str, Any] | None:
        rows = self.ordered(instrument)
        return next((x for x in rows if not self.done(x)), rows[-1] if rows else None)

    def next_step(self, lesson: dict[str, Any]) -> int:
        return next((i for i, s in enumerate(lesson["steps"]) if not self.is_passed(lesson, s) and not s["fun"]), len(lesson["steps"]) - 1)

    def _today(self, instrument: str) -> dict[str, Any] | None:
        lesson = self.current(instrument)
        if not lesson:
            return None
        items, day = [], self.today().toordinal()
        warm = [self.library.get(x["id"]) for x in self.library.every() if x["instrument"] == instrument and x["kind"] == "warmup"
                and x["level"] <= lesson["level"]]
        if warm:
            w = warm[day % len(warm)]
            s = day // len(warm) % len(w["steps"])
            items.append({"min": 3, "what": "Warm-up", "title": w["steps"][s]["title"], "lesson": w["id"], "step": s})
        i = self.next_step(lesson)
        old = self.due(instrument)
        if old and (old[0]["id"], old[1]) != (lesson["id"], i):
            items.append({"min": 2, "what": "One from before", "title": old[0]["steps"][old[1]]["title"], "lesson": old[0]["id"], "step": old[1]})
        items.append({"min": 8, "what": "Today's step", "title": lesson["steps"][i]["title"], "lesson": lesson["id"], "step": i})
        fun = [(x, j) for x in self.ordered(instrument) for j, s in enumerate(x["steps"]) if s["fun"] and (self.done(x) or x["id"] == lesson["id"])]
        if fun:
            x, j = fun[-1]
            items.append({"min": 4, "what": "Play it for fun", "title": x["steps"][j]["title"], "lesson": x["id"], "step": j})
        last = next((h for h in reversed(self.history.runs) if h["instrument"] == instrument and h.get("lesson") == lesson["id"] and h.get("finished")), None)
        why = lesson["about"]
        if last:
            why = f"Last time: {last['trouble'][0][0].lower()}{last['trouble'][0][1:]}." if last.get("trouble") else f"Last time: {last['percent']}% right."
        return {"lesson": lesson["id"], "title": lesson["title"], "level": lesson["level"], "why": why, "items": items}

    def chords(self) -> list[dict[str, Any]]:
        p, out = self.progress.data, []
        for name in [*music.TAUGHT, *[c for c in p["chords"] if c not in music.TAUGHT]]:
            hits = p["chords"].get(name, {"hits": 0})["hits"]
            into = [s for k, v in p["pairs"].items() if k.endswith(">" + name) for s in v]
            quick = median(into) if into else None
            solid = hits >= SOLID_HITS and quick is not None and quick <= SOLID_S
            out.append({"name": name, "status": "Solid" if solid else "Learning" if hits else "New"})
        return out

    def pairs(self) -> list[dict[str, Any]]:
        rows = [{"from": k.split(">")[0], "to": k.split(">")[1], "s": round(median(v), 1)} for k, v in self.progress.data["pairs"].items() if v]
        return sorted(rows, key=lambda x: -x["s"])

    # ---- for the screen and for Claude

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            r, s = self.run, self.settings.data
            run = None
            if r:
                run = {"id": r.id, "kind": r.kind, "state": r.state, "t0": r.t0, "marks": r.marks[-200:], "marked": len(r.marks),
                       "extra": len(r.judge.extra), "group": r.group, "wrong": r.wrong, "wrong_groups": r.wrong_groups}
                if r.fade:
                    run["fade"] = r.fade.level
                if r.rolls and r.state == "playing":
                    run["window"] = self._window(r)[1] | {"held": r.end is not None}
                if r.follow:
                    f = r.follow
                    run |= {"held": f.at[f.g] / f.ms if f.held else None, "group": f.g, "want": [n.key for n in f.want()] if f.held else [], "wrong": f.wrong,
                            "extra": f.extra, "stops": len(f.stopped) + f.held, "row": 0 if f.held else f.row}
            held = sorted(self.held)
            return {"rev": self.rev, "pretend": self.pretend, "gear": self.gear.view(), "has": {k: self.gear.has(k) for k in ("drums", "keys")},
                    "run": run, "result": self.result, "held": held, "chord": music.name_chord(held), "pad": self.pad_seen, "learn_pad": self.learn_pad,
                    "press": self.press, "learn_button": self.learn_button, "buttons": self.settings.data["buttons"],
                    "settings": {k: s[k] for k in ("click_ms", "lined_up", "claude_edit", "click", "backing", "stop_go_drums", "stop_go_keys", "leeway",
                                                  "pass_percent", "pass_seconds", "auto_next", "mix", "master", "next_seconds")},
                    "update": self.updater.view(),
                    "problems": self.library.problems}

    def run_view(self) -> dict[str, Any]:
        """The notes of the run that's ready or playing. Asked for once a run, as it can be long."""
        with self.lock:
            r = self.run
            if not r:
                raise Refused("Nothing is running.")
            st = r.step or {}
            count_in = r.demo + (0 if r.wait else r.plan.beats)

            def first(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
                return [x | {"at": x["at"] - count_in} for x in rows if x["at"] < r.demo]

            notes = [{"i": n.i, "key": n.key, "at": n.at, "len": n.length, "hand": n.hand, "finger": n.finger, "mark": n.mark, "label": n.label,
                      "group": n.group} for n in r.plan.notes]
            return {"id": r.id, "kind": r.kind, "instrument": r.instrument, "title": r.title, "tip": st.get("tip", ""), "bpm": r.bpm, "beats": r.plan.beats,
                    "total": r.plan.total, "options": r.options, "lesson_title": r.lesson["title"] if r.lesson else "Chords",
                    "steps": len(r.lesson["steps"]) if r.lesson else 1, "bars": st.get("bars", 1), "parts": st.get("parts", []), "top_bpm": st.get("top_bpm"),
                    "pads": list(dict.fromkeys(st["drums"])) if "drums" in st else [], "count_in": count_in, "rolls": r.rolls,
                    "threes": st.get("per_beat") == 3 and "drums" in st,
                    "bass": first(r.plan.bass) + r.plan.bass, "beat": first(r.plan.beat) + r.plan.beat, "demo_beats": r.demo,
                    "part": [r.options["part"] + 1, len(self.parts)] if r.options.get("part") is not None else None,
                    "riff": self.riff.now if r.options.get("riff") else None, "memory": r.memory, "fade": r.fade.level if r.fade else None,
                    "demo": [x | {"i": -1, "group": -1} for x in first(notes)], "notes": notes}

    def home(self) -> dict[str, Any]:
        with self.lock:
            return {"streak": self.history.streak(self.today().date()), "drums": self._today("drums"), "keys": self._today("keys")}

    def progress_view(self) -> dict[str, Any]:
        with self.lock:
            out: dict[str, Any] = {"streak": self.history.streak(self.today().date()), "days": self.history.days(self.today().date())}
            for i in ("drums", "keys"):
                now = self.current(i)
                out[i] = {"trend": self.history.trend(i), "lessons": [
                    {"id": x["id"], "title": x["title"], "level": x["level"], "status": "Done" if self.done(x) else "Now" if now and x["id"] == now["id"] else "",
                     "passed": sum(self.is_passed(x, s) for s in x["steps"]), "steps": len(x["steps"])} for x in self.ordered(i)]}
            out["chords"], out["pairs"] = self.chords(), self.pairs()
            return out

    def lesson_view(self, ident: str) -> dict[str, Any]:
        with self.lock:
            x = self.library.get(ident)
            row = next(r for r in self.library.every() if r["id"] == ident)
            return {"lesson": {k: v for k, v in x.items() if k != "n"}, "about": row, "progress": [
                {"title": s["title"], "passed": self.is_passed(x, s), "bpm": self.speed(x, s),
                 "memory": f"{x['id']}#{s['id']}" in self.progress.data["memory"]} for s in x["steps"]]}

    def lessons_view(self) -> dict[str, Any]:
        with self.lock:
            order = {x["id"]: n for i in ("drums", "keys") for n, x in enumerate(self.ordered(i))}
            rows = [r | {"done": self.done(self.library.get(r["id"]))} for r in self.library.every()]
            rows.sort(key=lambda r: (r["instrument"], r["kind"] == "warmup", order.get(r["id"], 0)))
            return {"lessons": rows, "deleted": self.library.deleted()}

    def recent(self, days: float = 14, limit: int = 100) -> list[dict[str, Any]]:
        since = time.time() - days * 86400
        return [r for r in self.history.runs if r["at"] >= since][-limit:]

    def may_edit(self, by: str) -> None:
        if by != "you" and not self.settings.data["claude_edit"]:
            raise Refused("Changes from Claude are switched off on the Lessons screen.")

    def save_lesson(self, lesson: Any, by: str, why: str = "") -> None:
        with self.lock:
            self.may_edit(by)
            self.library.save(lesson, by, why)
            self.bump()

    def undo_lesson(self, ident: str, by: str) -> str:
        with self.lock:
            self.may_edit(by)
            text = self.library.undo(ident)
            self.bump()
            return text

    def delete_lesson(self, ident: str, by: str, why: str = "") -> None:
        with self.lock:
            self.may_edit(by)
            self.library.delete(ident, by, why)
            self.bump()

    def set_order(self, instrument: str, ids: list[str], by: str) -> None:
        with self.lock:
            self.may_edit(by)
            if instrument not in ("drums", "keys"):
                raise Bad("instrument has to be drums or keys")
            for i in ids:
                if self.library.get(i)["instrument"] != instrument:
                    raise Bad(f"{i} isn't a {instrument} lesson")
            self.settings.data["order"][instrument] = list(dict.fromkeys(ids))
            self.settings.save()
            self.bump()

    def set_role(self, name: str, role: str) -> None:
        with self.lock:
            if role not in ("drums", "keys", "buttons", "off"):
                raise Refused("A piece of gear is drums, keyboard, buttons or not used.")
            self.settings.data["roles"][name] = role
            self.settings.save()
        self.gear.again()
        self.bump()

    def set_learn(self, pad: str | None) -> None:
        with self.lock:
            if pad is not None and pad not in music.PADS:
                raise Refused("There is no such pad.")
            self.learn_pad = pad
            self.bump()

    def forget_pads(self) -> None:
        with self.lock:
            self.settings.data["pads"] = {}
            self.settings.save()
            self.bump()

    def switch(self, name: str, on: bool) -> None:
        with self.lock:
            if name not in ("claude_edit", "click", "backing", "stop_go_drums", "stop_go_keys", "auto_next", "mix", "master"):
                raise Refused("There is no such switch.")
            self.settings.data[name] = on
            self.settings.save()
            self.bump()

    def set_leeway(self, how: str) -> None:
        with self.lock:
            if how not in LEEWAY:
                raise Refused("Leeway is a little, some or lots.")
            self.settings.data["leeway"] = how
            self.settings.save()
            self.bump()

    def set_next_seconds(self, seconds: int) -> None:
        with self.lock:
            if not 2 <= seconds <= 60:
                raise Refused("The next one can start after 2 to 60 seconds.")
            self.settings.data["next_seconds"] = seconds
            self.settings.save()
            self.bump()

    def set_passing(self, percent: int, seconds: int) -> None:
        with self.lock:
            if not 50 <= percent <= 100 or not 5 <= seconds <= 120:
                raise Refused("Passing is 50 to 100 percent, for 5 to 120 seconds.")
            self.settings.data |= {"pass_percent": percent, "pass_seconds": seconds}
            self.settings.save()
            self.bump()
