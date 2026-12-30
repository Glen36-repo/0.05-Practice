"""Claude's way in: reads the practice, and writes lessons and songs. Asks the running app, so there is one copy of everything
and one set of checks. The app keeps every older copy, and the player can switch changes off on the Lessons screen."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from .cli import DEFAULT_PORT


def _ask(req: urllib.request.Request | str) -> Any:
    from mcp.server.mcpserver.exceptions import ToolError  # the only kind whose words Claude gets to see

    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        try:
            why = json.load(e)["error"]
        except (ValueError, KeyError):
            why = f"the app answered {e.code}"
        raise ToolError(why) from None
    except OSError as e:
        raise ToolError("0.05 PRACTICE isn't running on this PC. Start it first.") from e


def build(port: int = DEFAULT_PORT) -> Any:
    from mcp.server.mcpserver import MCPServer

    base = f"http://127.0.0.1:{port}/api/"

    def get(path: str, **q: Any) -> Any:
        return _ask(base + path + ("?" + urllib.parse.urlencode(q) if q else ""))

    def do(name: str, **body: Any) -> Any:
        return _ask(urllib.request.Request(base + "do/" + name, json.dumps(body | {"by": "Claude"}).encode(), {"X-Practice": "1"}))

    mcp = MCPServer("0.05-practice", instructions=(
        "A drum and keyboard practice app for someone who plays bass and is new to drums (Roland TD-17) and keyboard. "
        "Read the practice history before changing a lesson, and aim changes at what is going wrong. Read lesson_format before writing one. "
        "Always give a short `why`: the player sees it. Every save is checked, the older copy is kept, and undo_lesson brings it back. "
        "Titles, descriptions and tips are what the player reads on screen: plain, short Australian English."))

    @mcp.tool()
    def get_status() -> dict[str, Any]:
        """What's plugged in, whether something is being played, the last result, and whether Claude may change lessons."""
        s = get("state")
        return {k: s[k] for k in ("gear", "run", "result", "settings", "update", "problems")}

    @mcp.tool()
    def get_practice(days: float = 14, limit: int = 100) -> dict[str, Any]:
        """Every run in the last `days`, oldest first: lesson, step, bpm, percent on time, average ms off the click, what kept going
        wrong, chord-change times. Kind `follow` is stop and go: `stops` is how often
        the music had to wait, and percent is notes without a stop. `at` is seconds since 1970. Also today's plan."""
        return {"today": get("home"), "runs": get("history", days=days, limit=limit)}

    @mcp.tool()
    def get_progress() -> dict[str, Any]:
        """Lessons done and to come, minutes a day, timing then and now, each chord's state and how long each chord change takes."""
        return get("progress")

    @mcp.tool()
    def list_lessons() -> dict[str, Any]:
        """Every lesson, song and warm-up in the order they're taught, who changed each last and why. Also deleted ones."""
        return get("lessons")

    @mcp.tool()
    def read_lesson(id: str) -> dict[str, Any]:
        """One lesson in full, with which steps are passed and the speed each is up to."""
        return get("lesson", id=id)

    @mcp.tool()
    def lesson_format() -> str:
        """How to write a lesson or a song. Read this first."""
        return get("format")["format"]

    @mcp.tool()
    def save_lesson(lesson: dict[str, Any], why: str) -> dict[str, Any]:
        """Add a lesson or song, or replace the one with the same id. The whole lesson, not just the changes. A step keeps its passed
        mark and speed as long as its id stays the same."""
        do("save_lesson", lesson=lesson, why=why)
        return next(r for r in get("lessons")["lessons"] if lesson.get("id") == r["id"] or not lesson.get("id") and r["title"] == str(lesson["title"]).strip())

    @mcp.tool()
    def undo_lesson(id: str) -> str:
        """Take back the last change to a lesson, whoever made it."""
        return do("undo_lesson", id=id)["said"]

    @mcp.tool()
    def delete_lesson(id: str, why: str) -> str:
        """Take a lesson or song off the list. undo_lesson brings it back."""
        do("delete_lesson", id=id, why=why)
        return "Off the list. undo_lesson brings it back."

    @mcp.tool()
    def set_lesson_order(instrument: str, ids: list[str]) -> list[str]:
        """The order lessons are taught in, for drums or keys. Ones left out follow after, by level. An empty list goes back to by level."""
        do("order", instrument=instrument, ids=ids)
        return [r["id"] for r in get("lessons")["lessons"] if r["instrument"] == instrument and r["kind"] != "warmup"]

    return mcp


def main(port: int = DEFAULT_PORT) -> None:
    build(port).run()
