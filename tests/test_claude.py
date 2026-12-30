from __future__ import annotations

import asyncio
import json

import pytest

from practice import claude_setup

from .test_web import url  # noqa: F401 - a fixture


def call(server, name, **args):
    r = asyncio.run(server.call_tool(name, args))
    return r


def test_tools_read_and_write(app, url):  # noqa: F811
    pytest.importorskip("mcp")
    from practice.mcp_server import build

    s = build(int(url.rsplit(":", 1)[1]))
    names = {t.name for t in asyncio.run(s.list_tools())}
    assert names == {"get_status", "get_practice", "get_progress", "list_lessons", "read_lesson", "lesson_format", "save_lesson", "undo_lesson",
                     "delete_lesson", "set_lesson_order"}
    assert "Hi-hat" in str(call(s, "lesson_format"))
    for n in ("get_status", "get_practice", "get_progress", "list_lessons"):
        assert call(s, n)
    lesson = {k: v for k, v in app.library.get("first-rock-beat").items() if k != "n"} | {"about": "Slower for now."}
    assert "Slower for now" in str(call(s, "save_lesson", lesson=lesson, why="Snare was late"))
    row = next(r for r in app.library.every() if r["id"] == "first-rock-beat")
    assert row["by"] == "Claude" and row["why"] == "Snare was late"
    assert "built-in" in str(call(s, "undo_lesson", id="first-rock-beat"))
    call(s, "delete_lesson", id="first-fill", why="Too soon")
    assert "first-fill" not in [r["id"] for r in app.library.every()]
    call(s, "set_lesson_order", instrument="keys", ids=["inversions"])
    assert app.ordered("keys")[0]["id"] == "inversions"
    app.switch("claude_edit", False)
    with pytest.raises(Exception, match="switched off"):
        call(s, "undo_lesson", id="first-fill")


def test_claude_settings_keep_everything_else(tmp_path):
    f = tmp_path / "claude_desktop_config.json"
    f.write_text('{"theme": "dark", "mcpServers": {"other": {"command": "keep"}}}', "utf8")
    assert claude_setup.change(f, claude_setup.entry()) and not claude_setup.change(f, claude_setup.entry())
    d = json.loads(f.read_text("utf8"))
    assert d["theme"] == "dark" and d["mcpServers"]["other"] == {"command": "keep"} and "0.05-practice" in d["mcpServers"]
    assert claude_setup.change(f, None) and "0.05-practice" not in json.loads(f.read_text("utf8"))["mcpServers"]
