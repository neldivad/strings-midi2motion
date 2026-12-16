# Limits, and open questions

The solver is **frozen**: it is packaged at its round-6 settings and its known failures are listed here as limits, not fixed. If you tune it, you are starting a new research round, so freeze the judge first (see [lessons.md](lessons.md)).

## Cost

One solve is one process, CPU only, no model, no network. In the research runs a 2 to 6 bar window took 15 to 150 seconds and peaked at 130 to 200 MB of memory. Run it under a memory cap and keep to two at once on a laptop. A posture the shipped banks do not hold (a rare string and gesture pair, more often for left-handed players and for plucks on the C and G strings) is solved once, in minutes, and cached under `~/.cache/strings-midi2motion/`.

## Quality, by the numbers

14 stress windows of 6 bars each, picked to hold the hard things: chords, high positions, fast runs, leaps, tremolo, pizzicato, mixed articulations. Same note lists before and after round 6. **Played** means the note reaches the player, its finger lands within 2 mm, its bow unit or pluck passes its checks and no arco-pizzicato switch was too fast. A stand-in note (the hand plays the nearest reachable pitch so it keeps moving) is **cut**, not played.

| | before round 6 | after (the shipped planner) |
|---|---|---|
| notes played | 368 of 946 (39 %) | **374 of 946 (40 %)** |
| played, but a check failed | 126 | 1 |
| cut | 452 | 571 |
| pinky stops landing within 2 mm | 0 of 123 | 86 of 87 |
| peak finger speed against its cap | 4.17x (11 windows over the cap) | 0.92x (none over) |
| wrist clamp frames (bow arm) | 0 | 29 |
| static stopping hand or bow hand (over half a second, with notes starting) | 43.6 s in 6 windows | 10.5 s in 5 windows |

The count barely moved. What changed is what it is made of: 126 notes the old planners played while a finger fell 3 mm short now land, and 121 notes they played while breaking the finger-speed cap, the switch time or the arm's reach are now honest cuts, with the hands moving on.

**Why the 572 notes of the 946 that are not played were lost** (571 cut, 1 failed; counted by cause):

| cause | notes | share of 946 |
|---|---|---|
| above first position (no string and frame can reach it) | 238 | 25 % |
| chord member (only the top note goes in: no double stops) | 159 | 17 % |
| finger speed (the finger cannot arrive in time) | 112 | 12 % |
| second voice (overlapping notes, one line kept) | 53 | 6 % |
| arco-pizzicato switch too fast (under 0.5 s) | 5 | 0.5 % |
| pluck out of reach (arm over 0.97 of its length) | 4 | 0.4 % |
| played but failed a check | 1 | 0.1 % |

Two of the 14 windows were cut from the author's private files and are not shipped. The 12 shipped windows hold 722 notes and play **319 of them (44 %)**; their causes: 200 above first position, 86 finger speed, 84 chord members, 23 second voice, 5 switch, 4 reach. Per window, `stress_*` presets carry their own count in the clip card.

By regime: first-position single lines play best (Bach Suite 1 prelude 80 of 89 notes; Borodin leaps 30 of 36); the finale's running sixteenths lose 11 of 48 to finger speed; the Bach Suite 6 prelude, written for a five-string cello above first position, plays 1 of 72 and is in the set to show exactly that.

## Round 7 (draft): ideas from OpenPiano

Three changes after [OpenPiano](https://github.com/qiao/openpiano) (MIT; ideas ported, no code copied), measured on the same 14 stress windows as above (the shipped note lists, solved before and after on one machine):

| | round 6 | round 7 |
|---|---|---|
| notes played | 374 of 946 | **409 of 946** |
| finger-speed cuts | 91 | 56 |
| stops whose fingertip slides over 3 mm while the note sounds | 78 of 268 | 54 of 303 |
| windows over the finger-continuity limit (5 degrees) | 6 | 5 |

- **Open strings hold the hand** (`B6_OPEN_HOLD`, on): an open string keeps the stopping hand in the frame of the stop before it instead of moving it to the open string's own frame, so the hand travels on toward the next stop while the open string sounds. All of the gain above is this change (Bach Suite 3 76 to 88, Debussy pizzicato 20 to 29, Haydn 32 to 37, Bach Suite 1 80 to 85). What got worse: the Debussy mixed window's worst sliding stop is 34.0 mm (was 29.9), one Debussy pizzicato stop now slides 6.4 mm, and finger continuity in Bach Suite 1 and Haydn is 7.2 and 7.7 degrees (6.4 and 6.9; both already over the limit). The slow parity tests (`show_bow`, `tchaik_fast`) differ by design and pass with `B6_OPEN_HOLD=0`; their presets are not rebuilt.
- **Time-aware fingering** (`B6_TIMED=1`, off): the fingering Viterbi pays for a shift or a string crossing that has less time than it needs (`play3.time_cost`, after OpenPiano's reach-in-time test). It changed one window by one note, because in first position the shifts are forced by the pitches, so it is opt-in. The finale's finger-speed cuts come from the posture banks: the half-position frames are a hand turned about 40 degrees from first position, so a 16th-note shift swings the finger joints past the cap. A re-solve of the half-position posture for continuity left the little finger 5.7 mm short, so the fix is extended-position frames, not a cost.
- **Broken chords** (`solve --chords roll`, off): a chord's distinct lower members sound for 0.1 s each, lowest first, slurred into the top note's bow. Tchaikovsky's chord window read from the score plays 7 of 12 notes rolled against 4 of 7 top-only. The shipped stress specs are unchanged.
- **Tried and dropped**: holding a stopped finger on its own stop with a Gaussian-smoothed hand path (OpenPiano's wrist smoothing) cut the sliding stops but played fewer notes than the open-string hold alone (Bach Suite 3 82 against 88, Haydn 33 against 37) and raised finger continuity to 11.9 degrees in the Debussy mixed window. A filtered resample before export was not tried: it would soften the articulations.

## Known limits

- **Nothing above first position.** The model reaches 0 to 5 semitones above each open string (C2 to D4 with the frames in use). Higher frames sink the stopping forearm into the cello's upper bout (31 mm at the fourth-position frame, 56 mm at the sixth, at every elbow swivel that does not clamp the wrist). This is the biggest single loss: 238 notes of 946. Thumb position and harmonics are not built.
- **No double stops.** A chord is played as its top note (159 notes). Tchaikovsky's chord window plays 4 of 61 notes, 44 of the rest being chord members.
- **A divisi second voice is dropped.** When two overlapping notes share a part, the higher is kept (53 notes).
- **The wrist clamps in fast D to A string crossings.** With the bow arm's swivel plan on (it fixed the wrist outside its comfort band on a 5-stroke sweep, 56.9 to 44.7 %, and the clamp frames from 14 to 0), the stress windows gained 29 clamp frames: 19 in the Haydn cadenza (two fast crossings, at 13.9 s and 14.7 s) and 10 in the Borodin Notturno. Every variant of the swivel knots left 14 to 19 at the Haydn crossings, so the cause is the plan's hair zone, not a knot. Smoothing the swivel made it worse and is off.
- **The left-handed seat needs a refit, and left-handed players are weaker.** A left-handed player is the mirror of the whole setup solved with the opposite arms. Its seat fit differs (knee swivel 17.8 against 25.2 degrees, tilt 23.5 against 29.6), and plucking was not in its objective. The round-6 solve of the left-handed hands showcase (`show_hands_left_3q_v012`) cut 7 plucks for reach (12 of 17 played) and clamped the wrist for 33 frames; round 5's `v011` has 0 clamp frames but 18 of 24 gestures on target against the right-handed 24 of 24, and 165 frames over the 0.97 reach limit. `v011` is the shipped one and v012 is not. Fix: refit the seat with plucking in the objective. The left-handed bow showcase and the excerpts are fine.
- **Runs of cut notes rose** (the research rule R-529: a limb with three or more cut notes in a row over half a second reads as frozen in text, whatever the limbs do). Round 6 cut notes instead of freezing limbs, so runs of cuts went from 9 to 19 (6 to 10 windows, 57.8 to 67.8 s): the finger-speed gate cuts the fast figure in a block while the hands move on (the Ravel tremolo window is seven runs of four notes over 0.75 s each). In all but five of them the limbs move.
- **The stopping hand still stands still in places: 10.5 s in 5 windows**, all in the stopping hand: Debussy pizzicato 3.77 s (one span of 19 notes), two private windows 4.9 s, Ravel pizzicato 1.13 s, Haydn 0.7 s. Not fixed.
- **The Ravel all-pizzicato probe keeps a reach residual**: 137 frames over 0.97 of the arm (peak 0.974) in its first second, after three re-plans. Reported, not fixed.
- **The forearm sits 6 to 11 mm in the upper bout** on the stopping side even in first position (a rig issue from round 3; the checks name it and the page shows the penetration), and finger continuity is 4.6 to 9.0 degrees against a 5 degree limit in 7 of the 14 windows (the limiter holds the limit except at finger-lift hand-offs).
- **Only the real 3/4 cello (`--scale 3q`, 0.93 of full size) has a fitted seat.** The android's hand is about four fifths of a man's and its arm is short for a cello bow: in the first static tests the whole hair, frog to tip, was out of reach at the real 3/4 and at full size and in reach only at 0.75 (smaller than a real quarter size). The seat that works at 3/4 is fitted for the middle of the hair (30 to 70 %, usable hair about 0.19 to 0.6 m by string), not for frog to tip. Other sizes were tested in round 2 and are not packaged.
- **Coverage of the articulation catalogue is 20 of 55 rows** by our own scoring (reads = 1, partly = 0.5, does not read = 0, judged from still strips from the close-up cameras, which flatters the page's main view). The catalogue is the 48 rows of the research plus 7 unlisted techniques. What reads: sustain, accent (the whip), sforzando, spiccato, ricochet, measured tremolo, sul ponticello, sul tasto, vibrato (in the close-up), trill, left-hand pizzicato, Bartok pizzicato, thumb pizzicato, col legno tratto. What reads partly: detache, martele, portato, fortepiano, tremolo, legato (and legato tremolo), portamento, staccato, sautille, col legno battuto, pizzicato with the index, knocks, mordent, grace notes. What is not built: espressivo and crescendo shapes, fast legato, staccatissimo, dig, flautando, sordino, harmonics, bow noise, bow-direction marks, fingered tremolo, most ornaments past the trill, and everything above first position. Round 6 was correctness, so the figure did not move.
- **Vibrato is a shimmer at the main view**: the hand rocks about 3 mm at the knuckle (the forearm drives the hand along the string, wrist 6 to 10 mm, tip rolls 1.3 to 2.7 mm at 5.2 to 6.3 Hz). Close-up cameras show it.
- **Some presets predate round 6.** The D major scale, the articulation showcase, the Tchaikovsky excerpts and the left-handed hands showcase were made by the round 3 to 5 planners: their little-finger stops land 3.1 to 3.5 mm short (the limit is 2) and their finger speed passes the cap (2.6 times on the scale and showcase). They are shipped as built; solving the same notes today gives the round-6 result, so `presets build` skips them.
- **Reading articulations from MIDI is a guess where the file says nothing.** The Mutopia MIDI files carry no articulation, and length, overlap and velocity labelled every note of the Bach Suite 6 window `accent` (72 of 72). The reader flags what it guessed (`src: inferred`); a score in MusicXML, or a MIDI with a map, reads better.
- **The sound is a checking aid.** One player's single notes with four dynamic layers and a section for spiccato and tremolo; legato is a crossfade, vibrato a pitch wobble, col legno and ornaments are approximations or plain sustains ([sounds.md](sounds.md)). A note nobody played is silent in the Performance view.

## Open questions

- Would a seat refit with plucking and the stopping elbow in the objective (both arms together) open positions above first and mend the left-handed seat in one move?
- Can a moving shoulder girdle (a trunk sway or turn with the stroke) make the upper arm move less than the forearm? Holding the elbow with the swivel plan tied: the upper arm swept 23 degrees and the forearm 20, because the hand travels 0.23 m at 0.4 m from a 0.485 m arm.
- A planner that spends the finger-speed budget on the notes that matter (strong beats) rather than cutting the figure in a block.
- Double stops: two strings stopped at once, and the bow on two strings.
- Ensemble: four players, sway and cueing. Violin and viola, where the chin and shoulder hold the instrument.
