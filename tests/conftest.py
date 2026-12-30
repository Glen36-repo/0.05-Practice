from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

from practice.core import Practice


def wait(ok: Callable[[], object], timeout: float = 8.0, what: str = "") -> None:
    end = time.monotonic() + timeout
    while not ok():
        assert time.monotonic() < end, f"timed out: {what}"
        time.sleep(0.02)


@pytest.fixture
def app(tmp_path: Path) -> Practice:
    """Joined up, with the pretend gear, but with no clock running: tests say when each hit was."""
    a = Practice(tmp_path, pretend=True)
    a.gear.start()
    a.settings.data["mix"] = False  # or what's next would be a roll of the dice. test_mix.py turns it on
    return a


@pytest.fixture
def live(app: Practice) -> Iterator[Practice]:
    app.start()
    yield app
    app.stop_app()
