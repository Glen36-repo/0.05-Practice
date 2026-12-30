"""MIDI in from the kit and the keyboard, using Windows' own MIDI (winmm). Nothing to install.

Only opens gear that is known, or picked in Set-up: on Windows one program at a time gets each MIDI port, so
taking everything would stop other programs using theirs.
"""

from __future__ import annotations

import ctypes
import logging
import re
import sys
import threading
import time
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)
LOOK_EVERY_S = 2.0
Hear = Callable[[str, int, int, float], None]  # role, note, strength (0 = let go), time.perf_counter() seconds


def control(status: int, a: int, b: int) -> tuple[str, int] | None:
    """A message a button could send, as a name that stays the same ("cc 20 ch 1"), and its value. None for anything else."""
    kind = {0x80: "note", 0x90: "note", 0xB0: "cc", 0xC0: "program"}.get(status & 0xF0)
    if kind is None:
        return None
    value = 127 if kind == "program" else 0 if status & 0xF0 == 0x80 else b
    return f"{kind} {a} ch {(status & 0x0F) + 1}", value


def guess(name: str) -> str:
    """drums, keys or off, from the name the gear gives itself."""
    if re.search(r"\bTD-?\d|V-?Drums|\bVAD", name, re.I):
        return "drums"
    if re.search(r"GO:?\s?KEYS|\bGO:?PIANO|\bFP-|\bJUNO|\bCASIO|piano|\bkeyboard", name, re.I):
        return "keys"
    return "off"


class Clock:
    """The driver stamps each note in its own milliseconds. This turns them into ours, following the two as they drift apart."""

    def __init__(self) -> None:
        self.offset: float | None = None
        self.at = 0.0

    def __call__(self, stamp_ms: int, now: float) -> float:
        seen = now - stamp_ms / 1000
        if self.offset is None or seen < self.offset or seen - self.offset > 0.25:
            self.offset = seen
        else:  # the quickest delivery is the true one; let go of it slowly, or drift could never be followed
            self.offset = min(seen, self.offset + (now - self.at) * 0.0002)
        self.at = now
        return min(now, stamp_ms / 1000 + self.offset)


class Gear:
    """What every kind of MIDI has: a list of gear, each with a role."""

    def __init__(self, hear: Hear, roles: dict[str, str]) -> None:
        self.hear, self.roles = hear, roles
        self.names: list[str] = []
        self.failed: dict[str, str] = {}
        self.on_change: Callable[[], None] = lambda: None
        self.on_control: Callable[[str, str, int], None] = lambda role, what, value: None

    def role(self, name: str) -> str:
        return self.roles.get(name) or guess(name)

    def view(self) -> list[dict[str, Any]]:
        return [{"name": n, "role": self.role(n), "problem": self.failed.get(n, "")} for n in self.names]

    def has(self, role: str) -> bool:
        return any(self.role(n) == role and n not in self.failed for n in self.names)

    def start(self) -> None: ...

    def stop(self) -> None: ...

    def again(self) -> None: ...


class Pretend(Gear):
    """A pretend TD-17 and keyboard, for trying the app without them."""

    def start(self) -> None:
        self.names = ["TD-17 (pretend)", "GO:KEYS (pretend)"]
        self.on_change()


class WinMidi(Gear):
    def __init__(self, hear: Hear, roles: dict[str, str]) -> None:
        super().__init__(hear, roles)
        self.mm: Any = getattr(ctypes, "WinDLL")("winmm")  # noqa: B009
        self.open: dict[str, tuple[Any, Any]] = {}
        self.wake, self.running = threading.Event(), True
        handle, word = ctypes.c_void_p, ctypes.c_size_t
        self.proc = getattr(ctypes, "WINFUNCTYPE")(None, handle, ctypes.c_uint, word, word, word)  # noqa: B009
        self.mm.midiInOpen.argtypes = [ctypes.POINTER(handle), ctypes.c_uint, self.proc, word, ctypes.c_uint]
        for f in ("midiInStart", "midiInStop", "midiInReset", "midiInClose"):
            getattr(self.mm, f).argtypes = [handle]

        class Caps(ctypes.Structure):
            _fields_ = [("mid", ctypes.c_ushort), ("pid", ctypes.c_ushort), ("version", ctypes.c_uint), ("name", ctypes.c_wchar * 32),
                        ("support", ctypes.c_uint)]

        self.caps = Caps
        self.mm.midiInGetDevCapsW.argtypes = [word, ctypes.POINTER(Caps), ctypes.c_uint]

    def start(self) -> None:
        threading.Thread(target=self._watch, name="midi", daemon=True).start()

    def stop(self) -> None:
        self.running = False
        self.wake.set()

    def again(self) -> None:
        self.failed.clear()
        self.wake.set()

    def _list(self) -> list[str]:
        out = []
        for i in range(self.mm.midiInGetNumDevs()):
            c = self.caps()
            ok = self.mm.midiInGetDevCapsW(i, ctypes.byref(c), ctypes.sizeof(c)) == 0
            out.append(c.name if ok else f"MIDI {i + 1}")
        return out

    def _watch(self) -> None:
        tries = 0
        while self.running:
            try:
                self._look(tries)
            except Exception:
                log.exception("looking for MIDI gear")
            tries += 1
            self.wake.wait(LOOK_EVERY_S)
            self.wake.clear()
        for name in list(self.open):
            self._close(name)

    def _look(self, tries: int) -> None:
        names = self._list()
        # port numbers move when something is plugged in, but an open one stays open
        changed = names != self.names
        for name in list(self.open):
            if name not in names or self.role(name) == "off":
                self._close(name)
                changed = True
        if changed or tries % 5 == 0:
            self.failed = {}
        for i, name in enumerate(names):
            if self.role(name) != "off" and name not in self.open and name not in self.failed:
                why = self._open(i, name)
                changed = True
                if why:
                    self.failed[name] = why
        self.names = names
        if changed:
            self.on_change()

    def _open(self, i: int, name: str) -> str:
        clock, hear = Clock(), self.hear

        def message(_h: Any, kind: int, _user: int, data: int, stamp: int) -> None:
            now = time.perf_counter()
            if kind != 0x3C3:  # MIM_DATA
                return
            status, note, vel = data & 0xF0, data >> 8 & 0x7F, data >> 16 & 0x7F
            if status in (0x80, 0x90):
                try:
                    hear(self.role(name), note, vel if status == 0x90 else 0, clock(stamp, now))
                except Exception:
                    log.exception("a note")
            said = control(data & 0xFF, note, vel)
            if said:
                try:
                    self.on_control(self.role(name), *said)
                except Exception:
                    log.exception("a button")

        proc, h = self.proc(message), ctypes.c_void_p()
        err = self.mm.midiInOpen(ctypes.byref(h), i, proc, 0, 0x30000)  # CALLBACK_FUNCTION
        if err:
            log.warning("%s didn't open (%s)", name, err)
            return "Another program is using it" if err in (4, 7) else f"Windows wouldn't open it ({err})"
        self.mm.midiInStart(h)
        self.open[name] = h, proc  # proc has to be kept, or Windows calls into nothing
        log.info("listening to %s as %s", name, self.role(name))
        return ""

    def _close(self, name: str) -> None:
        h, _ = self.open.pop(name)
        self.mm.midiInReset(h)
        self.mm.midiInClose(h)
        log.info("let go of %s", name)


def gear(hear: Hear, roles: dict[str, str], pretend: bool) -> Gear:
    if pretend:
        return Pretend(hear, roles)
    return WinMidi(hear, roles) if sys.platform == "win32" else Gear(hear, roles)
