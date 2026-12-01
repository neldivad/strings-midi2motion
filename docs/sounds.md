# Sounds

The page can play a clip with real cello samples. The sound is a **checking aid**: it lets you hear that the bow lands when the note starts and that a plucked note sounds when the finger lets go. It is not a rendering of the cellist's tone.

## What plays

Two CC0 sample libraries, both free to ship:

| library | licence | what we use | credit |
|---|---|---|---|
| [Karoryfer x bigcat cello](https://github.com/sfzinstruments/karoryfer-bigcat.cello): one solo cello, one player, close-miked and dry | CC0 1.0 | sustain (4 dynamic layers p, mp, mf, f; 2 round robins), staccato (4 layers; 3 to 4 round robins), pizzicato (1 layer; 4 round robins), 12 knocks on the body | Kamila Borowiak (player), Karoryfer Samples |
| [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) cello **section** (an ensemble, not a solo): Versilian Studios | CC0 1.0 (its Readme asks for credit and that the samples are not sold as such) | spiccato (2 velocity layers, 2 round robins) and tremolo (2 layers) | Versilian Studios LLC |

The page's credit line, shown under the sound bar and in each clip card: *Cello sounds: Karoryfer x bigcat (CC0), VSCO 2 Community Edition by Versilian Studios (CC0)*. Both libraries' licence texts ship beside the samples (`web/public/sounds/<library>/LICENSE`, with the VSCO Readme).

## What was cut, and how big it is

The sources were 315 MiB (328 MB) of 24-bit WAV (137 + 178 MiB). `tools/cut_sounds.py` keeps what the page can play and compresses it:

| step | size |
|---|---|
| both libraries as downloaded (WAV, with their SFZ programs and instrument files) | 328 MB |
| cut to the articulations, layers, round robins and pitch zones the page reads (WAV) | 155.9 MB |
| compressed: mono MP3, 44.1 kHz, LAME VBR quality 3 | **8.4 MB** in 378 files (bigcat 6.6 MB, VSCO 1.8 MB) |

What stays, from each library's `map.json` and `web/src/engine/sounds.ts` (the only code that reads them): bigcat sustain, staccato and pizzicato and the knocks `stuk01` to `stuk12`; VSCO spiccato and tremolo. What goes: bigcat's harmonics recordings and knocks 13 to 17, VSCO's sustain-with-vibrato and pizzicato sets (the page uses bigcat for those), and every pitch zone whose range starts above MIDI 66 (the cellist plays first position, C2 to D4, plus ornaments; a higher note would take the nearest zone, pitched). The library's SFZ programs, Kontakt files and instrument banks are not shipped. Each `map.json` was rewritten for the kept files and says so.

**Format: MP3.** Every major browser decodes MP3 (`decodeAudioData`), where Ogg Vorbis, which the drum app's kit uses, was not decoded by Safari until recently. Mono, because the page pans nothing (the VSCO section was stereo). Files sit in folders by articulation, layer and octave (`sustain/p/o3/`) so no folder holds more than 20.

**Fades.** The samples have no loop points and end loud: a sustain is 4 to 6.6 s and stops abruptly. The page picks a take that is long enough for the note (`need` in the bank's `pick`) and fades every voice in and out itself (a 6 ms fade-in and a 40 ms release for a sustain, equal-power curves), so nothing runs to the end of a file in play. As a safety net the long samples (sustain, tremolo) also carry a 30 ms fade-out written into the file, so a note that does reach the end of its take does not click. No compressor and no processing beyond one static gain per sample, measured from the sample's own level, so the level follows the note's velocity.

## How the page makes each articulation sound

One table, in `web/src/engine/sounds.ts`: a note's articulation label picks a **voice**, a recipe of one or more sample parts through filters and an envelope.

| articulation | what plays | real or approximated |
|---|---|---|
| detache, sustain, tenuto, legato, espressivo, portato | bigcat sustain by velocity layer. In a slur the next note skips the attack (it starts 0.35 s into its sample) and crossfades in over 90 ms while the previous one fades out | real recording; the legato is our crossfade (no recorded transitions) |
| any of those with vibrato | the same with a pitch wobble at the file's vibrato rate (clamped 4.5 to 7.5 Hz), 24 cents, 0.12 s delay | a wobble on a vibrato-free recording |
| staccato, staccatissimo | bigcat staccato by layer, cut short, 0.12 s release | real |
| spiccato | VSCO spiccato, length from the gap to the next note | real, but a section |
| sautille, ricochet | the same spiccato, softer and cut to the bounce gap | approximation |
| accent, marcato, martele | bigcat staccato (loud layer) plus the loud sustain, the body easing down after 0.12 s | layered, the library's own marcato recipe |
| sforzando, fortepiano | staccato plus a body that drops to 7 % (sforzando) or hands over to the soft layer (fortepiano) | layered with an envelope |
| tremolo | VSCO tremolo | real, but a section |
| measured tremolo | one short staccato per stroke, at the file's stroke times | re-triggered (no solo tremolo recording) |
| pizzicato (index), thumb | bigcat pizzicato; velocity sets the level and the brightness (a low-pass); thumb is rounder | real, plus a filter |
| Bartok | pizzicato plus a short knock, high-passed | layered snap |
| left-hand pizzicato | pizzicato, quieter and duller, sounding when the finger leaves | filter |
| knocks | bigcat body knocks, chosen by the spot (top plate or rim) and the fingertip or knuckle | real |
| col legno | a 50 ms pizzicato at pitch plus a knock (battuto); a thin filtered sustain plus a noise bed (tratto) | approximation |
| sul tasto, sul ponticello, flautando | sustain through filters (darker; brighter and glassy; thin) | filters |
| trill, mordent, grace, slide, harmonics, anything unknown | a plain sustain; listed once in the console and in the sound bar's tooltip | not sounded as ornaments |

**Timing.** The sound bar has three sources. *MIDI* plays the notes as written. *Performance* plays **when the motion made the sound**: the bow landing on the string (spiccato, sautille, ricochet, col legno battuto, measured tremolo use the rising edge of the hair's contact), the stroke start for a bowed note, the finger's stop where there is no stroke, the pluck, snap or knock event. A note nobody played is silent in Performance, so a cut note is audible as a hole. *Stack* plays both, MIDI on the left and Performance on the right. At half or quarter speed the note lengths stretch and the samples do not.

## What it cannot do

No real legato transitions, no solo-cello tremolo or spiccato (the section stands in), no sul ponticello, sul tasto or col legno recordings (filters stand in), no harmonics, no tone that follows bow pressure or bow position. A physical model of a bowed string would be the route to the last of these. Philharmonia Orchestra's samples have the widest articulation list but their licence forbids making them available as samples, so they cannot ship.

## Rebuilding the samples

The sources are not in this repository. Download both libraries (CC0) into a folder as `bigcat_cello/` and `vsco2ce_cello/` (the repositories' own layout: `Samples/` and `samples/`), then `python tools/cut_sounds.py SOURCE web/public/sounds`. `tools/source_maps/` holds the map of each library's original files that the cut reads. It needs ffmpeg on the path (or the `imageio-ffmpeg` wheel).
