#!/usr/bin/env python3
"""play3.py (round 4, R-618): play2.py plus the three articulations that must READ on the body: the accent / martele bite (a set: the hand rises a little and drops, the stick tilts, pressure up; a sharp start the arm carries, the roll of the hand lagging then catching up), spiccato / sautille (the hair leaves the string between notes in an arc, the bow pivots in the fingers, bow_contact string = -1 while off the string) and left-hand vibrato (the hand and forearm rock along the string about the stopped fingertip). play2.py stays (round 3 clips).

    python tools/play3.py showcase right 0.93        # show_artic_right_3q_v001
    python tools/play3.py excerpt <spec.json> right 0.93   # a spec written by tools/span_find.py, with vibrato on its long notes (key from the spec)
Rows and numbers: work/format/motion_map_v002.md.
"""
import json, os, pathlib, sys, time
sys.dont_write_bytecode = True
import numpy as np
from scipy.spatial.transform import Rotation as Rot, Slerp
from scipy.optimize import minimize, differential_evolution
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import static_export as SE, bow as BW, left_hand as LH, cello_lib as CL, bow_fit2 as F2
from static_export import b64, q16, smooth, jr, STR_ID
from cello_lib import AR, HD, CFG, HZ, deg, rad, Y
import paths as PTH
OUT = PTH.DATA; EV = SE.EV
SE.ALLOW[("forearm", "neck")] = 0.014; SE.ALLOW[("forearm", "fingerboard")] = 0.010        # the forearm capsule is 38 mm radius to the wrist point (a real wrist ~25 mm): the wrist end of the stopping forearm sits AT the neck by construction; reported with this allowance, raw numbers in meta.collision_raw
LABEL = {1.0: "full", 0.93: "3q", 0.75: "s75", 0.85: "half"}
VOC_B = (1, 2)                            # frame bases (semitone of finger 1 above the open string): half position and first position; fingers 1-4 = b..b+3. Round 3: b = 4 puts the stopping forearm 31 mm and b = 6 56 mm into the cello's upper bout at every swivel without a wrist clamp (work/round3_v001.md), so the model plays first position only
VEL_PT = ([20, 52, 76, 92, 108, 127], [0.09, 0.15, 0.24, 0.32, 0.42, 0.50])      # velocity -> bow speed (m/s), the table above
LIFT = 0.02
KIND_OF0 = {"sustain": "detache", "detache": "detache", "tenuto": "detache", "legato": "legato", "legato_fast": "legato", "staccato": "staccato", "staccatissimo": "staccato", "spiccato": "staccato",
           "accent": "accent", "marcato": "accent", "sforzando": "accent", "fortepiano": "accent", "portato": "portato", "martele": "accent"}
KIND_OF = dict(KIND_OF0, spiccato="spiccato", sautille="sautille", martele="martele", marcato="accent")
SUPPORTED = ("detache", "legato", "staccato", "accent", "portato", "martele", "spiccato", "sautille")
VIB_ROCK_MAX_DEG = 3.5                     # the hand's rock about the stopped tip never above 3.5 deg (a pinky's 35 mm lever would need 5.4 deg for 3.3 mm: the hand then hit the fingerboard 11 mm and the IK lost the other fingers); the knuckle's width shrinks instead
VIB_HAND_X = 0.0                           # a wrist slide on top of the rotation was tried (1.8x): the knuckle then moves with it and the tip misses 2.3-3.3 mm (R-556: stays off)
VIB_MIN_S = 0.70                           # vibrato only on a note sounding >= 0.70 s (it starts 0.15 s after the onset and grows over 0.30 s: a shorter note never reaches full width), never on an open string, never on short families
VIB_OK = ("detache", "sustain", "legato", "tenuto", "accent", "marcato", "portato", "legato_fast")
LIFT_ON = 0.0010                           # the hair is off the string when the contact lifts more than 1 mm


# ====================================================================== fingering
T_SHIFT, W_SHIFT = 0.40, 6.0            # timed fingering (round 7): a change of hand frame (b) needs about T_SHIFT s between the two stops, a string crossing in the same frame T_CROSS; below that the
T_CROSS, W_CROSS = 0.25, 1.5             # transition costs W * (1 - dt / T)^2 more (the stop before the change is the one the finger gate cuts). After OpenPiano's reach-in-time test (packages/fingering/src/reach.ts),
                                         # here as a soft cost so a forced move still has a plan. Transitions into or out of an open string are free of it: the hand moves while the open string sounds.


def time_cost(a, b, dt):
    """the timed part of a transition between two stopped states (string, b, f, cost): 0 when there is time for the hand's move"""
    if dt is None or a[2] == 0 or b[2] == 0: return 0.0
    c = 0.0
    if a[1] != b[1]: c += W_SHIFT * max(0.0, 1.0 - dt / (T_SHIFT + 0.05 * (abs(a[1] - b[1]) - 1))) ** 2
    elif a[0] != b[0]: c += W_CROSS * max(0.0, 1.0 - dt / T_CROSS) ** 2
    return c


def plan_fingering(notes, open_midi, timed=False):
    """notes with midi -> per note dict(string, b, f, m): Viterbi over (string, b, finger); open strings are f = 0 with any b (the hand prepares for the next note). A note no state can play is cut (None).
    timed=True (round 7) adds time_cost: the time between two onsets decides how much a frame change or a string crossing costs."""
    states = []
    for n in notes:
        S_ = []
        for si, om in enumerate(open_midi):
            m = n["midi"] - om
            if m == 0:
                for b in VOC_B: S_.append((si, b, 0, 0.35 + 0.05 * (b > 2)))                 # open strings: a small cost (cellists avoid them in a cantabile line) + the b is free
            elif 1 <= m <= 9:
                for b in VOC_B:
                    f = m - b + 1
                    if 1 <= f <= 4: S_.append((si, b, f, 0.15 * m + (0.3 if f == 4 else 0.1 if f in (2, 3) else 0.0) + (1.2 if b == 1 else 0.0) + 0.25 * max(0, b - 2)))
        states.append(S_)
    def trans(a, b):
        if a[0] == b[0] and a[1] == b[1]: return 0.0 if a[2] != 0 or b[2] != 0 else 0.0
        c = 0.0
        if a[1] != b[1]: c += 1.0 + 0.3 * abs(a[1] - b[1]) - (0.6 if (a[2] == 0 or b[2] == 0) else 0.0)
        if a[0] != b[0]: c += 0.5 if a[1] == b[1] else 0.3
        return c
    best = None; cost = []; back = []; prev_idx = None; out = [None] * len(notes); chain = [k for k in range(len(notes)) if states[k]]
    for pos, k in enumerate(chain):
        S_ = states[k]
        if pos == 0: cost.append([s[3] for s in S_]); back.append([-1] * len(S_)); continue
        P = states[chain[pos - 1]]; pc = cost[-1]; row = []; bk = []; dt = (notes[k]["t0"] - notes[chain[pos - 1]]["t0"]) if timed else None
        for s in S_:
            cands = [pc[j] + trans(P[j], s) + time_cost(P[j], s, dt) for j in range(len(P))]; j = int(np.argmin(cands)); row.append(cands[j] + s[3]); bk.append(j)
        cost.append(row); back.append(bk)
    if chain:
        j = int(np.argmin(cost[-1]))
        for pos in range(len(chain) - 1, -1, -1):
            k = chain[pos]; s = states[k][j]; out[k] = dict(string=s[0], b=s[1], f=s[2], m=notes[k]["midi"] - open_midi[s[0]]); j = back[pos][j]
    return out


# ====================================================================== the stopping-hand postures (cached)
class Case2(LH.Case):
    """left_hand.Case plus the forearm's clearance from the neck, the fingerboard and the body (round 2 skipped the neck and fingerboard for the arm: the stopping forearm sat 7-13 mm inside them on the new seat)"""
    def evaluate(self, X, detail=False):
        cost, D = super().evaluate(X, detail=True); pen2 = CL.arm_clearance(self.C, self.P, D["pr"], skip=("endpin", "pegbox")); cost = cost + 2.0 * np.maximum(0.0, pen2 * 1000 - 2.0) ** 2
        return (cost, D) if detail else cost


class Bank:
    """hand postures per (string, b): the wrist offset + rotation vector x (6) of left_hand.Case. One base solve (DE) per (scene, hand), the others by a Nelder-Mead polish from the nearest solved key"""
    def __init__(self, S, stop_h, tag, verbose=True):
        self.S, self.h, self.verbose = S, stop_h, verbose; self.path = f"lh_postures_{tag}_c2.json"; self.cache = PTH.load_cache(self.path); self.cases = {}
    def case(self, i, b):
        if (i, b) not in self.cases: self.cases[(i, b)] = Case2(self.S.scale, [b, b + 1, b + 2, b + 3], f"b{b}", string=i, scene=self.S, hand=self.h)
        return self.cases[(i, b)]
    def get(self, i, b):
        k = f"{i}_{b}"
        if k in self.cache: return np.array(self.cache[k]["x"])
        cs = self.case(i, b); t0 = time.time(); near = sorted(self.cache, key=lambda q: 3 * abs(int(q.split("_")[0]) - i) + abs(int(q.split("_")[1]) - b))
        f1 = lambda y: float(cs.evaluate(np.asarray(y, float)[:, None])[0])
        if near: x = np.array(self.cache[near[0]]["x"]); fx = f1(x)
        else:
            r = cs.solve(seed=0, maxiter=50); x, fx = r.x, r.fun
        for _ in range(2):
            m = minimize(f1, x, method="Nelder-Mead", options=dict(maxiter=160 if near else 300, xatol=1e-5, fatol=1e-6))
            if m.fun < fx - 1e-9: x, fx = m.x, m.fun
            else: break
        rng = np.random.default_rng(7); rep, D = cs.report(x)
        for r_ in range(2 if not near else 1):                                  # restarts from perturbed postures while a fingertip is off by > 2.5 mm (the thumb 3 mm)
            if all(v["miss_mm"] <= (3.0 if a == "thumb" else 2.5) for a, v in rep["digits"].items()): break
            x1 = x + np.concatenate([rng.normal(0, 0.012, 3), rng.normal(0, 0.06, 3)]); m = minimize(f1, x1, method="Nelder-Mead", options=dict(maxiter=160, xatol=1e-5, fatol=1e-6))
            if m.fun < fx - 1e-9: x, fx = m.x, m.fun; rep, D = cs.report(x)
        rep, D = cs.report(x); self.cache[k] = dict(x=[float(v) for v in x], cost=float(fx), miss={a: v["miss_mm"] for a, v in rep["digits"].items()}, arm_ratio=rep["arm_ratio"], arm_elbow=rep["arm_elbow"], from_=near[0] if near else "DE")
        PTH.save_cache(self.path, self.cache)
        if self.verbose: print(f"  posture {STR_ID[i]} b={b}: cost {fx:.1f} miss {self.cache[k]['miss']} reach {rep['arm_ratio']} elbow {rep['arm_elbow']} [{time.time() - t0:.0f}s, from {self.cache[k]['from_']}]", flush=True)
        return x


# ====================================================================== the bow plan
def bow_speed(vel, dur, bpm_eq=60.0):
    return float(np.interp(vel, *VEL_PT)) * float(np.clip(bpm_eq / 60.0, 0.85, 1.6)) ** 0.5


def units_of(notes):
    """a slur group is one bow; every other note its own. -> list of dict(idx, kind, t0, t1, vel)"""
    U = []
    for k, n in enumerate(notes):
        if U and n["slur"] is not None and notes[U[-1]["idx"][-1]]["slur"] == n["slur"]: U[-1]["idx"].append(k); continue
        U.append(dict(idx=[k]))
    for u in U:
        ns = [notes[k] for k in u["idx"]]; u["t0"], u["t1"] = ns[0]["t0"], ns[-1]["t1"]; u["vel"] = float(np.mean([n["vel"] for n in ns]))
        if len(ns) > 1: u["kind"] = "portato" if all(n["artic"] == "portato" for n in ns) else "legato"
        else: u["kind"] = KIND_OF.get(ns[0]["artic"], "detache"); u["unsupported"] = ns[0]["artic"] if ns[0]["artic"] not in KIND_OF else None
        if u["kind"] == "legato" and len(ns) > 1 and any(n["artic"] == "portato" for n in ns): u["kind"] = "portato"
    return U


def envelope(kind, t, a0, a1, notes_t):
    """unit speed envelope e(t) >= 0 over [a0, a1] (unitless; scaled later so its integral is the stroke length). notes_t = onsets inside the unit."""
    e = np.zeros_like(t); on = (t >= a0) & (t < a1); u = t - a0; d = a1 - a0
    if kind == "staccato": tau = 0.025
    elif kind == "accent": tau = 0.04
    elif kind == "martele": tau = 0.02
    else: tau = 0.04
    ramp = np.minimum(smooth(u / tau), smooth((a1 - t) / tau))
    base = np.where(on, ramp, 0.0)
    if kind == "accent": base = base * (1.0 + 1.6 * np.exp(-np.maximum(u, 0) / 0.09))        # a speed spike on the attack (about 2.6x), decaying in ~0.09 s
    elif kind == "martele": base = base * (1.0 + 2.0 * np.exp(-np.maximum(u, 0) / 0.05))     # the hammered start: 3x, gone in 0.05 s, then the stroke runs on and STOPS (0.02 s ramp at the end)
    elif kind in ("spiccato", "sautille"): base = np.where(on, np.sin(np.pi * np.clip(u / max(d, 1e-6), 0, 1)), 0.0)    # one arc of speed per note: the bow turns in the air (speed 0 at the apex), runs fastest on the string
    elif kind == "portato":                                                   # one bow, a pulse per note: the speed dips to 0.3 between notes (the bow nearly stops, no re-attack)
        ph = np.zeros_like(t)
        for k, tn in enumerate(notes_t):
            te = notes_t[k + 1] if k + 1 < len(notes_t) else a1; w = (t - tn) / max(te - tn, 1e-3); ph = np.where((t >= tn) & (t < te), 0.3 + 0.7 * np.sin(np.pi * np.clip(w, 0, 1)) ** 2, ph)
        base = base * ph
    return base


def ease_bump(t, ta, tb, tc):
    """0 before ta, rises smoothly to 1 at tb (the peak), falls smoothly to 0 at tc"""
    return np.where(t < tb, smooth((t - ta) / max(tb - ta, 1e-6)), smooth((tc - t) / max(tc - tb, 1e-6))) * ((t > ta) & (t < tc))


def bounce_H(kind, ioi, vel):
    """peak lift of the hair (m) over one off-string arc [mine; Bach/Flesch-type practice: spiccato lifts a few cm at a slow tempo and less as it speeds up, sautille barely leaves the string]"""
    vf = 0.75 + 0.5 * vel / 127.0
    return float((np.clip(0.05 * ioi - 0.003, 0.008, 0.035) if kind == "spiccato" else np.clip(0.020 * ioi, 0.0018, 0.005)) * vf)


def plan_bow(notes, U, t, zlo, zhi, max_retake=0.6, hair_mid=None):
    """-> s(t) (m from the frog), pressure (0..1.2), per-unit info, bow info, extras. Direction alternates (down first; down again after a rest when the unit starts on a strong beat: a retake in the gap).
    Round 4 extras (arrays at 120 Hz): lift (m, the contact's height above the string along the normal), psi (deg, the bow's pitch about the string axis through the contact), dlt (deg, the roll lag of the hand), contact (bool)."""
    N = len(t); s = np.zeros(N); pres = np.zeros(N); info = []; mid = 0.5 * (zlo + zhi); pos = mid; last_end_t = 0.0; direction = -1; clipped = 0; speed_capped = 0; vmax = 0.0
    bpm_eq = 60.0 / max(0.15, float(np.median([n["t0"] - m["t0"] for m, n in zip(notes[:-1], notes[1:])] or [1.0])))
    segs = []; lift = np.zeros(N); psi = np.zeros(N); dlt = np.zeros(N); arcs = []; sets = []
    pos = 0.5 * sum(U[0].get("zone", (zlo, zhi))) if U else pos
    bouncy = lambda uu: uu is not None and KIND_OF.get(uu["notes"][0]["artic"] or "detache", "detache") in ("spiccato", "sautille") and len(uu["idx"]) == 1
    for u in U: u["notes"] = [notes[k] for k in u["idx"]]
    prev_air_end = None
    for ui, u in enumerate(U):
        zlo, zhi = u.get("zone", (zlo, zhi)); mid = hair_mid if (hair_mid is not None and zlo + 0.05 <= hair_mid <= zhi - 0.05) else 0.5 * (zlo + zhi); pos = mid if ui == 0 else pos
        ns = u["notes"]; kind = u["kind"] if u["kind"] in SUPPORTED else "detache"; u["kind_used"] = kind
        gap = u["t0"] - last_end_t; rest_before = gap >= 0.6 and ui > 0
        b0 = ns[0].get("b0", 0.0); strong = abs(b0 - round(b0)) < 0.05
        direction = 1 if ui == 0 else -direction
        if rest_before and strong: direction = 1
        dur = u["t1"] - u["t0"]; a_f = float(np.clip(u["vel"] / 127.0, 0.3, 1.0)); extra = {}
        if kind in ("spiccato", "sautille"):
            pu, nu = (U[ui - 1] if ui else None), (U[ui + 1] if ui + 1 < len(U) else None)
            gp = u["t0"] - pu["t0"] if (bouncy(pu) and u["t0"] - pu["t0"] < 0.9) else None; gn = nu["t0"] - u["t0"] if (bouncy(nu) and nu["t0"] - u["t0"] < 0.9) else None
            ioi = gn or gp or max(0.2, dur * 1.2)
            if kind == "spiccato" and ioi <= 0.20: kind = u["kind_used"] = "sautille"
            if ns[0]["artic"] == "sautille": kind = u["kind_used"] = "sautille"
            a0 = max(u["t0"] - 0.5 * (gp or ioi), last_end_t + 0.0); a1 = u["t0"] + 0.5 * (gn or ioi)
            cdur = float(np.clip(0.45 * min(dur, ioi), 0.035, 0.10)); c0 = u["t0"] - 0.025; c1 = u["t0"] + cdur; Hn = bounce_H(kind, ioi, u["vel"]); extra = dict(ioi=round(ioi, 3), H_mm=round(Hn * 1000, 1), contact_s=round(c1 - c0, 3))
            u["bounce"] = (c0, c1, Hn, gp is not None)
        elif kind == "staccato": a0, a1 = u["t0"], u["t0"] + max(0.06, min(0.55 * dur, 0.25))
        elif kind == "martele": a0, a1 = u["t0"], u["t0"] + max(0.08, min(0.6 * dur, 0.40))
        else: a0, a1 = u["t0"], u["t1"] - (0.04 if kind in ("detache", "accent") else 0.03)
        v = bow_speed(u["vel"], dur, bpm_eq) * (1.25 if kind == "staccato" else 1.15 if kind in ("spiccato", "sautille") else 1.0)
        if kind == "sautille": v *= 0.8
        e = envelope(kind, t, a0, a1, [n["t0"] for n in ns]); i0 = max(0, int(np.floor(a0 * HZ)) - 1); i1 = min(N, int(np.ceil(a1 * HZ)) + 2); mean_e = e[i0:i1].sum() / HZ
        L = v * mean_e
        if L < 0.2 and kind not in ("spiccato", "sautille"):                       # a short stroke toward the middle is longer than one away from it, so a run of short strokes drifts back to the middle of the hair (long strokes are not touched)
            v *= 1.0 + 0.6 * float(np.clip((mid - pos) / max(0.5 * (zhi - zlo), 1e-3), -1, 1)) * direction; L = v * mean_e
        room = (zhi - pos) if direction > 0 else (pos - zlo)
        retake_ok = (rest_before or gap >= 0.25) and kind != "martele"
        if retake_ok:                                                          # bring the bow, inside the gap and under the speed limit, to where an equal stroke is centred on the hair (a run of equal strokes then never moves it)
            can = max_retake * max(0.0, gap - 0.06); lo_s, hi_s = (zlo, zhi - L) if direction > 0 else (zlo + L, zhi); mid_e = min(max(mid, zlo + L / 2), zhi - L / 2) if zhi - zlo >= L else mid; want = min(max(mid_e - direction * L / 2, lo_s), hi_s) if hi_s >= lo_s else pos
            new = pos + min(max(want - pos, -can), can)
            if abs(new - pos) > 1e-6: segs.append((last_end_t, a0, pos, new)); pos = new
            room = (zhi - pos) if direction > 0 else (pos - zlo)
        scale = 1.0
        if L > room + 2e-3: scale = max(0.05, room / L); clipped += 1
        pk = float((v * e * scale).max())
        cap_v = 0.6 if kind in ("staccato", "spiccato", "sautille") else 0.7
        if pk > cap_v: scale *= cap_v / pk; speed_capped += 1
        sp = v * e * scale; vel_s = direction * sp; Ls = float(sp.sum() / HZ)
        s_end = pos + direction * Ls
        segs.append((a0, a1, pos, s_end, "stroke", i0, i1, vel_s))
        vmax = max(vmax, float(np.abs(vel_s).max()))
        pb = 0.35 + 0.35 * (u["vel"] / 127.0); pr = np.where((t >= a0) & (t < a1), pb, 0.0)
        if kind in ("accent", "martele"):
            eg = float(np.clip((pos - (zlo + 0.01)) / 0.05, 0.25, 1.0)) if direction > 0 else float(np.clip(((zhi - 0.01) - pos) / 0.05, 0.25, 1.0))      # near the end of the usable hair the arm is at its limit: the wrist gesture shrinks there (a clamped wrist is not a bite)
            pr = pr * (1.0 + (0.8 if kind == "accent" else 1.0) * np.exp(-np.maximum(t - a0, 0) / 0.10))
            w0 = max(last_end_t + 0.01, a0 - 0.20); w1 = a0 - 0.01; wl = w1 - w0
            if kind == "accent":
                # the SET: after the last stroke the hand rises a little (the hair leaves the string), then drops in just before the note: hair on the string 0.01 s before the onset, the stick tilting as the weight goes in
                if wl >= 0.06:
                    Hs = (0.007 + 0.015 * a_f) * min(1.0, wl / 0.14); tb = w0 + 0.55 * wl; sets.append((w0, tb, w1, Hs)); extra["set_mm"] = round(Hs * 1000, 1)
                else: extra["set_mm"] = 0.0
                psi += 3.5 * a_f * eg * ease_bump(t, a0 - 0.09, a0 + 0.02, a0 + 0.14)
            else:
                # martele: the bow is STOPPED on the string before (pressure builds, the stick tilts onto the hair: the pinch), the stroke is hammered off, and it stops dead on the string
                psi += 4.0 * a_f * eg * ease_bump(t, a0 - 0.14, a0 - 0.005, a0 + 0.10); pr = np.maximum(pr, np.where((t >= a0 - 0.12) & (t < a0), pb * (0.6 + 0.9 * smooth((t - (a0 - 0.12)) / 0.12)), 0.0))
            dlt += -(4.5 if kind == "accent" else 5.5) * a_f * eg * smooth((t - (a0 - 0.03)) / 0.04) * np.exp(-np.maximum(t - a0, 0) / 0.09) * (t >= a0 - 0.03)
        if kind == "staccato": pr = np.where((t >= a0 - 0.03) & (t < a1), pb * 1.25, 0.0)
        pres = np.maximum(pres, pr)
        info.append(dict(unit=ui, kind=kind, notes=len(ns), t0=round(a0, 3), t1=round(a1, 3), direction="down" if direction > 0 else "up", s0=round(pos, 3), s1=round(s_end, 3), length_m=round(Ls, 3), speed_peak=round(float(np.abs(sp).max()), 3),
                         speed_mean=round(Ls / max(a1 - a0, 1e-6), 3), budget_clipped=bool(scale < 1.0), requested_m=round(L, 3), **extra))
        pos = s_end; last_end_t = a1
    # ---- the lift: set windows (accent), air arcs (spiccato / sautille)
    for (w0, tb, w1, Hs) in sets: lift += Hs * ease_bump(t, w0, tb, w1)
    bu = [(ui, u) for ui, u in enumerate(U) if "bounce" in u]
    for k, (ui, u) in enumerate(bu):
        c0, c1, Hn, chained = u["bounce"]
        if k + 1 < len(bu) and bu[k + 1][0] == ui + 1:                          # the arc to the next note of the run
            n0 = bu[k + 1][1]["bounce"][0]; L_ = n0 - c1
            if L_ >= 0.03: arcs.append((c1, n0, Hn))
        if not chained:                                                          # the first note of a run: the hair comes down from the air out of the previous stroke
            pe = info[ui - 1]["t1"] + 0.02 if ui else max(0.0, c0 - 0.30)
            if c0 - pe >= 0.10: arcs.append((pe, c0, Hn * min(1.0, (c0 - pe) / 0.25)))
    for (ta, tb_, Hn) in arcs:
        w = np.clip((t - ta) / max(tb_ - ta, 1e-6), 0, 1); lift += Hn * np.sin(np.pi * w) * ((t >= ta) & (t < tb_))
    # the bow pivots in the fingers: pitch follows the lift and the bow's direction of travel (zero at the apex where the bow turns)
    # assemble s(t) from the segments: piecewise (hold, retake ramps, strokes)
    s = np.zeros(N); cur = mid; cursor = 0
    for sg in segs:
        if len(sg) == 4:                                                        # a retake: smooth move from `pos` to `new` over [ta, tb] (the gap before the stroke)
            ta, tb, p0, p1 = sg; ia, ib = max(cursor, int(round(ta * HZ))), int(round(tb * HZ))
            s[cursor:ia] = cur
            if p1 != p0 and ib > ia: n_ = np.arange(ia, ib); mv = abs(p1 - p0) / max_retake; ie = min(ib, ia + max(2, int(round(mv * HZ)))); w = smooth((np.arange(ia, ie) - ia) / max(1, ie - ia)); s[ia:ie] = p0 + (p1 - p0) * w; s[ie:ib] = p1
            else: s[ia:ib] = p0
            cursor = max(cursor, ib); cur = p1
        else:
            a0, a1, p0, p1, _, i0, i1, vel_s = sg; s[cursor:i0] = cur if cursor < i0 else s[cursor:i0]
            seg = p0 + np.cumsum(vel_s[i0:i1]) / HZ; s[i0:i1] = seg; cursor = i1; cur = float(seg[-1]) if len(seg) else cur
    s[cursor:] = cur
    vs = np.gradient(s) * HZ; psi += 150.0 * lift * np.tanh(vs / 0.06)             # 150 deg per m: a 3 cm lift tilts the stick 4.5 deg at full speed
    air = lift > LIFT_ON; pres = np.where(air, 0.0, pres)
    for u_, inf in zip(U, info):
        if "H_mm" in inf:
            a, b = int(round(inf["t0"] * HZ)), int(round(inf["t1"] * HZ)); inf["lift_peak_mm"] = round(float(lift[a:b + 1].max() * 1000), 1); inf["air_frac"] = round(float(air[a:b + 1].mean()), 2)
        if inf["kind"] == "accent":
            a = int(round((inf["t0"] - 0.22) * HZ)); b = int(round(inf["t0"] * HZ)); inf["set_peak_mm"] = round(float(lift[max(0, a):b + 1].max() * 1000), 1)
    return s, pres, info, dict(clipped=clipped, speed_capped=speed_capped, speed_max=vmax, bpm_eq=bpm_eq), dict(lift=lift, psi=psi, dlt=dlt, air=air)


def mm_checks(notes, U, uinfo, s, t, ex):
    """the motion-map checks of work/format/motion_map_v001.md and v002.md, on the planned bow position (120 Hz): per family, the units that fail"""
    v = np.gradient(s) * HZ; res = {k: dict(n=0, bad=[]) for k in ("detache", "legato", "staccato", "accent", "portato", "martele", "spiccato", "sautille")}; lift, air = ex["lift"], ex["air"]
    for ui, (u, inf) in enumerate(zip(U, uinfo)):
        k = inf["kind"]; a, b = int(round(inf["t0"] * HZ)), int(round(inf["t1"] * HZ)); sg = 1.0 if inf["direction"] == "down" else -1.0; seg = sg * v[a + 2:b - 1]
        if len(seg) < 3: continue
        res[k]["n"] += 1; mean = float(np.abs(seg).mean()) + 1e-9; bad = []
        if abs(v[a:b + 1]).max() > 0.705: bad.append("speed>0.7")
        if seg.min() < -0.02 and k not in ("spiccato", "sautille"): bad.append("reverses")
        ns = [notes[i] for i in u["idx"]]
        if k == "legato":
            inner = [(int(round(n["t0"] * HZ)) - 3, int(round(n["t0"] * HZ)) + 3) for n in ns[1:]]; mn = min([float((sg * v[x0:x1]).min()) for x0, x1 in inner] or [mean])
            if mn < 0.8 * mean: bad.append(f"inner dip {mn / mean:.2f}")
        if k == "portato":
            dips = [float((sg * v[int(round(n["t0"] * HZ)) - 2:int(round(n["t0"] * HZ)) + 2]).min()) for n in ns[1:]]
            if dips and max(dips) > 0.45 * mean: bad.append(f"dip {max(dips) / mean:.2f}")
        if k in ("accent", "martele"):
            pk = float((sg * v[a:a + int(0.15 * HZ)]).max()); mn_ = float((sg * v[a + int(0.2 * HZ):b - 1]).mean()) if b - a > int(0.35 * HZ) else mean
            if pk < 1.8 * max(mn_, 1e-6) and b - a > int(0.35 * HZ): bad.append(f"spike {pk / max(mn_, 1e-6):.2f}")
            if k == "accent" and inf.get("set_mm", 0) > 0 and inf.get("set_peak_mm", 0) < 4.0: bad.append(f"set only {inf.get('set_peak_mm')} mm")
            if k == "martele":
                nxt = U[ui + 1]["t0"] if ui + 1 < len(U) else inf["t1"] + 0.3; nxt = min(nxt, inf["t1"] + 0.2); g0, g1 = int(round((inf["t1"] + 0.02) * HZ)), int(round((nxt - 0.12) * HZ))
                if g1 > g0 and abs(s[g1] - s[g0]) > 0.005: bad.append("moves in the gap")
                if air[max(0, a - 12):b + 1].any(): bad.append("hair off the string")
        if k == "staccato":
            nxt = U[ui + 1]["t0"] if ui + 1 < len(U) else inf["t1"] + 0.3; g0, g1 = int(round((inf["t1"] + 0.02) * HZ)), int(round((nxt - 0.12) * HZ))
            if g1 > g0 and abs(s[g1] - s[g0]) > 0.02: bad.append("moves in the gap")
            if inf["t1"] - inf["t0"] > 0.2501: bad.append("long")
        if k in ("spiccato", "sautille") and ui + 1 < len(U) and "bounce" in U[ui + 1]:
            lo, hi = (8.0, 40.0) if k == "spiccato" else (1.5, 8.0)
            if u["idx"] and inf.get("lift_peak_mm") is not None and not (lo <= inf["lift_peak_mm"] <= hi) and inf["lift_peak_mm"] > 0: bad.append(f"lift {inf['lift_peak_mm']} mm outside {lo}-{hi}")
            if inf.get("air_frac", 0) < 0.25: bad.append(f"air only {inf.get('air_frac')}")
            if inf.get("contact_s", 0) > 0.55 * inf.get("ioi", 1): bad.append("contact too long")
        if bad: res[k]["bad"].append((ui, bad))
    return res


DPHI_F = tuple(range(-90, -30, 15)) + tuple(range(-30, 31, 3)) + tuple(range(45, 121, 15))


def arm_perf2(S, h, W, Hm, curls, ident, qf=None, phi=None):
    """SE.arm_perf with an optional fixed swivel plan (deg, per frame): rig.solve(phi=...) instead of the rig's own comfort plan"""
    rig = S.rig[h]; out = rig.solve(W, Hm, phi=phi); N = len(W); perf = SE.bake.assemble(rig, out, W, Hm, curls, 0.0, None, "cello", f"{ident}_{h}", events=[], contacts=[], mode=None)
    if qf is not None:
        H = S.H[h]
        for n_, f in enumerate(range(0, N, EV)):
            Pb, _ = H.bones(out["Hw"][f], out["pts"]["W"][f], qf[f]); perf["delta"][n_].update(Pb)
        perf["qf"] = qf
    return perf, out


def stop_swivel_offset(S, h, W, Hm):
    """the swivel offset (deg, from the rig's prior) of one stopping posture, chosen by solving the arm at each candidate and measuring the forearm and upper arm against the cello's BODY solids (the neck and fingerboard are skipped: the wrist end of the forearm capsule is at the neck by construction), a joint-limit clamp counted as 1000 mm"""
    rig = S.rig[h]; C = S.C; Wr = np.repeat(W[None], 3, 0); Hr = np.repeat(Hm[None], 3, 0); S0, _ = rig.shoulder(np.zeros(3), np.zeros(3)); pri = deg(rig.prior(S0, rig.to_chest(Wr))); sol = [so for so in C.solids() if so["name"].startswith("body")]; best = None
    for dp in DPHI_F:
        o = rig.solve(Wr, Hr, phi=pri + dp); Sx, Ex, Wx = o["pts"]["S"][1], o["pts"]["E"][1], o["pts"]["W"][1]; pen = 0.0
        for a_, b_, r in ((Sx + (Ex - Sx) * 0.45, Ex, 0.043), (Ex, Wx, 0.038)):
            pts = np.stack([a_ + (b_ - a_) * u for u in np.linspace(0, 1, 6)], 0)
            for so in sol: pen = max(pen, float(np.maximum(0, -(C.sdf(pts, so) - r)).max()))
        clamp = any(bool(v[1]) for v in o["flags"]["limit_clamp"].values()) or bool(o["flags"]["swing_clamp"][1] or o["flags"]["twist_clamp"][1])
        ell = float(np.sqrt(o['flags']['wrist_ellipse']).max()); sc = pen * 1000 + (1000.0 if clamp else 0.0) + 300.0 * max(0.0, ell - 0.95) + 0.05 * abs(dp)
        if best is None or sc < best[0]: best = (sc, dp)
    return best[1]



def bow_zone(S, h, i, x, sg, mid_s, pen_mm=3.0):
    """the run of hair positions around mid_s where the solved bow arm is clean on string i (see the call)"""
    C = S.C; rig = S.rig[h]; W, R, *_ = BW.targets(C, i, x, sg); o = rig.solve(W, R); fl = o["flags"]; bad = fl["swing_clamp"] | fl["twist_clamp"] | fl["reach_over"] | (np.sqrt(fl["wrist_ellipse"]) > 1.0) | (fl["reach_ratio"] > 0.97)
    for v in fl["limit_clamp"].values(): bad = bad | v
    sol = [so for so in C.solids() if so["name"].startswith("body")]; pen = np.zeros(len(sg)); Sx, Ex, Wx = o["pts"]["S"], o["pts"]["E"], o["pts"]["W"]; hy = o["Hw"][:, :, 1]
    for a_, b_, r in ((Sx + (Ex - Sx) * 0.45, Ex, 0.043), (Ex, Wx, 0.038), (Wx, Wx + hy * CFG["capsules"]["hand"]["len"], CFG["capsules"]["hand"]["r"])):
        pts = np.stack([a_ + (b_ - a_) * u for u in np.linspace(0, 1, 6)], 1)
        for so in sol: pen = np.maximum(pen, np.maximum(0, -(C.sdf(pts, so) - r)).max(-1))
    ok = ~bad & (pen * 1000 <= pen_mm); idx = np.nonzero(ok)[0]
    if not len(idx): return (float(sg[len(sg) // 2] - 0.03), float(sg[len(sg) // 2] + 0.03))
    runs = np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1); run = min(runs, key=lambda g: abs(0.5 * (sg[g[0]] + sg[g[-1]]) - mid_s) if not (sg[g[0]] <= mid_s <= sg[g[-1]]) else -len(g))
    return (float(sg[run[0]]), float(sg[run[-1]]))

# ====================================================================== the clip
def fit_rho(C, P, rig, i, x_D, seed=1):
    """the bow's roll for another string with the grip fixed: DE on rho0, rho1 over the playing zone"""
    core, ext = F2.zone_samples(C); s = np.concatenate([core, ext])
    def f(y):
        x = np.array([x_D[0], x_D[1], y[0], y[1], *x_D[4:]]); W, R, *_ = BW.targets(C, i, x, s); pr, dp, v, pen = CL.probe_best(rig, C, P, W, R); return float(3 * v[:len(core)].max() + v[:len(core)].mean() + 0.3 * v[len(core):].max())
    r = differential_evolution(f, [(-25, 25), (-25, 25)], maxiter=30, popsize=10, seed=seed, tol=1e-6, polish=False); x = np.array(x_D, float); x[2:4] = r.x; return x, float(r.fun)


def frames_from3(C, x, s, Cp, th, psi):
    """BW.frames_from with the bow pitched by psi (deg) about the string axis through the contact point Cp (the bow pivots in the fingers: one end rises as the hair lifts)"""
    al, ga, r0, r1, gx, gy, gz = x; dh, uh = BW.grip_axes(al, ga); Fh = np.stack([dh, uh, np.cross(dh, uh)], 1); s = np.asarray(s, float); th = rad(np.asarray(th, float)); ps = rad(np.asarray(psi, float))
    d0 = np.broadcast_to(C.w_hat, (len(s), 3)); u0 = np.cos(th)[:, None] * C.n_hat + np.sin(th)[:, None] * (-C.s_hat)
    ax = C.s_hat; rot = lambda v: v * np.cos(ps)[:, None] + np.cross(ax, v) * np.sin(ps)[:, None] + ax[None] * (v @ ax)[:, None] * (1 - np.cos(ps))[:, None]
    d = rot(np.array(d0)); u = rot(u0); Fw = np.stack([d, u, np.cross(d, u)], 2); R = Fw @ Fh.T
    sg = Y["bow"]["grip_from_hair_start"] * C.bow_scale; W = Cp - np.einsum("nij,nj->ni", R, np.array([gx, gy, gz])[None] + (s - sg)[:, None] * dh[None]); return W, R, d, u, dh


def build(spec, scale, left_handed, fit_key="fit2", verbose=True):
    t0_ = time.time(); mirror = left_handed; bow_h, stop_h = ("L", "R") if left_handed else ("R", "L"); lab = LABEL[scale]; BW.set_hand(bow_h)
    fp = OUT / (f"bow_fit2_{scale}_lefty.json" if left_handed else f"bow_fit2_{scale}.json") if fit_key == "fit2" else OUT / (f"bow_fit_{scale}_lefty.json" if left_handed else f"bow_fit_{scale}.json")
    fit = json.load(open(fp))[str(scale)]; seat = fit["seat"]; S = SE.Scene(scale, seat["placement"], lean=seat["lean"], turn=seat["turn"], mirror=mirror); C = S.C; x_D = np.array(fit["grip"])
    notes = [dict(n) for n in spec["notes"]]; notes.sort(key=lambda n: n["t0"])
    # ---- fingering
    fing = plan_fingering(notes, C.open_midi); played = [k for k in range(len(notes)) if fing[k] is not None]; cut = [k for k in range(len(notes)) if fing[k] is None]
    notes_p = [notes[k] for k in played]; fing_p = [fing[k] for k in played]
    lead = spec.get("lead", 0.8); tail = spec.get("tail", 0.8); T = notes_p[-1]["t1"] + tail; N = int(round(T * HZ)); t = np.arange(N) / HZ
    strings_used = sorted({f["string"] for f in fing_p}); keys_used = sorted({(f["string"], f["b"]) for f in fing_p})
    if verbose: print(f"{spec['name']}: {len(notes)} notes, {len(cut)} cut, strings {[STR_ID[i] for i in strings_used]}, frames {[(STR_ID[i], b) for i, b in keys_used]}", flush=True)
    # ---- bow: grips per string, the usable hair (intersection over the strings used)
    grips = {2: x_D}
    for i in strings_used:
        if i not in grips: grips[i], c_ = fit_rho(C, S.P, S.rig[bow_h], i, x_D); (print(f"  grip roll on {STR_ID[i]}: cost {c_:.2f}", flush=True) if verbose else None)
    lo, hi = np.array(Y["bow"]["contact_range"]) * C.bow_scale; sg_ = np.linspace(lo, hi, 61); core, ext = F2.zone_samples(C); mid_s = 0.5 * (core[0] + core[-1]); zones = {}; dps = {}
    for i in strings_used:                                     # the usable hair per string, by SOLVING the arm over the whole hair with the rig's own swivel plan (not a probe): no clamp, no limit hit, reach <= 0.97, arm and hand clear of the body (<= 3 mm)
        zones[i] = bow_zone(S, bow_h, i, grips[i], sg_, mid_s); dps[i] = None
    zlo = max(z[0] for z in zones.values()); zhi = min(z[1] for z in zones.values())
    if zhi - zlo < 0.06: zlo, zhi = float(core[0]), float(core[-1])
    U = units_of(notes_p)
    for u in U:
        zs = [zones[fing_p[k]["string"]] for k in u["idx"]]; za, zb = max(z[0] for z in zs) + 0.01, min(z[1] for z in zs) - 0.01; u["zone"] = (za, zb) if zb - za >= 0.06 else (min(z[0] for z in zs), max(z[0] for z in zs) + 0.06)
    s, pres, uinfo, binfo, ex = plan_bow(notes_p, U, t, zlo, zhi, hair_mid=0.5 * (lo + hi)); lift, psi, dlt, air = ex["lift"], ex["psi"], ex["dlt"], ex["air"]
    if verbose: print(f"usable hair by string { {STR_ID[i]: tuple(round(v, 3) for v in z) for i, z in zones.items()} }; common {zlo:.3f}-{zhi:.3f} m, {len(U)} bow units, budget clipped {binfo['clipped']}, peak speed {binfo['speed_max']:.2f} m/s", flush=True)
    # which string the bow is on: a coordinate q(t) in 0..3, moving to the next unit's string during the last 0.10 s before its first note
    q = np.full(N, float(fing_p[0]["string"]));
    for ui, u in enumerate(U):
        si = fing_p[u["idx"][0]]["string"]; prev = fing_p[U[ui - 1]["idx"][-1]]["string"] if ui else si
        if si != prev: q = q + (si - prev) * smooth((t - (u["t0"] - 0.10)) / 0.10) * (t < u["t0"] + 1.0) + (si - prev) * (t >= u["t0"] + 1.0)
    # within a slur group the bow crosses strings during the group (by the notes' strings), smoothly 0.08 s before each note
    for ui, u in enumerate(U):
        for kk in u["idx"][1:]:
            si, pv = fing_p[kk]["string"], fing_p[kk - 1]["string"]
            if si != pv: q = q + (si - pv) * smooth((t - (notes_p[kk]["t0"] - 0.08)) / 0.08) * (t < notes_p[kk]["t0"] + 1.0) + (si - pv) * (t >= notes_p[kk]["t0"] + 1.0)
    q = np.clip(q, 0, 3)
    pts = [BW.contact_pt(C, i) for i in range(4)]
    qi = np.floor(np.clip(q, 0, 2.999)).astype(int); w_ = q - qi; P4 = np.stack(pts, 0); Cp = P4[qi] * (1 - w_)[:, None] + P4[qi + 1] * w_[:, None]
    def roll_i(i): return BW.roll_of(C, grips.get(i, x_D), s)
    R4 = np.stack([roll_i(i) for i in range(4)], 0); th = R4[qi, np.arange(N)] * (1 - w_) + R4[qi + 1, np.arange(N)] * w_
    Cpl = Cp + lift[:, None] * C.n_hat[None]; Wb, Rb, d, u_b, dh = frames_from3(C, x_D, s, Cpl, th + dlt, psi)
    # ---- the stopping hand
    bank = Bank(S, stop_h, f"{lab}_{'left' if left_handed else 'right'}_{fp.stem}", verbose); post = {key: bank.get(*key) for key in keys_used}; cs_ = {key: bank.case(*key) for key in keys_used}
    pose = {key: cs_[key].pose(np.asarray(post[key], float)[:, None]) for key in keys_used}
    frames = []; fidx = []                                                      # the distinct consecutive frames and each note's index into them
    for f in fing_p:
        key = (f["string"], f["b"])
        if not frames or frames[-1] != key: frames.append(key)
        fidx.append(len(frames) - 1)
    u_t = np.zeros(N); tin = [n["t0"] for n in notes_p]; prev_end = 0.0; shift_wins = []
    for k in range(1, len(notes_p)):
        if fidx[k] != fidx[k - 1]:
            te = tin[k] - 0.03; ln = min(0.35, max(0.12, 0.7 * (tin[k] - tin[k - 1]))); ts = max(te - ln, prev_end + 0.005, tin[k - 1] + 0.02); te = max(te, ts + 0.06); prev_end = te
            u_t += smooth((t - ts) / (te - ts)); shift_wins.append((k - 1, ts, te))
    u_t = np.clip(u_t, 0, len(frames) - 1)
    Wf = np.stack([pose[k][0][0] for k in frames]); Hf = np.stack([pose[k][1][0] for k in frames]); Tf = np.stack([cs_[k].targets for k in frames])           # (J,3), (J,3,3), (J,5,3)
    j0 = np.clip(np.floor(u_t).astype(int), 0, max(0, len(frames) - 2)); lam = u_t - j0; j1 = np.minimum(j0 + 1, len(frames) - 1)
    W_s = Wf[j0] * (1 - lam)[:, None] + Wf[j1] * lam[:, None]; T_s = Tf[j0] * (1 - lam)[:, None, None] + Tf[j1] * lam[:, None, None]
    Hm_s = np.zeros((N, 3, 3))
    if len(frames) > 1:
        for jj in range(len(frames) - 1):
            m = (j0 == jj)
            if m.any(): Hm_s[m] = Slerp([0, 1], Rot.from_matrix(np.stack([Hf[jj], Hf[jj + 1]])))(lam[m]).as_matrix()
    else: Hm_s[:] = Hf[0]
    down = np.zeros((N, 5)); rel_t = {}
    for k, (n, f) in enumerate(zip(notes_p, fing_p)):
        if f["f"] == 0: continue
        nxt = notes_p[k + 1] if k + 1 < len(notes_p) else None; t_rel = (nxt["t0"] + 0.05) if (nxt and nxt["t0"] - n["t1"] < 0.03) else n["t1"] + 0.03
        up = smooth((t - (n["t0"] - 0.22)) / 0.20); rel = smooth((t - t_rel) / 0.12); down[:, f["f"]] = np.maximum(down[:, f["f"]], up * (1 - rel))
    tgt = T_s.copy()
    for dg in range(1, 5): tgt[:, dg] = T_s[:, dg] + (LIFT * (1 - down[:, dg]))[:, None] * C.n_hat[None]
    H_s = S.H[stop_h]
    def ik_all(Wx, Hx):
        qf_ = np.zeros((N, 5, 3)); ms_ = np.zeros((N, 5))
        for i in range(5): qf_[:, i], ms_[:, i] = H_s.ik(i, np.einsum("nji,nj->ni", Hx, tgt[:, i] - Wx))
        return qf_, ms_
    qf, miss = ik_all(W_s, Hm_s)
    # ---- vibrato (R-618): the stopping fingertip stays on its stop, the hand and forearm rock about it along the string. A rotation of the hand about the fingertip (axis across the strings) moves the knuckle along the string by r * theta (r = fingertip to knuckle, measured from the first IK pass) and the wrist further out
    vib = []; W_0, Hm_0 = W_s.copy(), Hm_s.copy(); piv = np.zeros((N, 3)); J0, _ = H_s.fk(qf); Wv = W_s.copy(); Hv = Hm_s.copy(); any_v = np.zeros(N, bool)
    if spec.get("vibrato", True):
        for k, (n, f) in enumerate(zip(notes_p, fing_p)):
            dur = n["t1"] - n["t0"]
            if f["f"] == 0 or dur < VIB_MIN_S or (n["artic"] or "sustain") not in VIB_OK: continue
            ts, te = n["t0"] + 0.15, n["t1"]
            for (kk, sa, sb) in shift_wins:
                if kk == k: te = min(te, sa - 0.02)                  # the hand shifts to the next frame: the vibrato has faded before it starts
            if te - ts < 0.45: continue
            win = (t >= ts) & (t < te); fi = min(int(round((ts + 0.3) * HZ)), N - 1)
            tipw = Hm_s[fi] @ J0[fi, f["f"], 3] + W_s[fi]; knw = Hm_s[fi] @ J0[fi, f["f"], 0] + W_s[fi]; kv = knw - tipw; r_k = float(np.linalg.norm(kv)); kh = kv / r_k
            ax = np.cross(C.s_hat, kh); sin_phi = float(np.linalg.norm(ax)); ax = ax / max(sin_phi, 1e-9); sgn = 1.0 if np.dot(np.cross(ax, kv), -C.s_hat) > 0 else -1.0       # rotation axis: the knuckle then travels along the string (its component perpendicular to the finger)
            Ak = (3.0 + 2.0 * float(np.clip((n["vel"] - 40) / 80.0, 0, 1))) * 1e-3; rate = 5.2 + 1.1 * ((k * 0.6180339) % 1.0); th_max = min(Ak / (r_k * max(sin_phi, 0.4)), rad(VIB_ROCK_MAX_DEG)); Ak = min(Ak, th_max * r_k * max(sin_phi, 0.4))
            env = smooth((t - ts) / 0.30) * smooth((te - t) / 0.12) * win; thv = sgn * env * np.sin(2 * np.pi * rate * (t - ts)) * th_max; pv = tgt[:, f["f"]]
            wr = W_s[fi] - pv[fi]; vwr = np.cross(ax, wr) * sgn; aw_rot = float(vwr @ -C.s_hat) * th_max * 1.0         # the wrist's travel along the string from the rotation alone (signed against the knuckle's)
            Aw = VIB_HAND_X * Ak; extra = max(0.0, Aw - abs(aw_rot)) * (1.0 if aw_rot >= 0 else -1.0)                     # the hand swings MORE than the knuckle: the wrist gets the rest as a slide along the string (the finger flexes to keep its tip on the stop)
            Rv = Rot.from_rotvec(thv[:, None] * ax[None]); Wk = pv + Rv.apply(W_s - pv) + (env * np.sin(2 * np.pi * rate * (t - ts)) * extra)[:, None] * (-C.s_hat)[None]; Hk = np.einsum("nij,njk->nik", Rv.as_matrix(), Hm_s)
            for dg in range(5):                                                                                   # the other digits ride with the hand (a lifted finger does not stay still in the air while the hand rocks); the stopped finger's tip stays
                if dg != f["f"]: tgt[win, dg] = (pv + Rv.apply(tgt[:, dg] - pv))[win]
            Wv = np.where(win[:, None], Wk, Wv); Hv = np.where(win[:, None, None], Hk, Hv); any_v |= win
            vib.append(dict(note=k, t0=round(ts, 3), t1=round(te, 3), finger=f["f"], rate_hz=round(rate, 2), knuckle_mm_set=round(Ak * 1000, 2), r_knuckle_mm=round(r_k * 1000, 1), finger_vs_string_deg=round(float(np.degrees(np.arcsin(min(1.0, sin_phi)))), 1), rock_deg=round(float(np.degrees(th_max)), 2)))
        if vib: W_s, Hm_s = Wv, Hv; qf, miss = ik_all(W_s, Hm_s)
    J, _ = H_s.fk(qf); tipS = np.einsum("nij,nkj->nki", Hm_s, J[:, :, 3]) + W_s[:, None]
    # ---- the arms
    curl = np.repeat(np.array([[0.35, 0.55, 0.55, 0.55, 0.5]]), N, 0)
    dp_k = [stop_swivel_offset(S, stop_h, pose[k][0][0], pose[k][1][0]) for k in frames]; dp_f = np.array(dp_k, float); dpt = dp_f[j0] * (1 - lam) + dp_f[j1] * lam
    rs = S.rig[stop_h]; S0, _ = rs.shoulder(np.zeros(N), np.zeros(N)); phi_s = deg(rs.prior(S0, rs.to_chest(W_0))) + dpt
    pB, _ = SE.arm_perf(S, bow_h, Wb, Rb, curl, "play2_bow", qf=None); pS, _ = arm_perf2(S, stop_h, W_s, Hm_s, np.zeros((N, 5)), "play2_stop", qf=qf, phi=phi_s); perf = {bow_h: pB, stop_h: pS}
    Wa, Ha = pB["pts"]["W"], pB["Hw"]; al, ga, r0, r1, gx, gy, gz = x_D; dh_, uh_ = BW.grip_axes(al, ga); g = np.array([gx, gy, gz]); sgp = Y["bow"]["grip_from_hair_start"] * C.bow_scale
    err = deg(np.arccos(np.clip((np.einsum("nij,j->ni", Ha, dh_) * d).sum(1), -1, 1))); dev = Wa + np.einsum("nij,nj->ni", Ha, g[None] + (s - sgp)[:, None] * dh_[None]) - Cpl
    drift = dev @ C.s_hat; nrm = dev @ C.n_hat; fl = pB["flags"]; sw = fl["swing_clamp"] | fl["twist_clamp"]; chB = pB["ch"]
    sounding = np.zeros(N)
    for u in U: sounding[(t >= u["t0"] + 0.02) & (t < u["t1"] - 0.02)] = 1
    ua = pB["pts"]["E"] - pB["pts"]["S"]; un = ua / np.linalg.norm(ua, axis=1, keepdims=True); fa = pB["pts"]["W"] - pB["pts"]["E"]; fn = fa / np.linalg.norm(fa, axis=1, keepdims=True)
    on = sounding > 0; ua_down = deg(np.arccos(np.clip(-un[:, 2], -1, 1))); el_int = deg(np.arccos(np.clip((-un * fn).sum(1), -1, 1)))
    ua_sweep = float(deg(np.arccos(np.clip(un[on] @ un[on].mean(0) / np.linalg.norm(un[on].mean(0)), -1, 1))).max()) if on.any() else 0.0
    fa_swing = float(deg(np.arccos(np.clip(fn[on] @ fn[on].mean(0) / np.linalg.norm(fn[on].mean(0)), -1, 1))).max()) if on.any() else 0.0
    bowm = dict(bow_axis_err_deg_max=jr(err.max()), contact_drift_along_string_mm_max=jr(np.abs(drift).max() * 1000, 1), contact_normal_miss_mm_max=jr(np.abs(nrm).max() * 1000, 1), reach_ratio_max=jr(fl["reach_ratio"].max(), 3), reach_ratio_mean_sounding=jr(fl["reach_ratio"][on].mean(), 3) if on.any() else None,
                frames_over_0_97=int(fl["reach_over"].sum()), unattained_mm_max=jr(fl["unattained_m"].max() * 1000, 1), wrist_clamp_frames=int(sw.sum()), pron_range_deg=[jr(chB["pron"].min(), 1), jr(chB["pron"].max(), 1)], wrist_ellipse_max=jr(np.sqrt(fl["wrist_ellipse"].max()), 3),
                hair_zone_m=[jr(zlo, 3), jr(zhi, 3)], stroke_len_m=[jr(min(i_["length_m"] for i_ in uinfo), 3), jr(float(np.mean([i_["length_m"] for i_ in uinfo])), 3), jr(max(i_["length_m"] for i_ in uinfo), 3)], bow_speed_peak_m_s=jr(binfo["speed_max"], 3), budget_clipped_units=binfo["clipped"],
                upper_arm_from_down_deg=[jr(ua_down[on].min(), 1), jr(ua_down[on].max(), 1)] if on.any() else None, upper_arm_sweep_deg=jr(ua_sweep, 1), forearm_swing_deg=jr(fa_swing, 1), elbow_interior_deg=[jr(el_int[on].min(), 1), jr(el_int[on].max(), 1)] if on.any() else None,
                sh_flex_range=[jr(chB["sh_flex"][on].min(), 1), jr(chB["sh_flex"][on].max(), 1)] if on.any() else None, sh_abd_range=[jr(chB["sh_abd"][on].min(), 1), jr(chB["sh_abd"][on].max(), 1)] if on.any() else None, elbow_flex_range=[jr(chB["elbow"][on].min(), 1), jr(chB["elbow"][on].max(), 1)] if on.any() else None, trunk_lean_deg=jr(seat["lean"], 1))
    chk, _ = SE.arm_checks(pB, bow_h, bow_h); a2, _ = SE.arm_checks(pS, stop_h, stop_h); chk.update(a2); mmc = mm_checks(notes_p, U, uinfo, s, t, ex)
    def put(nm, ok, val, lim, tx, hand): chk[nm] = {"pass": bool(ok), "value": val, "limit": lim, "frames": 0, "hand": hand, "text": tx}
    put("bow-line straightness", err.max() <= 3.0, bowm["bow_axis_err_deg_max"], 3.0, "angle between the solved bow axis and the bridge direction, worst frame (deg)", bow_h)
    put("contact drift along string", np.abs(drift).max() <= 0.005, bowm["contact_drift_along_string_mm_max"], 5.0, "the solved bow line's contact vs the planned one, along the string (mm)", bow_h)
    put("wrist clamp frames", sw.sum() == 0, bowm["wrist_clamp_frames"], 0, "frames where the wrist ellipse or the twist budget was hit (120 Hz)", bow_h)
    for fam, r_ in mmc.items():
        if r_["n"]: put(f"motion map: {fam}", not r_["bad"], f"{r_['n'] - len(r_['bad'])}/{r_['n']}", "all units", f"units of the {fam} row passing its checks (work/format/motion_map_v001.md); failing: {r_['bad'][:4]}", bow_h)
    slow = [i_["speed_mean"] for i_ in uinfo if i_["budget_clipped"]]; put("bow budget", all(v_ >= 0.08 for v_ in slow), f"{binfo['clipped']} shortened, slowest {min(slow) if slow else 0:.2f} m/s", ">= 0.08 m/s", "bow units whose stroke was shortened (speed reduced) because the usable hair ran out; passes while the slowed bow still moves at >= 0.08 m/s", bow_h)
    put("bow speed cap", True, binfo["speed_capped"], 0, "bow units whose speed was cut to the 0.7 m/s cap (informational)", bow_h)
    over = np.array([max(0.0, -LH.margins(H_s, qf[f]).min()) for f in range(0, N, 4)]); spd = np.abs(np.diff(qf, axis=0)) * HZ; cap = HD.FC["speed_caps"]; capn = np.array([[cap["thumb_cmc"], cap["thumb_cmc"], cap["thumb_mcp"]]] + [[cap["mcp"], cap["abd"], cap["pip"]]] * 4)
    d2 = np.abs(np.diff(qf, 2, axis=0)); put("C-FNG-1 joint range", over.max() <= CFG["margin_deg"], jr(over.max()), CFG["margin_deg"], "deg over a hard finger limit, worst frame", stop_h)
    put("C-FNG-2 finger speed", (spd / capn).max() <= 1.0, jr((spd / capn).max()), 1.0, "worst finger joint speed (x its hard cap)", stop_h); put("C-FNG-3 finger continuity", d2.max() <= HD.FC["step_deg"], jr(d2.max()), HD.FC["step_deg"], "second difference per 120 Hz frame (deg)", stop_h)
    # ---- vibrato measured from the solved frames (120 Hz) and from the 30 fps samples the file carries: rate, width at the knuckle and at the wrist, the fingertip's hold, the pad's roll (finger joint swing)
    vm = []
    if os.environ.get('DBG'): np.savez('/tmp/strings_midi2motion_dbg.npz', t=t, W_s=W_s, Hm_s=Hm_s, W_0=W_0, Hm_0=Hm_0, J=J, J0=J0, tgt=tgt, tipS=tipS, qf=qf, sw=sw, lift=lift, psi=psi, dlt=dlt, s=s, el=el_int, s_hat=C.s_hat, w_hat=C.w_hat, n_hat=C.n_hat)
    for v_ in vib:
        a, b = int(round((v_["t0"] + 0.35) * HZ)), int(round((v_["t1"] - 0.12) * HZ)); f_ = v_["finger"]
        if b - a < 12: continue
        Kn = np.einsum("nij,nj->ni", Hm_s[a:b], J[a:b, f_, 0]) + W_s[a:b]; ks = Kn @ C.s_hat; ws = W_s[a:b] @ C.s_hat; ts_ = tipS[a:b, f_] @ C.s_hat; tipw = tipS[a:b, f_]; tg = tgt[a:b, f_]
        def rate_of(x, fs):
            x = x - x.mean(); n = max(len(x) * 8, 512); F = np.abs(np.fft.rfft(x * np.hanning(len(x)), n)); fr = np.fft.rfftfreq(n, 1.0 / fs); m = (fr > 3) & (fr < 9); return float(fr[m][np.argmax(F[m])])
        k30 = ks[::EV]; amp = lambda x: float((x.max() - x.min()) / 2 * 1000)
        pip = qf[a:b, f_, 1]; vm.append(dict(note=v_["note"], rate_hz_120=round(rate_of(ks, HZ), 2), rate_hz_30fps=round(rate_of(k30, HZ / EV), 2), planned_hz=v_["rate_hz"], knuckle_halfwidth_mm=round(amp(ks), 2), wrist_halfwidth_mm=round(amp(ws), 2), tip_along_string_mm=round(amp(ts_), 2),
                                           tip_miss_max_mm=round(float(miss[a:b, f_].max() * 1000), 2), finger_joint_swing_deg=round(float((qf[a:b, f_].max(0) - qf[a:b, f_].min(0)).max() / 2), 1), knuckle_width_set_mm=v_["knuckle_mm_set"]))
    if vm:
        put("vibrato rate", all(5.0 <= v_["rate_hz_120"] <= 6.5 for v_ in vm), f"{min(v_['rate_hz_120'] for v_ in vm)}-{max(v_['rate_hz_120'] for v_ in vm)} Hz", "5.0-6.5 Hz", "vibrato rate on the solved knuckle track (FFT peak over the full-width part of each vibrato note)", stop_h)
        put("vibrato width", all(2.0 <= v_["knuckle_halfwidth_mm"] <= 5.5 for v_ in vm), f"{min(v_['knuckle_halfwidth_mm'] for v_ in vm)}-{max(v_['knuckle_halfwidth_mm'] for v_ in vm)} mm", "2-5.5 mm", "half-width of the knuckle (MCP) along the string; the wrist swings more (meta.vibrato)", stop_h)
        put("vibrato tip held", all(v_["tip_miss_max_mm"] <= 2.0 and v_["tip_along_string_mm"] <= 1.5 for v_ in vm), f"miss {max(v_['tip_miss_max_mm'] for v_ in vm)} mm, along string {max(v_['tip_along_string_mm'] for v_ in vm)} mm", "miss <= 2.0, along <= 1.5 mm", "rolling contact: the fingertip stays on its stop (miss to the stop <= 2 mm, its own travel along the string <= 1.5 mm half-width) while the pad rolls (the finger joints swing, meta.vibrato.finger_joint_swing_deg); judged on the vibrato frames only", stop_h)
    # ---- events and notes (a note = one row; strokes are per bow unit)
    ev = []; rows = []; fingers_hit = 0; strokes_ok = 0
    for k, (n, f) in enumerate(zip(notes_p, fing_p)):
        fr = int(round((n["t0"] + 0.05) * HZ)); fr = min(fr, N - 1); name = STR_ID[f["string"]]
        if f["f"]:
            m_ = float(miss[fr, f["f"]] * 1000); ev.append(dict(t=round(n["t0"] - 0.05, 3), hand=stop_h, kind="stop", string=name, finger=f["f"], pos=f"b{f['b']}", note=int(n["midi"]), target=[round(float(v_), 4) for v_ in tgt[fr, f["f"]]], miss_mm=jr(m_, 2), ok=bool(m_ <= 2.0), artic=n["artic"]))
            ev.append(dict(t=round(n["t1"] + 0.03, 3), hand=stop_h, kind="release", string=name, finger=f["f"], pos="", note=int(n["midi"]), target=[round(float(v_), 4) for v_ in tgt[fr, f["f"]]], miss_mm=0.0, ok=True, artic=n["artic"]))
        rows.append([round(float(n["t0"]), 3), int(n["midi"]), int(n["vel"]), name, int(f["f"]), n["artic"] or "sustain", int(n["slur"] or 0), next((v_["rate_hz"] for v_ in vib if v_["note"] == k), 0.0), round(float(n["t1"] - n["t0"]), 3)])
    for ui, (u, ui_) in enumerate(zip(U, uinfo)):
        a = int(round(ui_["t0"] * HZ)); b = min(N - 1, int(round(ui_["t1"] * HZ))); f0 = fing_p[u["idx"][0]]; fm = min(N - 1, a + 6)
        dr = abs(drift[fm]) * 1000; ok_b = bool(dr <= 5.0 and err[fm] <= 3.0 and not sw[a:b + 1].any()); strokes_ok += ok_b
        ev.append(dict(t=round(ui_["t0"], 3), hand=bow_h, kind="stroke_start", string=STR_ID[f0["string"]], finger=0, pos=ui_["direction"], note=int(notes_p[u["idx"][0]]["midi"]), target=[round(float(v_), 4) for v_ in Cpl[fm]], miss_mm=jr(np.linalg.norm(dev[fm]) * 1000, 2), ok=ok_b, artic=ui_["kind"], len_m=ui_["length_m"], notes=ui_["notes"]))
        ev.append(dict(t=round(ui_["t1"], 3), hand=bow_h, kind="stroke_end", string=STR_ID[fing_p[u["idx"][-1]]["string"]], finger=0, pos="tip" if ui_["direction"] == "down" else "frog", note=int(notes_p[u["idx"][-1]]["midi"]), target=[round(float(v_), 4) for v_ in Cpl[b]], miss_mm=jr(np.linalg.norm(dev[b]) * 1000, 2), ok=True, artic=ui_["kind"]))
        for kk in u["idx"][1:]:
            ev.append(dict(t=round(notes_p[kk]["t0"], 3), hand=stop_h, kind="change", string=STR_ID[fing_p[kk]["string"]], finger=fing_p[kk]["f"], pos="", note=int(notes_p[kk]["midi"]), target=[0.0, 0.0, 0.0], miss_mm=0.0, ok=True, artic=notes_p[kk]["artic"]))
        if ui + 1 < len(U) and fing_p[U[ui + 1]["idx"][0]]["string"] != fing_p[u["idx"][-1]]["string"]:
            tc = U[ui + 1]["t0"] - 0.05; ev.append(dict(t=round(tc, 3), hand=bow_h, kind="crossing", string=STR_ID[fing_p[U[ui + 1]["idx"][0]]["string"]], finger=0, pos="", note=-1, target=[round(float(v_), 4) for v_ in Cpl[min(N - 1, int(tc * HZ))]], miss_mm=0.0, ok=True))
    ev.sort(key=lambda e: e["t"]); stops_ok = sum(e["ok"] for e in ev if e["kind"] == "stop"); n_stops = sum(e["kind"] == "stop" for e in ev)
    # ---- 30 fps
    sl30 = slice(0, N, EV); N30 = len(range(0, N, EV)); M = SE.full_deltas(S, perf["L"], perf["R"]); pen_, pairs = SE.cello_pen(S, perf, N30); col = SE.collision_runs(pen_, pairs)
    ends = np.concatenate([Cpl - d * s[:, None], Cpl + d * (C.hair - s)[:, None]], 1)[sl30]; bc = np.stack([np.where(air, -1.0, np.round(q))[sl30], s[sl30], pres[sl30]], 1)
    ordr = [1, 2, 3, 4, 0]; thumbB, indexB = pB["tips"]["thumb"][sl30], pB["tips"]["index"][sl30]
    handsd = {stop_h: dict(role="stop", digits=["index", "middle", "ring", "little", "thumb"], tips=b64(q16(tipS[sl30][:, ordr], 10000)), targets=b64(q16(tgt[sl30][:, ordr], 10000)), miss_mm=b64(q16(miss[sl30][:, ordr] * 1000, 10))),
              bow_h: dict(role="bow", digits=["thumb", "index"], tips=b64(q16(np.stack([thumbB, indexB], 1), 10000)), targets=b64(q16(np.stack([thumbB, indexB], 1), 10000)), miss_mm=b64(q16(np.zeros((N30, 2)), 10)))}
    hname = "left-handed" if left_handed else "right-handed"; key = spec["key"].format(h="left" if left_handed else "right", lab=lab)
    meta = dict(test="play", case=spec["name"], scale=scale, handedness=hname, placement=S.placement, lean=seat["lean"], turn=seat["turn"], summary=bowm, piece=spec.get("piece", spec["name"]), bow_hand=bow_h, stop_hand=stop_h, seat_fit=fp.name, source=spec.get("source", ""),
                frames_used=[f"{STR_ID[i]}/b{b}" for i, b in keys_used], units=uinfo, cut_notes=[dict(i=int(k), midi=int(notes[k]["midi"]), t=round(notes[k]["t0"], 3)) for k in cut], artic_counts={a: sum(1 for n in notes_p if n["artic"] == a) for a in sorted({n["artic"] or "sustain" for n in notes_p})},
                artic_sources={a: sum(1 for n in notes_p if n.get("src") == a) for a in sorted({n.get("src") or "spec" for n in notes_p})}, unsupported={u["unsupported"]: 1 for u in U if u.get("unsupported")}, zones={STR_ID[i]: [round(v, 3) for v in z] for i, z in zones.items()},
                bars=spec.get("bars", []), vibrato=vm, vibrato_planned=vib, artic_motion=dict(off_string_frames_120=int(air.sum()), lift_peak_mm=jr(lift.max() * 1000, 1), pitch_deg=[jr(psi.min(), 1), jr(psi.max(), 1)], roll_lag_deg=[jr(dlt.min(), 1), jr(dlt.max(), 1)], vib_min_note_s=VIB_MIN_S))
    clip = dict(key=key, title=spec["title"].format(h=hname, sc=scale), frames=N30, delta=M, pen_mm=pen_ * 1000, collisions=col, bow_ends=ends, bow_contact=bc, hands=handsd, events=ev, checks=chk, notes=rows, meta=meta)
    obj = SE.pack(S, clip); obj["handedness"] = "left" if left_handed else "right"; obj["notes_columns"] = ["t", "midi", "velocity", "string", "finger", "articulation", "slur_group", "vibrato_hz", "dur"]
    json.dump(obj, open(OUT / f"{key}.motion.json", "w"), separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    pen_max = float(pen_.max() * 1000) if len(pen_) else 0.0
    stats = dict(key=key, title=clip["title"], handedness=obj["handedness"], scale=scale, bow=bowm, strokes_ok=int(strokes_ok), n_strokes=len(U), stops_ok=int(stops_ok), n_stops=int(n_stops), n_notes=len(notes), notes_cut=len(cut), finger_miss_max_mm=jr(miss[:, 1:].max() * 1000, 2),
                 finger_miss_hold_max_mm=jr(max([float(miss[min(N - 1, int((n['t0'] + 0.05) * HZ)), f['f']] * 1000) for n, f in zip(notes_p, fing_p) if f['f']] or [0.0]), 2), collision_runs=len(col), pen_max_mm=jr(pen_max, 1),
                 motion_map_checks=mmc, collision_pairs={k_: [v_[0], jr(v_[1] * 1000, 1)] for k_, v_ in pairs.items()}, checks={k_: dict(pass_=v_["pass"], value=v_["value"]) for k_, v_ in chk.items()}, units=uinfo, frames_used=meta["frames_used"], seconds=round(time.time() - t0_))
    json.dump(stats, open(OUT / f"{key}.stats.json", "w"), indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    print(key, json.dumps(bowm), f"{strokes_ok}/{len(U)} strokes ok;", f"{stops_ok}/{n_stops} stops ok; collisions {len(col)} (max {pen_max:.1f} mm) [{time.time() - t0_:.0f}s]", flush=True)
    return stats


def showcase_spec():
    """a synthetic showcase phrase, one articulation per bar, each bar easy to watch (R-618): detache, accented detache, martele, spiccato, sautille, legato with vibrato on long notes, staccato. First position, D and A strings, 100 bpm quarter = 0.6 s"""
    lead = 0.8; ns = []; bars = []; t = lead; beat = 0.0
    def bar(label, items, rest=0.7):
        nonlocal t, beat
        t_start = t
        for (dt, dur, midi, vel, art, slur) in items:
            ns.append(dict(t0=round(t, 3), t1=round(t + dur, 3), b0=float(round(beat)), midi=midi, vel=vel, artic=art, src="spec", slur=slur, slur_pos=None)); t += dt; beat += 1
        bars.append(dict(label=label, t0=round(t_start, 3), t1=round(t - (items[-1][0] - items[-1][1]), 3))); t += rest
    bar("detache", [(0.6, 0.56, m, 80, "detache", None) for m in (52, 53, 54, 53)])
    bar("accent (detache, accented)", [(0.75, 0.5, m, 112, "accent", None) for m in (52, 53, 54, 53)])
    bar("martele", [(0.75, 0.42, m, 104, "martele", None) for m in (52, 53, 54, 53)])
    bar("spiccato", [(0.35, 0.12, m, 82, "spiccato", None) for m in (52, 53, 54, 53, 52, 53, 54, 52)])
    bar("sautille", [(0.15, 0.09, m, 72, "sautille", None) for m in (59, 60) * 5])
    bar("legato + vibrato", [(1.6, 1.6, 59, 78, "legato", 1), (1.6, 1.6, 61, 84, "legato", 1), (2.0, 1.9, 53, 92, "sustain", None)], rest=0.9)
    bar("staccato", [(0.4, 0.18, m, 90, "staccato", None) for m in (52, 54, 53, 54, 52, 53)])
    return dict(name="show_artic", key="show_artic_{h}_{lab}_v001", title="Articulation showcase v001: detache, accent, martele, spiccato, sautille, legato + vibrato, staccato ({h}, {sc} cello)",
                piece="Synthetic phrase, one articulation per bar: " + ", ".join(f"{i + 1} {b['label']}" for i, b in enumerate(bars)) + "; first position, D and A strings, 100 bpm quarter", notes=ns, lead=lead, tail=1.0, bars=bars)


def scale_spec():
    """the D major scale of round 2, as a note list: 15 quarter notes at 60 bpm, detache, vel 90"""
    SC = [(2, 0), (2, 2), (2, 4), (2, 5), (3, 0), (3, 2), (3, 4), (3, 5), (3, 4), (3, 2), (3, 0), (2, 5), (2, 4), (2, 2), (2, 0)]; om = [36, 43, 50, 57]; lead = 0.8
    ns = [dict(t0=lead + k, t1=lead + k + 1.0, b0=float(k), midi=om[si] + m, vel=90, artic="detache", src="spec", slur=None, slur_pos=None) for k, (si, m) in enumerate(SC)]
    return dict(name="d_major_scale", key="play_{h}_{lab}_v002", title="Playing v002: D major scale, {h} ({sc} cello)", piece="D major scale D3-D4-D3, 15 quarter notes at 60 bpm, one note per bow, detache, first position", notes=ns, lead=lead, tail=0.8)
