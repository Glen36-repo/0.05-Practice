"""Settings, progress and practice history, in %LOCALAPPDATA%\\0.05 PRACTICE."""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from .lessons import write

log = logging.getLogger(__name__)


def data_dir() -> Path:
    if sys.platform == "win32":
        return Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "0.05 PRACTICE"
    return Path.home() / ".local" / "share" / "0.05-practice"


class Store:
    """One small JSON file. A damaged one is put aside, never written over."""

    def __init__(self, path: Path, start: dict[str, Any]) -> None:
        self.path, self.data = path, start
        if path.is_file():
            try:
                got = json.loads(path.read_text("utf8"))
                if not isinstance(got, dict):
                    raise ValueError("not a settings file")
                self.data = start | got
            except (OSError, ValueError) as e:
                bad = path.with_name(f"{path.stem}-damaged-{datetime.now():%Y%m%d-%H%M%S}.json")
                log.error("%s couldn't be read (%s), kept as %s", path.name, e, bad.name)
                os.replace(path, bad)

    def save(self) -> None:
        write(self.path, self.data)


class History:
    """One line for every run, added to and never changed."""

    def __init__(self, path: Path) -> None:
        self.path, self.runs, self.lock = path, [], threading.Lock()  # type: Path, list[dict[str, Any]], threading.Lock
        if path.is_file():
            for line in path.read_text("utf8", errors="replace").splitlines():
                try:
                    run = json.loads(line)
                    if isinstance(run, dict) and {"at", "instrument", "seconds"} <= run.keys():
                        self.runs.append(run)
                except ValueError:
                    log.warning("a line of the history couldn't be read")

    def add(self, run: dict[str, Any]) -> None:
        with self.lock:
            self.runs.append(run)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "a", encoding="utf8") as f:
                f.write(json.dumps(run, ensure_ascii=False) + "\n")

    def days(self, today: date, n: int = 14) -> list[dict[str, Any]]:
        with self.lock:
            runs = list(self.runs)
        sums: dict[date, dict[str, float]] = {}
        for r in runs:
            d = sums.setdefault(datetime.fromtimestamp(r["at"]).date(), {"drums": 0.0, "keys": 0.0})
            d[r["instrument"]] = d.get(r["instrument"], 0.0) + r["seconds"]
        out = []
        for i in range(n - 1, -1, -1):
            day = today - timedelta(days=i)
            s = sums.get(day, {"drums": 0.0, "keys": 0.0})
            out.append({"day": day.isoformat(), "drums": round(s["drums"] / 60, 1), "keys": round(s["keys"] / 60, 1)})
        return out

    def streak(self, today: date) -> int:
        with self.lock:
            played = {datetime.fromtimestamp(r["at"]).date() for r in self.runs}
        day, n = today if today in played else today - timedelta(days=1), 0
        while day in played:
            n, day = n + 1, day - timedelta(days=1)
        return n

    def trend(self, instrument: str) -> dict[str, Any] | None:
        """How far from the click: the first runs against the latest ones."""
        with self.lock:
            e = [r["error"] for r in self.runs if r["instrument"] == instrument and r.get("error") is not None]
        if len(e) < 6:
            return None
        n = min(5, len(e) // 2)
        return {"then": round(median(e[:n])), "now": round(median(e[-n:]))}
