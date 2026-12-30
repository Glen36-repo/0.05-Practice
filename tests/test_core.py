"""Whole runs, with the time of every hit made up."""

from __future__ import annotations

import sys
import time

import pytest

from practice.core import Practice, Refused
from practice.midi import Clock, gear, guess

NOTE = {"Kick": 36, "Snare": 38, "Hi-hat": 42, "Tom 1": 48, "Tom 2": 45, "Tom 3": 43, "Crash 1": 49, "Ride": 51, "Open hi-hat": 46}


def run(app, off=None, skip=(), bars=8, **options):
    """Play a run in time, except where `off` (pad or key -> ms) says otherwise, until it's passed or for so many bars."""
    app.last_hit.clear()
    app.prepare(**options)
    r = app.run
    t0 = time.perf_counter() - 20
    app.go(r.id, t0)
    if r.wait:
        for g in range(len(r.groups)):
            keys = [int(n.key) for n in r.groups[g]]
            for k in keys:
                app.hear("keys", k, 80, time.perf_counter())
            for k in keys:
                app.hear("keys", k, 0, time.perf_counter())
        return app.result
    for n in r.plan.notes:
        if r.end is not None or r.rolls and n.at >= bars * r.plan.beats:
            break
        gone = r.judge.sweep(n.at * r.judge.ms - 160)
        r.marks += [[x.i, None, "missed"] for x in gone]
        if n.key not in skip:
            t = t0 + n.at * 60 / r.bpm + (off or {}).get(n.key, 0) / 1000
            app.hear(r.instrument, NOTE[n.key] if r.instrument == "drums" else n.key, 90, t)
            if r.instrument == "keys":
                app.hear("keys", n.key, 0, t)
    if r.end is None and r.rolls:
        app.end()
    else:
        app._finish(r)
    return app.result


def test_holding_it_for_ten_seconds_passes_and_goes_on(app):
    short = run(app, lesson="steady-time", step=0, bars=2)  # 7 seconds
    assert short["percent"] == 100 and not short["passed"] and not short["roll"] and "10 seconds" in short["next"]["why"]
    app.progress.data["bpm"].clear()
    one = run(app, lesson="steady-time", step=0)
    assert one["passed"] and one["roll"] and one["extra"] == 0 and one["next"]["options"]["step"] == 1
    assert app.home()["drums"]["items"][1]["step"] == 1
    assert 11 <= one["total"] <= 12  # what's scored is the last 10 seconds, at 70 bpm


def test_a_bad_start_is_forgotten_once_it_comes_good(app):
    app.prepare(lesson="steady-time", step=0)
    r, t0 = app.run, time.perf_counter() - 20
    app.go(r.id, t0)
    for n in r.plan.notes:
        if r.end is None:
            app.hear("drums", 38, 90, t0 + n.at * 60 / 70 + (0.12 if n.at < 20 else 0.01))
        if n.at == 20:
            assert app.snapshot()["run"]["window"]["percent"] < 20
    assert 28 < r.marks[-1][0] < 32  # 80% of the last 12
    app._finish(r)
    assert app.result["passed"] and app.result["percent"] >= 80


def test_the_percent_and_time_can_be_changed(app):
    app.set_passing(95, 20)
    r = run(app, lesson="steady-time", step=0, bars=5)
    assert not r["passed"]
    r = run(app, lesson="steady-time", step=0, bpm=70, bars=12)
    assert r["passed"] and 23 <= r["total"] <= 24
    with pytest.raises(Refused):
        app.set_passing(20, 10)


def test_slower_does_not_pass_but_leads_back_up(app):
    r = run(app, lesson="steady-time", step=0, bpm=50)
    assert not r["passed"] and r["roll"] and r["next"]["options"]["bpm"] == 60


def test_stop_too_soon_says_nothing(app):
    app.prepare(lesson="steady-time", step=0)
    app.go(app.run.id, time.perf_counter() - 1)
    app.end()
    assert app.run is None and app.result is None


def test_late_snare_is_found_and_does_not_pass_behind_the_hi_hat(app):
    for _ in range(2):
        r = run(app, {"Snare": 70}, lesson="first-rock-beat", step=4)
        assert "Snare is late" in r["trouble"][0]["text"] and not r["passed"]
        assert r["next"]["options"]["only"] == ["Snare"]


def test_early_missed_and_extra(app):
    r = run(app, {"Hi-hat": -90}, skip=("Kick",), lesson="first-rock-beat", step=4)
    rows = {x["name"]: x for x in r["rows"]}
    assert rows["Kick"]["missed"] == rows["Kick"]["notes"] and rows["Hi-hat"]["early"] == rows["Hi-hat"]["notes"]
    assert any("Kick is missing" in t["text"] for t in r["trouble"])


def test_line_up_is_taken_off(app):
    app.lineup("drums")
    r, t0 = app.run, time.perf_counter() - 20
    app.go(r.id, t0)
    for i in range(16):
        app.hear("drums", 38, 90, t0 + i * 0.75 + 0.05)
    app._finish(r)
    assert app.result["ok"] and app.result["ms"] == 50
    assert run(app, {"Snare": 50}, lesson="steady-time", step=0)["percent"] == 100


def test_too_few_hits_do_not_line_up(app):
    app.lineup("drums")
    app.go(app.run.id, time.perf_counter() - 20)
    app._finish(app.run)
    assert not app.result["ok"] and not app.settings.data["lined_up"]


def test_open_hi_hat_counts_and_a_double_read_does_not(app):
    app.prepare(lesson="steady-time", step=2)
    r, t0 = app.run, time.perf_counter() - 20
    app.go(r.id, t0)
    app.hear("drums", 46, 90, t0)
    app.hear("drums", 46, 20, t0 + 0.01)
    app.hear("drums", 44, 20, t0 + 0.2)  # the pedal
    assert len(r.marks) == 1 and not r.judge.extra


def test_wait_mode_and_wrong_notes(app):
    app.prepare(chords=["C", "Am"])
    app.go(app.run.id, 0)
    r = app.run
    for k in (60, 64, 66):
        app.hear("keys", k, 80, time.perf_counter())
    assert r.wrong == [66] and r.group == 0 and app.snapshot()["held"] == [60, 64, 66]
    app.hear("keys", 66, 0, time.perf_counter())
    app.hear("keys", 67, 80, time.perf_counter())
    assert r.group == 1 and r.wrong_groups == 1
    # Am shares C and E with C: they can stay down
    app.hear("keys", 67, 0, time.perf_counter())
    app.hear("keys", 57, 80, time.perf_counter())
    assert r.group == 2


def test_chord_drill_ends_and_times_the_changes(app):
    r = run(app, chords=["C", "Am"])
    assert r["kind"] == "chords" and r["clean"] == r["groups"] == 12
    assert {(p["from"], p["to"]) for p in r["pairs"]} == {("C", "Am"), ("Am", "C")}
    assert next(c for c in app.chords() if c["name"] == "C")["status"] == "Learning"


def test_every_step_can_be_played_right_through(app):
    for row in app.library.every():
        for i in range(len(row["steps"])):
            r = run(app, lesson=row["id"], step=i)
            assert r["percent"] == 100, (row["id"], i, r)
            assert r["next"]["title"]


def test_part_of_a_step_does_not_pass_it(app):
    for _ in range(3):
        r = run(app, lesson="first-rock-beat", step=4, only=["Snare"])
        assert r["percent"] == 100 and not r["passed"]
    assert run(app, lesson="first-rock-beat", step=4, bar=1)["next"]["title"] == "Put it back together"
    assert not app.progress.data["passed"]


def test_history_and_progress_are_there_next_time(app, tmp_path):
    run(app, lesson="steady-time", step=0)
    run(app, lesson="steady-time", step=0, bars=3)
    again = Practice(tmp_path, pretend=True)
    assert again.progress_view()["drums"]["lessons"][0]["passed"] == 1 and again.home()["streak"] == 1
    assert len(again.recent()) == 2


def test_nothing_heard_is_not_remembered(app):
    app.prepare(lesson="steady-time")
    app.go(app.run.id, time.perf_counter() - 20)
    app._finish(app.run)
    assert app.result["headline"] == "Nothing was heard" and not app.history.runs


def test_teach_a_pad(app):
    app.set_learn("Tom 1")
    app.hear("drums", 99, 90, time.perf_counter())
    assert app.pad(99) == "Tom 1" and app.learn_pad is None
    app.forget_pads()
    assert app.pad(99) == ""


def test_claude_can_be_switched_off(app):
    x = {k: v for k, v in app.library.get("steady-time").items() if k != "n"} | {"about": "New words."}
    app.switch("claude_edit", False)
    with pytest.raises(Refused, match="switched off"):
        app.save_lesson(x, "Claude", "x")
    with pytest.raises(Refused):
        app.undo_lesson("steady-time", "Claude")
    app.save_lesson(x, "you")


def test_lesson_order(app):
    assert app.ordered("drums")[0]["id"] == "steady-time"
    app.set_order("drums", ["first-fill"], "Claude")
    assert [x["id"] for x in app.ordered("drums")][:2] == ["first-fill", "steady-time"]


def test_old_run_cannot_be_started(app):
    app.prepare(lesson="steady-time")
    first = app.run.id
    app.prepare(lesson="steady-time")
    with pytest.raises(Refused, match="Start again"):
        app.go(first, time.perf_counter())


def test_gear_is_only_taken_if_known():
    assert guess("TD-17") == "drums" and guess("GO:KEYS") == "keys" and guess("UM-ONE") == "off" and guess("StudioLive") == "off"


def test_clock_uses_the_quickest_delivery_and_follows_drift():
    c = Clock()
    assert c(1000, 5.010) == pytest.approx(5.010)
    assert c(2000, 6.002) == pytest.approx(6.002)
    assert c(3000, 7.030) == pytest.approx(7.002, abs=0.001)  # this one was delivered 28 ms late


def test_a_key_held_when_the_cable_comes_out_is_let_go(app):
    app.hear("keys", 60, 80, time.perf_counter())
    app.gear.names = ["TD-17"]
    app.gear.on_change()
    assert app.snapshot()["held"] == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows' own MIDI")
def test_windows_midi_looks_without_trouble(caplog):
    seen = []
    g = gear(lambda *a: None, {}, False)
    g._look(0)
    g.on_change = lambda: seen.append(1)
    g.start()
    time.sleep(0.3)
    g.stop()
    assert isinstance(g.view(), list) and "looking for MIDI" not in caplog.text


def test_nothing_heard_points_at_the_cable_not_the_speed(app):
    app.prepare(lesson="steady-time")
    app.go(app.run.id, time.perf_counter() - 20)
    app._finish(app.run)
    assert app.result["silent"] and app.result["next"] is None


def test_a_stray_tap_does_not_take_the_place_of_the_real_hit(app):
    app.prepare(lesson="steady-time", step=2, bpm=65)
    r, t0 = app.run, time.perf_counter() - 20
    app.go(r.id, t0)
    for i in range(24):
        app.hear("drums", 42, 8, t0 + i * 30 / 65 - 0.13)
        app.hear("drums", 42, 90, t0 + i * 30 / 65 + 0.01)
        app.hear("drums", 38, 20, t0 + i * 30 / 65 + 0.02)
        if r.end is not None:
            break
    app._finish(r)
    assert app.result["percent"] == 100 and app.result["passed"] and set(app.result["strays"]) == {"Hi-hat", "Snare"}
    assert app.recent()[-1]["strays"]


def test_after_a_step_comes_the_one_after_it(app):
    assert run(app, lesson="first-rock-beat", step=2)["next"]["options"]["step"] == 3
