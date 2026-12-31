# 0.05 PRACTICE: notes for Claude

A practice app for someone who plays bass and is new to drums (Roland TD-17) and keyboard. Plain, short Australian English on screen.

## Rules
- This repo is, or will be, public: no keys, serial numbers, addresses or personal details in code, docs, tests or commit messages.
- A new `__version__` on main publishes a release and every installed app offers it. Only with the owner's OK.
- Updates only when Update is pressed, never while something is being played.
- Claude may read practice and change lessons and songs through MCP, nothing else. Every change is checked (`lessons.check`), the older copy is kept, and the owner can switch it off.
- Only open MIDI gear that is known or picked: on Windows a port belongs to one program at a time.

## Layout
`music.py` notes, pads, chords. `lessons.py` the lesson format, checks, saving and undo. `song.py` a song written as sections, and the steps made from it. `builtin/lessons.json` the built-in lessons. `score.py` lesson to notes, matching hits, the report (no clock: test it with made-up hits). `midi.py` Windows MIDI. `settings.py` settings, progress, history. `mix.py` what Auto plays next. `riff.py` Riff Repeater. `master.py` Master Mode. `core.py` joins it up. `web/` the screen, no build step. `mcp_server.py` Claude. `update.py`, `installer/` as in the other 0.05 apps.

## Checks
`ruff check . && mypy practice && python -m pytest -q -n auto` (`CHROME=<path>` if Playwright has no browser of its own). The app needs only the standard library; keep it that way. `installer/try.ps1` installs, opens, updates and uninstalls it on GitHub's Windows machine.

## Traps
- One clock: `time.perf_counter()`. The driver's stamp (`midi.Clock`) and the click (`sound.js`, from `getOutputTimestamp`) are both turned into it. Never score with the time a message happened to arrive.
- `click_ms` (Line up the click) is taken off every hit. It covers the sound card, speakers and the kit together.
- The screen starts the click, then says when beat 0 is (`go`). The app never guesses it.
- Stop and go (`score.Follow`): the app decides when to stop and moves `t0` when the note is played; the screen follows (`sound.js` `follow`), throwing away sounds already lined up. A hit is judged by when it happened, so one still on its way isn't a stop. It never passes a step or changes its speed.
- Steps with a beat roll (`Run.rolls`, 6 minutes at most; songs and fun steps play to their end instead) until `_window` is good: the percent and seconds from Set-up, and 60% on every pad or hand, or a late snare hides behind the hi-hat.
- Hear it first: the demo is the first `Run.demo` beats of the plan, moved to before the count-in (`run_view`). Beat 0 is still your first note, so nothing else has to know.
- Parts (`_break_up`): kept in `Practice.parts`, and `options.part` says which. Playing anything without a part drops them.
- Auto (`auto_next`, `result.roll`): never after Stop or an idle run (`Run.left`), or it would play to an empty room.
- Mix it up (`mix.py`): only when Auto starts things (`Practice.mixing`), never after Stop. The tests turn it off in `conftest.py`, as it rolls dice. `progress.aside` leaves a step until tomorrow.
- `_long_enough`: a pattern whose bars differ has to be held once through, or a fill passes unplayed.
- Riff Repeater (`riff.py`): each go is its own run with an end, never rolling, and never passes the step. `result.straight_on` makes the screen start the next go with no result screen; never after Stop or an idle run. `Riff.now` holds the climb, and any other run clears it.
- Master Mode (`master.py`): only on whole runs, never on parts, loops or chord drills. `run.fade` is one level per bar of the pattern, and `seen()` in `stage.js` turns it into how much shows. Only a step already passed has to be fully faded to finish.
- Songs (`song.py`): `song` is the source and `steps` are made from it on every check, so never edit the steps. Step ids come from the section names, so renaming a section loses its passed marks. Only `section` steps roll; the halves and the whole play to the end. No one else's song goes in this repo or in `builtin/`: they're saved on the player's PC.
- Steps from before: `progress.back` holds when each passed step is next due. A bad go never takes a pass away.
- Buttons: `core.control` turns a press into `press`, and the screen does it (`BUTTON` in `app.js`), as only the screen can start the click. A pad or key counts only between goes; gear set to Buttons counts any time.
- MCP: only `ToolError` text reaches Claude; any other exception is hidden from it.
- A step's id carries its passed mark and speed. Keep it when changing a lesson.
