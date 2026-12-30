"""What Auto plays next when it mixes things up."""

from __future__ import annotations

import random
import time

import pytest

from practice import core

from .test_core import NOTE, run


@pytest.fixture
def mixed(app):
    app.settings.data["mix"] = True
    app.mix.dice = random.Random(5)
    return app


def struggle(app, seconds=130, off=110, **options):
    """Keep playing, never on time, until it's had enough."""
    app.last_hit.clear()
    app.prepare(**options, hear=False)
    r = app.run
    app.go(r.id, time.perf_counter())
    r.t0 = r.began = time.perf_counter() - seconds
    for n in r.plan.notes:
        at = n.at * r.judge.ms
        if at > seconds * 1000 or r.end is not None:
            break
        r.judge.sweep(at - 160)
        app.hear("drums", NOTE[n.key], 90, r.t0 + (at + off) / 1000)
    app._stuck(r, seconds * 1000)
    assert r.end is not None
    app._finish(r)
    return app.result


def passed(app, *steps):
    for lesson, step in steps:
        app.progress.data["passed"][f"{lesson}#{app.library.get(lesson)['steps'][step]['id']}"] = time.time()


STEADY = [("steady-time", i) for i in range(4)]


def test_two_minutes_without_getting_it_goes_to_something_easier_and_back(mixed):
    passed(mixed, *STEADY, ("first-song", 0))
    seen = set()
    for _ in range(12):
        mixed.tries.clear()
        mixed.mix.form["drums"] = 0
        r = struggle(mixed, lesson="first-rock-beat", step=2)
        assert r["roll"] and not r["passed"] and r["headline"] == "Let's make it easier for a bit"
        o = r["next"]["options"]
        if o["lesson"] == "first-rock-beat":
            assert o["bpm"] < 60 or o["only"]  # the same thing, smaller or slower
            seen.add("smaller")
        else:
            assert (o["lesson"], o["step"]) in [*STEADY, ("first-song", 0)] and "back to All three" in r["next"]["why"]
            seen.add("known")
            again = run(mixed, **o)["next"]
            assert (again["options"]["lesson"], again["options"]["step"]) == ("first-rock-beat", 2) and "Back to this one" in again["why"]
    assert seen == {"smaller", "known"}


def test_five_minutes_in_all_still_breaks_it_up(mixed):
    passed(mixed, *STEADY)
    struggle(mixed, lesson="first-rock-beat", step=2)
    struggle(mixed, lesson="first-rock-beat", step=2)
    r = struggle(mixed, lesson="first-rock-beat", step=2, seconds=60)
    assert r["headline"] == "Let's break this one up" and r["next"]["options"]["part"] == 0


def test_a_part_that_will_not_come_is_left_until_tomorrow(mixed):
    passed(mixed, *STEADY, ("first-rock-beat", 0), ("first-rock-beat", 1))
    mixed.tries["first-rock-beat#all-three"] = 290
    first = struggle(mixed, seconds=20, lesson="first-rock-beat", step=2)["next"]["options"]
    first.pop("hear")
    r = struggle(mixed, seconds=190, **first)
    assert "for today" in r["next"]["why"] and r["next"]["options"]["lesson"] in ("steady-time", "first-rock-beat") and not mixed.parts
    assert mixed.open_step(mixed.library.get("first-rock-beat")) is None
    for _ in range(30):
        o = run(mixed, **r["next"]["options"])["next"]["options"]
        assert (o["lesson"], o["step"]) != ("first-rock-beat", 2)
    later = mixed.today().toordinal() + 1
    mixed.today = lambda: core.datetime.fromordinal(later)
    assert mixed.open_step(mixed.library.get("first-rock-beat")) == 2


def test_doing_well_moves_on_mixes_and_reaches_ahead(mixed):
    passed(mixed, *STEADY, ("first-song", 0), ("first-rock-beat", 0))
    where, whys = [], set()
    for _ in range(40):
        mixed.mix.form["drums"], mixed.mix.recent = 3, []
        mixed.progress.data["passed"].pop("first-rock-beat#all-three", None)
        n = run(mixed, lesson="first-rock-beat", step=1)["next"]
        where.append((n["options"]["lesson"], n["options"]["step"]))
        whys.add(n["why"].split(",")[0])
    assert where.count(("first-rock-beat", 2)) > 10  # mostly the next step
    assert {w[0] for w in where} >= {"first-rock-beat", "quarter-hats", "steady-time"}  # another lesson, and one from before
    assert "That was easy. Now faster." in whys


def test_no_reaching_ahead_when_it_is_hard(mixed):
    passed(mixed, *STEADY, ("first-song", 0))
    for _ in range(25):
        mixed.mix.form["drums"] = -3
        o = run(mixed, lesson="first-rock-beat", step=0)["next"]["options"]
        assert mixed.library.get(o["lesson"])["level"] <= 2 and o["lesson"] in ("first-rock-beat", "steady-time", "first-song")


def test_stop_and_mix_off_give_the_plain_next_step(mixed):
    passed(mixed, *STEADY)
    assert run(mixed, lesson="first-rock-beat", step=0, bars=2)["next"]["title"].startswith("The same again")
    mixed.switch("mix", False)
    for _ in range(5):
        assert run(mixed, lesson="first-rock-beat", step=0)["next"]["options"]["step"] == 1


def test_keys_that_wait_get_a_second_look_before_anything_else(mixed):
    passed(mixed, ("finding-notes", 0), ("finding-notes", 1))

    def wrong():
        mixed.prepare(lesson="first-chords", step=0)
        r = mixed.run
        mixed.go(r.id, time.perf_counter())
        for g in r.groups:
            mixed.hear("keys", 61, 80, time.perf_counter())
            mixed.hear("keys", 61, 0, time.perf_counter())
            for k in [n.key for n in g]:
                mixed.hear("keys", k, 80, time.perf_counter())
            for k in [n.key for n in g]:
                mixed.hear("keys", k, 0, time.perf_counter())
        return mixed.result["next"]["options"]

    assert wrong()["lesson"] == "first-chords"
    assert wrong()["lesson"] == "finding-notes"


def test_a_song_stopped_half_way_is_not_passed(mixed):
    mixed.prepare(lesson="first-song", step=0, hear=False)
    r = mixed.run
    mixed.go(r.id, time.perf_counter() - 12)
    for n in r.plan.notes[:12]:
        mixed.hear("drums", NOTE[n.key], 90, r.t0 + n.at * r.judge.ms / 1000)
    mixed.end()
    assert mixed.result["percent"] == 100 and not mixed.result["passed"] and not mixed.result["roll"]


def test_a_fill_has_to_be_played_before_it_passes(mixed):
    mixed.prepare(lesson="first-fill", step=2, hear=False)
    assert mixed._long_enough(mixed.run) == 16  # four bars at 60, not 10 seconds of the beat before it
    mixed.prepare(lesson="first-rock-beat", step=2, hear=False)
    assert mixed._long_enough(mixed.run) == 10
