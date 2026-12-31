"""A song, taught bit by bit. It's written once, as sections and the order they come in, and the steps are made from that:
the chords, each section a hand at a time, one section into the next, then halves, then the whole thing."""

from __future__ import annotations

import math
from collections.abc import Callable
from typing import Any

from .music import split_chord

SECTIONS, ORDER, LONGEST, ALL = 8, 24, 32, 200  # sections, places in the order, bars in a section, bars in a song
SLOW, NEARLY = 0.7, 0.85  # of the song's own speed: to learn a section, to put it together
JOIN = 2  # bars either side of a change


def slower(bpm: float, by: float) -> float:
    return min(bpm, max(40, round(bpm * by / 5) * 5))


def cut(section: dict[str, Any], beats: int, per_beat: int, a: int, b: int) -> dict[str, Any]:
    """Bars a to b (from 0, b not included) of a section."""
    lo, hi = a * beats, b * beats
    out: dict[str, Any] = {"bars": b - a}
    for k in ("keys", "bass"):
        if k in section:
            out[k] = [e | {"at": e["at"] - lo, "len": min(e["len"], hi - e["at"])} for e in section[k] if lo <= e["at"] < hi]
    for k in ("drums", "beat"):
        if k in section:
            size = per_beat * beats
            out[k] = {p: (line * math.ceil(b * size / len(line)))[a * size:b * size] for p, line in section[k].items()}
    return out


def join(parts: list[dict[str, Any]], beats: int, per_beat: int) -> dict[str, Any]:
    """One after another."""
    out: dict[str, Any] = {"bars": sum(p["bars"] for p in parts)}
    for k in ("keys", "bass"):
        rows, at = [], 0
        for p in parts:
            rows += [e | {"at": e["at"] + at} for e in p.get(k, [])]
            at += p["bars"] * beats
        if rows:
            out[k] = rows
    for k in ("drums", "beat"):
        pads = list(dict.fromkeys(x for p in parts for x in p.get(k, {})))
        if pads:
            out[k] = {x: "".join(p.get(k, {}).get(x, "-" * (p["bars"] * beats * per_beat)) for p in parts) for x in pads}
    return out


def names(section: dict[str, Any]) -> list[str]:
    """The chords in a section, in order, as the chord drill knows them. G/B is a G with a different bass note."""
    out = []
    for e in section.get("keys", []):
        name = e["label"].split("/")[0].strip()
        try:
            split_chord(name)
        except ValueError:
            continue
        out.append(name)
    return out


def steps(song: dict[str, Any], instrument: str) -> list[dict[str, Any]]:
    """What to learn, in order. Written the way `lessons.check` reads a step."""
    beats, per, bpm = song["beats"], song["per_beat"], song["bpm"]
    by = {s["name"]: s for s in song["sections"]}
    order: list[str] = song["order"]
    same = {"beats": beats, "per_beat": per, "top_bpm": bpm}
    out: list[dict[str, Any]] = []

    def put(ident: str, title: str, tip: str, music: dict[str, Any], speed: float, **more: Any) -> None:
        full = music["bars"] >= 8 or more.get("whole")
        out.append(same | music | {"id": ident, "title": title, "tip": tip, "bpm": slower(bpm, speed),
                                   "repeat": 1 if full else math.ceil(8 / music["bars"])} | more)

    def through(which: list[str]) -> dict[str, Any]:
        return join([cut(by[n], beats, per, 0, by[n]["bars"]) for n in which], beats, per)

    def marks(which: list[str]) -> list[list[Any]]:
        at, rows = 1, []
        for n in which:
            rows.append([at, n])
            at += by[n]["bars"]
        return rows

    chords = list(dict.fromkeys(c for n in dict.fromkeys(order) for c in names(by[n])))[:16]
    if instrument == "keys" and len(chords) > 1:
        out.append(same | {"id": "chords", "title": "The chords in it", "tip": f"{len(chords)} chords. Learn the changes first and the song is half done.",
                           "bpm": slower(bpm, SLOW), "repeat": 2, "chords": chords})
    known: list[str] = []
    changes = list(dict.fromkeys(p for p in zip(order, order[1:], strict=False) if p[0] != p[1]))
    done: set[tuple[str, str]] = set()
    for n in dict.fromkeys(order):
        s, ident = by[n], "part-" + n
        music = cut(s, beats, per, 0, s["bars"])
        tip = s.get("tip", "")
        hands = {e["hand"] for e in s.get("keys", [])}
        if instrument == "drums":
            put(ident, n, tip or "Slow, until it feels easy.", music, SLOW, section=True)
        else:
            one = {h: music | {"keys": [e for e in music["keys"] if e["hand"] == h]} for h in sorted(hands, reverse=True)}
            if len(hands) == 2:
                put(f"{ident}-r", f"{n}: right hand", tip or "It waits for you. Find the notes, no rush.", one["R"], SLOW, wait=True, repeat=1)
                put(f"{ident}-l", f"{n}: left hand", "Just the left. It waits for you.", one["L"], SLOW, wait=True, repeat=1)
                put(ident, f"{n}: both hands", tip or "In time now, but slow.", music, SLOW, section=True)
            else:
                put(f"{ident}-r", f"{n}: find the notes", tip or "It waits for you. No rush.", music, SLOW, wait=True, repeat=1)
                put(ident, f"{n}: in time", tip or "Slow, until it feels easy.", music, SLOW, section=True)
        known.append(n)
        for a, b in changes:
            if (a, b) not in done and a in known and b in known:
                done.add((a, b))
                end, start = min(JOIN, by[a]["bars"]), min(JOIN, by[b]["bars"])
                both = join([cut(by[a], beats, per, by[a]["bars"] - end, by[a]["bars"]), cut(by[b], beats, per, 0, start)], beats, per)
                if both.get("keys") or both.get("drums"):
                    put(f"join-{a}-{b}", f"{a} into {b}", "The end of one and the start of the next. This is where songs fall over.", both, SLOW, section=True,
                        parts=[[1, a], [end + 1, b]])
    if len(order) > 3:
        half = math.ceil(len(order) / 2)
        for ident, title, which in (("first-half", "First half", order[:half]), ("second-half", "Second half", order[half:])):
            put(ident, title, ", ".join(which) + ".", through(which), NEARLY, whole=True, parts=marks(which))
    if len(order) > 1:
        put("whole-slow", "The whole song, a bit slower", "Keep going if you slip. The song doesn't stop.", through(order), NEARLY, whole=True, parts=marks(order))
        put("whole", "The whole song", "Full speed, start to finish.", through(order), 1, whole=True, parts=marks(order))
    else:
        put("whole", "The whole song", "Full speed, start to finish.", through(order), 1, whole=True)
    return out


def check(raw: Any, instrument: str, step: Callable[[str, Any, str], dict[str, Any]], bad: type[ValueError]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """The song, tidied, and the steps made from it. `step` is the check every step gets."""
    if not isinstance(raw, dict):
        raise bad("song has to be an object with sections and an order")
    rows = raw.get("sections")
    if not isinstance(rows, list) or not 1 <= len(rows) <= SECTIONS:
        raise bad(f"a song needs 1 to {SECTIONS} sections")
    shared = {k: raw[k] for k in ("bpm", "beats", "per_beat") if k in raw}
    if "bpm" not in shared:
        raise bad("song: bpm is the speed of the real song, and has to be there")
    song: dict[str, Any] = {"sections": []}
    for i, s in enumerate(rows, 1):
        if not isinstance(s, dict) or not isinstance(s.get("name"), str) or not 0 < len(s["name"].strip()) <= 20:
            raise bad(f"section {i} needs a name, 20 letters at most")
        name = s["name"].strip()
        if name.lower() in [x["name"].lower() for x in song["sections"]]:
            raise bad(f"two sections are called {name}. Write it once and put it in the order twice")
        if "chords" in s:
            raise bad(f"{name}: write the notes under keys, with the chord's name as the label. The chord drill is made from those")
        mine = {k: v for k, v in s.items() if k in ("keys", "drums", "bass", "beat", "bars", "tip")}
        good = step(f"section {i}", mine | shared | {"title": name, "repeat": 1}, instrument)
        if good["bars"] > LONGEST:
            raise bad(f"{name}: {good['bars']} bars is too long for one section. {LONGEST} at most, so split it")
        song |= {k: good[k] for k in ("bpm", "beats", "per_beat")}
        song["sections"].append({"name": name} | {k: good[k] for k in ("bars", "keys", "drums", "bass", "beat", "tip") if good.get(k)})
    by = {x["name"].lower(): x for x in song["sections"]}
    order = raw.get("order") or [x["name"] for x in song["sections"]]
    if not isinstance(order, list) or not 1 <= len(order) <= ORDER:
        raise bad(f"order has to be a list of 1 to {ORDER} section names")
    for n in order:
        if str(n).strip().lower() not in by:
            raise bad(f"order: there is no section called {n!r}. There is {', '.join(x['name'] for x in song['sections'])}")
    song["order"] = [by[str(n).strip().lower()]["name"] for n in order]
    missing = [x["name"] for x in song["sections"] if x["name"] not in song["order"]]
    if missing:
        raise bad(f"order: {', '.join(missing)} is never played")
    total = sum(by[n.lower()]["bars"] for n in song["order"])
    if total > ALL:
        raise bad(f"{total} bars is too long for a song. {ALL} at most, so leave out a repeat")
    made = []
    for i, s in enumerate(steps(song, instrument), 1):
        made.append(step(f"step {i}", s, instrument) | {k: s[k] for k in ("section", "whole", "parts") if k in s})
    return song, made
