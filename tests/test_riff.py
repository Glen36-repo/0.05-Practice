"""Riff Repeater and Master Mode."""

from __future__ import annotations

import random
import time

import pytest

from practice.core import Refused

from .conftest import wait
from .test_core import NOTE, run
from .test_screen import screen  # noqa: F401

SONG = {"lesson": "verse-chorus-song", "step": 0}


def play(app, wrong=lambda n: False, bars=99, stop=False, **options):
    """A run where `wrong` says which notes are left out."""
    app.last_hit.clear()
    app.prepare(**options)
    r = app.run
    app.go(r.id, time.perf_counter())
    r.t0 = r.began = time.perf_counter() - 100
    for n in r.plan.notes:
        if r.end is not None or n.at >= bars * r.plan.beats:
            break
        r.marks += [[x.i, None, "missed"] for x in r.judge.sweep(n.at * r.judge.ms - 160)]
        if not wrong(n):
            t = r.t0 + n.at * r.judge.ms / 1000
            app.hear(r.instrument, NOTE[n.key] if r.instrument == "drums" else n.key, 90, t)
            if r.instrument == "keys":
                app.hear("keys", n.key, 0, t)
    if stop:
        app.end()
        return app.result
    if r.end is None:
        r.marks += [[x.i, None, "missed"] for x in r.judge.sweep(1e12)]
    app._finish(r)
    return app.result


def bar_of(n, size=8):
    return int(n.at // 4) % size + 1


def test_it_loops_the_bars_that_go_wrong_slow_first_and_faster_each_time(app):
    first = play(app, lambda n: bar_of(n) in (4, 5) and n.key != "Hi-hat", hear=False, **SONG)
    assert first["riff"] == [4, 5] and first["pattern"][3] > 0.2 and first["pattern"][0] == 0
    app.prepare(**SONG, riff=True)
    o = app.run.options
    assert (o["bar"], o["to"], o["bpm"], o["mode"]) == (4, 5, 50, "time")  # 70% of 75
    assert app.run.demo and {int(n.at // 4) for n in app.run.plan.notes} == {0, 1, 2, 3}
    assert app.run_view()["riff"]["target"] == 75 and not app.run.rolls
    speeds, r = [], play(app, **SONG, riff=True)
    while r["straight_on"]:
        speeds.append(r["next"]["options"]["bpm"])
        r = play(app, **r["next"]["options"])
    assert speeds == [60, 70, 75] and r["headline"] == "Up to speed"
    assert r["next"]["title"] == "Put it back together" and r["next"]["options"] == SONG and app.riff.now is None
    assert not app.is_passed(app.library.get("verse-chorus-song"), app.library.get("verse-chorus-song")["steps"][0])  # only the whole thing passes it


def test_not_yet_stays_then_slows_and_only_the_first_go_is_played_to_you(app):
    r = play(app, lambda n: n.key == "Snare", **SONG, bar=1, to=1, riff=True)
    at = r["bpm"]
    assert r["straight_on"] and r["next"]["options"]["bpm"] == at and "Same again" in r["next"]["why"]
    app.prepare(**r["next"]["options"])
    assert not app.run.demo
    r = play(app, lambda n: n.key == "Snare", **r["next"]["options"])
    assert r["next"]["options"]["bpm"] == at - 5
    for _ in range(20):
        if not r["straight_on"]:
            break
        r = play(app, lambda n: n.key == "Snare", **r["next"]["options"])
    assert not r["straight_on"] and "plenty of loops" in r["next"]["why"]


def test_stop_and_nobody_there_end_the_loop(app):
    r = play(app, **SONG, bar=1, to=4, riff=True, bars=3, stop=True)
    assert not r["straight_on"] and not r["roll"] and r["next"]["title"].startswith("Carry on")
    app.prepare(**r["next"]["options"])
    assert app.run.bpm == r["bpm"]
    r = play(app, lambda n: True, **SONG, bar=1, to=4, riff=True)
    assert r["silent"] and not r.get("straight_on") and not r["roll"]


def test_it_works_on_every_step_but_chord_drills(app):
    for row in app.library.every():
        for i, s in enumerate(app.library.get(row["id"])["steps"]):
            if "chords" in s:
                with pytest.raises(Refused):
                    app.prepare(lesson=row["id"], step=i, riff=True)
                continue
            r = play(app, lesson=row["id"], step=i, riff=True)
            assert r["percent"] == 100 and r["straight_on"], (row["id"], i)
            app.prepare(lesson=row["id"], step=i)
            assert app.riff.now is None and not app.run.options["riff"]


def test_a_bar_that_comes_good_drops_off_the_list(app):
    play(app, lambda n: bar_of(n) == 3, hear=False, **SONG)
    assert app.riff.pick(app.library.get("verse-chorus-song"), app.library.get("verse-chorus-song")["steps"][0]) == (3, 3)
    for _ in range(3):
        r = play(app, hear=False, **SONG)
    assert r["pattern"][2] < 0.2 and r["riff"] == [1, 4]


def test_auto_sends_you_to_the_bad_bars(app):
    app.settings.data["mix"] = True
    seen = set()
    for i in range(12):
        app.mix.dice = random.Random(i)
        seen.add(play(app, lambda n: bar_of(n, 4) == 4, hear=False, lesson="first-fill", step=2)["next"]["title"])
    assert "Riff Repeater: bar 4" in seen


# ---- Master Mode

BEAT = {"lesson": "first-rock-beat", "step": 2}


def test_notes_fade_a_step_for_each_clean_bar_and_come_back_when_missed(app):
    app.switch("master", True)
    play(app, hear=False, bars=2, stop=True, **BEAT)
    kept = app.progress.data["fade"]["first-rock-beat#all-three"]["level"]
    assert kept == [2]
    app.prepare(**BEAT, hear=False)
    assert app.run_view()["fade"] == [2] and app.snapshot()["run"]["fade"] == [2]
    play(app, lambda n: n.key == "Snare", hear=False, bars=2, **BEAT)
    assert app.progress.data["fade"]["first-rock-beat#all-three"]["level"] == [0]


def test_each_bar_fades_by_itself(app):
    app.switch("master", True)
    play(app, lambda n: bar_of(n) == 3, hear=False, **SONG)
    assert app.progress.data["fade"]["verse-chorus-song#the-whole-song"]["level"] == [3, 3, 0, 3, 3, 3, 3, 3]


def test_a_passed_step_goes_on_until_it_is_from_memory(app):
    app.switch("master", True)
    first = play(app, hear=False, **BEAT)
    assert first["passed"] and not first["memory"]  # new ones pass as they always did
    app.progress.data["fade"].clear()
    again = play(app, hear=False, **BEAT)
    assert again["met"] and again["memory"] and again["bars"] >= 2
    assert app.lesson_view("first-rock-beat")["progress"][2]["memory"]
    day = app.today().toordinal()
    app.progress.data["fade"]["first-rock-beat#all-three"]["day"] = day - 1
    app.prepare(**BEAT)
    assert app.run.fade.level == [3]  # a hint, the next day


def test_it_fades_when_it_waits_for_you_too_and_not_on_part_of_a_step(app):
    app.switch("master", True)
    run(app, lesson="finding-notes", step=1)
    assert app.progress.data["fade"]["finding-notes#c-d-and-e"]["level"] == [4, 4]
    app.prepare(**BEAT, only=["Kick"])
    assert app.run.fade is None
    app.prepare(**BEAT, riff=True)
    assert app.run.fade is None
    app.prepare(**BEAT, mode="follow", hear=False)
    assert app.run.fade.level == [0]
    app.switch("master", False)
    app.prepare(**BEAT)
    assert app.run.fade is None


def test_on_the_screen(screen, live):  # noqa: F811
    screen.click("#nav button[data-id=drums]")
    screen.click("[aria-label='Play Snare on every beat']")
    screen.click("text=Master Mode")
    wait(lambda: live.settings.data["master"] and live.run and live.run.fade)
    screen.wait_for_selector("button[aria-pressed=true]:has-text('Master Mode')")
    screen.click("footer >> text=Riff Repeater")
    wait(lambda: live.run and live.run.options["riff"] and live.run.state == "playing", 15)
    screen.wait_for_selector("text=heading for 70")
    r = live.run
    live.settings.data["leeway"] = "lots"
    for n in r.plan.notes:
        wait(lambda n=n: time.perf_counter() >= r.t0 + n.at * r.judge.ms / 1000, 25)
        live.hear("drums", 38, 90, r.t0 + n.at * r.judge.ms / 1000)
    wait(lambda: live.run and live.run.id != r.id and live.run.state == "playing", 15)
    assert live.run.bpm == r.bpm + 10
    screen.wait_for_selector("text=Good. Up to 60.")
