# Licences of the bundled scores and presets

The code is GPL-3.0-or-later (see `../LICENSE`). The scores below are third-party works with their own terms; a preset's motion file is a derivative of its score (and of the code), so it carries the score's licence. The stress and excerpt presets say which score they come from in `presets.json` (`source.score`) and in the page's clip card.

| file in `scores/` | work | licence | source | presets |
|---|---|---|---|---|
| `sq11738245_tchaikovsky1.mxl` | Tchaikovsky, String Quartet No. 1 in D, Op. 11 (cello part used) | CC0 1.0 | OpenScore String Quartets project, musescore.com/openscore-quartets (score id 11738245) | legato and staccato excerpts; stress: running 16ths, chords |
| `sq8482283_ravel.mxl` | Ravel, String Quartet in F (cello part) | CC0 1.0 | OpenScore String Quartets (score id 8482283) | measured-tremolo excerpt; stress: pizzicato, tremolo, all-pizzicato probe |
| `sq10675759_borodin2.mxl` | Borodin, String Quartet No. 2 in D (cello part) | CC0 1.0 | OpenScore String Quartets (score id 10675759) | tremolo excerpt; stress: leaps, Notturno |
| `sq8661306_debussy.mxl` | Debussy, String Quartet in G minor, Op. 10 (cello part) | CC0 1.0 | OpenScore String Quartets (score id 8661306) | stress: pizzicato chords, mixed articulations, all-pizzicato probe |
| `bwv1007-1.mid` | J. S. Bach, Cello Suite No. 1 in G, BWV 1007, Prelude | public domain | Mutopia Project, piece id 517 (Schirmer, 1916) | stress: string-crossing arpeggios |
| `cellosuite3-1.mid` | J. S. Bach, Cello Suite No. 3 in C, BWV 1009, Prelude | public domain | Mutopia Project, piece id 890 (Bach-Gesellschaft edition) | stress: runs into the upper register |
| `cadenza.mid` | C. Brey, cadenza for Haydn's Cello Concerto in D, 1st movement | public domain | Mutopia Project, piece id 231 | stress: runs, high positions, leaps |
| `bwv-1012-1.mid` | J. S. Bach, Cello Suite No. 6 in D, BWV 1012, Prelude | **Creative Commons Attribution-ShareAlike 3.0** | Mutopia Project, Mutopia-2008/07/30-1494 (Bach-Gesellschaft Edition 1879, Band 27); typeset by Hajo Dezelski, LilyPond 2.11.54 | stress: high positions (`stress_bach6_prelude_b20-25_right_3q_v002`) |

The OpenScore scores are CC0 (`scores/CC0-1.0.txt` is the legal text); OpenScore asks for no credit, and we give it. The Mutopia files are MIDI renders of the LilyPond scores and carry no articulation, so the reader infers it and flags every note it labels so.

## CC BY-SA 3.0: the Bach Suite 6 prelude

Credit: *J. S. Bach, Cello Suite VI, BWV 1012, Prelude. Typeset by Hajo Dezelski for the Mutopia Project (mutopiaproject.org), Mutopia-2008/07/30-1494, Creative Commons Attribution-ShareAlike 3.0.* The file `scores/bwv-1012-1.mid`, the note list `sources/stress/bach6_prelude_b20-25.spec.json` and the motion file `../web/public/presets/stress/stress_bach6_prelude_b20-25_right_3q_v002.motion.json` are adaptations of it: if you redistribute them, keep this credit and share them under CC BY-SA 3.0 (https://creativecommons.org/licenses/by-sa/3.0/). The rest of the app is not an adaptation of it: the share-alike applies to these three files, not to the code.

## What is not here

Presets and tests use public scores only.

## Sounds

The two sample libraries are CC0; their licence texts are in `../web/public/sounds/*/LICENSE`. See `../docs/sounds.md`.
