"""Play it again, Next and Stop from a MIDI controller."""

from __future__ import annotations

import pytest

from practice.core import Practice, Refused
from practice.midi import control

from .conftest import wait
from .test_screen import screen  # noqa: F401  (the browser)


def test_what_a_button_can_send():
    assert control(0xC2, 7, 0) == ("program 7 ch 3", 127)
    assert control(0xB0, 20, 127) == ("cc 20 ch 1", 127) and control(0xB0, 20, 0) == ("cc 20 ch 1", 0)
    assert control(0x99, 49, 80) == ("note 49 ch 10", 80) and control(0x89, 49, 64) == ("note 49 ch 10", 0)
    assert control(0xF8, 0, 0) is None and control(0xE0, 1, 2) is None


@pytest.mark.parametrize("what", ["program 7 ch 1", "cc 20 ch 1", "note 60 ch 1"])
def test_learn_press_forget(app, tmp_path, what):
    app.set_learn_button("next")
    app.control("buttons", what, 0)
    assert app.learn_button == "next"
    app.control("buttons", what, 127)
    assert app.learn_button is None and app.press["n"] == 0  # learning it isn't pressing it
    assert Practice(tmp_path, pretend=True).settings.data["buttons"] == {"next": what}
    app.value.clear()
    app.control("buttons", what, 127)
    app.control("buttons", what, 0)
    assert app.press == {"n": 1, "do": "next"}
    app.set_learn_button("again")
    app.value.clear()
    app.control("buttons", what, 127)
    assert app.settings.data["buttons"] == {"again": what}  # one button, one job
    app.forget_button("again")
    app.value.clear()
    app.control("buttons", what, 127)
    assert app.press["n"] == 1
    with pytest.raises(Refused):
        app.set_learn_button("louder")


def test_a_button_that_never_lets_go_still_works_each_time(app):
    app.settings.data["buttons"] = {"again": "cc 5 ch 1"}
    app.control("buttons", "cc 5 ch 1", 127)
    app.control("buttons", "cc 5 ch 1", 127)  # the same press, sent twice
    assert app.press["n"] == 1
    app.value["cc 5 ch 1"] = (127, app.value["cc 5 ch 1"][1] - 1)
    app.control("buttons", "cc 5 ch 1", 127)
    assert app.press["n"] == 2


def test_a_pad_only_counts_between_goes_and_the_hi_hat_pedal_never(app):
    app.set_learn_button("next")
    app.control("drums", "cc 4 ch 10", 90)
    assert app.learn_button == "next"
    app.control("drums", "note 49 ch 10", 90)
    app.value.clear()
    app.prepare(lesson="steady-time")
    app.control("drums", "note 49 ch 10", 90)
    assert app.press["n"] == 0
    app.stop()
    app.value.clear()
    app.control("drums", "note 49 ch 10", 90)
    assert app.press["n"] == 1


def test_the_screen_does_it(screen, live):  # noqa: F811
    screen.click("#nav button[data-id=setup]")
    for name, what in (("Play it again", "program 1 ch 1"), ("Next", "program 2 ch 1"), ("Stop", "program 3 ch 1")):
        screen.click(f"[aria-label='Learn {name}']")
        wait(lambda: live.learn_button)
        live.control("buttons", what, 127)
        screen.wait_for_selector(f"text=Program change {what.split()[1]}, channel 1")

    def press(n):
        live.value.clear()
        live.control("buttons", f"program {n} ch 1", 127)

    press(2)  # from anywhere: today's step
    wait(lambda: live.run and live.run.state == "playing", 12)
    assert live.run.title == "Snare on every beat"
    first = live.run.id
    press(1)
    wait(lambda: live.run and live.run.id != first and live.run.state == "playing", 12)
    assert live.run.title == "Snare on every beat"
    press(2)
    wait(lambda: live.run and live.run.title == "Kick on every beat" and live.run.state == "playing", 12)
    press(3)
    wait(lambda: live.run is None)
    screen.wait_for_selector("text=Today", state="attached")
