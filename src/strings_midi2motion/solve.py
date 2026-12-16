"""solve.py: a score or MIDI window -> a cellist's performance (`cello.motion/1`, docs/formats.md), solved at the ADOPTED round-6 settings (frozen).

    from strings_midi2motion.solve import spec_from_score, solve_spec
    spec = spec_from_score("quartet.mxl", part="cello", mvt=2, bars=(111, 116))          # or a .mid: track=1, bars=(1, 6), bpb=4
    stats = solve_spec(spec, "clip.motion.json", hand="right", scale="3q")

A `spec` is the planner's input: a list of notes (`t0`, `t1` seconds, `midi`, `vel`, `artic`, `slur`, `mode`, ...) plus a title; a `.json` spec can also be solved as it is (the bundled presets keep theirs in presets/sources/).
The chain is the lab's own, vendored unchanged in `solver/` and `rig/` (`solver/build6.py` is the one planner: bow plan with the swivel plan on, the hand pieces, the finger-speed limiter, the posture banks).
One solve is one process (1 to 3 GB, CPU only, minutes for a few bars): run it under a memory cap.
"""
import json, os, pathlib, shutil, sys, tempfile

HERE = pathlib.Path(__file__).resolve().parent
for _d in (HERE / "solver", HERE / "rig"):
    if str(_d) not in sys.path: sys.path.insert(0, str(_d))
sys.dont_write_bytecode = True

SCALES = {"3q": 0.93}                     # the only cello size with a fitted seat (the real 3/4); docs/limits.md
MAX_SECONDS = 90.0                        # a window longer than this needs --long (solve in windows: the lab never solved a whole piece in one go)


def _maps(name):
    if name is None: return None
    p = pathlib.Path(name)
    if p.exists(): return str(p)
    q = HERE / "data" / "maps" / (name if name.endswith(".yaml") else name + ".yaml")
    if q.exists(): return str(q)
    sys.exit(f"--artic-map {name}: not a file and not a bundled map (bundled: musescore_gm, brso_articulate_example)")


def parse_bars(s):
    if s is None: return None
    if isinstance(s, (tuple, list)): return int(s[0]), int(s[1])
    a, _, b = str(s).partition("-"); return int(a), int(b or a)


def spec_from_score(path, *, part="cello", track=None, bars=None, mvt=1, bpb=4.0, bpm=None, artic_map=None, vibrato=True, name=None, title=None, chords="top"):
    """a `.mxl` / `.xml` / `.musicxml` (part = a name fragment or id; mvt = movement for multi-movement files; bars = real bar numbers of that movement, 1-based, inclusive) or a `.mid`
    (track = index or name fragment; bars = (first, last) with `bpb` quarter notes a bar, the file's own tempo) -> the planner's spec. One voice: the top note of every onset, a second voice
    that overlaps it is dropped, and what is dropped is counted in spec['audit'] (the solver plays one line). chords="roll" plays each chord as a broken chord (wlib.to_spec)."""
    import wlib as W
    path = pathlib.Path(path); name = name or path.stem; bars = parse_bars(bars); mapf = _maps(artic_map)
    if path.suffix.lower() in (".mxl", ".xml", ".musicxml"):
        ns, meta = W.load(str(path), part=part)
        if bars is None:
            rows = [r for r in W.mvt_bars(meta) if r[0] == mvt]
            if not rows: sys.exit(f"{path.name}: no movement {mvt}")
            bars = (rows[0][1], rows[-1][1])
        sel, rng, nb = W.window_xml(ns, meta, mvt, *bars)
        where = f"{path.name}, part {part}, mvt {mvt}, bars {bars[0]}-{bars[1]}"
    else:
        ns, meta = W.load(str(path), track=(int(track) if str(track).lstrip("-").isdigit() else track) if track is not None else None, mapfile=mapf)
        end = max((n["b1"] for n in ns), default=0.0)
        rng = ((bars[0] - 1) * bpb, bars[1] * bpb) if bars else (0.0, end)
        sel, _ = W.window_beats(ns, *rng)
        where = f"{path.name}, track {track}, bars {bars[0]}-{bars[1]} ({bpb:g} quarter beats a bar)" if bars else f"{path.name}, track {track}, the whole file"
    sel = [n for n in sel if n["midi"] is not None]
    if not sel: sys.exit(f"{where}: no notes in that window")
    if bpm:                                       # a score with no tempo mark reads at 120 or the first mark: rescale to the asked bpm (constant tempo only)
        first = (meta.get("tempos") or [(0, 120.0)])[0][1] if meta.get("tempos") else 120.0
        f = float(first) / float(bpm)
        for n in sel: n["t0"] *= f; n["t1"] *= f
    label = title or f"{name}: {where}"
    spec, audit = W.to_spec(sel, rng, name, name, label, label, where + ("; tempo set to %g bpm" % bpm if bpm else "; the file's own tempo"), vibrato=vibrato, chords=chords)
    spec["key"] = name; spec["title"] = label + " ({h}, {sc} cello)"; spec["audit"] = {k: v for k, v in audit.items() if not k.startswith(("orig_", "midi_by"))}
    spec["bars"] = [dict(label=name, t0=spec["notes"][0]["t0"], t1=spec["notes"][-1]["t1"])]
    return spec


def duration(spec):
    return spec["notes"][-1]["t1"] - spec["notes"][0]["t0"]


def solve_spec(spec, out, *, hand="right", scale="3q", long=False, verbose=True):
    """solve a spec -> `out` (NAME.motion.json) and NAME.stats.json beside it. Returns the stats dict. Never overwrites."""
    out = pathlib.Path(out)
    if scale not in SCALES: sys.exit(f"--scale {scale}: only {', '.join(SCALES)} has a fitted seat (see docs/limits.md)")
    if hand not in ("right", "left"): sys.exit("--hand is right or left (the bow hand)")
    stem = out.name[:-len(".motion.json")] if out.name.endswith(".motion.json") else out.name[:-len(".json")]
    sout = out.with_name(stem + ".stats.json")
    for p in (out, sout):
        if p.exists(): sys.exit(f"{p} exists: nothing is overwritten (choose a new name)")
    if duration(spec) > MAX_SECONDS and not long: sys.exit(f"the window is {duration(spec):.0f} s: solve in windows of at most {MAX_SECONDS:.0f} s (--bars), or pass --long if you accept the time and memory")
    out.parent.mkdir(parents=True, exist_ok=True)
    import build6 as B6
    spec = dict(spec); spec["key"] = stem; spec.setdefault("title", stem + " ({h}, {sc} cello)")
    with tempfile.TemporaryDirectory(prefix="strings_midi2motion_") as td:
        B6.OUTW = pathlib.Path(td)
        stats = B6.build(spec, SCALES[scale], hand == "left", verbose=verbose)
        mo = json.load(open(pathlib.Path(td) / f"{stem}.motion.json"))
        mo["library"] = dict(name="strings-midi2motion", version=__import__("strings_midi2motion").__version__, schema="cello.motion/1", planner="build6 (round 6)")
        json.dump(mo, open(out, "w"), separators=(",", ":"))
        shutil.move(str(pathlib.Path(td) / f"{stem}.stats.json"), sout)
    return stats
