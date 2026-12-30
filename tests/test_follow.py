"""Stop and go: the music stops when the player does, and carries on from the note it was waiting for."""

from __future__ import annotations

import threading
import time

import pytest

from practice.core import Refused
from practice.score import Follow, plan

from .conftest import wait
from .test_core import NOTE

BEAT = {"beats": 4, "bars": 1, "repeat": 4, "per_beat": 2, "drums": {"Hi-hat": "xxxxxxxx", "Snare": "--x---x-", "Kick": "x---xx--"}}


def follow(bpm=60, leeway="some", step=BEAT):
    p = plan(step)
    return Follow(p.notes, bpm, leeway), p


def play(f, off=lambda n: 0.0, skip=lambda n: False):
    """Every note in order, holding whenever it's due. Gives back how far beat 0 moved in the end."""
    moved = 0.0
    for g in f.groups:
        for n in g:
            if skip(n):
                continue
            t = n.at * f.ms + off(n)
            f.hold(t - 0.01)
            moved += f.hit([n.key], t, 90)[1]
    return moved


def test_in_time_never_stops():
    f, _ = follow()
    assert play(f) == 0 and f.done and f.report(4)["stops"] == 0 and f.extra == 0 and f.best == len(f.groups)


@pytest.mark.parametrize("bpm", [50, 60, 75, 90, 120, 160])
def test_swung_eighths_never_stop_it(bpm):
    f, _ = follow(bpm)
    third = f.ms / 6  # from half way through the beat to two thirds
    assert play(f, lambda n: third if n.at % 1 else -15) == 0
    assert f.done and not f.stopped and f.extra == 0


def test_loose_playing_gets_through_and_a_little_leeway_is_stricter():
    assert play(follow(70)[0], lambda n: 110 if int(n.at * 2) % 3 else -110) == 0
    strict, _ = follow(70, "little")
    play(strict, lambda n: 125 if n.at == 2 else 0)
    assert len(strict.stopped) == 1


def test_it_stops_waits_and_carries_on_from_that_note():
    f, _ = follow()
    assert f.hit(["Hi-hat"], 5, 90)[0] == [] and f.hit(["Kick"], 0, 90)[1] == 0
    assert not f.hold(690) and f.hold(701)  # the & of 1 is at 500, and has 200 ms
    assert not f.hold(5000)  # only once
    assert [n.key for n in f.want()] == ["Hi-hat"]
    assert f.hit(["Snare"], 3000, 90) == ([], 0.0) and f.wrong == ["Snare"] and f.extra == 0
    done, move = f.hit(["Hi-hat"], 8000, 90)
    assert len(done) == 1 and move == 7500 and not f.held and f.wrong == []
    # the next one, on 2, is half a second after that hit
    assert not f.hold(8500 - move + 150)
    f.hit(["Hi-hat"], 8500 - move, 90)
    assert f.hit(["Snare"], 8500 - move, 90)[1] == 0 and len(f.stopped) == 1


def test_only_the_missing_pad_is_waited_for_and_the_whole_beat_can_be_played_again():
    f, _ = follow()
    f.hit(["Hi-hat"], 0, 90)
    assert f.hold(201) and [n.key for n in f.want()] == ["Kick"]
    assert f.hit(["Hi-hat"], 2000, 90) == ([], 0.0) and f.wrong == []
    move = f.hit(["Kick"], 2005, 90)[1]
    assert move == 2005
    f, _ = follow()
    f.hit(["Hi-hat"], 0, 90)
    f.hold(201)
    move = f.hit(["Kick"], 2000, 90)[1]
    f.hit(["Hi-hat"], 2012 - move, 90)  # the hand lands just behind the foot
    assert f.extra == 0
    assert f.report(4)["trouble"][0]["text"] == "Kick on 1 stopped you once"


def test_a_hit_still_on_its_way_when_it_stopped_is_not_a_stop():
    f, _ = follow()
    f.hit(["Hi-hat"], 0, 90)
    f.hold(201)
    assert f.hit(["Kick"], 199, 90)[1] == 0 and not f.held and not f.stopped


def test_count_in_hits_are_free_and_way_early_ones_are_extra():
    f, _ = follow()
    f.hit(["Hi-hat"], -900, 90)
    assert f.extra == 0
    f.hit(["Hi-hat"], 0, 90)
    f.hit(["Kick"], 0, 90)
    f.hit(["Hi-hat"], 180, 90)
    assert f.extra == 1


def run_follow(app, late=(), beats=16, **options):
    """Through the app with made-up times. `late`: beats where the player stops for 3 s."""
    app.last_hit.clear()
    app.prepare(mode="follow", **options)
    r = app.run
    app.go(r.id, time.perf_counter() - 60)
    f = r.follow
    for g, at in zip(f.groups, f.at, strict=True):
        if r.end is not None or r.rolls and at >= beats * f.ms:
            break
        for n in g:
            t = r.t0 + (at + app.settings.data["click_ms"]) / 1000 + (3 if n.at in late else 0)
            if n.at in late:
                f.hold(at + 2000)
            app.hear(r.instrument, NOTE[n.key] if r.instrument == "drums" else n.key, 90, t)
    if r.end is None and r.rolls:
        app.end()
    else:
        app._finish(r)
    return app.result


def test_no_stops_leads_to_keeping_time_but_does_not_pass_the_step(app):
    app.settings.data["click_ms"] = 60.0
    for _ in range(3):
        r = run_follow(app, lesson="first-rock-beat", step=3)
        assert r["percent"] == 100 and r["stops"] == 0 and r["next"]["options"]["mode"] == "time" and r["headline"] == "Right through without stopping"
    assert not app.progress.data["passed"] and not app.progress.data["bpm"]
    assert app.recent()[-1]["stops"] == 0 and app.recent()[-1]["error"] is None


def test_what_to_do_after_stops(app):
    app.set_passing(80, 60)
    r = run_follow(app, late=(2.5, 6.5), lesson="first-rock-beat", step=3)
    assert r["stops"] == 2 and "on the & of 3 stopped you twice" in r["trouble"][0]["text"] and r["next"]["title"] == "The same again"
    r = run_follow(app, late=tuple(float(b) for b in range(16)), lesson="first-rock-beat", step=3)
    assert r["percent"] < 85 and r["next"]["options"]["only"] and r["next"]["options"]["mode"] == "follow"
    app.set_passing(80, 10)
    r = run_follow(app, lesson="first-rock-beat", step=3, only=["Snare"])
    assert r["next"]["title"] == "Put it back together" and r["next"]["options"]["only"] is None


def test_every_step_with_a_beat_can_be_played_this_way(app):
    for row in app.library.every():
        for i, s in enumerate(app.library.get(row["id"])["steps"]):
            if "chords" not in s:
                r = run_follow(app, beats=40, lesson=row["id"], step=i)
                assert r["percent"] == 100 and r["extra"] == 0, (row["id"], i, r)


def test_the_choice_is_remembered(app):
    app.prepare(lesson="steady-time")
    assert app.run.kind == "time"
    app.switch("stop_go_drums", True)
    app.prepare(lesson="steady-time")
    assert app.run.kind == "follow"
    app.prepare(lesson="finding-notes", step=2)
    assert app.run.kind == "time"
    app.switch("stop_go_keys", True)
    app.prepare(lesson="finding-notes", step=0)
    assert app.run.kind == "wait"  # a step made to wait still does
    app.set_leeway("lots")
    assert app.snapshot()["settings"]["leeway"] == "lots"
    with pytest.raises(Refused):
        app.set_leeway("heaps")
    with pytest.raises(Refused):
        app.prepare(lesson="steady-time", mode="fast")


def test_standing_still_is_not_practice_time(app):
    app.prepare(lesson="steady-time", mode="follow")
    r = app.run
    app.go(r.id, time.perf_counter() - 1)
    r.began -= 600
    r.follow.hold(900)
    r.held_at = time.perf_counter() - 595
    app.stop()
    assert 10 < app.recent()[-1]["seconds"] < 20


def test_live_it_stops_by_itself_and_carries_on(live):
    live.prepare(lesson="steady-time", bpm=120, mode="follow")
    r = live.run
    live.go(r.id, time.perf_counter() + 0.1)
    live.hear("drums", 38, 90, r.t0)
    old = r.t0
    wait(lambda: live.snapshot()["run"]["held"] == 1.0)
    assert time.perf_counter() - (old + 0.5 + 0.2) < 0.1, "it has to stop straight away"
    assert live.snapshot()["run"]["want"] == ["Snare"]
    time.sleep(0.5)
    hit = time.perf_counter()
    live.hear("drums", 38, 90, hit)
    s = live.snapshot()["run"]
    assert s["held"] is None and s["stops"] == 1 and s["t0"] == pytest.approx(hit - 0.5, abs=0.002)

    def rest():
        for n in r.plan.notes[2:]:
            if live.run is None:
                return
            t = r.t0 + n.at * 0.5
            time.sleep(max(0, t - time.perf_counter()))
            live.hear("drums", 38, 90, t)

    threading.Thread(target=rest, daemon=True).start()
    wait(lambda: live.result and live.run is None, 15)  # the run goes last, once the result is all there
    # 10 seconds without a stop, to the end of that bar, then on to keeping time
    assert live.result["stops"] == 1 and live.result["roll"] and live.result["next"]["options"]["mode"] == "time"
    assert 20 <= live.result["groups"] <= 26


def test_rushing_a_note_still_counts_as_playing_it():
    f, _ = follow(70, step=BEAT | {"per_beat": 1, "drums": {"Snare": "xxxx"}})
    assert play(f, lambda n: -280) == 0 and not f.stopped and f.extra == 0
