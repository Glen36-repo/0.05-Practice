"""The real screen in a real browser, played by a pretend drummer and keyboard player."""

from __future__ import annotations

import os
import threading
import time

import pytest

from practice.web.server import serve

from .conftest import wait
from .test_core import NOTE

play = pytest.importorskip("playwright.sync_api")


@pytest.fixture
def screen(live):
    srv = serve(live, 0)
    errors: list[str] = []
    with play.sync_playwright() as p:
        b = p.chromium.launch(executable_path=os.environ.get("CHROME") or None, args=["--autoplay-policy=no-user-gesture-required"])
        pg = b.new_page(viewport={"width": 1440, "height": 900})
        pg.on("pageerror", lambda e: errors.append(str(e)))
        pg.goto(f"http://127.0.0.1:{srv.server_port}/", wait_until="domcontentloaded")
        pg.wait_for_selector(".today")
        yield pg
        b.close()
    srv.shutdown()
    assert not errors


def drummer(app):
    def go():
        wait(lambda: app.run and app.run.state == "playing")
        r = app.run
        for n in r.plan.notes:
            if app.run is not r:
                return
            t = r.t0 + n.at * 60 / r.bpm
            time.sleep(max(0, t - time.perf_counter()))
            app.hear("drums", NOTE[n.key], 90, t)

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t


def test_every_page_opens(screen):
    for ident, text in (("drums", "Steady time"), ("keys", "Finding notes"), ("chords", "C major"), ("progress", "Minutes a day"),
                        ("lessons", "Claude can edit"), ("setup", "Line up the click"), ("today", "What do you want to play?")):
        screen.click(f"#nav button[data-id={ident}]")
        screen.wait_for_selector(f"text={text}")


def test_play_a_drum_step(screen, live):
    live.settings.data["lined_up"] = True
    screen.click("#nav button[data-id=drums]")
    drummer(live)
    screen.click("[aria-label='Play Snare on every beat']")
    screen.wait_for_selector("text=Next:", timeout=40000)
    assert live.result["passed"] and "100%" in screen.inner_text("#main")
    screen.wait_for_selector("text=Kick on every beat >> nth=0")
    wait(lambda: live.run and live.run.title == "Kick on every beat", 12)  # by itself
    screen.click("footer button.stop")
    wait(lambda: live.run is None)


def test_passing_is_set_in_set_up(screen, live):
    screen.click("#nav button[data-id=setup]")
    screen.select_option("select:near(:text('For how long'))", "30")
    wait(lambda: live.settings.data["pass_seconds"] == 30)
    screen.select_option("select:near(:text('On time, percent'))", "70")
    wait(lambda: live.settings.data["pass_percent"] == 70)
    assert live.settings.data["pass_seconds"] == 30


def test_stop_and_chord_help(screen, live):
    screen.click("text=Start keyboard")
    screen.wait_for_selector("#stage canvas")
    wait(lambda: live.run and live.run.state == "playing")
    screen.click("footer button.stop")
    wait(lambda: live.run is None)
    screen.click("#nav button[data-id=chords]")
    screen.wait_for_selector("text=Play C, E, G with fingers 1, 3, 5.")
    for k in (60, 64, 67):
        live.hear("keys", k, 80, time.perf_counter())
    screen.wait_for_selector("text=Yes. That's C major.")


SPY = """() => {
  window.clicks = []; const make = AudioContext.prototype.createOscillator;
  AudioContext.prototype.createOscillator = function () {
    const o = make.call(this), start = o.start.bind(o);
    o.start = (t) => { window.clicks.push(t); start(t); };
    return o;
  };
}"""


def test_stop_and_go_on_the_screen(screen, live):
    screen.evaluate(SPY)
    screen.click("#nav button[data-id=drums]")
    screen.click("[aria-label='Play Snare on every beat']")
    screen.wait_for_selector("#stage canvas")
    screen.click("text=Stop and go")
    wait(lambda: live.run and live.run.kind == "follow" and live.run.state == "playing", 15)
    r = live.run
    screen.wait_for_selector("text=Play Snare to carry on.", timeout=15000)  # nobody played 1
    before = r.t0
    screen.wait_for_timeout(700)
    first = screen.evaluate("window.clicks")
    screen.wait_for_timeout(400)
    assert screen.evaluate("window.clicks") == first, "nothing new is lined up while it waits"
    live.hear("drums", 38, 90, time.perf_counter())
    moved = r.t0 - before
    screen.wait_for_selector("text=Listen to the click")
    wait(lambda: len(screen.evaluate("window.clicks")) > len(first))
    assert moved > 1
    # the click for 2 is one beat after that hit: where it was first put, plus how far beat 0 moved
    spb = 60 / r.bpm
    grid = first[-1]
    late = [(t - grid - moved) / spb for t in screen.evaluate("window.clicks")[len(first):]]
    assert all(abs(x - round(x)) < 0.01 for x in late), late
    drummer_rest(live, r)
    screen.wait_for_selector("text=Where it stopped", timeout=40000)
    assert live.result["stops"] == 1 and live.settings.data["stop_go_drums"]
    screen.click("#nav button[data-id=drums]")


def drummer_rest(app, r):
    def go():
        for n in r.plan.notes[1:]:
            if app.run is not r:
                return
            t = r.t0 + n.at * 60 / r.bpm
            time.sleep(max(0, t - time.perf_counter()))
            app.hear("drums", NOTE[n.key], 90, t)

    threading.Thread(target=go, daemon=True).start()


def test_no_kit_is_said_plainly(screen, live):
    live.pretend = False
    live.gear.names = ["Some other box"]
    live.bump()
    screen.click("#nav button[data-id=drums]")
    screen.click("[aria-label='Play Snare on every beat']")
    screen.wait_for_selector("text=No kit found. Plug it in")
    wait(lambda: live.run and live.run.state == "playing", 15)
    live.run.t0 -= 60
    screen.wait_for_selector("text=This PC can’t find your kit")
