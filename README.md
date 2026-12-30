# 0.05 PRACTICE

Learn drums and keyboard from scratch, with a MIDI kit and a MIDI keyboard. It shows what to play, plays a click and backing, listens over USB, and says what was early, late, missed or wrong. A Windows app; the kit and keyboard make their own sound.

- **Drums:** notes move towards a line, every hit is marked on time, early or late. After a run: when each pad landed, how even it was, and the one thing to do next.
- **Hear it first:** new steps are played to you before the count-in.
- **Auto:** the next thing starts by itself after 10 seconds (Set-up changes it), so you can keep your hands on the sticks. It mixes things up, harder when it's going well and easier when it isn't.
- **Stuck?** After 5 minutes on a step it's broken into parts, then put back together.
- **Riff Repeater:** loops the bars you keep missing, slow first, then faster as you get them right.
- **Master Mode:** the notes fade out as you learn them, until you're playing from memory.
- **Stop and go:** plays in time, stops when you stop, and carries on when you hit the note it's waiting for. Leeway leaves room for loose timing and swing.
- **Keyboard:** waits for the right notes, stops and goes, or keeps time. One hand at a time if you like.
- **Chords:** 26 chords with fingers and inversions, names whatever chord you hold, and times how long each change takes.
- **Hands free:** Play it again, Next and Stop from any MIDI button or pedal, or a spare pad.
- **Lessons:** 58 lessons, songs and warm-ups built in, levels 1 to 6. Drums from the first beat to half-time shuffle, keyboard from finding C to rock, country and dance. A step keeps rolling until you've held 80% on time for 10 seconds (change both in Set-up), then goes on to the next one. Its speed goes up by itself. Passed steps come back later, so they stick.
- **Claude:** can read your practice and write or change lessons and songs. Every change shows who made it and why, and can be undone. It can be switched off.

## Install
Download `0.05-PRACTICE-Setup-*.exe` from Releases and run it. It isn't signed, so Windows may warn the first time: More info > Run anyway. After that the app says when there's a newer one, and installs it when you press Update.

First time: plug in, open Set-up, and press Line up the click. Early and late mean nothing until that's done.

## If something isn't found
- Known names (TD-17, other V-Drums, GO:KEYS, FP, JUNO and a few more) are picked up by themselves. Anything else: Set-up, then say what it is.
- "Another program is using it": on Windows one program at a time gets each MIDI port. Close the other one.
- No gear? The F, J and K keys play kick, snare and hi-hat, and A to L play C to C.

## Where things are kept
`%LOCALAPPDATA%\0.05 PRACTICE`: progress, history, settings, and any lessons that were added or changed. Updating or uninstalling leaves it alone.

## Run it from here
`python -m practice --sim` (Python 3.12 or newer, nothing else needed) opens it in the browser with a pretend kit and keyboard. `python -m practice mcp` is Claude's side and needs `pip install .[claude]`.
