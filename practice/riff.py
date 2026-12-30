"""Riff Repeater: a few bars round and round, slow at first and faster each time they're right. No clock in here."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .core import Practice, Run

START = 0.7  # of the speed to get to
MOST = 4  # bars in one loop
OFTEN = 0.2  # a bar that goes wrong more often than this needs work
GOES = 14  # then it's enough for now
UP, QUICK, FAST = 5, 10, 95  # bpm faster when it's right, and when it's this many percent right


def key(lesson: dict[str, Any], step: dict[str, Any]) -> str:
    return f"{lesson['id']}#{step['id']}"


class Riff:
    def __init__(self, app: Practice) -> None:
        self.app = app
        self.now: dict[str, Any] | None = None

    # ---- which bars

    def seen(self, r: Run) -> None:
        """Keep how often each bar of the pattern goes wrong. The last go counts for half."""
        if not r.lesson or not r.step or "chords" in r.step or r.options["only"]:
            return
        size, first = r.step["bars"], (r.options["bar"] or 1) - 1
        length = (r.options["to"] or r.options["bar"] or size) - first
        sums: dict[int, list[int]] = {}
        said = r.verdicts()
        for n in r.plan.notes:
            if n.i in said:
                s = sums.setdefault(first + int((n.at + 1e-6) // r.plan.beats) % length, [0, 0])
                s[0], s[1] = s[0] + (said[n.i] != "on"), s[1] + 1
        kept = self.app.progress.data["bars"].setdefault(key(r.lesson, r.step), [])
        kept[size:] = []
        kept += [None] * (size - len(kept))
        for b, (bad, all_) in sums.items():
            kept[b] = round(bad / all_ if kept[b] is None else (kept[b] + bad / all_) / 2, 3)

    def bars(self, lesson: dict[str, Any], step: dict[str, Any]) -> list[float | None]:
        kept = self.app.progress.data["bars"].get(key(lesson, step), [])
        return kept if len(kept) == step["bars"] else [None] * step["bars"]

    def pick(self, lesson: dict[str, Any], step: dict[str, Any]) -> tuple[int, int]:
        """The bars that go wrong most, from 1. A bad bar brings the bad ones beside it."""
        rates = [x or 0.0 for x in self.bars(lesson, step)]
        worst = max(rates)
        if worst <= OFTEN:
            return 1, min(MOST, len(rates))
        a = b = rates.index(worst)
        while b - a + 1 < MOST:
            left, right = rates[a - 1] if a else 0.0, rates[b + 1] if b + 1 < len(rates) else 0.0
            if max(left, right) < max(OFTEN, worst / 2):
                break
            a, b = (a - 1, b) if left > right else (a, b + 1)
        return a + 1, b + 1

    # ---- going round

    def prepare(self, lesson: dict[str, Any], i: int, bpm: float | None, bar: int | None, to: int | None, only: list[str] | None) -> dict[str, Any]:
        """Start on some bars, or carry on with them. Says how the next go is played."""
        step = lesson["steps"][i]
        if bar is None:
            bar, to = self.pick(lesson, step)
        bar = max(1, min(step["bars"], bar))
        to = max(bar, min(step["bars"], bar + MOST - 1, to or bar))
        same = {"key": key(lesson, step), "bar": bar, "to": to, "only": only}
        if not self.now or bpm is None or any(self.now[k] != v for k, v in same.items()):
            target = max(step["bpm"], self.app.speed(lesson, step))
            start = min(target, max(40, round(target * START / 5) * 5))
            self.now = same | {"start": start, "target": target, "goes": 0, "bad": 0, "said": "", "new": True}
            bpm = start
        else:
            self.now["new"] = False
        self.now |= {"bpm": bpm, "start": min(bpm, self.now["start"]), "target": max(bpm, self.now["target"])}
        return self.now

    def name(self) -> str:
        assert self.now
        return f"bar {self.now['bar']}" if self.now["bar"] == self.now["to"] else f"bars {self.now['bar']} to {self.now['to']}"

    def item(self, lesson: dict[str, Any], i: int, why: str) -> dict[str, Any]:
        a, b = self.pick(lesson, lesson["steps"][i])
        return {"title": f"Riff Repeater: {f'bar {a}' if a == b else f'bars {a} to {b}'}", "why": why,
                "options": {"lesson": lesson["id"], "step": i, "bar": a, "to": b, "riff": True}}

    def next(self, r: Run, percent: float, good: bool) -> tuple[dict[str, Any], bool]:
        """What follows a go, and whether it starts straight away."""
        assert self.now and r.lesson and r.step
        f, whole = self.now, {"lesson": r.lesson["id"], "step": r.options["step"]}
        on = {**r.options, "part": None}
        if r.left:
            return {"title": f"Carry on with {self.name()}", "why": f"You were up to {r.bpm:g} bpm, heading for {f['target']:g}.", "options": on}, False
        f["goes"] += 1
        if good and r.bpm >= f["target"]:
            name, self.now = self.name(), None
            return {"title": "Put it back together", "why": f"You've got {name} at full speed. Now the whole thing.", "options": whole}, False
        if f["goes"] >= GOES:
            self.now = None
            return {"title": f"The whole thing at {r.bpm:g} bpm", "why": "That's plenty of loops for now. See what stuck.", "options": whole | {"bpm": r.bpm}}, False
        if good:
            bpm, f["bad"] = min(f["target"], r.bpm + (QUICK if percent >= FAST else UP)), 0
            f["said"] = f"Good. Up to {bpm:g}."
        else:
            f["bad"] += 1
            bpm = max(40, r.bpm - UP) if f["bad"] % 2 == 0 else r.bpm
            f["said"] = f"Back to {bpm:g}. Take it easy." if bpm < r.bpm else "Not yet. Same again."
        return {"title": f"Riff Repeater: {self.name()}", "why": f["said"], "options": on | {"bpm": bpm}}, True
