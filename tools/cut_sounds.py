#!/usr/bin/env python3
"""cut_sounds.py: cut the two CC0 sample libraries down to what the page plays and compress them (how web/public/sounds/ was made; the sources are not in this repo).

    python tools/cut_sounds.py SOUNDS_SRC web/public/sounds        # SOUNDS_SRC holds bigcat_cello/ and vsco2ce_cello/ as downloaded (their Samples/ or samples/ folders, LICENSE and readme)

tools/source_maps/<library>.map.json lists the original files of each library by pitch zone, velocity layer and round robin (what the page reads); the cut rewrites it for the files it keeps.

What stays, from each library's map.json and web/src/engine/sounds.ts (the only code that reads them):
  Karoryfer x bigcat solo cello: sustain, staccato and pizzicato (every velocity layer and round robin) and the knocks stuk01-12;   VSCO 2 CE cello section: spiccato and tremolo.
  Only the pitch zones that can sound: the player's notes are first position (C2 to D4) plus ornaments, so every zone whose range starts at MIDI 66 or lower (a higher note takes the nearest zone, pitched).
  Not used by the page, so dropped: bigcat harmonics, noises 13-17, the VSCO sustain-vibrato and pizzicato sets, every zone above MIDI 66.
Format: MP3, mono, 44.1 kHz, LAME VBR q3 (every major browser decodes MP3; the drum app's kit uses Ogg Vorbis, which Safari did not decode until recently). Long samples (the ones with no loop point) get a 30 ms
fade-out written into the file so a note that runs to the end of its take does not click; the page's own envelopes (fade-in, release) stay in sounds.ts. Needs ffmpeg (on PATH, or the imageio-ffmpeg wheel).
"""
import json, pathlib, shutil, subprocess, sys

MAX_LO = 66
KEEP = {"bigcat_cello": ("sustain", "staccato", "pizzicato"), "vsco2ce_cello": ("spiccato", "tremolo")}
LONG = ("sustain", "tremolo")
FADE_S = 0.03


def ffmpeg():
    exe = shutil.which("ffmpeg")
    if exe: return exe
    try:
        import imageio_ffmpeg; return imageio_ffmpeg.get_ffmpeg_exe()
    except ImportError: sys.exit("ffmpeg not found (install it, or pip install imageio-ffmpeg)")


def encode(ff, src, dst, fade_at=None):
    dst.parent.mkdir(parents=True, exist_ok=True)
    af = ["-af", f"afade=t=out:st={fade_at - FADE_S:.3f}:d={FADE_S}"] if fade_at else []
    subprocess.run([ff, "-v", "error", "-y", "-i", str(src), "-ac", "1", "-ar", "44100", *af, "-c:a", "libmp3lame", "-q:a", "3", str(dst)], check=True)


def duration(ff, src):
    r = subprocess.run([ff, "-i", str(src)], capture_output=True, text=True).stderr
    t = r.split("Duration:")[1].split(",")[0].strip().split(":"); return float(t[0]) * 3600 + float(t[1]) * 60 + float(t[2])


def main(src, out):
    src, out = pathlib.Path(src), pathlib.Path(out); ff = ffmpeg(); before = after = 0
    for lib, arts in KEEP.items():
        m = json.load(open(pathlib.Path(__file__).resolve().parent / "source_maps" / f"{lib}.map.json")); base = src / lib; o = out / lib; arts_out = {}
        for art in arts:
            A = m["articulations"][art]; zones = [z for z in A["zones"] if z["lo_midi"] <= MAX_LO]
            for z in zones:
                for L in z["layers"]:
                    new = []
                    for f in L["round_robin"]:
                        rel = pathlib.Path(art) / (L["layer"] or "one") / f"o{z['root_midi'] // 12}" / (pathlib.Path(f).stem + ".mp3")   # <= 20 files in a folder
                        encode(ff, base / f, o / rel, duration(ff, base / f) if art in LONG else None); new.append(rel.as_posix()); before += (base / f).stat().st_size
                    L["round_robin"] = new
            arts_out[art] = dict(A, zones=zones)
        if lib == "bigcat_cello":
            files = []
            for n in range(1, 13):
                f = f"Samples/noises/stuk{n:02d}.wav"; rel = f"noises/stuk{n:02d}.mp3"; encode(ff, base / f, o / rel); before += (base / f).stat().st_size; files.append(dict(file=rel, duration_s=round(duration(ff, base / f), 3)))
            arts_out["knocks_noises"] = dict(m["articulations"]["knocks_noises"], files=files, note="12 short body or bow knocks (stuk01-12), mono MP3")
        mo = dict(m, articulations=arts_out, format="MP3 mono 44.1 kHz (cut and compressed by tools/cut_sounds.py from the library's original files)", base_dir=lib)
        json.dump(mo, open(o / "map.json", "w"), indent=1)
        for f in ("LICENSE", "readme.txt", "Readme.txt"):
            if (base / f).exists(): shutil.copyfile(base / f, o / f)
    after = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"source files used {before / 1e6:.1f} MB -> {after / 1e6:.1f} MB written to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3: sys.exit(__doc__)
    main(*sys.argv[1:])
