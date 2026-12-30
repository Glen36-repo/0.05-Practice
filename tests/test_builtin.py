"""The built-in lessons can be played by a person with two hands and two feet, and passed."""

from __future__ import annotations

from itertools import pairwise

import pytest

from practice.lessons import Library
from practice.score import plan

from .test_core import run

FEET = {"Kick", "Hi-hat pedal"}


@pytest.fixture(scope="module")
def steps(tmp_path_factory):
    lib = Library(tmp_path_factory.mktemp("lib"))
    return [(f"{row['id']}: {s['title']}", s) for row in lib.every() for s in lib.get(row["id"])["steps"]]


def test_there_is_a_full_set(app):
    rows = app.library.every()
    for inst in ("drums", "keys"):
        assert {r["level"] for r in rows if r["instrument"] == inst} == {1, 2, 3, 4, 5, 6}
        assert sum(r["kind"] == "warmup" for r in rows if r["instrument"] == inst) >= 3
        assert sum(r["kind"] == "song" for r in rows if r["instrument"] == inst) >= 5


def test_two_hands_are_enough_on_the_kit(steps):
    for name, s in steps:
        if "drums" not in s:
            continue
        groups: dict[float, set] = {}
        for n in plan(s).notes:
            groups.setdefault(n.at, set()).add(n.key)
        for at, pads in groups.items():
            assert len(pads - FEET) <= 2, f"{name}, beat {at}: {pads}"
            assert not {"Hi-hat", "Open hi-hat"} <= pads, f"{name}, beat {at}"


def test_hands_reach_and_do_not_fight_over_keys(steps):
    for name, s in steps:
        if "drums" in s:
            continue
        size = s["bars"] * s["beats"]
        notes = [n for n in plan(s).notes if n.at < size]
        for at in sorted({n.at for n in notes}):
            down = [n for n in notes if n.at <= at + 1e-6 and n.at + n.length > at + 0.01]
            keys = [n.key for n in down]
            assert len(set(keys)) == len(keys), f"{name}, beat {at}: a key is already down"
            for hand in "LR":
                mine = sorted(n.key for n in down if n.hand == hand)
                assert not mine or mine[-1] - mine[0] <= 12 and len(mine) <= 5, f"{name}, beat {at}: {hand} {mine}"
                now = sorted((n for n in notes if n.at == at and n.hand == hand and n.finger), key=lambda n: n.key)
                f = [n.finger for n in now]
                assert f == sorted(f, reverse=hand == "L"), f"{name}, beat {at}: fingers {f}"
            left, right = [n.key for n in down if n.hand == "L"], [n.key for n in down if n.hand == "R"]
            assert not left or not right or max(left) < min(right), f"{name}, beat {at}: the hands cross"


def test_no_pad_or_key_comes_too_fast(steps):
    for name, s in steps:
        if s.get("wait"):
            continue
        lanes: dict = {}
        for n in plan(s).notes:
            lanes.setdefault(n.key, []).append(n.at * 60 / s["top_bpm"])
        for key, times in lanes.items():
            least = 0.14 if key in FEET or isinstance(key, int) else 0.12
            assert min((b - a for a, b in pairwise(times)), default=9) > least, f"{name}: {key} at {s['top_bpm']} bpm"


def test_every_step_can_be_passed(app):
    for row in app.library.every():
        for i in range(len(row["steps"])):
            for _ in range(2):
                r = run(app, lesson=row["id"], step=i, bars=400)
            assert r["percent"] == 100 and app.is_passed(app.library.get(row["id"]), app.library.get(row["id"])["steps"][i]), f"{row['id']} {i}: {r['percent']}"
