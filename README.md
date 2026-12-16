# strings-midi2motion

A score or MIDI file in, an android cellist's motion out. **Realism first**: the cellist is a rigged android that has to play every note with human joint ranges, speed limits and without its arms going through the cello or its own body. When a note cannot be played that way, it is cut (or played softer, or as the nearest reachable pitch while the hand keeps moving) and the loss is written down. A web page plays the result in 3D with sound.

The name is for the string quartet; **the cello comes first**. Violin and viola, where the chin and shoulder hold the instrument, are not built.

![The page: the cellist from the front, the finger hand and the bow hand in close-ups](docs/media/stills/page-full.png)

Stills: [front](docs/media/stills/still-front.png) · [finger camera](docs/media/stills/still-finger.png) · [bow camera](docs/media/stills/still-bow.png).

The solver is **frozen** at its round-6 settings: it is packaged exactly as the research finished, with its failures listed as limits instead of being fixed (see [Honest limits](#honest-limits)). Try the presets in the browser at **[strings-midi2motion.vercel.app](https://strings-midi2motion.vercel.app)**; solving your own score runs locally (below).

## Preview

[![The cellist plays a MIDI line in three camera views with the MIDI roll under them, then the menu moves on to the first technique](docs/media/preview.gif)](https://strings-midi2motion.vercel.app)

[preview_v006_1080p.mp4](docs/media/preview_v006_1080p.mp4) (2 min 5 s, 1080p, with sound) shows the cellist playing from MIDI in three camera views with the MIDI roll underneath, eleven bowing and plucking techniques one after another (accent, sforzando, spiccato, ricochet, col legno, sul tasto, tremolo, vibrato, pizzicato, Bartók snap, knocks), the first-position limit, and one command turning your own `.mid` into a performance.

## Quick start

```bash
git clone https://github.com/neldivad/strings-midi2motion && cd strings-midi2motion
pip install -e .                                       # numpy, scipy, PyYAML; Python 3.10+
strings-midi2motion serve                              # then open http://127.0.0.1:8827/
```

The page opens on 29 bundled presets, already solved, with sound. To solve your own score (a minute for a few bars, CPU only, a few hundred MB), then drop the file it writes onto the page:

```bash
strings-midi2motion solve my_quartet.mxl --part cello --mvt 1 --bars 5-12 --hand right -o my_cello.motion.json
strings-midi2motion solve my_suite.mid  --track 1 --bars 1-6 --bpb 4 --hand left  -o my_suite.motion.json
```

The page runs from the built app in `web/dist/` (checked in: no Node needed). To change the page: `cd web && npm ci && npm run build` (or `npm run dev`, port 8827).

## The command line

| command | what it does |
|---|---|
| `strings-midi2motion solve IN [--part P \| --track T] [--mvt N] [--bars A-B] [--bpb 4] [--bpm N] [--hand right\|left] [--scale 3q] -o NAME.motion.json` | solves one window of a score. `IN` is MusicXML (`.mxl`, `.xml`, `.musicxml`), a MIDI file, or a `.json` note list (the format of `presets/sources/`). `--part` picks the MusicXML part (a name fragment, default `cello`); `--track` picks the MIDI track (an index or a name fragment); `--mvt` the movement of a multi-movement MusicXML file, whose `--bars` are that movement's own bar numbers; `--bars` are real bars, 1-based, inclusive (default: the whole movement or file); `--bpb` is quarter notes per bar for MIDI; `--bpm` sets the tempo of a score with no tempo mark (default: the score's, else 120). `--hand` is the **bow hand**: `left` is a left-handed player, a mirrored setup. `--scale 3q` is the only size with a fitted seat. `--artic-map` reads a MIDI articulation map ([docs/formats.md](docs/formats.md)). Writes the motion and, next to it, `NAME.stats.json`. Never overwrites. |
| `strings-midi2motion serve [--port 8827]` | serves the built page (`web/dist/`) and its data (`web/public/`) on `127.0.0.1` only. |
| `strings-midi2motion presets list` · `presets build [--only ID ...] [--out DIR] [--jobs 2]` | lists the bundled presets; re-solves the ones the packaged solver can reproduce from their frozen note lists (`presets/sources/`). |

The solver plays **one line**: for chords it takes the top note (or, with `--chords roll`, plays them as broken chords in one bow) and for overlapping voices the higher one, and says how many notes it left out. A window longer than 90 s needs `--long`; solve in windows of a few bars, as the research did. On a shared machine run it under a cap and at low priority, and no more than two at once:

```bash
systemd-run --user --scope -q -p MemoryMax=4G nice -n 10 strings-midi2motion solve ... 
```

Timing from the research runs: 15 to 150 seconds for a 2 to 6 bar window, peak memory 130 to 200 MB. A posture the shipped banks do not hold (a rare string and gesture pair) is solved once, which takes minutes, and kept in `~/.cache/strings-midi2motion/` (`STRINGS_MIDI2MOTION_CACHE` moves it); nothing is written next to the package.

## The motion JSON, in brief

A 30 fps file: the android's bones as quantised deltas from its rest pose (`web/public/assets/android_base.glb`), the cello, the bow's two ends and where its hair meets the string, both hands' fingertips with their targets, the notes with their articulations, one event per finger stop and bow stroke, and the checks the solver ran. The schema is `cello.motion/1`; the whole file at its seventh revision is in [docs/formats.md](docs/formats.md).

## Presets and credits

29 presets in `web/public/presets/` (listed in `manifest.json`; definitions in `presets/presets.json`), each right-handed and, where it exists, left-handed. Every score is shipped in `presets/scores/` and the licences are listed apart from the code licence in [presets/LICENSES.md](presets/LICENSES.md).

| kind | presets | source | licence |
|---|---|---|---|
| showcase | bow (15 bow techniques, one per bar), hands (vibrato, pizzicato, ornaments, knocks), articulations; right and left | made-up phrases written for this project | GPL-3.0-or-later |
| scale | a D major scale, one note per bow; right and left | ours | GPL-3.0-or-later |
| excerpt | legato and staccato from Tchaikovsky's String Quartet No. 1; measured tremolo from Ravel's String Quartet; tremolo from Borodin's String Quartet No. 2 | OpenScore String Quartets | CC0 |
| stress | 12 windows of 6 bars with the hard things in them (chords, high positions, fast runs, leaps, tremolo, pizzicato) and 2 all-pizzicato probes | OpenScore quartets (Ravel, Debussy, Tchaikovsky, Borodin); Bach Suites 1 and 3 and a Brey cadenza for Haydn's concerto (Mutopia, public domain); Bach Suite 6 prelude (Mutopia, **CC BY-SA 3.0**) | as listed |

The Bach Suite 6 prelude preset (`stress_bach6_prelude_b20-25_right_3q_v002`) is **CC BY-SA 3.0**, typeset by Hajo Dezelski for the [Mutopia Project](https://www.mutopiaproject.org) (Mutopia-2008/07/30-1494): credit Mutopia and the typesetter, and share adaptations (its motion file included) under the same licence.

Presets made in earlier rounds (the scale, the articulation showcase, the Tchaikovsky excerpts, the left-handed hands showcase) are shipped as built; only the round-6 ones re-solve to the same file ([docs/limits.md](docs/limits.md)).

- **The cello sound** is [Karoryfer x bigcat](https://github.com/sfzinstruments/karoryfer-bigcat.cello) solo cello (CC0) and the cello section of [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) by Versilian Studios (CC0), cut down and compressed (315 MB of source, 8.4 MB shipped); see [docs/sounds.md](docs/sounds.md).
- **The android model** (`web/public/assets/android_base.glb`) is built in code by us and shared with the drum app; the rig that drives it is vendored in `src/strings_midi2motion/rig/` from the same research lab.

## Honest limits

On the 14 stress windows of the final run, **374 of 946 notes are played (40 %)**; 571 are cut and 1 played note fails a check. The cuts say why: 238 notes are above first position, 159 are chord members, 112 are too fast for the fingers, 53 are a second voice, 5 are arco-pizzicato switches too fast and 4 are out of reach. The full list is in [docs/limits.md](docs/limits.md):

- **Nothing above first position** (the cello's lowest string up to D4): the stopping forearm would sink into the upper bout.
- **No double stops**, and a second voice (divisi) is dropped.
- **The wrist clamps** in fast D and A string crossings (the Haydn cadenza).
- **Left-handed players are weaker**: the mirrored seat needs a refit, and the left-handed hands showcase stays at its round-5 version because the round-6 solve regressed.
- **Cut notes can come in runs**: a fast figure the fingers cannot follow is cut, and the cuts cluster.
- **Coverage of the articulation catalogue is 20 of 55** rows by our own scoring.
- **The sound is a checking aid**: sampled single notes and a section, no real legato transitions.

## How it works

1. Read the score. MusicXML marks (staccato, tenuto, accent, slurs, tremolo, pizzicato words) and, for MIDI, a map of channels, programs, keyswitches, controllers and track names; only where neither says anything, the length, overlap and velocity guess (flagged as a guess).
2. Keep one line, and find each note's string and finger: a search over (string, frame, finger) with costs for open strings, stretches, shifts and string changes.
3. Plan the bow: one bow unit per slur, a direction, a speed from the velocity, a stroke inside the usable part of the hair for that string, a contact lane along the string, and the articulation's gesture (the hair leaving the string for spiccato, a whip into the string for an accent, a roll onto the stick for col legno).
4. Solve the arms at 120 Hz: the bow arm with a planned elbow swivel, the stopping hand from a bank of hand postures per string and frame, the fingers through a speed- and acceleration-limited tracker, the forearm driving vibrato along the string. Plucks, the Bartok snap, knocks, trills, grace notes and slides are hand pieces with their own planned gestures.
5. Check the hard limits: joint ranges, speed and acceleration ceilings, reach, collisions of body, arms, bow and cello, finger landing within 2 mm.
6. Cut what cannot be played (a note out of position, too fast for the fingers, a pluck too soon after the bow, a pluck out of reach), re-plan without it so the hands keep moving, up to twice.
7. Pack the result at 30 fps.

More: [what failing taught us](docs/lessons.md) · [limits](docs/limits.md) · [file formats](docs/formats.md) · [sounds](docs/sounds.md).

## Tests

```bash
pip install -e '.[test]'
pytest                       # about a minute: the 14 stress windows read back to their note lists, two excerpts solve to the shipped motion, one CLI solve
pytest -m slow               # also solves the bow showcase and a stress window (a few minutes)
```

The parity test checks that the packaged solver reproduces the preset it was packaged from: the frozen note list of a preset is solved and compared with the shipped motion file (floats within 1e-3, the packed int16 channels within two steps; in the research environment bit for bit). A second test cuts every bundled stress window from its shipped score with the command line's reader and compares the notes with the list the preset was solved from. A third scans the shipped files for any private source name.

## Licence

The code (the Python package, the solver and the rig, and the web app) is licensed under the **GNU General Public License v3.0 or later**; see [LICENSE](LICENSE). It forks the drum app's code (the vendored rig and the page), which is GPL-3.0. Copyleft: you may use, change and share it, and anything you distribute built on it must be released under the same licence, with its source.

The bundled data keeps its own terms (the full list is in [presets/LICENSES.md](presets/LICENSES.md), and the sample licences travel with the samples):

- OpenScore quartet scores: **CC0**. Mutopia Bach Suites 1 and 3 and the Brey cadenza: **public domain**. Mutopia Bach Suite 6 prelude: **CC BY-SA 3.0** (see above).
- Karoryfer x bigcat cello and VSCO 2 CE cello: **CC0**; Versilian Studios asks for credit and that the samples are not sold as such.
- The showcase phrases and the scale: part of the code, GPL-3.0-or-later.
- three.js, React, Radix and shadcn/ui: MIT, under their own licences.
