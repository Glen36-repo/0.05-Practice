"""Turns a lesson step into notes with times, matches what was played to them, and says how it went. No clock, no MIDI."""

from __future__ import annotations

from dataclasses import dataclass, field
from statistics import mean, median, pstdev
from typing import Any

from .music import chord, note_number

ON_MS = 40.0  # within this is on time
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


def plan(step: dict[str, Any], bar: int | None = None, only: list[str] | None = None) -> Plan:
    """The notes for a whole run. `bar` (from 1) loops one bar, `only` keeps some pads or one hand."""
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
        first, length = max(0, min(bars - 1, bar - 1)), 1
        repeat = min(64, max(4, repeat * bars // 2))
    size, start = length * beats, first * beats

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
                if n.got is None and not n.missed and -early <= d <= late and (best is None or abs(d) < abs(best[0])):
                    best = d, n
        if best is None:
            self.extra.append((t, keys[0]))
            return None
        best[1].got, best[1].vel = best[0], vel
        return best[1]

    def sweep(self, t: float) -> list[Note]:
        """Notes that can't be hit any more."""
        gone = [n for n in self.notes if n.got is None and not n.missed and t > n.at * self.ms + self.window[n.i][1]]
        for n in gone:
            n.missed = True
        return gone


def verdict(ms: float) -> str:
    return "early" if ms < -ON_MS else "late" if ms > ON_MS else "on"


def beat_name(at: float, beats: int) -> str:
    """Where in the bar: 3, or "the & of 3"."""
    b = at % beats
    n, part = int(b) + 1, round((b % 1) * 12)
    return str(n) if part == 0 else {3: f"the e of {n}", 6: f"the & of {n}", 9: f"the a of {n}", 4: f"the 2nd part of {n}",
                                     8: f"the 3rd part of {n}"}.get(part, f"just after {n}")


def _lane(n: Note) -> str:
    return n.key if isinstance(n.key, str) else {"L": "Left hand", "R": "Right hand"}[n.hand or "R"]


def report(notes: list[Note], extra: int, beats: int) -> dict[str, Any]:
    """Counts for the run and each pad or hand, and what to work on, in plain words."""
    total = len(notes)
    lanes: dict[str, list[Note]] = {}
    for n in notes:
        lanes.setdefault(_lane(n), []).append(n)
    rows = []
    for name, group in lanes.items():
        got = [n.got for n in group if n.got is not None]
        rows.append({"name": name, "notes": len(group), "on": sum(verdict(g) == "on" for g in got), "early": sum(verdict(g) == "early" for g in got),
                     "late": sum(verdict(g) == "late" for g in got), "missed": len(group) - len(got),
                     "avg": round(mean(got), 1) if got else None, "spread": round(pstdev(got), 1) if got else None,
                     "dots": [round(g) for g in got[-60:]]})
    out: dict[str, Any] = {"total": total, "extra": extra, "rows": rows}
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
