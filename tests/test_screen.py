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
    assert live.result["percent"] == 100 and "100%" in screen.inner_text("#main")


def test_stop_and_chord_help(screen, live):
    screen.click("text=Start keyboard")
    screen.wait_for_selector("#stage canvas")
    wait(lambda: live.run and live.run.state == "playing")
    screen.click("text=Stop")
    wait(lambda: live.run is None)
    screen.click("#nav button[data-id=chords]")
    screen.wait_for_selector("text=Play C, E, G with fingers 1, 3, 5.")
    for k in (60, 64, 67):
        live.hear("keys", k, 80, time.perf_counter())
    screen.wait_for_selector("text=Yes. That's C major.")
