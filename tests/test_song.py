"""Songs written as sections, and taught bit by bit."""

from __future__ import annotations

import copy
import json

import pytest

from practice.lessons import Bad, check
from practice.score import plan

from .conftest import wait
from .test_riff import play
from .test_screen import screen  # noqa: F401


def bar(label, notes, at, low):
    return [{"at": at, "notes": notes, "len": 4, "hand": "R", "label": label}, {"at": at, "notes": low, "len": 2, "hand": "L"},
            {"at": at + 2, "notes": low, "len": 2, "hand": "L"}]


VERSE = bar("G", "B3 D4 G4", 0, "G2") + bar("C", "C4 E4 G4", 4, "C3") + bar("G/B", "B3 D4 G4", 8, "B2") + bar("D", "A3 D4 F#4", 12, "D3")
CHORUS = bar("Em", "B3 E4 G4", 0, "E3") + bar("C", "C4 E4 G4", 4, "C3")
KEYS = {"id": "try", "title": "Try", "instrument": "keys", "kind": "song", "level": 3, "song": {
    "bpm": 120, "sections": [{"name": "Verse", "bars": 4, "keys": VERSE, "beat": {"Kick": "x---x---"}}, {"name": "Chorus", "bars": 2, "keys": CHORUS}],
    "order": ["Verse", "Chorus", "verse", "Chorus"]}}
DRUMS = {"id": "beats", "title": "Beats", "instrument": "drums", "kind": "song", "level": 2, "song": {
    "bpm": 100, "sections": [{"name": "Verse", "drums": {"Hi-hat": "xxxxxxxx", "Snare": "--x---x-", "Kick": "x---x---"}},
                             {"name": "Chorus", "drums": {"Ride": "xxxxxxxx" * 2, "Snare": "--x---x-" * 2, "Kick": "x---x-x-" * 2}}],
    "order": ["Verse", "Verse", "Chorus"]}}


def test_it_is_built_up_from_the_chords_to_the_whole_song():
    x = check(KEYS)
    assert [s["title"] for s in x["steps"]] == [
        "The chords in it", "Verse: right hand", "Verse: left hand", "Verse: both hands", "Chorus: right hand", "Chorus: left hand", "Chorus: both hands",
        "Verse into Chorus", "Chorus into Verse", "First half", "Second half", "The whole song, a bit slower", "The whole song"]
    by = {s["id"]: s for s in x["steps"]}
    assert by["chords"]["chords"] == ["G", "C", "D", "Em"]  # G/B is a G
    assert by["part-verse-r"]["wait"] and not by["part-verse"]["wait"]
    assert (by["part-verse"]["bpm"], by["part-verse"]["top_bpm"], by["whole"]["bpm"]) == (85, 120, 120)
    assert by["whole"]["parts"] == [[1, "Verse"], [5, "Chorus"], [7, "Verse"], [11, "Chorus"]]


def test_the_whole_song_is_every_note_of_every_section_in_order():
    whole = plan(check(KEYS)["steps"][-1])
    assert whole.total == 48 and len(whole.notes) == 2 * (4 * 5 + 2 * 5)
    second = [(n.at - 16, n.key) for n in whole.notes if 16 <= n.at < 24]
    assert second == sorted((e["at"], k) for e in CHORUS for k in [n.key for n in plan({"beats": 4, "bars": 2, "repeat": 1, "keys": [
        e | {"fingers": "", "label": ""}]}).notes])
    assert {b["at"] // 4 for b in whole.beat} == {0, 1, 2, 3, 6, 7, 8, 9}  # the chorus has no backing beat
    into = plan(next(s for s in check(KEYS)["steps"] if s["id"] == "join-verse-chorus") | {"repeat": 1})
    assert into.total == 16 and [n.key for n in into.notes if n.at == 0] == [n.key for n in whole.notes if n.at == 8]


def test_drums_and_a_song_with_one_hand_or_one_section():
    assert [s["title"] for s in check(DRUMS)["steps"]] == ["Verse", "Chorus", "Verse into Chorus", "The whole song, a bit slower", "The whole song"]
    x = copy.deepcopy(KEYS)
    x["song"] = {"bpm": 45, "sections": [{"name": "Riff", "bars": 2, "keys": [{"at": 0, "notes": "E4"}, {"at": 6, "notes": "G4", "len": 2}]}]}
    steps = check(x)["steps"]
    assert [s["title"] for s in steps] == ["Riff: find the notes", "Riff: in time", "The whole song"] and {s["bpm"] for s in steps} == {40, 45}


def test_it_reads_back_the_same_and_the_song_wins_over_old_steps():
    x = check(KEYS)
    assert check(json.loads(json.dumps(x))) == x
    x["song"]["order"] = ["Verse", "Chorus"]
    assert len(check(x)["steps"]) == 10


@pytest.mark.parametrize("change, why", [
    (lambda s: s.update(order=["Verse", "Bridge"]), "no section called 'Bridge'"),
    (lambda s: s.update(order=["Verse"]), "Chorus is never played"),
    (lambda s: s.pop("bpm"), "speed of the real song"),
    (lambda s: s.update(sections=[]), "1 to 8 sections"),
    (lambda s: s["sections"][1].update(name="verse"), "two sections are called"),
    (lambda s: s["sections"][0].update(bars=40), "split it"),
    (lambda s: (s["sections"][0].update(bars=32), s.update(order=["Verse", "Chorus"] * 7)), "too long for a song"),
    (lambda s: s["sections"][0]["keys"][0].update(notes="H4"), "section 1 (Verse), note 1"),
    (lambda s: s["sections"][0].update(chords=["G"]), "under keys"),
])
def test_what_is_wrong_is_said_plainly(change, why):
    x = copy.deepcopy(KEYS)
    change(x["song"])
    with pytest.raises(Bad) as e:
        check(x)
    assert why in str(e.value)
    x = copy.deepcopy(KEYS) | {"kind": "lesson"}
    with pytest.raises(Bad):
        check(x)


def test_every_step_can_be_played_and_a_section_has_to_be_held_once_through(app):
    for raw in (KEYS, DRUMS):
        x = app.library.save(raw, "Claude")
        for i, s in enumerate(x["steps"]):
            if s.get("wait") or "chords" in s:
                app.prepare(lesson=x["id"], step=i)
                assert app.run.wait
                continue
            app.prepare(lesson=x["id"], step=i, mode="time")
            assert app.run.rolls is bool(s.get("section"))
            if s.get("section"):
                assert app._long_enough(app.run) >= s["bars"] * 4 * 60 / app.run.bpm - 1
            assert play(app, lesson=x["id"], step=i, mode="time", hear=False)["percent"] == 100
    app.prepare(lesson="try", step=3, riff=True)
    assert app.run.options["riff"]
    n = len(app.library.get("try")["steps"])
    assert play(app, lesson="try", step=n - 1, mode="time", hear=False)["passed"] or app.is_passed(app.library.get("try"), app.library.get("try")["steps"][-1])


def test_claude_can_save_one_and_the_screen_says_which_section(screen, live):  # noqa: F811
    live.library.save(KEYS, "Claude", "You asked for it")
    screen.reload()
    screen.click("#nav button[data-id=keys]")
    screen.click("text=Try")
    screen.click("[aria-label='Play The whole song']")
    wait(lambda: live.run and live.run.state == "playing", 15)
    screen.wait_for_selector("text=Verse, bar 1 of 12", timeout=15000)
