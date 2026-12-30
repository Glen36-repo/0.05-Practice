"""Turns a lesson step into notes with times, matches what was played to them, and says how it went. No clock, no MIDI."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from statistics import mean, median, pstdev
from typing import Any

from .music import chord, note_number

ON_MS = {"little": 40.0, "some": 60.0, "lots": 80.0}  # within this is on time, by leeway
WINDOW_MS = 150.0  # a hit can't belong to a note further away than this


@dataclass
class Note:
    i: int
    key: str | int  # a pad's name or a MIDI note number
    at: float  # beats from the start of the run
    length: float = 0.0
    hand: str = ""
    finger: int = 0
    mark: str = ""  # g ghost, X accent
    label: str = ""
    group: int = 0  # notes that are played together
    got: float | None = None  # ms: minus is early
    vel: int = 0
    missed: bool = False


@dataclass
class Plan:
    notes: list[Note]
    beats: int  # in a bar
    total: float  # beats
    bass: list[dict[str, Any]] = field(default_factory=list)
    beat: list[dict[str, Any]] = field(default_factory=list)


def _hits(grid: dict[str, str], per_beat: int) -> list[tuple[float, str, str]]:
    return sorted((i / per_beat, pad, c) for pad, line in grid.items() for i, c in enumerate(line) if c != "-")


def plan(step: dict[str, Any], bar: int | None = None, only: list[str] | None = None, beats_long: float = 0, to: int | None = None) -> Plan:
    """The notes for a whole run. `bar` (from 1) loops one bar, or up to bar `to`, `only` keeps some pads or one hand, `beats_long` repeats it to at least that."""
    beats, bars, repeat = step["beats"], step["bars"], step["repeat"]
    raw: list[Note] = []
    if "drums" in step:
        raw = [Note(0, pad, at, mark="" if c == "x" else c) for at, pad, c in _hits(step["drums"], step["per_beat"])]
    elif "chords" in step:
        for turn, name in enumerate(step["chords"]):
            c = chord(name, step.get("inversion", 0))
            raw += [Note(0, k, turn * beats, beats, "R", f, label=name) for k, f in zip(c["notes"], c["fingers"], strict=True)]
    else:
        for e in step["keys"]:
            names = e["notes"].split()
            fingers = [int(f) for f in e["fingers"].split()] or [0] * len(names)
            raw += [Note(0, note_number(k), e["at"], e["len"], e["hand"], f, label=e["label"]) for k, f in zip(names, fingers, strict=True)]
    if only:
        raw = [n for n in raw if n.key in only or (n.hand and n.hand in only)]
    first, length = 0, bars
    if bar:
        first = max(0, min(bars - 1, bar - 1))
        length = max(1, min(bars, to or bar) - first)
        repeat = min(64, max(4, repeat * bars // 2)) if to is None else max(2, 4 // length)
    size, start = length * beats, first * beats
    repeat = max(repeat, math.ceil(beats_long / size))

    def inside(at: float) -> bool:
        return start <= at < start + size

    raw = [n for n in raw if inside(n.at)]
    if not raw:
        raise ValueError("there is nothing to play in that part")
    out = Plan([], beats, float(size * repeat))
    for r in range(repeat):
        for n in raw:
            out.notes.append(Note(0, n.key, n.at - start + r * size, n.length, n.hand, n.finger, n.mark, n.label))
        out.bass += [{"at": b["at"] - start + r * size, "note": note_number(b["note"]), "len": b["len"]} for b in step.get("bass", []) if inside(b["at"])]
        if step.get("beat"):
            per = step["per_beat"]
            n_bars = len(next(iter(step["beat"].values()))) // (per * beats)
            for b in range(bars):
                if b % n_bars == 0:
                    out.beat += [{"at": at + b * beats - start + r * size, "pad": pad, "mark": c} for at, pad, c in _hits(step["beat"], per)
                                 if inside(at + b * beats)]
    out.notes.sort(key=lambda n: (n.at, str(n.key)))
    group, last = -1, None
    for i, n in enumerate(out.notes):
        if n.at != last:
            group, last = group + 1, n.at
        n.i, n.group = i, group
    return out


def alike(step: dict[str, Any]) -> bool:
    """Every bar of the pattern is the same."""
    beats, bars = step["beats"], step["bars"]
    if "drums" in step:
        size = step["per_beat"] * beats
        return all(line == line[:size] * bars for line in step["drums"].values())
    seen = [{(round(e["at"] - b * beats, 3), e["notes"]) for e in step.get("keys", []) if b * beats <= e["at"] < (b + 1) * beats} for b in range(bars)]
    return all(x == seen[0] for x in seen)


class Judge:
    """Matches hits to notes as they come in. Times are ms from beat 0."""

    def __init__(self, notes: list[Note], bpm: float) -> None:
        self.ms = 60000 / bpm
        self.by_key: dict[str | int, list[Note]] = {}
        for n in notes:
            self.by_key.setdefault(n.key, []).append(n)
        self.notes = notes
        self.extra: list[tuple[float, str | int]] = []
        self.window: dict[int, tuple[float, float]] = {}
        for same in self.by_key.values():
            times = [n.at * self.ms for n in same]
            for j, n in enumerate(same):  # never past half way to the next note on the same pad
                before = (times[j] - times[j - 1]) / 2 if j else WINDOW_MS
                after = (times[j + 1] - times[j]) / 2 if j + 1 < len(same) else WINDOW_MS
                self.window[n.i] = min(before, WINDOW_MS), min(after, WINDOW_MS)

    def hit(self, keys: list[str | int], t: float, vel: int) -> Note | None:
        best: tuple[float, Note] | None = None
        for k in keys:
            for n in self.by_key.get(k, []):
                d = t - n.at * self.ms
                early, late = self.window[n.i]
                if (n.got is None or abs(d) < abs(n.got)) and not n.missed and -early <= d <= late and (best is None or abs(d) < abs(best[0])):
                    best = d, n
        if best is None:
            self.extra.append((t, keys[0]))
            return None
        if best[1].got is not None:  # a stray one came first (a bounce, a tap): this is the real one, and that was extra
            self.extra.append((best[1].at * self.ms + best[1].got, keys[0]))
        best[1].got, best[1].vel = best[0], vel
        return best[1]

    def sweep(self, t: float) -> list[Note]:
        """Notes that can't be hit any more."""
        gone = [n for n in self.notes if n.got is None and not n.missed and t > n.at * self.ms + self.window[n.i][1]]
        for n in gone:
            n.missed = True
        return gone


# How late a hit can be before the music stops for it: this much of the way to the next note, and never more than so many ms.
# Swung eighths land a third of the way to the next one (heavy swing, over half), so "some" lets swing through.
LEEWAY = {"little": (0.3, 120.0), "some": (0.5, 200.0), "lots": (0.65, 350.0)}
SAME_MS = 150.0  # after a stop, the other pads of that beat may land this much after the one it waited for


class Follow:
    """Stop and go: the music stops at a note that isn't played, and carries on from there when it is.

    Notes are taken in order, so a late hit is never mistaken for an early next one. Times are ms from beat 0, and
    after a stop beat 0 has to move: `hit` says by how much."""

    def __init__(self, notes: list[Note], bpm: float, leeway: str = "some") -> None:
        self.ms = 60000 / bpm
        self.groups: list[list[Note]] = []
        for n in notes:
            if n.group == len(self.groups):
                self.groups.append([])
            self.groups[n.group].append(n)
        part, most = LEEWAY[leeway]
        at = [g[0].at * self.ms for g in self.groups]
        gaps = [min(most, part * (b - a)) for a, b in zip(at, at[1:], strict=False)]
        self.late = [*gaps, most]
        ahead = most * 1.5  # rushing it is still playing it: stopping for a note that was just played makes no sense
        self.early = [ahead, *[min(ahead, max(part, 0.5) * (b - a)) for a, b in zip(at, at[1:], strict=False)]]
        self.at = at
        self.g = 0
        self.held = False
        self.stopped: list[list[Note]] = []  # for each stop, the notes it waited for
        self.row = self.best = 0  # beats in a row without a stop
        self.since = 0.0  # when the last stop was
        self.extra = 0
        self.wrong: list[str | int] = []
        self.after = -1e9

    @property
    def done(self) -> bool:
        return self.g == len(self.groups)

    def want(self) -> list[Note]:
        return [] if self.done else [n for n in self.groups[self.g] if n.got is None]

    def hold(self, t: float) -> bool:
        """True when the music has to stop now."""
        if self.held or self.done or t <= self.at[self.g] + self.late[self.g]:
            return False
        self.held, self.wrong = True, []
        return True

    def hit(self, keys: list[str | int], t: float, vel: int) -> tuple[list[Note], float]:
        """The notes this finished off (all that are played together, once they're all in), and how far beat 0 moves."""
        if self.done:
            self.extra += 1
            return [], 0.0
        off = t - self.at[self.g]
        if off < -self.early[self.g]:
            last = self.groups[self.g - 1] if self.g else []
            if self.g and not (t < self.after and any(n.key in keys for n in last)):
                self.extra += 1  # before the first note it's only the count-in
            return [], 0.0
        note = next((n for n in self.want() if n.key in keys), None)
        if note is None:
            if any(n.key in keys for n in self.groups[self.g]) and self.held:
                return [], 0.0  # playing the whole beat again to get going
            if not self.held:
                self.extra += 1
            elif keys[0] not in self.wrong:
                self.wrong.append(keys[0])
            return [], 0.0
        note.got, note.vel = off, vel
        if self.want():
            return [], 0.0
        group, late = self.groups[self.g], self.late[self.g]
        waited = [n for n in group if n.got is not None and n.got > late]
        move = 0.0
        if waited:
            self.stopped.append(waited)
            self.row, move, self.since = 0, off, self.at[self.g]
            self.after = self.at[self.g] + SAME_MS
        else:  # in time after all: the hit was on its way when the music stopped
            self.row += 1
            self.best = max(self.best, self.row)
        self.g, self.held, self.wrong = self.g + 1, False, []
        return group, move

    def clean_ms(self) -> float:
        """How long it has gone without a stop."""
        return 0.0 if self.held or not self.g else self.at[self.g - 1] - self.since + self.ms

    def report(self, beats: int) -> dict[str, Any]:
        n, stops = max(1, self.g), len(self.stopped)
        places: dict[tuple[str, float], int] = {}
        for group in self.stopped:
            for lane, at in {(_lane(x), round(x.at % beats, 3)) for x in group}:
                places[lane, at] = places.get((lane, at), 0) + 1
        worst = sorted(places.items(), key=lambda x: (-x[1], x[0][1]))[:3]
        times = {1: "once", 2: "twice"}
        trouble = [{"lane": lane, "kind": "stop", "text": f"{lane} on {beat_name(at, beats)} stopped you {times.get(k, f'{k} times')}"} for (lane, at), k in worst]
        head = "Right through without stopping" if not stops else f"{stops} stop{'s' if stops > 1 else ''}. {trouble[0]['text']}"
        return {"groups": n, "clean": n - stops, "percent": round(100 * (n - stops) / n), "stops": stops, "best": self.best, "extra": self.extra,
                "trouble": trouble, "headline": head}


def verdict(ms: float, on: float) -> str:
    return "early" if ms < -on else "late" if ms > on else "on"


def beat_name(at: float, beats: int) -> str:
    """Where in the bar: 3, or "the & of 3"."""
    b = at % beats
    n, part = int(b) + 1, round((b % 1) * 12)
    return str(n) if part == 0 else {3: f"the e of {n}", 6: f"the & of {n}", 9: f"the a of {n}", 4: f"the 2nd part of {n}",
                                     8: f"the 3rd part of {n}"}.get(part, f"just after {n}")


def _lane(n: Note) -> str:
    return n.key if isinstance(n.key, str) else {"L": "Left hand", "R": "Right hand"}[n.hand or "R"]


def report(notes: list[Note], extra: int, beats: int, on: float = ON_MS["some"]) -> dict[str, Any]:
    """Counts for the run and each pad or hand, and what to work on, in plain words."""
    total = len(notes)
    lanes: dict[str, list[Note]] = {}
    for n in notes:
        lanes.setdefault(_lane(n), []).append(n)
    rows = []
    for name, group in lanes.items():
        got = [n.got for n in group if n.got is not None]
        rows.append({"name": name, "notes": len(group), "on": sum(verdict(g, on) == "on" for g in got),
                     "early": sum(verdict(g, on) == "early" for g in got), "late": sum(verdict(g, on) == "late" for g in got), "missed": len(group) - len(got),
                     "avg": round(mean(got), 1) if got else None, "spread": round(pstdev(got), 1) if got else None,
                     "dots": [round(g) for g in got[-60:]]})
    out: dict[str, Any] = {"total": total, "extra": extra, "rows": rows, "on_ms": on}
    for k in ("on", "early", "late", "missed"):
        out[k] = sum(r[k] for r in rows)
    out["percent"] = round(100 * out["on"] / total) if total else 0
    every = [abs(n.got) for n in notes if n.got is not None]
    out["error"] = round(mean(every), 1) if every else None
    # places in the bar that go wrong again and again
    places: dict[tuple[str, float], list[Note]] = {}
    for n in notes:
        places.setdefault((_lane(n), round(n.at % beats, 3)), []).append(n)
    trouble: list[tuple[float, str, str, str]] = []
    for (lane, at), group in places.items():
        if len(group) < 3:
            continue
        got = [n.got for n in group if n.got is not None]
        where, miss = beat_name(at, beats), 1 - len(got) / len(group)
        if miss >= 0.4:
            trouble.append((miss * 120, lane, f"{lane} is missing on {where}", "missed"))
        elif got and abs(median(got)) > 25:
            m = median(got)
            trouble.append((abs(m), lane, f"{lane} is {'late' if m > 0 else 'early'} on {where}, by about {abs(m):.0f} ms", "late" if m > 0 else "early"))
    trouble.sort(reverse=True)
    out["trouble"] = [{"lane": a, "text": b, "kind": c} for _, a, b, c in trouble[:3]]
    out["even"] = _evenness(lanes, beats)
    return out


def _evenness(lanes: dict[str, list[Note]], beats: int) -> dict[str, Any] | None:
    """How hard the busiest pad was hit, place by place in the bar."""
    pads = {k: v for k, v in lanes.items() if isinstance(v[0].key, str) and len(v) >= 8}
    if not pads:
        return None
    name = max(pads, key=lambda k: len(pads[k]))
    hits: dict[float, list[int]] = {}
    for n in pads[name]:
        if n.vel and not n.mark:
            hits.setdefault(round(n.at % beats, 3), []).append(n.vel)
    if len(hits) < 2:
        return None
    level = median([v for vs in hits.values() for v in vs])
    bars = [{"at": beat_name(at, beats), "vel": round(mean(v)), "weak": mean(v) < level * 0.65} for at, v in sorted(hits.items())]
    weak = [str(b["at"]) for b in bars if b["weak"]]
    return {"pad": name, "bars": bars, "text": f"{name} drops away on {', '.join(weak)}." if weak else f"{name} is nice and even."}


def headline(r: dict[str, Any]) -> str:
    if r["on"] + r["early"] + r["late"] == 0:
        return "Nothing was heard"
    if r["percent"] >= 95:
        return "That was tight"
    if r["percent"] >= 85:
        return "Solid. Only small things left" if not r["trouble"] else "Solid, but " + _small(r["trouble"][0]["text"])
    if r["trouble"]:
        return "Getting there. " + r["trouble"][0]["text"]
    return "Getting there" if r["percent"] >= 60 else "Slow it down and go again"


def _small(t: str) -> str:
    return t[0].lower() + t[1:]
