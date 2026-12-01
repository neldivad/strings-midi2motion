# File formats

Four JSON files cross the boundary between the solver and the page: the **note list** (what the solver plays), the **motion** (what to draw), the **stats** (how the solve went) and the **preset manifest** (the bundled examples). All are plain JSON, UTF-8. `strings-midi2motion solve IN -o clip.motion.json` writes `clip.motion.json` and `clip.stats.json`.

## Motion JSON (`schema: "cello.motion/1"`, revision 7)

A compact 30 frames-per-second pose file, 0.3 to 4 MB per clip, because poses are packed as little-endian 16-bit integers in base64 strings. Do not read it by eye; decode what you need. The schema name has not changed since it was first written; seven revisions only **added** fields (v1 the contract, v2 the instrument's details, v3 handedness, v4 the articulation per note, v5 the round-4 gestures, v6 the bow's own channels, v7 the hands). A reader of an older revision reads a newer file unchanged, and the page reads all of them. This document is the file as of v7. The body part is the drum app's `verify.motion/1`, so one decoder poses the android for both.

World space is Blender's: x to the player's left, y back (the player faces -y), z up, metres.

### Top level

| field | meaning |
|---|---|
| `schema` | always `"cello.motion/1"` |
| `handedness` | `"right"` (the bow in the right hand) or `"left"` (a left-handed player: the whole setup mirrored, solved with the opposite arms) |
| `key`, `title` | clip name and a human title |
| `fps`, `frames` | 30, and the number of frames `M` |
| `names` | the android's bones, in order (51 names); `nb = len(names)` |
| `delta` | base64 int16, shape `[M][nb][12]`: for each frame and bone a 3x4 matrix, row-major, the **delta from the bone's rest pose** in its parent's frame. Rotation entries divide by 32000; translation entries (indices 3, 7, 11) divide by 10000 (metres). The rest pose ships as `web/public/assets/android_base.glb`. |
| `pen` | base64 int16 `[M]`: whole-body penetration into the cello in millimetres, divide by 10 |
| `collisions` | runs of frames over the 3 mm penetration limit: `f0`, `f1`, `max_mm`, `pairs` (for example `forearm.L x body_upper`) |
| `instrument` | the cello as data (below) |
| `bow` | base64 int16 `[M][6]`: the bow hair's frog end then its tip end, xyz, divide by 10000 |
| `bow_contact` | base64 int16 `[M][3]`: the string the hair is on (0 to 3 for C G D A, **-1 while the hair is off the string**: spiccato, the accent's set, a pizzicato), the distance from the frog along the hair in m x 10000, and the pressure x 10000 (0 to 1.2) |
| `tol_mm` | 2.0: an event is `ok` when its fingertip miss is inside it |
| `hands` | `{L: {...}, R: {...}}`, the player's physical hands (below) |
| `events` | one per planned contact (below) |
| `checks` | the solver's pass / fail list: `{name: {pass, value, limit, frames, hand, text, detail?}}`, 38 checks for a plucked and bowed clip: the rig's own (`C-JT-1` joint range, `C-JT-2` comfort, `C-TW-1` twist, `C-IK-2/3` reach, `C-CONT-1..4` speed, acceleration and continuity, `C-COL-1` collisions, `C-END-1` end-point caps, each tagged ` R` or ` L`) and ours (bow-line straightness, contact drift along the string, wrist clamp frames, finger range, speed and continuity, switch time, fingers against the fingerboard, vibrato rate and width, and one `motion map: <family>` per articulation family present) |
| `notes` | the source notes (below) |
| `notes_columns` | the names of the note columns |
| `meta` | what the solve knew (below) |
| `bow_channels` | v6: `{names, scale, unit, frames, data}`, base64 int16 `[M][6]`, value = int16 / scale: `bow_cx` (mm along the string from the normal contact place, + toward the bridge), `bow_roll` (deg about the bow's own axis: 12 is the playing lean, +9 soft, about 100 col legno), `bow_lift` (mm of the hair above the string), `bow_yaw` and `bow_pitch` (deg), `bow_stick` (0 to 1: how far the bow is turned onto its stick) |
| `hand_string_pull` | v7: `{columns: [string, s_m, pull_mm], data}` per frame: the string a finger is drawing (-1 none), the point along it from the nut in metres, and its displacement in mm (5 to 45, then ringing down in about 0.25 s; the Bartok slap returns sharply) |
| `library` | written by `solve`: `{name, version, schema, planner}` |

### `instrument`

`scale` (0.93 for the real 3/4), `endpin` (floor point and body point), `endpin_extension`, `body` (solids the page draws semi-transparent: ellipsoids `{name, c, axes [s, w, n half-axes], q}`, boxes `{name, c, size, q}`, capsules `{name, a, b, r}`), `neck` (`nut`, `heel`, widths), `fingerboard_end`, `strings` (four: `id` C G D A, `nut`, `bridge`, `open_midi` 36 43 50 57), `seat` (`c`, `h`), `bow_length`, `bow_hair`, `source`.

### `hands`

`L` and `R` are always the player's physical left and right hand. In a right-handed file `L.role` is `"stop"` (the stopping hand) and `R.role` is `"bow"`; in a left-handed file they swap. Each has `digits` (stopping hand: index, middle, ring, little, thumb; bow hand: thumb, index), `tips` (base64 int16, per frame and digit xyz, divide by 10000), `targets` (the planned point of each digit, same layout: for a stop, where the string is; for a pluck, where the free fingertip aims) and `miss_mm` (base64 int16 per frame and digit, divide by 10).

### `events`

`{t, hand, kind, string, finger, pos, note, target, miss_mm, ok, artic, ...}`. `hand` is the physical hand that acts. Stopping-hand kinds: `stop` (a finger down on a string at a semitone; `pos` is the frame, `b1` or `b2`; `standin: true` when it is a stand-in pitch, never scored), `release`, `shift`. Bow-hand kinds: `stroke_start`, `stroke_end` (a slur is one pair, `len_m` the stroke's length, `notes` how many it carries), `crossing`, and `change` (a later note of a slur: the finger changes under the moving bow). v7 adds `pluck` (`digit` index or thumb, `pull_mm`), `snap` (the Bartok pinch), `knock` (`spot`: `top_a`, `top_b`, `top_d`, `rib`) and `switch` (an arco to pizzicato or knock switch: `available_s`, `needed_s`, `ok` false when too fast). `artic` is the family the unit was played with.

### `notes` and `notes_columns`

One row per source note that reached the player: `[t, midi, velocity, string, finger, articulation, slur_group, vibrato_hz, dur, hand_mode, hand_orn, cut_reason]`. `string` is `C G D A`; `finger` 0 is an open string; `articulation` is a canonical name (`detache`, `legato`, `staccato`, `accent`, `portato`, `martele`, `spiccato`, `sautille`, `accent_swerve`, `sforzando`, `fortepiano`, `ricochet`, `col_legno_battuto`, `col_legno_tratto`, `sul_tasto`, `sul_ponticello`, `tremolo`, `tremolo_measured`, ...); `slur_group` is 0 for a note that is its own bow, else the id its bow shares; `vibrato_hz` is the planned rate (0 none); `dur` is seconds; `hand_mode` is `arco`, `pizz` (index), `pizz_thumb`, `bartok`, `lhpizz` (left-hand pizzicato), `knock_tip`, `knock_knuckle` or `skip` (cut); `hand_orn` is `trill`, `mordent`, `grace`, `slide` or empty; `cut_reason` names why a note was cut. A knock has no pitch: its row is a nominal midi 36 with string `""`.

### `meta`

`test`, `case`, `scale`, `handedness`, `piece`, `source` (the score and bars), `bow_hand`, `stop_hand`, `seat_fit`, `summary` (the bow numbers: reach, wrist clamp frames, pronation range, bow speed, the usable hair per string), `frames_used` (left-hand frames as `string/b<semitone of finger 1>`), `units` (one row per bow unit: kind, direction, hair range, length, speed, requested length and whether the budget clipped it, plus the numbers of its family: lift, bounce heights, stroke rate), `bow5` (per unit: contact range, tilt, lift, wrist path, clamp frames, reach, per-joint speed against its cap), `cut_notes` and `cuts_by_reason` (every cut note against its source note, with the stand-in pitch when there is one), `gate_log` (the finger-speed gate's passes), `freeze` (static spans), `artic_counts`, `vibrato_planned` and `vibrato` (planned and measured rate, knuckle, wrist and tip half-width, tip miss), `hand_modes`, `hand_gestures` (per pluck or knock: time, velocity, string or spot, the wrist's posture, pull and hover in mm), `hand_switches`, `hand_orn`, `hand_lhpizz`, `hand_postures`, `hand_stats`, `artic_motion`, `zones` (the usable hair per string), `bars` (labels of the made-up phrases).

## Note list (the solver's input)

`{key, title, notes, lead, tail, vibrato, bars?, piece?, source?}`. `key` and `title` may hold `{h}`, `{lab}` and `{sc}` which the solver fills (hand, size label, scale). `lead` and `tail` are seconds of rest before the first and after the last note (0.8 and 1.0). `vibrato` false turns vibrato off. A note: `{t0, t1, b0, midi, vel, artic, src, slur, slur_pos, mode, ...}`: times in seconds, `b0` the start in quarter notes, `midi` (null for a knock), `vel` 1 to 127, `artic` the articulation name, `src` where it was read (`xml`, `channel`, `program`, `keyswitch`, `cc`, `trackname`, `inferred`, `spec`), `slur` a group id or null, `mode` as in `hand_mode`, and optionally `orn: {type: trill|mordent|grace|slide, to, dur}`, `fing: [frame, finger]` (the frame base b, 1 or 2, and the finger) to force a fingering and `spot` for a knock. The bundled ones are in `presets/sources/`.

A MIDI file can carry its articulation through a map (`--artic-map`): a YAML file with `channels` (1 to 16 to a name), `programs` (GM program to a name), `keyswitches` (note numbers or names such as `C0` to a name), `ks_below` (notes below this are labels), `cc` (`{controller: {lo-hi: name}}`) and `track_names` (`[[regex, name]]`). `musescore_gm` and `brso_articulate_example` ship in `src/strings_midi2motion/data/maps/`.

## Stats JSON

`NAME.stats.json`: the solve's numbers: `bow` (reach, wrist clamp frames, pronation range, hair zones), `strokes_ok` of `n_strokes`, `stops_ok` of `n_stops`, `plucks_ok` of `n_gestures`, `n_notes`, `notes_cut` with `cuts_by_reason`, `finger_miss_max_mm`, collision runs and the deepest penetration, the checks, `gate_log`, `freeze`, `finger_speed_max` (against its cap), switches, gestures, ornaments, vibrato, and `seconds`.

## Preset manifest (`web/public/presets/manifest.json`)

`{schema: "strings-midi2motion/presets/1", version, presets: [...]}`. A preset: `id`, `title`, `kind` (`showcase`, `scale`, `excerpt`, `stress`), `motion` (a path relative to the manifest), `handedness`, `notes` (what it is, in words), `artic` (counts by articulation), `vibrato`, `synthetic` (a made-up phrase), `licence`, `credit`, `planner` (which round's planner made it). `presets/presets.json` adds `source` (`score`, `spec` and the arguments that cut the window) for each.
