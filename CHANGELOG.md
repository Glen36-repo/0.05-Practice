# What's new

## Next
- **Learn a whole song:** Claude writes a song once, as sections and the order they come in, and the app builds the lesson: the chords in it, each section one hand at a time and then both, each section into the next, halves, then the whole song, a bit slower and then at full speed. For keyboard and drums. A section has to be held once right through, and the screen says which section you're in.

## 0.5.0
- **Riff Repeater**, for drums and keyboard: loops the bars you keep missing, up to 4 at a time. It starts at 70% of the speed, goes up 5 bpm each time you get it (10 when it's nearly perfect), and drops back after two bad ones. At full speed it says to put it back together. It's a button while you play and after a go, where every bar shows how often it goes wrong and you can pick your own. It can go on a MIDI button, and Auto uses it too.
- **Master Mode**, for drums and keyboard: the notes fade out bar by bar as you get them right, and come back where you miss, until you're playing from memory. A step you've already passed keeps going until the notes are gone. The next day they start a little less faded. It's off until you turn it on, while playing or in Set-up.

## 0.4.0
- **The full set of lessons:** 58 lessons, songs and warm-ups, up from 10, levels 1 to 6. Drums: slow beats, ride and crash, fills, loud and soft, shuffle, country two-step and train beat, waltz, open hi-hat, ghost notes, fast rock, half time, and six songs. Keyboard: band chords, chords on the beat and in eighths, broken chords, sevenths and blues, five-note fills, then rock, country and dance or rap, and six songs. Passed steps and speeds carry over.
- **Auto mixes it up:** mostly the next step, now and then another lesson, one from before, a play for fun, or the same thing faster. It reaches for harder ones when it's going well. After 2 minutes on one that isn't coming it gives you something easier, then another try. 5 minutes in all still breaks it into parts, and a part that won't come is left until tomorrow. Turn off Mix it up in Set-up to go straight through in order.
- A pattern with a fill has to be held once right through before it passes. Before, 10 seconds of the beat was enough.
- Play for fun steps and songs play right to the end. Stop part way shows how it went.
- Beats in threes are counted 1 & a.

## 0.3.0
- **Hear it first:** a step you haven't come across yet is played to you, on the screen and out loud, before the count-in. Hear it plays any step again, and can go on a MIDI button.
- **Stuck on one?** After 5 minutes on a step without passing it, it's broken into parts: the pad, hand or bar that goes wrong most, then more of it, then all of it slower, then the whole thing again. Each part starts by itself once you've got the one before.
- **Auto:** once you pass, the next step starts by itself after 10 seconds, on drums, keyboard and chords. Not passed yet? The same step starts again, or a part of it. Change the time or turn it off in Set-up. It doesn't start anything after Stop, or when nobody's playing.
- **Steps from before:** a passed step comes back the next day, then after 3 days, a week, and longer each time you still have it. One that's slipped is back tomorrow. They're on Today, and now and then between new steps.

## 0.2.0
- **Stop and go**, for drums and keyboard: plays in time, stops at a note you don't play, and carries on from there when you play it. Leeway (a little, some, lots) sets how late a hit can be before it stops; "some" lets swung eighths through. Afterwards it shows where it stopped. The choice is remembered.
- Steps keep rolling until you've held 80% on time for 10 seconds, then go on to the next one by themselves. A bar shows how close you are. Both numbers can be changed in Set-up. Stop shows how you went.
- Leeway also sets what counts as on time when keeping time: 40, 60 or 80 ms. It was 40.
- The left edge of each box is now the moment to hit, like notes in a MIDI editor. Before, it was the middle, so playing by eye came out early.
- A line on every beat, and a yellow one at the start of each bar.
- A bounce or stray tap just before the real hit no longer takes its place, which made hits look early. Extra hits are listed by pad.
- Play it again, Next and Stop can be on a MIDI controller: Set-up learns any note, controller or program change. A spare pad works too, between goes.
- When no kit or keyboard is plugged in, or nothing is heard, it says so instead of telling you to slow down.
- A result says when the click hasn't been lined up.

## 0.1.0
First version: drums, keyboard and chords, 10 lessons and warm-ups, progress, Claude's way in, updates from inside the app.
Not in yet: loading MIDI files, written music, levels 4 to 6, band songs.
