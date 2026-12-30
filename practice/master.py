"""Master Mode: the notes fade out as you learn them, bar by bar, until you're playing from memory. No clock in here."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .core import Run

GONE = 4  # 0 is all there, 4 is nothing to see


class Fade:
    """How faded each bar of the pattern is. A clean bar takes it a step further, a bad one brings it back a step."""

    def __init__(self, r: Run, kept: dict[str, Any] | None, today: int, need: float) -> None:
        assert r.step
        self.need, self.today = need, today
        self.bars: list[list[int]] = []  # the notes in each bar of the run
        for n in r.plan.notes:
            b = int((n.at + 1e-6) // r.plan.beats)
            while len(self.bars) <= b:
                self.bars.append([])
            self.bars[b].append(n.i)
        size = r.step["bars"]
        self.level = list(kept["level"]) if kept and len(kept["level"]) == size else [0] * size
        if kept and kept["day"] != today:
            self.level = [max(0, x - 1) for x in self.level]  # a day later, a hint to start with
        for b in range(size):
            if b >= len(self.bars) or not self.bars[b]:
                self.level[b] = GONE  # nothing to play in it
        self.done = 0

    def look(self, said: dict[int, str]) -> bool:
        """Take in the bars that are over. True when something changed."""
        before = list(self.level)
        while self.done < len(self.bars) and all(i in said for i in self.bars[self.done]):
            now = [said[i] for i in self.bars[self.done]]
            if now:
                b, on = self.done % len(self.level), 100 * now.count("on") / len(now)
                if on >= self.need and not {"missed", "waited", "wrong"} & set(now):
                    self.level[b] = min(GONE, self.level[b] + 1)
                elif on < self.need:
                    self.level[b] = max(0, self.level[b] - 1)
            self.done += 1
        return self.level != before

    @property
    def gone(self) -> bool:
        return min(self.level) >= GONE

    def keep(self) -> dict[str, Any]:
        return {"level": self.level, "day": self.today}
