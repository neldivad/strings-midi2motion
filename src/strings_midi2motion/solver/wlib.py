#!/usr/bin/env python3
"""wlib.py (stress round, strings-stress-v1): load a cello part from MusicXML or MIDI, tag notes, cut a window by bars. No planner code here.
    python tools/stress/wlib.py bars <file> [mvt|track] [bpb] [bpm]     # per-bar table (notes, range, notes/s, share in first position, chord members, articulation counts)
Windows are cut from the WHOLE part: every note of every voice (chord members included) is kept in `all_notes`; the planner's input keeps the top voice per onset (like span_find.cut) and the dropped members are counted as cut: 'double stop'."""
import json, pathlib, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import artic_read as A
FIRST = {o + m for o in (36, 43, 50, 57) for m in range(0, 6)}      # what the planner can place: open string + m 1..5 above it on one string (VOC_B = (1, 2))
IN_RANGE = lambda midi: any(0 <= midi - o <= 5 for o in (36, 43, 50, 57))


def load(path, kind=None, track=None, mapfile=None, bpm=None, part="cello"):
    """-> notes (artic merged, inferred), meta. MusicXML: part 'cello'. MIDI: track index/name filter."""
    p = str(path)
    if p.lower().endswith((".mxl", ".xml", ".musicxml")):
        ns, meta = A.read_musicxml(p, part); A.xml_slur_legato(ns); A.infer(ns); meta["kind"] = "xml"
        meta["bars"] = [dict(num=m[0], b0=m[1], len=m[2]) for m in meta["measures"]]
        return ns, meta
    ns = A.read_midi(p, mapfile); meta = dict(kind="midi", file=pathlib.Path(p).name)
    smf = A.parse_smf(p); meta["ppq"] = smf["ppq"]; meta["tracks"] = [(i, t["name"], sum(1 for e in t["events"] if e[1] == "on")) for i, t in enumerate(smf["tracks"])]
    if track is not None:
        ns = [n for n in ns if (n["track"] == track if isinstance(track, int) else (track in (n["track_name"] or "")))]
    A.infer(ns)
    return ns, meta


def mvt_bars(meta):
    """measure list -> [(mvt, number, b0, len)] for MusicXML (a movement restarts when the bar number falls back to <= 1)"""
    out = []; k = 1; prev = -1
    for m in meta["measures"]:
        try: v = int(m[0])
        except ValueError: v = prev + 1
        if v <= prev and v <= 1: k += 1
        prev = v; out.append((k, v, m[1], m[2]))
    return out


def window_xml(ns, meta, mvt, m0, m1):
    rows = [r for r in mvt_bars(meta) if r[0] == mvt and m0 <= r[1] <= m1]; b0 = rows[0][2]; b1 = rows[-1][2] + rows[-1][3]
    return [n for n in ns if b0 <= n["b0"] < b1], (b0, b1), len(rows)


def window_beats(ns, b0, b1):
    return [n for n in ns if b0 - 1e-6 <= n["b0"] < b1 - 1e-6], (b0, b1)


ROLL_S = 0.10                                       # chords="roll": each lower chord member sounds this long (at most a quarter of the chord's length shared out), the top note follows in the same bow


def to_spec(w, rng, name, key_piece, title, piece, source, lead=0.8, tail=1.0, vibrato=True, expand_measured=True, chords="top"):
    """planner spec from window notes: one voice (the top note per onset; a note that starts inside a longer one and overlaps it by > 40 % of its own length is a second voice: the lower of the two goes), times rebased to `lead`.
    chords="roll" plays a chord as a broken chord (round 7, after OpenPiano's idea of splitting what one hand cannot hold at once): its distinct lower members, lowest first, each for ROLL_S,
    slurred into the top note's bow, which then sounds to the end of the chord. chords="top" (the default) keeps the top note only and counts the members as dropped.
    `orig` = index of the note in the window's full list (sorted by onset, pitch): a measured tremolo expands to 16ths (as tools/artic/bow_excerpts.py does by hand) and all its pieces carry one `orig`.
    Returns spec, audit (every note of the window, with the reason a note is dropped before the planner sees it)"""
    w = sorted(w, key=lambda n: (n["b0"], n["midi"])); oid = {id(n): i for i, n in enumerate(w)}; top = {}
    for n in w:
        key = round(n["b0"], 3)
        if key not in top or n["midi"] > top[key]["midi"]: top[key] = n
    cand = sorted(top.values(), key=lambda n: n["b0"]); keep = []; cid = {id(c) for c in cand}; dr_chord = [n for n in w if id(n) not in cid]; dr_voice = []
    for n in cand:
        if keep and n["t0"] < keep[-1]["t1"] - 0.04 and (keep[-1]["t1"] - n["t0"]) > 0.4 * (n["t1"] - n["t0"]):
            if n["midi"] > keep[-1]["midi"]: dr_voice.append(keep.pop()); keep.append(n)
            else: dr_voice.append(n)
        else: keep.append(n)
    t_first = keep[0]["t0"]; out = []; dset = {id(c) for c in dr_chord}; rolled = []
    for n in keep:
        art = n["artic"] or "sustain"; vel = n["vel"] + (10 if art in ("accent", "marcato") else 0)
        base = dict(b0=round(n["b0"] - rng[0], 4), midi=n["midi"], vel=min(127, vel), artic=art, src=n["src"], slur=n["slur"], slur_pos=n["slur_pos"], marks=n["marks"], dyn=n.get("dyn"), measure=n.get("measure"), orig=oid[id(n)])
        t0 = lead + n["t0"] - t_first; t1 = lead + n["t1"] - t_first
        if art == "measured_tremolo" and expand_measured:
            k = max(2, int(round((n["b1"] - n["b0"]) / 0.25))); q = t1 - t0
            for j in range(k): out.append(dict(base, t0=round(t0 + j * q / k, 4), t1=round(t0 + (j + 1) * q / k - 0.012, 4), artic="tremolo_measured", slur=900 + oid[id(n)], vel=max(base["vel"], 70)))
            continue
        mem = []
        if chords == "roll":
            key = round(n["b0"], 3); seen = {n["midi"]}
            for c in w:
                if round(c["b0"], 3) == key and c["midi"] < n["midi"] and c["midi"] not in seen and id(c) in dset: seen.add(c["midi"]); mem.append(c)
            mem = sorted(mem, key=lambda c: c["midi"])[-3:]                                   # at most a four-note chord
        if mem:
            g = min(ROLL_S, 0.25 * (t1 - t0) / len(mem)); sl = n["slur"] if n["slur"] is not None else 700000 + oid[id(n)]
            for j, c in enumerate(mem):
                d = dict(base, midi=c["midi"], orig=oid[id(c)], t0=round(t0 + j * g, 4), t1=round(t0 + (j + 1) * g, 4), artic=art if art != "sustain" else "legato", slur=sl, slur_pos=(n["slur_pos"] if j == 0 and n["slur"] is not None and n["slur_pos"] != "first" else "first" if j == 0 else "mid"), rolled=True)
                if art == "pizzicato": d["mode"] = "pizz"; d["artic"] = "detache"; d["src_artic"] = "pizzicato"; d["slur"] = None; d["slur_pos"] = None
                out.append(d); rolled.append(id(c))
            t0 = t0 + len(mem) * g
            base = dict(base, slur=sl, slur_pos=("last" if n["slur"] is None else "mid" if n["slur_pos"] == "first" else n["slur_pos"]))
        d = dict(base, t0=round(t0, 4), t1=round(t1, 4))
        if art == "pizzicato": d["mode"] = "pizz"; d["artic"] = "detache"; d["src_artic"] = "pizzicato"
        out.append(d)
    spec = dict(name=name, key=f"stress_{key_piece}_{{h}}_{{lab}}_v001", title=f"Stress {title} ({{h}}, {{sc}} cello)", piece=piece, source=source, notes=out, lead=lead, tail=tail, vibrato=vibrato)
    rs = set(rolled); dr_chord = [c for c in dr_chord if id(c) not in rs]
    audit = dict(notes_in=len(w), kept=len(keep) + len(rolled), rolled_chord=len(rolled), dropped_chord=len(dr_chord), dropped_voice=len(dr_voice), orig_chord=[oid[id(n)] for n in dr_chord], orig_voice=[oid[id(n)] for n in dr_voice], midi_by_orig={i: n["midi"] for i, n in enumerate(w)})
    return spec, audit


def bar_table(ns, meta, bpb=4, mvt=None):
    rows = []
    if meta["kind"] == "xml":
        for (k, v, b0, ln) in mvt_bars(meta):
            if mvt and k != mvt: continue
            w = [n for n in ns if b0 <= n["b0"] < b0 + ln]
            if w: rows.append((k, v, b0, ln, w))
    else:
        mx = max(n["b1"] for n in ns); i = 0
        while i * bpb < mx:
            w = [n for n in ns if i * bpb <= n["b0"] < (i + 1) * bpb]
            if w: rows.append((1, i + 1, i * bpb, bpb, w))
            i += 1
    out = []
    for k, v, b0, ln, w in rows:
        sec = max(1e-6, (w[-1]["t1"] - w[0]["t0"])); inr = sum(IN_RANGE(n["midi"]) for n in w); ch = sum(1 for n in w if n.get("chord")); ar = {}
        for n in w: ar[n["artic"]] = ar.get(n["artic"], 0) + 1
        out.append(dict(mvt=k, bar=v, b0=round(b0, 2), notes=len(w), lo=min(n["midi"] for n in w), hi=max(n["midi"] for n in w), t0=round(w[0]["t0"], 1), nps=round(len(w) / max(0.5, (w[-1]["t1"] - w[0]["t0"] if len(w) > 1 else 1)), 1), inpos=round(inr / len(w), 2), chords=ch, artic=ar))
    return out
