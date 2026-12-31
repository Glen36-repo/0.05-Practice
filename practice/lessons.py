"""Lessons and songs: what they look like, checking them, and keeping them.

Built-in lessons come with the app. Anything changed is saved in the data folder, which wins over the built-in one, with every
older copy kept beside it. An app update never touches the data folder.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

from . import song as songs
from .music import HIGH, LOW, PADS, note_number, split_chord

BUILT_IN = Path(__file__).parent / "builtin"
KINDS = ("lesson", "song", "warmup")
MARKS = "xXgG-"

FORMAT = """A lesson is JSON:
{"id": "first-rock-beat", "title": "First rock beat", "instrument": "drums" or "keys", "level": 1 to 6,
 "kind": "lesson", "song" or "warmup", "about": "one short sentence", "steps": [ ... ]}

Every step: {"title": "short", "tip": "one thing to think about", "bpm": 70 (30-240), "top_bpm": 90 (it speeds up to here),
 "beats": 4 (beats in a bar, 2-7), "repeat": 4 (times the pattern is played), "fun": true (optional: the play-for-fun one)}
plus ONE of:
- "drums": {"Hi-hat": "x-x-x-x-", "Snare": "--x---x-", "Kick": "x---xx--"}
  with "per_beat": 2 (slots in a beat: 1, 2, 3 or 4). x = hit, X = accent, g = ghost (soft), - = nothing. | and spaces are ignored.
  Every line is the same length and a whole number of bars. Pads: """ + ", ".join(PADS) + """.
- "keys": [{"at": 0, "notes": "C4 E4 G4", "fingers": "1 3 5", "hand": "R", "len": 4, "label": "C"}, ...] with "bars": 4.
  "at" and "len" are in beats from the start of the pattern. C4 is middle C, range C2 to C7. Fingers count from the thumb (1),
  one for each note. "label" is the chord name, if it is one. "wait": true waits for the right notes instead of keeping time.
- "chords": ["C", "Am", "F", "G"]: a chord-change drill, right hand, each chord held until it's right. "inversion": 0, 1 or 2.
Optional on drums and keys steps: "bass": [{"at": 0, "note": "E2", "len": 1}, ...] is played as backing, and "beat" is a backing drum
pattern written like "drums" (same "per_beat").

A REAL SONG is better written as "song" instead of "steps", with "kind": "song". You write each section once, and the app makes the steps:
the chords in it, each section one hand at a time and then both, each section into the next, halves, then the whole song.
 "song": {"bpm": 120 (the real song's speed), "beats": 4, "per_beat": 2,
          "sections": [{"name": "Verse", "bars": 8, "keys": [...], "bass": [...], "beat": {...}, "tip": "optional"}, ...],
          "order": ["Verse", "Chorus", "Verse", "Chorus"]}
 Drums songs have "drums" in each section instead of "keys". "at" starts from 0 in every section. 8 sections, 32 bars in each and 200
 bars in all, at most. Put the chord's name in "label" on the right-hand chords: the chord drill is made from them. Reading a song back
 gives both "song" and "steps"; change "song" and send that, as the steps are made again from it.
 Where the music comes from: ask the player for the sheet music they own (a PDF or photo), a chord chart, or a MIDI or MusicXML file, or
 use music that's out of copyright. The key, speed, chords and order of sections can be looked up. Don't copy a whole score or tab from
 a site that sells it or doesn't let programs read it. From chords alone, write your own simple part in the right style, and say in
 "about" that it's a simple version. Never guess a tune: if you aren't sure of the notes, leave it out and say so. Songs stay on this PC."""


class Bad(ValueError):
    """The lesson can't be saved. The text says why, for whoever is saving it."""


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def _num(where: str, d: dict, key: str, low: float, high: float, default: float | None = None) -> float:
    v = d.get(key, default)
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not low <= v <= high:
        raise Bad(f"{where}: {key} has to be a number from {low:g} to {high:g}")
    return v


def _text(where: str, d: dict, key: str, longest: int, need: bool = True) -> str:
    v = d.get(key, "")
    if not isinstance(v, str) or len(v) > longest or (need and not v.strip()):
        raise Bad(f"{where}: {key} has to be text, {longest} letters at most" + (" and not empty" if need else ""))
    return v.strip()


def _grid(where: str, grid: Any, per_beat: int, beats: int) -> tuple[dict[str, str], int]:
    if not isinstance(grid, dict) or not grid:
        raise Bad(f"{where}: write drums as {{\"Kick\": \"x---x---\"}}")
    out: dict[str, str] = {}
    for pad, line in grid.items():
        if pad not in PADS:
            raise Bad(f"{where}: there is no pad called {pad!r}. The pads are {', '.join(PADS)}")
        line = re.sub(r"[|\s]", "", line) if isinstance(line, str) else "?"
        if set(line) - set(MARKS):
            raise Bad(f"{where}: {pad} can only use x, X, g and -")
        out[pad] = line
    size, bar = {len(v) for v in out.values()}, per_beat * beats
    if len(size) != 1 or min(size) == 0 or min(size) % bar:
        raise Bad(f"{where}: every line has to be the same length, in whole bars of {bar} (now {sorted(size)})")
    if not any(set(v) - {"-"} for v in out.values()):
        raise Bad(f"{where}: there is nothing to hit")
    return out, min(size) // bar


def _step(where: str, s: Any, instrument: str) -> dict[str, Any]:
    if not isinstance(s, dict):
        raise Bad(f"{where}: isn't a step")
    out: dict[str, Any] = {"title": _text(where, s, "title", 60), "tip": _text(where, s, "tip", 240, need=False)}
    where = f"{where} ({out['title']})"
    out["id"] = slug(str(s.get("id") or out["title"])) or "step"
    out["bpm"] = _num(where, s, "bpm", 30, 240, 70)
    out["top_bpm"] = _num(where, s, "top_bpm", out["bpm"], 240, min(240, out["bpm"] + 20))
    beats = out["beats"] = int(_num(where, s, "beats", 2, 7, 4))
    out["repeat"] = int(_num(where, s, "repeat", 1, 64, 4))
    out["fun"] = bool(s.get("fun", False))
    has = [k for k in ("drums", "keys", "chords") if k in s]
    if len(has) != 1 or (has[0] == "drums") != (instrument == "drums"):
        raise Bad(f"{where}: needs {'drums' if instrument == 'drums' else 'keys or chords'}, and only one of them")
    per_beat = out["per_beat"] = int(_num(where, s, "per_beat", 1, 4, 2))
    if has[0] == "drums":
        out["drums"], out["bars"] = _grid(where, s["drums"], per_beat, beats)
    elif has[0] == "chords":
        names = s["chords"]
        if not isinstance(names, list) or not 2 <= len(names) <= 16:
            raise Bad(f"{where}: chords has to be a list of 2 to 16 chord names")
        for n in names:
            try:
                split_chord(str(n))
            except ValueError as err:
                raise Bad(f"{where}: {err}") from None
        if any(a == b for a, b in zip(names, names[1:] + names[:1], strict=True)):
            raise Bad(f"{where}: the same chord twice in a row isn't a change")
        out |= {"chords": [str(n) for n in names], "inversion": int(_num(where, s, "inversion", 0, 3, 0)), "bars": len(names), "wait": True}
    else:
        out["wait"] = bool(s.get("wait", False))
        bars = out["bars"] = int(_num(where, s, "bars", 1, 200))
        if not isinstance(s["keys"], list) or not s["keys"]:
            raise Bad(f"{where}: keys has to be a list, with something in it")
        events, seen = [], set()
        for i, e in enumerate(s["keys"], 1):
            w = f"{where}, note {i}"
            if not isinstance(e, dict):
                raise Bad(f"{w}: has to look like {{\"at\": 0, \"notes\": \"C4\"}}")
            at = _num(w, e, "at", 0, bars * beats - 0.01)
            length = _num(w, e, "len", 0.05, bars * beats, 1)
            if at + length > bars * beats + 0.001:
                raise Bad(f"{w}: runs past the end of bar {bars}")
            try:
                numbers = [note_number(n) for n in str(e.get("notes", "")).split()]
            except ValueError as err:
                raise Bad(f"{w}: {err}") from None
            if not numbers or any(not LOW <= n <= HIGH for n in numbers):
                raise Bad(f"{w}: needs notes from C2 to C7")
            fingers = [int(f) if f in tuple("12345") else 0 for f in str(e.get("fingers", "")).split()]
            if fingers and (len(fingers) != len(numbers) or 0 in fingers or len(set(fingers)) != len(fingers)):
                raise Bad(f"{w}: needs one finger (1 to 5) for each note, each used once")
            hand = e.get("hand", "R")
            if hand not in ("L", "R"):
                raise Bad(f"{w}: hand has to be L or R")
            for n in numbers:
                if (at, n) in seen:
                    raise Bad(f"{w}: the same key twice at beat {at:g}")
                seen.add((at, n))
            events.append({"at": at, "len": length, "notes": str(e["notes"]).strip(), "fingers": " ".join(map(str, fingers)), "hand": hand,
                           "label": _text(w, e, "label", 12, need=False)})
        out["keys"] = sorted(events, key=lambda e: e["at"])
    if out["bars"] * out["repeat"] > 200:
        raise Bad(f"{where}: {out['bars'] * out['repeat']} bars is too long. 200 at most")
    if s.get("bass"):
        out["bass"] = []
        if not isinstance(s["bass"], list):
            raise Bad(f"{where}: bass has to be a list")
        for i, b in enumerate(s["bass"], 1):
            w = f"{where}, bass note {i}"
            if not isinstance(b, dict):
                raise Bad(f"{w}: has to look like {{\"at\": 0, \"note\": \"E2\", \"len\": 1}}")
            try:
                note_number(str(b.get("note", "")))
            except ValueError as err:
                raise Bad(f"{w}: {err}") from None
            out["bass"].append({"at": _num(w, b, "at", 0, out["bars"] * beats - 0.01), "note": b["note"], "len": _num(w, b, "len", 0.05, 64, 1)})
    if s.get("beat"):
        out["beat"], n = _grid(f"{where}, beat", s["beat"], per_beat, beats)
        if out["bars"] % n:
            raise Bad(f"{where}: the backing beat is {n} bars, which doesn't fit into {out['bars']}")
    return out


def check(raw: Any) -> dict[str, Any]:
    """The lesson, tidied, or Bad with what's wrong."""
    if not isinstance(raw, dict):
        raise Bad("a lesson has to be a JSON object")
    title = _text("lesson", raw, "title", 60)
    ident = str(raw.get("id") or slug(title))
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,59}", ident):
        raise Bad("id can only be small letters, numbers and dashes")
    inst, kind = raw.get("instrument"), raw.get("kind", "lesson")
    if inst not in ("drums", "keys"):
        raise Bad("instrument has to be drums or keys")
    if kind not in KINDS:
        raise Bad(f"kind has to be one of {', '.join(KINDS)}")
    made: list[dict[str, Any]] = []
    extra: dict[str, Any] = {}
    steps = raw.get("steps")
    if raw.get("song") is not None:
        if kind != "song":
            raise Bad("a lesson with a song in it has to be kind song")
        extra["song"], made = songs.check(raw["song"], inst, _step, Bad)
    elif not isinstance(steps, list) or not 1 <= len(steps) <= 20:
        raise Bad("a lesson needs 1 to 20 steps")
    out = {"id": ident, "title": title, "instrument": inst, "level": int(_num("lesson", raw, "level", 1, 6)), "kind": kind,
           "about": _text("lesson", raw, "about", 240, need=False), "steps": made or [_step(f"step {i}", s, inst) for i, s in enumerate(steps or [], 1)]} | extra
    ids = [s["id"] for s in out["steps"]]
    if len(set(ids)) != len(ids):
        raise Bad("two steps have the same title")
    return out


def write(path: Path, data: Any) -> None:
    """All or nothing: a power cut leaves the old file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class Library:
    """Every lesson, built in and changed. A file is {lesson, by, at, why}, or {deleted: true, by, at, why}."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder / "lessons"
        self.lock = threading.RLock()
        self.problems: list[str] = []
        self.built: dict[str, dict[str, Any]] = {}
        for i, raw in enumerate(json.loads((BUILT_IN / "lessons.json").read_text("utf8"))):
            lesson = check(raw)
            self.built[lesson["id"]] = lesson | {"n": i}
        self.mine: dict[str, dict[str, Any]] = {}
        for f in sorted(self.folder.glob("*.json")):
            try:
                rec = json.loads(f.read_text("utf8"))
                if not rec.get("deleted"):
                    rec["lesson"] = check(rec["lesson"])
                self.mine[f.stem] = rec
            except (OSError, ValueError, KeyError, TypeError) as e:
                self.problems.append(f"{f.name} couldn't be read and was left alone: {e}")

    def get(self, ident: str) -> dict[str, Any]:
        with self.lock:
            rec = self.mine.get(ident)
            if rec and not rec.get("deleted"):
                return rec["lesson"]
            if ident in self.built and not rec:
                return self.built[ident]
        raise Bad(f"there is no lesson called {ident!r}")

    def every(self) -> list[dict[str, Any]]:
        with self.lock:
            out = []
            for ident in [*self.built, *[i for i in self.mine if i not in self.built]]:
                rec = self.mine.get(ident)
                if rec and rec.get("deleted"):
                    continue
                x = self.get(ident)
                out.append({k: x[k] for k in ("id", "title", "instrument", "level", "kind", "about")} | {
                    "steps": [s["title"] for s in x["steps"]], "by": rec["by"] if rec else "Built in", "at": rec["at"] if rec else None,
                    "why": rec["why"] if rec else "", "changes": rec.get("changes", []) if rec else [],
                    "status": "" if not rec else "Changed" if ident in self.built or self._old(ident) else "New", "can_undo": bool(rec)})
            return out

    def _old(self, ident: str) -> list[Path]:
        return sorted((self.folder / "old" / ident).glob("*.json"))

    def _keep(self, ident: str) -> None:
        if ident in self.mine:
            old = self._old(ident)
            n = int(old[-1].stem) + 1 if old else 1
            write(self.folder / "old" / ident / f"{n:05d}.json", self.mine[ident])

    def save(self, raw: Any, by: str, why: str = "") -> dict[str, Any]:
        lesson = check(raw)
        ident = lesson["id"]
        with self.lock:
            rec = self.mine.get(ident)
            before = None if rec and rec.get("deleted") else rec["lesson"] if rec else self.built.get(ident)
            if before and {k: v for k, v in before.items() if k != "n"} == lesson:
                raise Bad("nothing is different from the lesson that's there now")
            new = {"lesson": lesson, "by": by, "at": time.time(), "why": why.strip()[:400], "changes": differences(before, lesson)}
            self._keep(ident)
            write(self.folder / f"{ident}.json", new)
            self.mine[ident] = new
        return lesson

    def delete(self, ident: str, by: str, why: str = "") -> None:
        with self.lock:
            self.get(ident)
            new = {"deleted": True, "by": by, "at": time.time(), "why": why.strip()[:400]}
            self._keep(ident)
            write(self.folder / f"{ident}.json", new)
            self.mine[ident] = new

    def undo(self, ident: str) -> str:
        """Back one change. Says what happened."""
        with self.lock:
            if ident not in self.mine:
                raise Bad("there is nothing to undo on this one")
            old = self._old(ident)
            if old:
                rec = json.loads(old[-1].read_text("utf8"))
                write(self.folder / f"{ident}.json", rec)
                self.mine[ident] = rec
                old[-1].unlink()
                return "The copy before this one is back."
            (self.folder / f"{ident}.json").unlink(missing_ok=True)
            del self.mine[ident]
            return "The built-in lesson is back." if ident in self.built else "It was new, so it's gone."

    def deleted(self) -> list[dict[str, Any]]:
        with self.lock:
            return [{"id": i, "by": r["by"], "at": r["at"], "why": r["why"]} for i, r in self.mine.items() if r.get("deleted")]


def differences(a: dict[str, Any] | None, b: dict[str, Any]) -> list[str]:
    """What changed, in plain words."""
    if a is None:
        return [f"New, with {len(b['steps'])} step{'s' if len(b['steps']) != 1 else ''}"]
    out = []
    for key, name in (("title", "Title"), ("level", "Level"), ("about", "Description"), ("kind", "Kind")):
        if a[key] != b[key]:
            out.append(f"{name}: {b[key]}, was {a[key] or 'empty'}")
    was, now = {s["id"]: s for s in a["steps"]}, {s["id"]: s for s in b["steps"]}
    out += [f"Added a step: {s['title']}" for i, s in now.items() if i not in was]
    out += [f"Took out a step: {s['title']}" for i, s in was.items() if i not in now]
    for i in [i for i in now if i in was]:
        x, y = was[i], now[i]
        bits = [f"{y[k]:g} {n}, was {x[k]:g}" for k, n in (("bpm", "bpm"), ("top_bpm", "bpm at most"), ("repeat", "times through")) if x[k] != y[k]]
        if any(x.get(k) != y.get(k) for k in ("drums", "keys", "chords", "bars", "beats", "per_beat")):
            bits.append("different notes")
        if any(x.get(k) != y.get(k) for k in ("bass", "beat")):
            bits.append("different backing")
        if x["tip"] != y["tip"]:
            bits.append("new tip")
        if x.get("wait") != y.get("wait"):
            bits.append("waits for you" if y.get("wait") else "keeps time")
        if bits:
            out.append(f"{y['title']}: {', '.join(bits)}")
    if list(was) != list(now) and set(was) == set(now):
        out.append("Steps in a different order")
    return out or ["Small tidy-up"]
