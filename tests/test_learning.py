"""Hear it first, steps from before, and breaking up a step that won't come."""

from __future__ import annotations

import time

import pytest

from practice import core
from practice.core import Practice, Refused

from .conftest import wait
from .test_core import NOTE, run
from .test_screen import SPY, screen  # noqa: F401

DAY = 86400


def test_a_new_step_is_played_first_and_only_once(app):
    app.prepare(lesson="first-rock-beat", step=3)
    v = app.run_view()
    assert v["demo_beats"] == 8 and v["count_in"] == 12
    assert [n["at"] for n in v["demo"] if n["key"] == "Snare"] == [-11, -9, -7, -5]
    assert min(n["at"] for n in v["notes"]) == 0 and max(n["at"] for n in v["demo"]) < -4
    app.prepare(lesson="first-rock-beat", step=3)
    assert app.run_view()["demo"] == [] and app.run_view()["count_in"] == 4
    app.prepare(lesson="first-rock-beat", step=3, hear=True)
    assert app.run_view()["demo_beats"] == 8 and "hear" not in app.run.options
    app.prepare(lesson="first-rock-beat", step=2, only=["Snare"])
    assert not app.run.demo


def test_backing_is_played_with_it_and_every_step_can_be_heard(app):
    app.prepare(lesson="steady-time", step=4)
    v = app.run_view()
    assert [b["at"] for b in v["bass"]][:2] == [-12, -11.5] and [b["at"] for b in v["bass"] if b["at"] >= 0][0] == 0
    for row in app.library.every():
        for i in range(len(row["steps"])):
            app.prepare(lesson=row["id"], step=i, hear=True)
            v = app.run_view()
            assert v["demo"] and v["demo_beats"] <= 16 and all(-v["count_in"] <= n["at"] < 0 for n in v["demo"])


def test_hits_while_it_plays_to_you_do_not_count(app):
    app.prepare(lesson="steady-time", hear=True)
    r = app.run
    app.go(r.id, time.perf_counter() + 9)
    app.hear("drums", 38, 90, time.perf_counter())
    assert not r.marks and not r.judge.extra


def test_steps_come_back_later_and_later(app, monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(core.time, "time", lambda: now[0])
    assert run(app, lesson="steady-time", step=0)["passed"]
    assert app.due("drums") is None and len(app.home()["drums"]["items"]) == 3
    for days in (1, 3, 7):
        now[0] += days * DAY
        lesson, i = app.due("drums")
        assert (lesson["id"], i) == ("steady-time", 0)
        assert [x["what"] for x in app.home()["drums"]["items"]][1] == "One from before"
        run(app, lesson="steady-time", step=0)
        assert app.due("drums") is None
        now[0] += (days - 0.5) * DAY
        assert app.due("drums") is None
        now[0] -= (days - 0.5) * DAY
    now[0] += 16 * DAY
    r = run(app, {"Snare": 100}, lesson="steady-time", step=0)  # it has slipped
    assert app.is_passed(app.library.get("steady-time"), app.library.get("steady-time")["steps"][0]) and not r["roll"]
    assert app.due("drums") is None
    now[0] += DAY
    assert app.due("drums")


def test_an_old_one_turns_up_between_new_ones(app, monkeypatch):
    now = [time.time()]
    monkeypatch.setattr(core.time, "time", lambda: now[0])
    run(app, lesson="steady-time", step=0)
    now[0] += DAY
    assert run(app, lesson="steady-time", step=1)["next"]["options"]["step"] == 0  # the second new one
    r = run(app, lesson="steady-time", step=0)
    assert r["next"]["options"]["step"] == 2  # and then on
    assert Practice(app.folder, pretend=True).due("drums") is None


def stuck(app, bad, mode="time", lesson="first-rock-beat", step=3, seconds=310):
    """Play badly on some pads until it's had enough."""
    app.prepare(lesson=lesson, step=step, mode=mode, hear=False)
    r = app.run
    app.go(r.id, time.perf_counter())
    r.t0 = r.began = time.perf_counter() - seconds
    for n in r.plan.notes:
        at = n.at * r.judge.ms
        if at > seconds * 1000 or r.end is not None:
            break
        r.marks += [[x.i, None, "missed"] for x in r.judge.sweep(at - 160)]
        app.hear("drums", NOTE[n.key], 90, r.t0 + (at + (110 if bad(n) else 0)) / 1000)
    app._stuck(r, seconds * 1000)
    assert r.stuck
    app._finish(r)
    return app.result


def test_five_minutes_without_getting_it_breaks_it_up(app):
    r = stuck(app, lambda n: n.key == "Kick")
    assert r["headline"] == "Let's break this one up" and r["roll"] and not r["passed"]
    titles = [p["title"] for p in app.parts]
    assert titles == ["Kick on its own", "Kick and Hi-hat", "All of it, at 45 bpm", "The whole thing again"]
    nxt = r["next"]
    for i, title in enumerate(titles):
        assert nxt["title"] == title and nxt["options"]["part"] == i
        app.prepare(**nxt["options"])
        assert app.run_view()["part"] == [i + 1, 4]
        r = run(app, **nxt["options"])
        nxt = r["next"]
    assert r["passed"] and nxt["options"]["step"] == 4 and not nxt["options"].get("part")


def test_one_bad_pad_is_enough_even_when_the_rest_pass(app):
    r = stuck(app, lambda n: n.key == "Kick", step=[s["title"] for s in app.library.get("first-rock-beat")["steps"]].index("All three"))
    assert r["percent"] >= 80 and app.parts[0]["title"] == "Kick on its own"


def test_the_parts_are_dropped_when_something_else_is_played(app):
    stuck(app, lambda n: n.key == "Kick")
    nxt = app.result["next"]["options"]
    bad = run(app, {"Kick": 120}, **nxt)
    assert bad["next"]["options"]["part"] == 0  # the same part until it's right
    app.prepare(lesson="steady-time")
    assert app.parts == []
    app.prepare(**nxt)
    assert app.run.options["part"] is None


def test_the_worst_bar_and_a_single_pad(app):
    r = stuck(app, lambda n: int(n.at % 8 // 4) == 1, lesson="kick-variations", step=3)
    assert "Bar 2, over and over" in [p["title"] for p in app.parts] and r["next"]["options"]["hear"]
    stuck(app, lambda n: True, lesson="steady-time", step=0)
    assert [p["title"] for p in app.parts] == ["All of it, at 55 bpm", "The whole thing again"]


def test_time_adds_up_over_goes_and_passing_clears_the_need(app):
    app.tries["steady-time#snare-on-every-beat"] = 295
    app.prepare(lesson="steady-time", hear=False)
    r = app.run
    app.go(r.id, time.perf_counter() - 10)
    r.began -= 10
    r.judge.sweep(9000)
    app._stuck(r, 10000)
    assert r.stuck
    app.stop()
    run(app, lesson="steady-time", step=0)
    app.tries["steady-time#snare-on-every-beat"] = 900
    app.prepare(lesson="steady-time")
    r = app.run
    app.go(r.id, time.perf_counter() - 10)
    r.judge.sweep(9000)
    app._stuck(r, 10000)
    assert not r.stuck  # it's passed: play it as long as you like


def test_it_is_heard_and_seen_on_the_screen(screen, live):  # noqa: F811
    screen.evaluate(SPY)
    screen.click("#nav button[data-id=drums]")
    screen.click("[aria-label='Play Snare on every beat']")
    screen.wait_for_selector("text=Listen first. Then it counts you in.")
    wait(lambda: live.run and live.run.state == "playing", 12)
    screen.wait_for_selector("text=Listen to the click", timeout=12000)  # the tip, once it's your turn
    assert live.run.t0 - time.perf_counter() < 60 / 70 * 4 + 0.2  # only the count-in is left
    screen.click("#nav button[data-id=keys]")
    screen.click("[aria-label='Play Every C']")
    wait(lambda: live.run and live.run.state == "playing", 12)
    screen.click("text=Hear it")
    screen.wait_for_selector("text=Then it’s your turn.")
    assert live.run.state == "ready"
    wait(lambda: live.run.state == "playing", 25)
    screen.wait_for_selector("text=Play C")


def test_auto_starts_whatever_is_next(app):
    first = run(app, lesson="finding-notes", step=0)
    assert first["roll"] and not first["passed"]  # one more good one, and that starts by itself too
    assert run(app, lesson="finding-notes", step=0)["roll"]
    assert not run(app, lesson="steady-time", step=0, bars=2)["roll"]  # Stop was pressed
    app.switch("auto_next", False)
    held = run(app, lesson="steady-time", step=0)
    assert held["met"] and held["passed"] and not held["roll"]
    app.set_next_seconds(3)
    with pytest.raises(Refused):
        app.set_next_seconds(0)


def test_auto_does_not_play_to_an_empty_room(live, monkeypatch):
    app = live
    monkeypatch.setattr(core, "IDLE_S", 0.5)
    app.prepare(lesson="steady-time", hear=False)
    r = app.run
    app.go(r.id, time.perf_counter() - 2)
    app.hear("drums", 38, 90, r.t0)
    wait(lambda: app.result and app.run is None, 5)
    assert r.left and not app.result["roll"]


def test_auto_on_the_screen(screen, live):  # noqa: F811
    screen.click("#nav button[data-id=setup]")
    screen.select_option("select:near(:text('Next one starts after'))", "3")
    wait(lambda: live.settings.data["next_seconds"] == 3)
    screen.click("#nav button[data-id=keys]")
    screen.click("[aria-label='Play Every C']")
    wait(lambda: live.run and live.run.state == "playing", 25)
    first = live.run
    for g in first.groups:
        for n in g:
            live.hear("keys", n.key, 80, time.perf_counter())
        for n in g:
            live.hear("keys", n.key, 0, time.perf_counter())
    screen.wait_for_selector("text=Starts in 3")
    wait(lambda: live.run and live.run.id != first.id and live.run.state == "playing", 25)
