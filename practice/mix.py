"""What Auto plays next: a bit of everything, harder when it's going well, easier when it isn't. No clock in here."""

from __future__ import annotations

import random
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .core import Practice, Run

STYLES = 4  # from this level the lessons are styles, so any of them can be next


class Mix:
    def __init__(self, app: Practice, dice: random.Random | None = None) -> None:
        self.app = app
        self.dice = dice or random.Random()
        self.form = {"drums": 0, "keys": 0}  # -3 having a hard time, 3 flying
        self.recent: list[str] = []
        self.back: dict[str, tuple[str, int]] = {}  # the step that was left for something easier, to come back to
        self.bad = 0  # goes in a row that weren't there yet

    def next(self, r: Run, rep: dict[str, Any], good: bool) -> dict[str, Any]:
        app, inst = self.app, r.instrument

        def plain() -> dict[str, Any]:
            return app._next_follow(r, rep) if r.follow else app._next(r, rep)

        if not r.lesson or not r.step:
            return plain()
        here, passed = (r.lesson["id"], r.options["step"]), app.is_passed(r.lesson, r.step)
        self.recent = [*self.recent[-5:], self._key(here)]
        self.bad = 0 if good else self.bad + 1
        if r.wait and not good and self.bad < 2:
            return plain()  # a short one, so have another look before going anywhere
        self.form[inst] = max(-3, min(3, self.form[inst] + (1 if good else -1)))
        if not good:
            if r.options["part"] is not None:
                app.set_aside(r.lesson, r.step)
                app.parts = []
                self.back.pop(inst, None)
                return self._known(r, "That's plenty on this one for today. A sleep often does the rest.") or self._onward(r) or plain()
            if not passed:
                self.back[inst] = here
            return self._easier(r, plain())
        if r.follow or r.partial or not passed:
            return plain()  # keep time, put it back together, bring it up to speed, or once more
        if self.back.get(inst) == here:
            del self.back[inst]
        left = self.back.pop(inst, None)
        if left:
            try:
                lesson = app.library.get(left[0])
                step = lesson["steps"][left[1]]
            except (ValueError, IndexError):
                pass  # it's been changed or taken out since
            else:
                if not app.is_passed(lesson, step):
                    return self._item(lesson, left[1], "Good. Back to this one for another try.")
        return self._onward(r) or plain()

    # ---- the ways to go

    def _easier(self, r: Run, advice: dict[str, Any]) -> dict[str, Any]:
        """Something known, or the same thing made smaller or slower."""
        assert r.lesson and r.step
        known = self._known(r, f"Something you know, then back to {r.step['title']}." if not self.app.is_passed(r.lesson, r.step)
                            else "Something easier for a minute.")
        smaller = not r.wait and not r.partial and r.bpm > 40
        if known and (not smaller or self.dice.random() < 0.6):
            return known
        a, b = self.app.riff.pick(r.lesson, r.step) if "chords" not in r.step else (1, 1)
        if not (r.wait or r.partial or r.follow) and b - a + 1 < r.step["bars"] and self.dice.random() < 0.6:
            return self.app.riff.item(r.lesson, r.options["step"], f"That's where it keeps going wrong in {r.step['title']}. Slow first, then up to speed.")
        return advice

    def _known(self, r: Run, why: str) -> dict[str, Any] | None:
        """A passed step that isn't harder than this one. The worse it's going, the further back it comes from."""
        assert r.lesson
        rows = [(x, i) for x, i in self._passed(r.instrument) if x["level"] <= r.lesson["level"] and self._key((x["id"], i)) not in self.recent[-2:]]
        if self.form[r.instrument] <= -2 and len(rows) > 2:
            rows = rows[:(len(rows) + 1) // 2]
        if not rows:
            return None
        lesson, i = self.dice.choice(rows)
        return self._item(lesson, i, why) | {"options": {"lesson": lesson["id"], "step": i, "bpm": lesson["steps"][i]["bpm"]}}

    def _onward(self, r: Run) -> dict[str, Any] | None:
        """Mostly the next new step. Now and then another lesson, one from before, or the same thing faster."""
        app, inst = self.app, r.instrument
        assert r.lesson and r.step
        form, rows = self.form[inst], []
        ahead = [x for x in app.ordered(inst) if app.open_step(x) is not None]
        for n, x in enumerate(ahead):
            if n and n > (form >= 1) + (form >= 3) and not (x["level"] == ahead[0]["level"] >= STYLES):
                continue
            i = app.open_step(x)
            assert i is not None
            if x["id"] == r.lesson["id"]:
                why = "You've got this step. Here's the next one."
            elif x["level"] > r.lesson["level"] and form >= 3:
                why = f"It's going well, so here's something harder, from {x['title']}."
            else:
                why = f"Something different, from {x['title']}."
            rows.append((5 if n == 0 else 2, self._item(x, i, why)))
        old = app.due(inst)
        if old:
            rows.append((4, self._item(*old, f"One from before, in {old[0]['title']}. See if you've still got it.")))
        known = [(x, i) for x, i in self._passed(inst) if self._key((x["id"], i)) not in self.recent[-4:]]
        if known:
            x, i = self.dice.choice(known)
            rows.append((1, self._item(x, i, f"One you know, from {x['title']}, at the speed you got to.")))
        fun = [(x, i) for x in app.ordered(inst) if app.done(x) for i, s in enumerate(x["steps"])
               if s["fun"] and self._key((x["id"], i)) not in self.recent[-4:]]
        if fun:
            rows.append((1, self._item(*self.dice.choice(fun), "You've earned a play. Enjoy this one.")))
        up = min(r.step["top_bpm"], round(r.bpm) + 10)
        if form >= 2 and not r.wait and up > r.bpm + 4 and self.recent[-3:].count(self.recent[-1]) < 2:
            rows.append((1, {"title": f"The same again at {up:g} bpm", "why": "That was easy. Now faster.",
                             "options": {"lesson": r.lesson["id"], "step": r.options["step"], "bpm": up}}))
        rows = [(w, x) for w, x in rows if x["options"].get("bpm") or self._key((x["options"]["lesson"], x["options"]["step"])) != self.recent[-1]]
        return self.dice.choices([x for _, x in rows], [w for w, _ in rows])[0] if rows else None

    # ---- bits

    def _passed(self, inst: str) -> list[tuple[dict[str, Any], int]]:
        return [(x, i) for x in self.app.ordered(inst) for i, s in enumerate(x["steps"]) if not s["fun"] and self.app.is_passed(x, s)]

    @staticmethod
    def _key(at: tuple[str, int]) -> str:
        return f"{at[0]}#{at[1]}"

    @staticmethod
    def _item(lesson: dict[str, Any], i: int, why: str) -> dict[str, Any]:
        return {"title": lesson["steps"][i]["title"], "why": why, "options": {"lesson": lesson["id"], "step": i}}
