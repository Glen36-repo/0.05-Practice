from __future__ import annotations

import json

import pytest

from practice.lessons import Bad, Library, check
from practice.score import plan

SONG = {"title": "Test song", "instrument": "drums", "level": 2, "kind": "song", "about": "A test.",
        "steps": [{"title": "Verse", "bpm": 90, "per_beat": 2, "tip": "Easy.", "drums": {"Snare": "--x---x-", "Kick": "x---x---"}}]}


def test_built_in_lessons_all_work(tmp_path):
    lib = Library(tmp_path)
    rows = lib.every()
    assert {r["instrument"] for r in rows} == {"drums", "keys"} and not lib.problems
    for r in rows:
        for s in lib.get(r["id"])["steps"]:
            p = plan(s)
            seconds = p.total * 60 / s["bpm"]
            assert p.notes and s["tip"] and 10 < seconds < 120, (r["id"], s["title"], seconds)


@pytest.mark.parametrize(("change", "says"), [
    ({"instrument": "banjo"}, "instrument"), ({"level": 9}, "level"), ({"steps": []}, "step"), ({"title": ""}, "title"),
    ({"steps": [{"title": "x", "bpm": 90, "drums": {"Cowbell": "x-------"}}]}, "Cowbell"),
    ({"steps": [{"title": "x", "bpm": 90, "drums": {"Snare": "x--"}}]}, "bar"),
    ({"steps": [{"title": "x", "bpm": 900, "drums": {"Snare": "x-------"}}]}, "bpm"),
    ({"steps": [{"title": "x", "bpm": 90}]}, "one of")])
def test_a_bad_lesson_is_refused_and_says_why(change, says):
    with pytest.raises(Bad, match=f"(?i){says}"):
        check(SONG | change)


def test_change_undo_delete_and_open_again(tmp_path):
    lib = Library(tmp_path)
    lib.save(SONG, "Claude", "For the set")
    row = next(r for r in lib.every() if r["id"] == "test-song")
    assert row["by"] == "Claude" and row["status"] == "New" and row["why"] == "For the set"
    faster = json.loads(json.dumps(SONG))
    faster["steps"][0]["bpm"] = 100
    lib.save(faster, "Claude", "Quicker")
    lib = Library(tmp_path)  # as if the app was opened again
    row = next(r for r in lib.every() if r["id"] == "test-song")
    assert row["status"] == "Changed" and any("100 bpm, was 90" in c for c in row["changes"])
    with pytest.raises(Bad, match="nothing is different"):
        lib.save(faster, "Claude")
    lib.undo("test-song")
    assert lib.get("test-song")["steps"][0]["bpm"] == 90
    lib.delete("test-song", "you")
    assert "test-song" not in [r["id"] for r in lib.every()] and [d["id"] for d in lib.deleted()] == ["test-song"]
    lib.undo("test-song")
    assert lib.get("test-song")["title"] == "Test song"


def test_a_built_in_lesson_comes_back(tmp_path):
    lib = Library(tmp_path)
    was = lib.get("first-rock-beat")
    lib.save({k: v for k, v in was.items() if k != "n"} | {"about": "Different."}, "Claude", "x")
    assert lib.get("first-rock-beat")["about"] == "Different."
    lib.undo("first-rock-beat")
    assert lib.get("first-rock-beat") == was
    with pytest.raises(Bad, match="nothing to undo"):
        lib.undo("first-rock-beat")


def test_a_damaged_file_leaves_the_rest_working(tmp_path):
    Library(tmp_path).save(SONG, "Claude")
    lib = Library(tmp_path)
    (lib.folder / "test-song.json").write_text("{half", "utf8")
    lib = Library(tmp_path)
    assert lib.problems and lib.get("steady-time")


def test_ids_cannot_leave_the_folder(tmp_path):
    with pytest.raises(Bad):
        Library(tmp_path).save(SONG | {"id": "../../evil"}, "Claude")
