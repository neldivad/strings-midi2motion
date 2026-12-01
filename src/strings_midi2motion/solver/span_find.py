#!/usr/bin/env python3
"""span_find.py (round 3; also the excerpt cutter: `show` / `make`, see the bottom): scan the cello part of CC0 OpenScore quartets (data/openscore/*.mxl) for the densest 8-16-bar spans per articulation family, restricted to what the
left-hand model can play (no chords, every pitch in first position: C2-F2, G2-C3, D3-G3, A3-D4 i.e. 36-41 43-48 50-55 57-62; <= 7 notes/s). Families: legato (notes in slurs of >= 3 notes), staccato (staccato / staccatissimo / spiccato marks),
accent (accent / marcato), portato (detached-legato, or tenuto + staccato). -> work/spans_v001.md, out/spans_v001.json (top 3 non-overlapping spans per family per quartet).
    python tools/span_find.py"""
import json, pathlib, sys
sys.dont_write_bytecode = True
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import artic_read as A


def cut(path, mvt, m0, m1, bpm, lead=0.8):
    ns, meta = A.read_musicxml(path, "cello"); A.xml_slur_legato(ns); ms = meta["measures"]; k = 1; prev = -1; sel = []
    for j, m in enumerate(ms):
        try: v = int(m[0])
        except ValueError: v = prev + 1
        if v <= prev and v <= 1: k += 1
        prev = v
        if k == mvt and m0 <= v <= m1: sel.append(j)
    b0, b1 = ms[sel[0]][1], ms[sel[-1]][1] + ms[sel[-1]][2]; w = [n for n in ns if b0 <= n["b0"] < b1]
    top = {}
    for n in w:
        key = round(n["b0"], 4)
        if key not in top or n["midi"] > top[key]["midi"]: top[key] = n
    w = sorted(top.values(), key=lambda n: n["b0"]); sec = lambda b: lead + (b - b0) * 60.0 / bpm
    out = []
    for n in w:
        art = n["artic"]; vel = n["vel"] + (10 if art in ("accent", "marcato") else 0)
        out.append(dict(t0=round(sec(n["b0"]), 4), t1=round(sec(n["b1"]), 4), b0=round(n["b0"] - b0, 4), midi=n["midi"], vel=min(127, vel), artic=art, src=n["src"], slur=n["slur"], slur_pos=n["slur_pos"], marks=n["marks"], dyn=n["dyn"], measure=n["measure"]))
    return out, dict(bpm=bpm, measures=[m0, m1], beats=[round(b0, 2), round(b1, 2)], file=pathlib.Path(path).name)
