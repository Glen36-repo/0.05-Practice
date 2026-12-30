from __future__ import annotations

import pytest

from practice import music


def test_notes():
    assert music.note_number("C4") == 60 and music.note_number("Bb2") == 46 and music.note_name(61, flat=True) == "Db4"
    with pytest.raises(ValueError, match="isn't a note"):
        music.note_number("H4")


@pytest.mark.parametrize(("name", "inversion", "names"), [
    ("C", 0, ["C", "E", "G"]), ("C", 1, ["E", "G", "C"]), ("F", 2, ["C", "F", "A"]), ("Am", 0, ["A", "C", "E"]),
    ("Bb", 0, ["Bb", "D", "F"]), ("D7", 0, ["D", "F#", "A", "C"]), ("Gm", 0, ["G", "Bb", "D"]), ("Asus4", 0, ["A", "D", "E"])])
def test_chords_are_spelt_right_and_near_middle_c(name, inversion, names):
    c = music.chord(name, inversion)
    assert c["names"] == names and len(c["fingers"]) == len(names)
    assert c["notes"] == sorted(c["notes"]) and all(50 < n < 80 for n in c["notes"])


def test_every_taught_chord_is_named_when_held():
    for name in music.TAUGHT:
        assert music.name_chord(music.chord(name)["notes"]) == name
    assert music.name_chord([64, 67, 72]) == "C/E" and music.name_chord([60, 61, 62]) is None and music.name_chord([60]) is None


def test_unknown_chord_says_what_is_known():
    with pytest.raises(ValueError, match="Csus4"):
        music.split_chord("C13")
