"""cli.py: the `strings-midi2motion` command.

    strings-midi2motion solve IN.mxl|IN.mid|IN.json [--part cello | --track N] [--mvt N] [--bars A-B] [--bpb 4] [--bpm N] [--hand right|left] [--scale 3q] -o NAME.motion.json
    strings-midi2motion serve [--port 8827]                    (a local server of the built page web/dist + web/public, 127.0.0.1 only)
    strings-midi2motion presets list | build [--only ID ...] [--out DIR] [--jobs 2]
"""
import argparse, json, os, pathlib, sys

from . import __version__


def _solve(a):
    from .solve import spec_from_score, solve_spec
    path = pathlib.Path(a.score)
    if not path.exists(): sys.exit(f"{path}: not found")
    if path.suffix.lower() == ".json": spec = json.load(open(path))
    else: spec = spec_from_score(path, part=a.part or "cello", track=a.track, bars=a.bars, mvt=a.mvt, bpb=a.bpb, bpm=a.bpm, artic_map=a.artic_map, vibrato=not a.no_vibrato, chords=a.chords)
    if "audit" in spec:
        au = spec["audit"]; print(f"read {au['notes_in']} notes in the window: {au['kept']} go to the solver ({au.get('rolled_chord', 0)} of them rolled chord members), {au['dropped_chord']} chord members and {au['dropped_voice']} second-voice notes are left out (one line is played)")
    st = solve_spec(spec, a.out, hand=a.hand, scale=a.scale, long=a.long)
    print(json.dumps(dict(bow_units=f"{st['strokes_ok']}/{st['n_strokes']}", stops=f"{st['stops_ok']}/{st['n_stops']}", gestures=f"{st['plucks_ok']}/{st['n_gestures']}", notes=st["n_notes"], notes_cut=st["notes_cut"], cuts_by_reason=st["cuts_by_reason"], seconds=st["seconds"])))
    print(f"wrote {a.out}")


def web_dir(explicit=None):
    cands = [explicit, os.environ.get("STRINGS_MIDI2MOTION_WEB"), pathlib.Path(__file__).resolve().parents[2] / "web"]
    for c in cands:
        if c and (pathlib.Path(c) / "dist" / "index.html").exists(): return pathlib.Path(c).resolve()
    sys.exit("web/ not found: run from a clone of the repo (pip install -e .), or pass --web DIR / set STRINGS_MIDI2MOTION_WEB")


def _serve(a):
    from .serve import run
    run(web_dir(a.web), port=a.port)


def _presets(a):
    from . import presets as P
    defs_path = pathlib.Path(a.defs) if a.defs else pathlib.Path(__file__).resolve().parents[2] / "presets" / "presets.json"
    if a.sub == "list": P.list_(defs_path)
    else: P.build(defs_path, a.out or (web_dir(a.web) / "public" / "presets"), only=a.only, jobs=a.jobs, mem=a.mem)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="strings-midi2motion", description="a score or MIDI file -> an android cellist's motion (cello first)")
    ap.add_argument("--version", action="version", version=f"strings-midi2motion {__version__}")
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("solve", help="solve one window of a score (one process, 1-3 GB, minutes: run it under a memory cap)")
    s.add_argument("score", help=".mxl / .xml / .musicxml, .mid, or a .json note list (presets/sources/)")
    s.add_argument("--part", help="MusicXML: the part (a name fragment or id; default cello)"); s.add_argument("--track", help="MIDI: the track (index or name fragment)")
    s.add_argument("--mvt", type=int, default=1, help="MusicXML: the movement (default 1); --bars are the movement's own bar numbers")
    s.add_argument("--bars", help="FIRST-LAST, real bars, 1-based, inclusive (default: the whole movement / file; solve in windows of a few bars)")
    s.add_argument("--bpb", type=float, default=4.0, help="MIDI: quarter notes per bar (default 4)")
    s.add_argument("--bpm", type=float, help="MusicXML with no tempo mark: the tempo to play it at (default: the score's, else 120)")
    s.add_argument("--artic-map", help="MIDI: an articulation map (a yaml file, or musescore_gm / brso_articulate_example); see docs/formats.md")
    s.add_argument("--no-vibrato", action="store_true", help="no vibrato on long notes")
    s.add_argument("--chords", default="top", choices=("top", "roll"), help="score/MIDI chords: play the top note only (default) or roll them as broken chords, lowest note first, in one bow")
    s.add_argument("--hand", default="right", choices=("right", "left"), help="the bow hand: a right-handed player (default) or a left-handed one (a mirrored setup)")
    s.add_argument("--scale", default="3q", help="the cello size (only 3q, the real 3/4, has a fitted seat)")
    s.add_argument("--long", action="store_true", help="allow a window over 90 s")
    s.add_argument("-o", "--out", required=True, help="motion JSON path (NAME.motion.json); NAME.stats.json is written next to it; nothing is overwritten")
    s.set_defaults(fn=_solve)
    v = sp.add_parser("serve", help="serve the page (web/dist + web/public) on 127.0.0.1 (local use only)")
    v.add_argument("--port", type=int, default=8827); v.add_argument("--web", help="the web folder (default: the repo's web/)")
    v.set_defaults(fn=_serve)
    pr = sp.add_parser("presets", help="the bundled presets"); ps = pr.add_subparsers(dest="sub", required=True)
    ps.add_parser("list", help="list the presets").set_defaults(fn=_presets)
    b = ps.add_parser("build", help="re-solve the round-6 presets from their frozen note lists (skips the ones already there)")
    b.add_argument("--only", nargs="*"); b.add_argument("--out", help="output folder (default web/public/presets)"); b.add_argument("--web"); b.add_argument("--jobs", type=int, default=1)
    b.add_argument("--mem", default="4G", help="memory cap per solve via systemd-run, when available ('' = none)"); b.set_defaults(fn=_presets)
    for x in (ps.choices["list"], b): x.add_argument("--defs", help="the preset list (default presets/presets.json)")
    a = ap.parse_args(argv); a.fn(a)


if __name__ == "__main__":
    main()
