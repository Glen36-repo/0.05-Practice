"""Note names, pads and chords. No state, no clock."""

from __future__ import annotations

import re

PADS = ["Crash 1", "Crash 2", "Ride", "Open hi-hat", "Hi-hat", "Tom 1", "Tom 2", "Snare", "Tom 3", "Kick", "Hi-hat pedal", "Aux"]
# Roland's own default map for the TD-17. The TD-25 and most others send the same main notes.
TD17 = {36: "Kick", 38: "Snare", 40: "Snare", 37: "Snare", 48: "Tom 1", 50: "Tom 1", 45: "Tom 2", 47: "Tom 2", 43: "Tom 3",
        58: "Tom 3", 46: "Open hi-hat", 26: "Open hi-hat", 42: "Hi-hat", 22: "Hi-hat", 44: "Hi-hat pedal", 49: "Crash 1",
        55: "Crash 1", 57: "Crash 2", 52: "Crash 2", 51: "Ride", 59: "Ride", 53: "Ride", 27: "Aux", 28: "Aux"}
SHARP = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = ["C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B"]
BASE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
LOW, HIGH = 36, 96  # a 61-key keyboard, C2 to C7

# quality -> (steps up from the root, what it is in words)
QUALITIES: dict[str, tuple[tuple[int, ...], str]] = {
    "": ((0, 4, 7), "major: root, up 4 keys, up 3 more"),
    "m": ((0, 3, 7), "minor: root, up 3 keys, up 4 more"),
    "7": ((0, 4, 7, 10), "seventh: the major chord, plus 3 more keys up"),
    "m7": ((0, 3, 7, 10), "minor seventh: the minor chord, plus 3 more keys up"),
    "maj7": ((0, 4, 7, 11), "major seventh: the major chord, plus 4 more keys up"),
    "sus4": ((0, 5, 7), "sus4: root, up 5 keys, up 2 more"),
    "sus2": ((0, 2, 7), "sus2: root, up 2 keys, up 5 more"),
    "dim": ((0, 3, 6), "diminished: root, up 3 keys, up 3 more"),
    "aug": ((0, 4, 8), "augmented: root, up 4 keys, up 4 more"),
    "5": ((0, 7), "power chord: root and fifth, neither major nor minor"),
}
LONG = {"": "major", "m": "minor", "7": "seventh", "m7": "minor seventh", "maj7": "major seventh", "sus4": "sus4", "sus2": "sus2",
        "dim": "diminished", "aug": "augmented", "5": "power chord"}
DEGREE = {0: "Root", 2: "2nd", 3: "Minor 3rd", 4: "3rd", 5: "4th", 6: "Flat 5th", 7: "5th", 8: "Sharp 5th", 10: "7th", 11: "Major 7th"}
# the order they are taught in
TAUGHT = ["C", "Am", "G", "F", "Dm", "Em", "D", "A", "E", "Bm", "Bb", "C7", "G7", "D7", "A7", "E7", "Am7", "Dm7", "Em7", "Cmaj7",
          "Fmaj7", "Dsus4", "Asus4", "Gsus4", "Csus2", "Dsus2"]


def note_number(name: str) -> int:
    m = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d)", name.strip())
    if not m:
        raise ValueError(f"{name!r} isn't a note. Write them like C4, F#3 or Bb2 (C4 is middle C)")
    return BASE[m[1].upper()] + {"#": 1, "b": -1, "": 0}[m[2]] + 12 * (int(m[3]) + 1)


def note_name(n: int, flat: bool = False) -> str:
    return (FLAT if flat else SHARP)[n % 12] + str(n // 12 - 1)


def split_chord(name: str) -> tuple[int, str]:
    m = re.fullmatch(r"([A-G])([#b]?)(.*)", name.strip())
    if not m or m[3] not in QUALITIES:
        raise ValueError(f"{name!r} isn't a chord this app knows. It knows: {', '.join('C' + q for q in QUALITIES)} on any root")
    return (BASE[m[1]] + {"#": 1, "b": -1, "": 0}[m[2]]) % 12, m[3]


def _flat(name: str) -> bool:
    root, q = split_chord(name)
    return "b" in name[:2] or (q in ("m", "m7", "dim") and root in (0, 2, 5, 7)) or (q not in ("m", "m7", "dim") and root == 5) or (
        q == "7" and root == 0)


def chord(name: str, inversion: int = 0, around: int = 60) -> dict:
    """A chord on the keys, right hand: notes, fingers and what each note is. The lowest note lands near `around`."""
    root, q = split_chord(name)
    steps, words = QUALITIES[q]
    inversion %= len(steps)
    order = [*steps[inversion:], *[s + 12 for s in steps[:inversion]]]
    low = around + (root + order[0] - around) % 12
    if low > around + 6:
        low -= 12
    base = low - order[0]
    notes = [base + s for s in order]
    if len(notes) == 2:
        fingers = [1, 5]
    elif len(notes) == 4:
        fingers = [1, 2, 3, 5]
    else:
        fingers = [1, 2, 5] if inversion == 1 else [1, 3, 5]
    flat = _flat(name)
    names = [(FLAT if flat else SHARP)[n % 12] for n in notes]
    root_name = re.match(r"[A-G][#b]?", name)
    assert root_name
    return {"name": name, "long": f"{root_name[0]} {LONG[q]}", "built": words, "inversion": inversion, "inversions": len(steps), "notes": notes,
            "names": names, "fingers": fingers, "what": [DEGREE[s % 12] for s in order], "bass": root + 36 if root else 48}


def name_chord(held: list[int]) -> str | None:
    """What chord these held notes make, or None. The lowest note breaks a tie."""
    if len(held) < 2:
        return None
    classes, low = {n % 12 for n in held}, min(held) % 12
    for root in [low, *sorted(classes - {low})]:
        shape = tuple(sorted((c - root) % 12 for c in classes))
        for q, (steps, _) in QUALITIES.items():
            if shape == steps:
                name = (FLAT if root in (10, 3, 8) else SHARP)[root] + q
                return name if root == low or q == "5" else f"{name}/{(FLAT if low in (10, 3, 8) else SHARP)[low]}"
    return None
