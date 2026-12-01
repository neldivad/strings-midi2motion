#!/usr/bin/env python3
"""artic_read.py (round 3, R-617): one per-note articulation list for a string part, from the sources in the house order:

  1. the MIDI itself: a library/preset MAP (yaml: channel -> articulation, program -> articulation, keyswitch notes, CC selects, track-name rules);
     BRSO Articulate / Kontakt give each articulation its own channel or a keyswitch; some libraries put it in the track name (s.celli.nat.slur);
     MuseScore's export puts pizz / tremolo on their own channels (GM programs 46 / 45).      -> src "channel" | "keyswitch" | "cc" | "program" | "trackname"
  2. MusicXML marks (staccato, tenuto, accent, strong-accent = marcato, detached-legato = portato, staccatissimo, spiccato, tremolo, slurs, pizz./arco words,
     fp/sfz/sf dynamics, trill marks).                                                           -> src "xml"
  3. only where neither says anything: length / overlap / velocity (a guess, flagged).           -> src "inferred"

Keyswitch notes (below the cello's lowest note, 36, or in the map's `keyswitch_range`) are LABELS: read, then dropped, never played.
No third-party packages (own SMF reader; lxml-free ElementTree for MusicXML / .mxl).

    python tools/artic_read.py song.mid [map.yaml]            # prints the counts by articulation and by source
    python tools/artic_read.py score.mxl [--part cello]
    from artic_read import read_midi, read_musicxml, merge, infer, canon
A note = dict(i, t0, t1 (s), b0, b1 (quarter beats), midi, vel, track, channel, artic, src, marks (raw), slur (group id or None), slur_pos 'first'|'mid'|'last'|None,
              chord (True when a chord member), dyn (xml dynamic), voice)
"""
import io, json, math, pathlib, re, struct, sys, zipfile
sys.dont_write_bytecode = True
import xml.etree.ElementTree as ET
import yaml

HERE = pathlib.Path(__file__).resolve().parent
MAPS = HERE.parent / "data" / "maps"
CELLO_LOW = 36

# canonical names (work/articulations_v001.md) and the aliases libraries / scores use for them
CANON = ["sustain", "detache", "marcato", "martele", "portato", "tenuto", "espressivo", "legato", "legato_fast", "staccato", "staccatissimo", "spiccato", "accent", "sforzando", "fortepiano",
         "tremolo", "measured_tremolo", "pizzicato", "snap_pizzicato", "col_legno", "sul_ponticello", "sul_tasto", "harmonic", "trill", "arco"]
ALIAS = {"long": "sustain", "sus": "sustain", "sustains": "sustain", "sustain": "sustain", "nat": "sustain", "arco": "sustain", "detach": "detache", "detache": "detache", "detached": "detache",
         "marcato": "marcato", "marc": "marcato", "strong-accent": "marcato", "martele": "martele", "portato": "portato", "detached-legato": "portato", "tenuto": "tenuto", "ten": "tenuto",
         "espressivo": "espressivo", "legato": "legato", "leg": "legato", "slur": "legato", "slurred": "legato", "legato_fast": "legato_fast", "staccato": "staccato", "stac": "staccato",
         "stacc": "staccato", "short": "staccato", "staccatissimo": "staccatissimo", "spiccato": "spiccato", "spicc": "spiccato", "spic": "spiccato", "accent": "accent", "acc": "accent",
         "sforzando": "sforzando", "sfz": "sforzando", "sf": "sforzando", "forte piano": "fortepiano", "fp": "fortepiano", "tremolo": "tremolo", "trem": "tremolo", "measured_tremolo": "measured_tremolo",
         "pizzicato": "pizzicato", "pizz": "pizzicato", "snap_pizzicato": "snap_pizzicato", "bartok": "snap_pizzicato", "col_legno": "col_legno", "col legno": "col_legno",
         "sul_ponticello": "sul_ponticello", "sul pont": "sul_ponticello", "sul_tasto": "sul_tasto", "harmonic": "harmonic", "harmonics": "harmonic", "trill": "trill", "novib": "sustain"}
DYN_VEL = {"pppp": 20, "ppp": 28, "pp": 40, "p": 52, "mp": 64, "mf": 76, "f": 92, "ff": 108, "fff": 118, "ffff": 124, "sf": 100, "sfz": 108, "sffz": 118, "fp": 90, "rf": 100, "rfz": 100}


def canon(name):
    if name is None: return None
    n = str(name).strip().lower().replace("-", "_") if str(name).strip().lower() not in ALIAS else str(name).strip().lower()
    return ALIAS.get(n, ALIAS.get(n.replace("_", " "), ALIAS.get(n.replace("_", "-"), n)))


# ============================================================ map files
def load_map(path):
    """a library/preset map: {library, preset, channels: {1..16 (1-based, as a DAW shows them): name}, programs: {gm: name}, keyswitches: {note (number or 'C0'): name}, ks_below: 36,
    ks_mode: latch, cc: {number: {value_lo-value_hi: name}}, track_names: [[regex, name]]}"""
    if path is None: return {}
    m = yaml.safe_load(open(path)); m = m or {}
    m["_channels"] = {int(k) - 1: canon(v) for k, v in (m.get("channels") or {}).items()}
    m["_programs"] = {int(k): canon(v) for k, v in (m.get("programs") or {}).items()}
    m["_ks"] = {note_num(k): canon(v) for k, v in (m.get("keyswitches") or {}).items()}
    m["_ks_below"] = int(m.get("ks_below", CELLO_LOW))
    m["_cc"] = {int(k): [(tuple(int(x) for x in str(r).split("-")) if "-" in str(r) else (int(r), int(r)), canon(v)) for r, v in d.items()] for k, d in (m.get("cc") or {}).items()}
    m["_names"] = [(re.compile(r, re.I), canon(v)) for r, v in (m.get("track_names") or [])]
    return m


def note_num(k):
    if isinstance(k, int): return k
    s = str(k).strip()
    if s.lstrip("-").isdigit(): return int(s)
    mm = re.fullmatch(r"([A-Ga-g])([#b]?)(-?\d+)", s)
    if not mm: raise ValueError(f"bad note name {k!r}")
    base = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[mm.group(1).upper()] + {"#": 1, "b": -1, "": 0}[mm.group(2)]
    return 12 * (int(mm.group(3)) + 1) + base                 # C4 = 60 (the MIDI-standard name; some DAWs call 60 C3)


# ============================================================ MIDI
def _vlq(b, i):
    v = 0
    while True:
        c = b[i]; i += 1; v = (v << 7) | (c & 0x7F)
        if not c & 0x80: return v, i


def parse_smf(path):
    """-> dict(ppq, tempos [(tick, usec_per_beat)], tracks [dict(name, events [(tick, kind, a, b, c)])]); events: ('on', ch, note, vel), ('off', ch, note), ('pc', ch, prog), ('cc', ch, num, val)"""
    b = open(path, "rb").read()
    if b[:4] != b"MThd": raise ValueError("not a MIDI file")
    fmt, ntr, div = struct.unpack(">HHH", b[8:14]); i = 8 + struct.unpack(">I", b[4:8])[0]; tracks = []; tempos = []
    if div & 0x8000: raise ValueError("SMPTE time division not supported")
    for _ in range(ntr):
        if b[i:i + 4] != b"MTrk": break
        ln = struct.unpack(">I", b[i + 4:i + 8])[0]; j = i + 8; end = j + ln; i = end; tick = 0; run = None; name = ""; ev = []
        while j < end:
            d, j = _vlq(b, j); tick += d; st = b[j]
            if st < 0x80: st = run
            else: j += 1
            if st == 0xFF:
                typ = b[j]; l, j = _vlq(b, j + 1); data = b[j:j + l]; j += l
                if typ == 0x03 and not name: name = data.decode("latin-1", "replace").strip("\x00 ")
                elif typ == 0x51 and l == 3: tempos.append((tick, int.from_bytes(data, "big")))
            elif st in (0xF0, 0xF7): l, j = _vlq(b, j); j += l
            else:
                run = st; k = st & 0xF0; ch = st & 0x0F
                if k in (0x80, 0x90, 0xA0, 0xB0, 0xE0): a, c = b[j], b[j + 1]; j += 2
                else: a = b[j]; c = 0; j += 1
                if k == 0x90 and c > 0: ev.append((tick, "on", ch, a, c))
                elif k == 0x80 or k == 0x90: ev.append((tick, "off", ch, a, 0))
                elif k == 0xC0: ev.append((tick, "pc", ch, a, 0))
                elif k == 0xB0: ev.append((tick, "cc", ch, a, c))
        tracks.append(dict(name=name, events=ev))
    return dict(ppq=div, tempos=sorted(tempos) or [(0, 500000)], tracks=tracks)


def tick_to_sec(smf):
    ppq = smf["ppq"]; tp = smf["tempos"]; seg = []; t = 0.0; last = 0; us = 500000
    if tp[0][0] > 0: tp = [(0, 500000)] + tp
    for tk, u in tp:
        t += (tk - last) / ppq * us / 1e6; seg.append((tk, t, u)); last = tk; us = u
    def f(tick):
        k = max(j for j, s in enumerate(seg) if s[0] <= tick); tk, t0, u = seg[k]; return t0 + (tick - tk) / ppq * u / 1e6
    return f


def read_midi(path, mapfile=None, strings_only=True):
    """-> notes list (articulation from the map where it says something; the rest left None for infer()); keyswitch notes become labels and are dropped"""
    m = load_map(mapfile) if mapfile and not isinstance(mapfile, dict) else (mapfile or {}); smf = parse_smf(path); ts = tick_to_sec(smf); ppq = smf["ppq"]; out = []; ks_dropped = 0
    for ti, tr in enumerate(smf["tracks"]):
        ev = sorted(tr["events"], key=lambda e: (e[0], {"off": 0, "pc": 1, "cc": 1, "on": 2}[e[1]])); prog = {}; ccs = {}; cur_ks = None; open_ = {}; ns = []
        tn = next((canon(v) for rg, v in m.get("_names", []) if rg.search(tr["name"] or "")), None)
        for tick, k, a, b_, c in ev:
            if k == "pc": prog[a] = b_
            elif k == "cc": ccs[(a, b_)] = c; cur_cc = m.get("_cc", {}).get(b_)
            if k == "cc" and m.get("_cc", {}).get(b_):
                for (lo, hi), nm in m["_cc"][b_]:
                    if lo <= c <= hi: cur_ks = (nm, "cc"); break
            elif k == "on":
                if a == 9: continue
                if b_ in m.get("_ks", {}) or (b_ < m.get("_ks_below", CELLO_LOW) and m.get("_ks")) and b_ in m["_ks"]:
                    cur_ks = (m["_ks"][b_], "keyswitch"); ks_dropped += 1; open_[(a, b_)] = None; continue
                if b_ < m.get("_ks_below", CELLO_LOW) and m.get("_ks"): ks_dropped += 1; open_[(a, b_)] = None; continue      # an unmapped note below the range with a ks map: still a label
                open_[(a, b_)] = dict(tick=tick, ch=a, midi=b_, vel=c, prog=prog.get(a), ks=cur_ks)
            elif k == "off":
                o = open_.pop((a, b_), None)
                if o: o["tick1"] = tick; ns.append(o)
        for o in ns:
            art = src = None
            if o["ch"] in m.get("_channels", {}): art, src = m["_channels"][o["ch"]], "channel"
            elif o["ks"]: art, src = o["ks"]
            elif o["prog"] in m.get("_programs", {}): art, src = m["_programs"][o["prog"]], "program"
            elif tn: art, src = tn, "trackname"
            out.append(dict(i=0, t0=ts(o["tick"]), t1=ts(o["tick1"]), b0=o["tick"] / ppq, b1=o["tick1"] / ppq, midi=o["midi"], vel=o["vel"], track=ti, track_name=tr["name"], channel=o["ch"],
                            artic=art, src=src, marks=[], slur=None, slur_pos=None, chord=False, dyn=None, voice=1))
    out.sort(key=lambda n: (n["t0"], n["midi"]))
    for k, n in enumerate(out): n["i"] = k
    return out


# ============================================================ MusicXML
def _ln(e): return e.tag.split("}")[-1]


def _root(path):
    p = pathlib.Path(path)
    if p.suffix.lower() == ".mxl":
        z = zipfile.ZipFile(p); cont = ET.fromstring(z.read("META-INF/container.xml")); rf = next(e for e in cont.iter() if _ln(e) == "rootfile").get("full-path")
        return ET.fromstring(z.read(rf))
    return ET.parse(p).getroot()


def part_names(root):
    return {sp.get("id"): (next((c.text for c in sp if _ln(c) == "part-name"), "") or "") for sp in root.iter() if _ln(sp) == "score-part"}


def _txt(e, tag):
    for c in e:
        if _ln(c) == tag: return c.text
    return None


def read_musicxml(path, part="cello", measures=None):
    """-> notes of one part (the first whose name contains `part`; or an exact part id), with tempo applied; `measures` = (first, last) 1-based inclusive to cut.
    Also returns meta: dict(name, tempos [(beat, bpm)], measures [(number, start_beat, length_beats)], time sigs)."""
    root = _root(path); names = part_names(root); pid = next((k for k, v in names.items() if part.lower() in v.lower() or k == part), None)
    if pid is None: raise ValueError(f"no part {part!r} in {names}")
    prt = next(p for p in root if _ln(p) == "part" and p.get("id") == pid)
    # pass 1: the tempo map and measure starts from the FIRST part (every part carries the same tempo marks in a score; this part's own are used)
    notes = []; beat = 0.0; div = 1; tempos = [(0.0, 120.0)]; meas = []; dyn = None; cur_art = "arco"; slurs = {}; slur_seq = 0; sig = (4, 4)
    for me in (m for m in prt if _ln(m) == "measure"):
        num = me.get("number"); pos = 0.0; start = beat; mx = 0.0; last_end = {}; last_note = None; tie_open = {}
        for el in me:
            t = _ln(el)
            if t == "attributes":
                d = _txt(el, "divisions")
                if d: div = float(d)
                for tm in el:
                    if _ln(tm) == "time": sig = (int(_txt(tm, "beats") or 4), int(_txt(tm, "beat-type") or 4))
            elif t == "direction":
                for sd in el.iter():
                    ln = _ln(sd)
                    if ln == "sound" and sd.get("tempo"): tempos.append((start + pos / div, float(sd.get("tempo"))))
                    if ln == "sound" and sd.get("pizzicato"): cur_art = "pizz" if sd.get("pizzicato") == "yes" else "arco"
                    if ln == "dynamics":
                        for dd in sd: dyn = _ln(dd) if _ln(dd) in DYN_VEL else (dd.text if dd.tag == "other-dynamics" else dyn)
                    if ln == "words" and sd.text:
                        w = sd.text.strip().lower()
                        if w.startswith("pizz"): cur_art = "pizz"
                        elif w.startswith("arco"): cur_art = "arco"
                        elif "col legno" in w: cur_art = "col legno"
                        elif "sul pont" in w: cur_art = "sul pont"
                        elif "sul tasto" in w: cur_art = "sul tasto"
                        elif "ord" in w and ("sul" not in w) and w.startswith(("ord", "norm", "nat")): cur_art = "arco"
            elif t == "backup": pos -= float(_txt(el, "duration"))
            elif t == "forward": pos += float(_txt(el, "duration"))
            elif t == "note":
                dur = float(_txt(el, "duration") or 0); chord = any(_ln(c) == "chord" for c in el); grace = any(_ln(c) == "grace" for c in el); rest = any(_ln(c) == "rest" for c in el)
                voice = int(_txt(el, "voice") or 1); on = pos - (dur if chord else 0.0)
                if chord: pos = on
                if grace: continue
                mx = max(mx, on + dur if not chord else on + dur)
                if not rest:
                    pe = next((c for c in el if _ln(c) == "pitch"), None)
                    if pe is not None:
                        step = _txt(pe, "step"); alt = int(float(_txt(pe, "alter") or 0)); octv = int(_txt(pe, "octave")); midi = 12 * (octv + 1) + {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[step] + alt
                        marks = []; slur_ev = []; tie_start = tie_stop = False
                        for c in el:
                            if _ln(c) == "tie": tie_start |= c.get("type") == "start"; tie_stop |= c.get("type") == "stop"
                            if _ln(c) == "notations":
                                for nn in c:
                                    ln = _ln(nn)
                                    if ln == "slur": slur_ev.append((nn.get("type"), nn.get("number") or "1"))
                                    elif ln in ("articulations", "technical", "ornaments"):
                                        for a in nn:
                                            la = _ln(a)
                                            if la == "tremolo": marks.append("tremolo" if (a.get("type") or "single") == "single" else "measured_tremolo")
                                            elif la in ("staccato", "tenuto", "accent", "strong-accent", "detached-legato", "staccatissimo", "spiccato", "trill-mark", "up-bow", "down-bow", "harmonic", "snap-pizzicato", "pizzicato", "stopped", "open-string"): marks.append(la)
                        # slur bookkeeping (per slur number): a note inside an open slur belongs to its group
                        for ty, nb in slur_ev:
                            if ty == "start": slur_seq += 1; slurs[nb] = slur_seq
                        grp = [slurs[k] for k in sorted(slurs)]; inner = max(grp) if grp else None; first = any(ty == "start" for ty, nb in slur_ev)
                        last = any(ty == "stop" for ty, nb in slur_ev)
                        for ty, nb in slur_ev:
                            if ty == "stop": slurs.pop(nb, None)
                        sp = ("first" if first and not last else "last" if last and not first else "mid") if inner else None
                        if inner and first and last: sp = "mid"
                        n = dict(i=0, t0=0.0, t1=0.0, b0=start + on / div, b1=start + (on + dur) / div, midi=midi, vel=DYN_VEL.get(dyn or "mf", 76), track=0, track_name=names[pid], channel=0, artic=None, src=None, marks=marks, slur=inner,
                                 slur_pos=sp, chord=chord, dyn=dyn, voice=voice, art_text=cur_art, measure=num, tie_stop=tie_stop, tie_start=tie_start)
                        if tie_stop and notes:             # a tied note continues the previous one of the same pitch (merge the length, keep one onset)
                            prev = next((q for q in reversed(notes) if q["midi"] == midi and q["voice"] == voice and abs(q["b1"] - n["b0"]) < 1e-6), None)
                            if prev is not None:
                                prev["b1"] = n["b1"]; prev["tie_start"] = tie_start; continue
                        notes.append(n)
                if not chord: pos += dur
        beat = start + max(mx, pos) / div if mx else start + sig[0] * 4.0 / sig[1]; meas.append((num, start, beat - start))
    # seconds from the tempo map (beats are quarter notes; a "tempo" in <sound> is quarter notes per minute)
    tempos = sorted(set(tempos)); tmap = [(0.0, 0.0, tempos[0][1] if tempos[0][0] == 0 else 120.0)]; t = 0.0; lb = 0.0; bpm = tmap[0][2]
    for b_, v in tempos:
        if b_ <= 0.0: tmap[0] = (0.0, 0.0, v); bpm = v; continue
        t += (b_ - lb) * 60.0 / bpm; tmap.append((b_, t, v)); lb = b_; bpm = v
    def sec(b_):
        k = max(j for j, s in enumerate(tmap) if s[0] <= b_ + 1e-9); b0, t0, v = tmap[k]; return t0 + (b_ - b0) * 60.0 / v
    for n in notes: n["t0"], n["t1"] = sec(n["b0"]), sec(n["b1"])
    if measures:
        keep = {str(k) for k in range(measures[0], measures[1] + 1)}; notes = [n for n in notes if n["measure"] in keep]
    notes.sort(key=lambda n: (n["b0"], n["midi"]))
    for k, n in enumerate(notes):
        n["i"] = k; mk = set(n["marks"]); a = None
        if "tremolo" in mk: a = "tremolo"
        elif "measured_tremolo" in mk: a = "measured_tremolo"
        elif n["art_text"] == "pizz" or "pizzicato" in mk: a = "pizzicato"
        elif "snap-pizzicato" in mk: a = "snap_pizzicato"
        elif n["art_text"] == "col legno": a = "col_legno"
        elif n["art_text"] == "sul pont": a = "sul_ponticello"
        elif n["art_text"] == "sul tasto": a = "sul_tasto"
        elif "staccatissimo" in mk: a = "staccatissimo"
        elif "spiccato" in mk: a = "spiccato"
        elif "detached-legato" in mk or ("tenuto" in mk and "staccato" in mk): a = "portato"
        elif "staccato" in mk: a = "staccato"
        elif "strong-accent" in mk: a = "marcato"
        elif "accent" in mk: a = "accent"
        elif "tenuto" in mk: a = "tenuto"
        elif "trill-mark" in mk: a = "trill"
        elif n["dyn"] in ("sfz", "sf", "sffz", "rfz") and False: a = "sforzando"
        if a: n["artic"], n["src"] = a, "xml"
    meta = dict(name=names[pid], tempos=tempos, measures=meas, parts=names)
    return notes, meta


def xml_slur_legato(notes):
    """a note inside a slur of >= 2 notes is `legato` unless a stronger mark (staccato under a slur = portato, tenuto under a slur = portato) says otherwise; the slur group stays on the note"""
    by = {}
    for n in notes:
        if n["slur"] is not None: by.setdefault(n["slur"], []).append(n)
    for g, ns in by.items():
        ns.sort(key=lambda n: n["b0"])
        if len(ns) < 2: continue
        for k, n in enumerate(ns):
            n["slur_pos"] = "first" if k == 0 else "last" if k == len(ns) - 1 else "mid"
            mk = set(n["marks"])
            if n["artic"] in (None, "tenuto") and not (mk & {"staccato", "staccatissimo"}): n["artic"], n["src"] = "legato", "xml"
            elif "staccato" in mk or "tenuto" in mk: n["artic"], n["src"] = "portato", "xml"
    for n in notes:
        if n["slur"] is not None and n["slur_pos"] is None: n["slur_pos"] = "mid"
    return notes


# ============================================================ merge and infer
def merge(midi_notes, xml_notes, tol_s=0.06):
    """MIDI notes keep their map-read articulation (source 1); where the MIDI carries none, the MusicXML mark of the same pitch at the same time (source 2) is used, with its slur group"""
    xs = {}
    for x in xml_notes: xs.setdefault(x["midi"], []).append(x)
    for n in midi_notes:
        if n["artic"] is not None: continue
        c = [x for x in xs.get(n["midi"], []) if abs(x["t0"] - n["t0"]) <= tol_s and x["artic"]]
        if c: x = min(c, key=lambda x: abs(x["t0"] - n["t0"])); n["artic"], n["src"], n["slur"], n["slur_pos"], n["marks"] = x["artic"], "xml", x["slur"], x["slur_pos"], x["marks"]
    return midi_notes


def infer(notes, gap_stac_s=0.04):
    """the last source (R-617): only for notes with no articulation yet. Per track, in time order:
    overlap with the next note (>= 20 ms) or a gap < 12 ms inside a run of notes starting <= 0.7 s apart -> `legato` slur chain (consecutive overlapped notes share a group);
    a short note (<= 0.25 beat and <= 0.30 s) followed by a gap, or sounding < 50 % of its inter-onset interval -> `staccato`;
    velocity >= 104 on a note longer than 0.25 s -> `accent`; else `sustain` (the base detache)."""
    tracks = {}
    for n in notes: tracks.setdefault((n["track"], n["voice"]), []).append(n)
    gid = max([n["slur"] or 0 for n in notes] + [0]) + 1000
    for key, ns in tracks.items():
        ns.sort(key=lambda n: n["t0"]); chain = None
        for k, n in enumerate(ns):
            nx = ns[k + 1] if k + 1 < len(ns) else None; dur = n["t1"] - n["t0"]; beat = max(1e-6, n["b1"] - n["b0"])
            ov = (n["t1"] - nx["t0"]) if nx else -9.0; ioi = (nx["t0"] - n["t0"]) if nx else dur
            if n["artic"] is not None:
                chain = None if n["slur"] is None else chain; continue
            if nx and ov >= 0.02 and ioi < 2.0:
                if chain is None: gid += 1; chain = gid
                n["artic"], n["src"], n["slur"] = "legato", "inferred", chain; n["slur_pos"] = "first" if n["slur_pos"] is None and chain not in [m_["slur"] for m_ in ns[:k]] else "mid"
            elif chain is not None and (k > 0 and ns[k - 1]["slur"] == chain) and (ns[k - 1]["t1"] - n["t0"]) >= 0.02:
                n["artic"], n["src"], n["slur"], n["slur_pos"] = "legato", "inferred", chain, "last"; chain = None
            else:
                chain = None
                if dur <= 0.30 and (dur / max(ioi, 1e-6) < 0.6 or (nx and nx["t0"] - n["t1"] >= gap_stac_s)) and (n["b1"] - n["b0"]) <= 0.26: n["artic"] = "staccato"
                elif dur / max(ioi, 1e-6) < 0.5 and dur <= 0.6: n["artic"] = "staccato"
                elif n["vel"] >= 104 and dur > 0.25: n["artic"] = "accent"
                else: n["artic"] = "sustain"
                n["src"] = "inferred"
    return notes


def summarize(notes):
    c = {}; s = {}
    for n in notes: c[n["artic"]] = c.get(n["artic"], 0) + 1; s[n["src"]] = s.get(n["src"], 0) + 1
    return dict(notes=len(notes), by_articulation=dict(sorted(c.items(), key=lambda kv: -kv[1])), by_source=s)
