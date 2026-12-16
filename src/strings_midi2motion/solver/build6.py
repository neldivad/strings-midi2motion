#!/usr/bin/env python3
"""hand_build.py (round 5, R-644 / R-618): the hands' techniques, one clip builder over play3.py (play2/play3 stay as they are).

    python tools/artic/hand_build.py showcase right 0.93       # show_hands_right_3q_v001
    python tools/artic/hand_build.py showcase left 0.93        # show_hands_left_3q_v001

A note has a `mode`: arco (the bow plays it: any play3 articulation), pizz (index plucks, the bow held in the palm), pizz_thumb (thumb: loud, chords), bartok (thumb + index pinch the string
and let it snap), lhpizz (the stopping finger plucks the string sideways as it leaves; the bow just rests), knock_tip / knock_knuckle (percussion on the cello's upper bout, bow held; `spot`
names the place; no pitch). Left-hand ornaments ride on a note as `orn`: trill / mordent / grace (`to` = the upper neighbour in semitones) and slide (portamento to the next note, same finger,
the hand moves with it). Vibrato is on every arco note >= 0.7 s: the FOREARM drives the hand along the string (a translation along the string and a rock about the knuckle), the finger joints flex
so the stopped fingertip only rolls a couple of millimetres on its stop. Rows and numbers: work/format/motion_map_v004.md; file fields: work/format/motion_format_v007.md (prefixed hand_).
"""
import json, os, pathlib, sys, time
sys.dont_write_bytecode = True
import numpy as np
from scipy.spatial.transform import Rotation as Rot
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import play3 as P3
from play3 import plan_fingering, Bank, units_of, plan_bow, mm_checks, stop_swivel_offset, bow_zone, fit_rho, frames_from3, arm_perf2, LABEL, VIB_OK, LIFT
import static_export as SE, bow as BW, left_hand as LH, cello_lib as CL
import hand_pose as HP, hand_gest as HG
import bow_plan as BP
import limiter as LM
from static_export import b64, q16, smooth, jr, STR_ID
from cello_lib import AR, HD, CFG, HZ, deg, rad, Y
import paths as PTH
OUT = PTH.DATA; EV = SE.EV; OUTW = pathlib.Path(os.environ.get("B6_OUT", "."))      # where clips are written (cli.py sets it); the shipped posture banks are read from the package data, new postures are cached in PTH.CACHE
RH_MODES = ("pizz", "pizz_thumb", "bartok", "knock_tip", "knock_knuckle")
SIDE = -1.0                                  # the string's side facing the bow hand: -w in both handednesses (the mirrored cello flips w with it)
PLUCK_S_BACK = 0.020                         # the plucking point: this far toward the nut from the end of the fingerboard
SWITCH_PEAK_V = 1.4                          # m/s, the wrist's peak speed in an arco <-> pizz switch (min-jerk: peak = 1.875 x distance / time)
VIB_ARTICS = VIB_OK + ("espressivo", "sustain")
TRILL_HZ = (8.0, 9.5)                        # the trilling finger's rate [mine: 7-10 Hz is a good player's]
mode_of = lambda n: n.get("mode", "arco")
STASH = {}
LIMIT = os.environ.get("B6_LIMIT", "1") != "0"; LEAD = 4
_cap = HD.FC["speed_caps"]; CAPN = np.array([[_cap["thumb_cmc"], _cap["thumb_cmc"], _cap["thumb_mcp"]]] + [[_cap["mcp"], _cap["abd"], _cap["pip"]]] * 4, float)
BOWPLAN = os.environ.get("B6_BOWPLAN", "1") != "0"
BP_S = [0.19, 0.29, 0.34, 0.40, 0.45, 0.50, 0.55, 0.60]; BP_D = json.loads(os.environ.get("B6_BP_D", "[-18.0, -12.0, 6.0, 20.0, 28.0, 34.0, 40.0, 50.0]"))   # round 6, step 5: the bow arm's swivel offset (deg from the rig's prior, + = elbow up) along the hair (m from the frog): the elbow low at the frog, level with the hand at the middle,
# rising toward the tip, the wrist deviation held inside its comfort band (tools/r6/arm_grid.py: at the frog the ulnar deviation grows with the elbow height, at the tip the radial one falls with it)
def dphi_of_s(s_): return np.interp(s_, BP_S, BP_D) if BOWPLAN else np.zeros_like(np.asarray(s_, float))
DSM = float(os.environ.get("B6_DSMOOTH", "0"))    # s: the swivel plan follows the hair position through a moving average of this width (a fast string crossing must not whip the elbow: the wrist clamped 8-11 frames there)
def _dsmooth(d_, hz=120):
    d_ = np.asarray(d_, float); k = int(round(DSM * hz))
    if k < 2 or d_.ndim != 1 or len(d_) < 3: return d_
    from scipy.ndimage import uniform_filter1d
    return uniform_filter1d(d_, k, mode="nearest")
BOW_DPHI0 = 0.0                                      # the bow arm's swivel offset (deg, + = elbow up) added to the rig's own plan on the arco frames (round 6, step 5)
LDQ = np.array([-10.0, 0.0, -35.0])                    # the hovering finger's joint offset (deg: MCP, abduction, PIP) at full lift (LIFT = 20 mm)
CONT = os.environ.get("B6_CONT", "1") != "0"        # continuous finger IK (lifted fingers seeded from their contact pose)
GATE = os.environ.get("B6_GATE", "1") != "0"        # the finger-speed gate (R-417)
TIMED = os.environ.get("B6_TIMED", "0") == "1"      # round 7, opt-in: fingering with a time term (play3.time_cost; after OpenPiano's reach-in-time test). Measured on the 14 stress windows: +1 note in one (shifts there are forced by the pitches), so off by default
OPEN_HOLD = os.environ.get("B6_OPEN_HOLD", "1") != "0"   # round 7: an open string keeps the hand in the frame of the stop before it (it was moved to the open string's own frame), so the hand moves on toward the next stop while the open string sounds
GATE_ITERS = 8; GATE_LAG_MM = 1.0                     # passes; a limited finger more than this late on its stop = the note is cut
VOC_M = range(0, 6)                                  # semitones above an open string the frames b = (1, 2) reach (play3.VOC_B)


def bow_zone6(S, h, i, x, sg, mid_s, pen_mm=3.0):
    """play3.bow_zone with the round-6 swivel plan (phi = the rig's prior + dphi_of_s(hair position)) instead of the rig's own plan: the run of hair positions around mid_s where the solved bow arm is clean on string i"""
    C = S.C; rig = S.rig[h]; W, R, *_ = BW.targets(C, i, x, sg); S0, _ = rig.shoulder(np.zeros(len(sg)), np.zeros(len(sg))); phi = deg(rig.prior(S0, rig.to_chest(W))) + dphi_of_s(sg); o = rig.solve(W, R, phi=phi); fl = o["flags"]
    bad = fl["swing_clamp"] | fl["twist_clamp"] | fl["reach_over"] | (np.sqrt(fl["wrist_ellipse"]) > 1.0) | (fl["reach_ratio"] > 0.97)
    for v in fl["limit_clamp"].values(): bad = bad | v
    sol = [so for so in C.solids() if so["name"].startswith("body")]; pen = np.zeros(len(sg)); Sx, Ex, Wx = o["pts"]["S"], o["pts"]["E"], o["pts"]["W"]; hy = o["Hw"][:, :, 1]
    for a_, b_, r in ((Sx + (Ex - Sx) * 0.45, Ex, 0.043), (Ex, Wx, 0.038), (Wx, Wx + hy * CFG["capsules"]["hand"]["len"], CFG["capsules"]["hand"]["r"])):
        pts = np.stack([a_ + (b_ - a_) * u for u in np.linspace(0, 1, 6)], 1)
        for so in sol: pen = np.maximum(pen, np.maximum(0, -(C.sdf(pts, so) - r)).max(-1))
    ok = ~bad & (pen * 1000 <= pen_mm); idx = np.nonzero(ok)[0]
    if not len(idx): return (float(sg[len(sg) // 2] - 0.03), float(sg[len(sg) // 2] + 0.03))
    runs = np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1); run = min(runs, key=lambda g: abs(0.5 * (sg[g[0]] + sg[g[-1]]) - mid_s) if not (sg[g[0]] <= mid_s <= sg[g[-1]]) else -len(g))
    return (float(sg[run[0]]), float(sg[run[-1]]))


def playable(m, open_midi): return any(0 <= m - o <= 5 for o in open_midi)


def standin_pitch(m, open_midi):
    """the nearest pitch the player can finger for a note it cannot reach: within a semitone if there is one, else the same pitch class in the reachable octave, else the nearest reachable pitch (R-417: misplayed, the nearest reachable)"""
    reach = sorted({o + k for o in open_midi for k in VOC_M})
    near = min(reach, key=lambda c: (abs(c - m), c))
    if abs(near - m) <= 1: return int(near)
    pc = [c for c in reach if (c - m) % 12 == 0]
    return int(min(pc, key=lambda c: abs(c - m))) if pc else int(near)


class Bank6(Bank):
    """the stopping-hand posture bank, round 6: out/static/lh_postures_<tag>_c2_v3.json (tools/r6/pinky.py: the same cost + the fingers' miss weighted, so the little finger lands) first; a key it does not hold falls back to the v1 bank"""
    def __init__(self, S, stop_h, tag, verbose=True):
        super().__init__(S, stop_h, tag, verbose); p2 = next((q for q in (OUT / f"lh_postures_{tag}_c2_{v}.json" for v in ("v5", "v4", "v3")) if q.exists()), OUT / "none.json"); self.v2 = json.load(open(p2)) if (p2.exists() and os.environ.get("B6_PINKY", "1") != "0") else {}
    def get(self, i, b):
        k = f"{i}_{b}"
        return np.array(self.v2[k]["x"]) if k in self.v2 else super().get(i, b)


# ====================================================================== the right hand's postures (bow held)
class RPost:
    """bow-hand postures per gesture type and string / spot, solved by hand_pose.PoseProblem and cached in out/static/hand_postures_<tag>.json"""
    def __init__(self, S, bow_h, x_grip, tag, verbose=True):
        self.S, self.h, self.x, self.C, self.verbose = S, bow_h, x_grip, S.C, verbose; self.path = f"hand_postures_{tag}_v3.json"; self.cache = PTH.load_cache(self.path); self.rep = {}

    def targets(self, kind, key):
        """-> free {digit: target}, contact (or None) for a posture key"""
        C = self.C; sd = C.w_hat * SIDE                                     # sd: from the string toward the bow hand
        if kind in ("pizz", "pizz_thumb", "bartok"):
            P = C.string_pt(key, C.fb_len - PLUCK_S_BACK)
            if kind == "pizz": return {1: P + sd * 0.0065}, None
            if kind == "pizz_thumb": return {0: P + sd * 0.0065}, None
            return {1: P + sd * 0.0055, 0: P - sd * 0.0055 + C.n_hat * -0.002}, None
        P, nu = self.spot(key)
        if kind == "knock_tip": return {1: P + nu * 0.004}, None
        H = self.S.H[self.h]; J, _ = H.fk(HP.curl_q()); nu_h = np.array([0, 0.7071, 0.7071]); p_h = J[2, 0] + 0.011 * nu_h; return {}, (p_h, nu_h, P, nu)

    _knock = False

    def problem(self, free, contact):
        """the posture problem: near the arco hold's hand rotation (mid-bow on the D string), the hand capsule allowed 15 mm into the plate for a knuckle (the capsule is a loose 28 mm model of a hand whose back is ~12 mm off its axis)"""
        _, Rm, *_ = BW.targets(self.C, 2, np.asarray(self.x, float), np.array([0.5 * (Y["bow"]["contact_range"][0] + Y["bow"]["contact_range"][1]) * self.C.bow_scale]))
        fr = list(free)
        def prefer(W, Hm, q):                                                              # a pluck / pinch / tap draws the tip UP off the board by extending the digit: start with it bent (PIP >= 55 deg, the thumb's MCP >= 35), or it runs out of range at the release
            c = np.zeros(len(W))
            for i in fr: c += 0.3 * np.maximum(0, (35.0 if i == 0 else 55.0) - q[:, i, 2]) ** 2
            return c
        return HP.PoseProblem(self.S, self.h, self.x, free=free, contact=contact, prefer=prefer, clear_board=(-0.015 if contact is not None else 0.004), ref_R=Rm[0], ref_deg=(65.0 if self._knock else 40.0))

    def spot(self, name):
        """a point on the cello's upper bout and its outward normal (world): 'top_a' / 'top_b' on the top plate, 'rib' on the bow-hand side of the bout"""
        C = self.C; k = C.scale; e = Y["body"]["ellipsoids"]["upper"]; cs, hs, hw, hn = e["c_s"] * k, e["half"][0] * k, e["half"][1] * k, e["half"][2] * k
        if name == "rib":
            s_ = cs + 0.07 * k; n_ = C.n_c + 0.03 * k; w_ = SIDE * hw * np.sqrt(max(0.0, 1 - ((s_ - cs) / hs) ** 2 - ((n_ - C.n_c) / hn) ** 2))
        else:
            s_, w_ = {"top_a": (cs - 0.02 * k, SIDE * 0.07 * k), "top_b": (cs + 0.03 * k, SIDE * 0.11 * k), "top_c": (cs + 0.075 * k, SIDE * 0.06 * k), "top_d": (cs + 0.04 * k, SIDE * 0.09 * k)}[name]; n_ = C.n_c + hn * np.sqrt(max(0.0, 1 - ((s_ - cs) / hs) ** 2 - (w_ / hw) ** 2))
        g = np.array([(s_ - cs) / hs ** 2, w_ / hw ** 2, (n_ - C.n_c) / hn ** 2]); g = g / np.linalg.norm(g); P = C.pt(s_, w_, n_); nu = g[0] * C.s_hat + g[1] * C.w_hat + g[2] * C.n_hat; return P, nu / np.linalg.norm(nu)

    def get(self, kind, key):
        k = f"{kind}_{key}"
        if k not in self.cache:
            free, contact = self.targets(kind, key); t0 = time.time(); best = None; self._knock = kind.startswith("knock")
            for att in range(3):
                PP = self.problem(free, contact); x, fx, rep = PP.solve(seed=att, maxiter=60, pop=28)
                if best is None or fx < best[1]: best = (x, fx, rep)
                if fx < 3.0: break
            x, fx, rep = best; self.cache[k] = dict(x=[float(v) for v in x], cost=fx, rep=rep); PTH.save_cache(self.path, self.cache)
            if self.verbose: print(f"  right-hand posture {k}: cost {fx:.2f} miss {rep['miss_mm']} bow_pen {rep['bow_pen_mm']} arm_pen {rep['arm_pen_mm']} ratio {rep['arm_ratio']} ellipse {rep['arm_ellipse']} [{time.time() - t0:.0f}s]", flush=True)
        self._knock = kind.startswith("knock"); x = np.array(self.cache[k]["x"]); free, contact = self.targets(kind, key); PP = self.problem(free, contact); W, Hm = PP.pose(x[:, None]); rep = dict(self.cache[k]["rep"]); rep["arm_dphi"] = float(PP.evaluate(x[:, None], detail=True)[1]["pr"]["dphi"][0]); return W[0], Hm[0], free, contact, rep


# ====================================================================== the clip
def ik_track(H, dg, p, idx):
    """finger IK along a run of frames, each frame seeded with the previous solution (a batch IK from one seed can flip between two answers when the target sits at the edge of the digit's reach: a 40 deg jump of the abduction in one frame); a break in the frame run starts again from the default seed"""
    q = np.zeros((len(p), 3)); ms = np.zeros(len(p)); prev = None
    for n in range(len(p)):
        seed = None if (prev is None or idx[n] - idx[n - 1] > 1) else prev; qn, mn = H.ik(dg, p[n:n + 1], seed=seed, iters=30 if seed is None else 12); q[n], ms[n] = qn[0], mn[0]; prev = qn[0]
    return q, ms


def _build(spec, scale, left_handed, fit_key="fit2", verbose=True, attempt=0):
    t0_ = time.time(); mirror = left_handed; bow_h, stop_h = ("L", "R") if left_handed else ("R", "L"); lab = LABEL[scale]; BW.set_hand(bow_h)
    fp = OUT / (f"bow_fit2_{scale}_lefty.json" if left_handed else f"bow_fit2_{scale}.json"); fit = json.load(open(fp))[str(scale)]; seat = fit["seat"]
    S = SE.Scene(scale, seat["placement"], lean=seat["lean"], turn=seat["turn"], mirror=mirror); C = S.C; x_D = np.array(fit["grip"]); G = HP.Grip(C, x_D); Hb, Hs = S.H[bow_h], S.H[stop_h]
    notes = [dict(n) for n in spec["notes"]]; notes.sort(key=lambda n: n["t0"])
    # ---- fingering (pitched notes only; a note may force its frame with fing=(b, f)). Round 6: a note with no (string, frame) state is NOT dropped from the player: it is cut as a note (logged against its source MIDI) and a STAND-IN
    # pitch (the nearest reachable: a semitone away, else the same pitch class in the reachable octave) keeps the stopping hand moving and the bow bowing (R-417 "misplayed, the nearest reachable key"; R-529 never freeze).
    pit = [k for k, n in enumerate(notes) if n.get("midi") is not None]; cutlog = {}
    for k in pit:
        m0 = notes[k]["midi"]
        if not playable(m0, C.open_midi): notes[k]["midi0"] = m0; notes[k]["midi"] = standin_pitch(m0, C.open_midi); notes[k]["standin"] = True; cutlog[k] = dict(reason="out of position")
    fp_ = plan_fingering([notes[k] for k in pit], C.open_midi, timed=TIMED); fing = [None] * len(notes)
    for j, k in enumerate(pit):
        fing[k] = fp_[j]; fo = notes[k].get("fing")
        if fo is not None and fing[k] is not None:
            for si, om in enumerate(C.open_midi):
                m = notes[k]["midi"] - om
                if fing[k]["string"] == si and m - fo[0] + 1 == fo[1] and 1 <= fo[1] <= 4: fing[k] = dict(string=si, b=fo[0], f=fo[1], m=m)
    lh_off = set()
    for k, n in enumerate(notes):
        if n.get("_cut"): cutlog[k] = dict(reason=n["_cut"])
        if mode_of(n) == "skip": lh_off.add(k)                                             # a pluck / knock the hands cannot reach in time: nobody plays it, the left hand does not stop it
    cut = sorted(cutlog); notes_p = notes; fing_p = fing
    lead = spec.get("lead", 0.8); tail = spec.get("tail", 0.8); T = notes_p[-1]["t1"] + tail; N = int(round(T * HZ)); t = np.arange(N) / HZ
    lh_i = [k for k, f in enumerate(fing_p) if f is not None and k not in lh_off]                 # the notes the left hand stops
    ar = [k for k, n in enumerate(notes_p) if mode_of(n) == "arco"]; notes_a = [notes_p[k] for k in ar]; fing_a = [fing_p[k] for k in ar]
    strings_arco = sorted({f["string"] for f in fing_a}); keys_used = sorted({(fing_p[k]["string"], fing_p[k]["b"]) for k in range(len(fing_p)) if fing_p[k] is not None})
    if verbose: print(f"{spec['name']}: {len(notes)} notes, {len(cut)} cut, {len(ar)} arco, frames {[(STR_ID[i], b) for i, b in keys_used]}", flush=True)
    # ---- bow plan (arco notes only)
    grips = {2: x_D}
    for i in strings_arco:
        if i not in grips: grips[i], c_ = fit_rho(C, S.P, S.rig[bow_h], i, x_D)
    lo, hi = np.array(Y["bow"]["contact_range"]) * C.bow_scale; sg_ = np.linspace(lo, hi, 61)
    import bow_fit2 as F2
    core, ext = F2.zone_samples(C); mid_s = 0.5 * (core[0] + core[-1]); zones = {i: bow_zone6(S, bow_h, i, grips[i], sg_, mid_s) for i in strings_arco}
    zlo = max(z[0] for z in zones.values()) if zones else float(core[0]); zhi = min(z[1] for z in zones.values()) if zones else float(core[-1])
    if zhi - zlo < 0.06: zlo, zhi = float(core[0]), float(core[-1])
    U = BP.units5(notes_a)
    for u in U:
        zs = [zones[fing_a[k]["string"]] for k in u["idx"]]; za, zb = max(z[0] for z in zs) + 0.01, min(z[1] for z in zs) - 0.01; u["zone"] = (za, zb) if zb - za >= 0.06 else (min(z[0] for z in zs), max(z[0] for z in zs) + 0.06)
    s, pres, uinfo, binfo, ex = BP.plan_bow5(notes_a, U, t, zlo, zhi, hair_mid=0.5 * (lo + hi), C=C, fing=fing_a); lift, psi, dlt, air, cx, yaw, tilt = ex["lift"], ex["psi"], ex["dlt"], ex["air"], ex["cx"], ex["yaw"], ex["tilt"]
    q = np.full(N, float(fing_a[0]["string"]) if fing_a else 2.0)
    for ui, u in enumerate(U):
        si = fing_a[u["idx"][0]]["string"]; prev = fing_a[U[ui - 1]["idx"][-1]]["string"] if ui else si
        if si != prev: q = q + (si - prev) * smooth((t - (u["t0"] - 0.10)) / 0.10) * (t < u["t0"] + 1.0) + (si - prev) * (t >= u["t0"] + 1.0)
    for ui, u in enumerate(U):
        for kk in u["idx"][1:]:
            si, pv = fing_a[kk]["string"], fing_a[kk - 1]["string"]
            if si != pv: q = q + (si - pv) * smooth((t - (notes_a[kk]["t0"] - 0.08)) / 0.08) * (t < notes_a[kk]["t0"] + 1.0) + (si - pv) * (t >= notes_a[kk]["t0"] + 1.0)
    q = np.clip(q, 0, 3); pts = [BW.contact_pt(C, i) for i in range(4)]; qi = np.floor(np.clip(q, 0, 2.999)).astype(int); w_ = q - qi; P4 = np.stack(pts, 0); Cp = P4[qi] * (1 - w_)[:, None] + P4[qi + 1] * w_[:, None]
    R4 = np.stack([BW.roll_of(C, grips.get(i, x_D), s) for i in range(4)], 0); th = R4[qi, np.arange(N)] * (1 - w_) + R4[qi + 1, np.arange(N)] * w_
    Cpl, Wb, Rb, d, u_b, dh = BP.bow_frames(C, x_D, s, Cp, th + dlt + tilt, psi, yaw, lift, cx, ex["stick"], ex["tilt_fing"])
    ends_arco = np.concatenate([Cpl - d * s[:, None], Cpl + d * (C.hair - s)[:, None]], 1)
    # ---- the right hand's excursions: pizz / bartok / knocks (the bow held in the palm); everything else keeps the arco pose
    RP = RPost(S, bow_h, x_D, f"{lab}_{'left' if left_handed else 'right'}", verbose); nh = C.n_hat; sh = C.s_hat
    gest = [(k, n) for k, n in enumerate(notes_p) if mode_of(n) in RH_MODES]; groups = []
    for k, n in gest:
        if groups and not any(mode_of(m) == "arco" and groups[-1][-1][1]["t0"] < m["t0"] < n["t0"] for m in notes_p) : groups[-1].append((k, n))
        else: groups.append([(k, n)])
    Wr, Rr = Wb.copy(), Rb.copy(); free_w = np.zeros((N, 5)); tipT = np.zeros((N, 5, 3)); off_str = np.zeros(N, bool); sw_rep = []; ge_rep = []; pulls = []; fb_s = C.fb_len - PLUCK_S_BACK; phi_keys = []; grp_win = []; gwin = []; redo = {}
    for gi, grp in enumerate(groups):
        keysW, keysR, keysTip = [], [], {0: [], 1: []}; first_n = grp[0][1]; last_n = grp[-1][1]
        before = [ui_["t1"] for ui_ in uinfo if ui_["t1"] <= first_n["t0"] - 0.05]; after = [ui_["t0"] for ui_ in uinfo if ui_["t0"] >= last_n["t0"] + 0.05]
        have_prev, have_next = bool(before), bool(after); prev_end = max(before) if before else 0.0; next_start = min(after) if after else None
        gk = []                                                                              # per gesture: the posture (wrist + hand rotation), the keys, the times
        for k, n in grp:
            md = mode_of(n); f = fing_p[k]
            if md in ("pizz", "pizz_thumb", "bartok"):
                i = f["string"]; W_in, R_in, free, contact, rep = RP.get(md, i); tips, hand, pk, prm = HG.pluck_keys(n["t0"], md, n["vel"], SIDE)
                gk.append(dict(k=k, dphi=rep["arm_dphi"], n=n, md=md, string=i, W_in=W_in, R_in=R_in, tips=tips, hand=hand, prm=prm, Pax=C.string_pt(i, fb_s), dirn=nh, t_touch=n["t0"] - prm["T_pull"], t_end=n["t0"] + prm["T_follow"], hover=prm["hover"], kind="pluck"))
            else:
                spot = n.get("spot", "top_a"); W_in, R_in, free, contact, rep = RP.get(md, spot); hand, prm = HG.knock_keys(n["t0"], md, n["vel"]); P_sp, nu = RP.spot(spot)
                gk.append(dict(k=k, dphi=rep["arm_dphi"], n=n, md=md, spot=spot, W_in=W_in, R_in=R_in, hand=hand, prm=prm, P=P_sp, nu=nu, dirn=nu, t_touch=n["t0"] - prm["T_down"], t_end=n["t0"] + prm["T_up"], hover=prm["hover"], kind="knock"))
        g0, gL = gk[0], gk[-1]; t_in = g0["t_touch"] - (0.10 if g0["kind"] == "pluck" else 0.02)
        W_h = g0["W_in"] + g0["dirn"] * g0["hover"]; R_h = g0["R_in"]; t_f_end = gL["t_end"] + 0.05; W_end = gL["W_in"] + gL["dirn"] * gL["hover"]
        if have_prev:
            avail = t_in - prev_end; dist_est = float(np.linalg.norm(W_h - Wb[int(round(max(prev_end, 0.0) * HZ))])); T_need = max(0.45, 1.875 * dist_est / SWITCH_PEAK_V) + 0.05; too = avail < T_need; T_leave = max(avail, 0.20) if too else T_need; t_l0 = t_in - T_leave
            W_a, R_a = Wb[int(round(t_l0 * HZ))], Rb[int(round(t_l0 * HZ))]; dist = float(np.linalg.norm(W_h - W_a))
            sw_rep.append(dict(kind="arco->" + mode_of(first_n), t_arco_end=round(prev_end, 3), t_hover=round(t_in, 3), available_s=round(avail, 3), needed_s=round(T_need, 3), too_fast=bool(too), dist_m=round(dist, 3), used_s=round(T_leave, 3), peak_v_m_s=round(1.875 * dist / max(T_leave, 1e-3), 2)))
            for dt_ in (-0.10, -0.05): keysW.append((t_l0 + dt_, Wb[max(0, int(round((t_l0 + dt_) * HZ)))]))
            keysW += [(t_l0, W_a), (t_l0 + 0.5 * T_leave, 0.5 * (W_a + W_h) + nh * 0.075), (t_in, W_h)]; keysR += [(t_l0, R_a), (t_in, R_h)]; t_start = t_l0
        else:
            keysW += [(0.0, W_h), (t_in, W_h)]; keysR += [(0.0, R_h), (t_in, R_h)]; t_start = 0.0
        free_digits = set()
        for gj, g in enumerate(gk):
            if g["kind"] == "pluck":
                for dg, ks in g["tips"].items():
                    free_digits.add(dg); keysTip[dg] += [(tt, g["Pax"] + sh * os_ + C.w_hat * ow_ + nh * on_) for (tt, (os_, ow_, on_)) in ks]
                pulls.append((g["t_touch"], g["n"]["t0"], g["prm"]["pull"], g["md"] == "bartok", g["string"]))
            elif g["md"] == "knock_tip":
                free_digits.add(1); keysTip[1] += [(tt, g["P"] + g["nu"] * (0.004 + 0.55 * h_)) for (tt, h_) in g["hand"]]
            keysW += [(tt, g["W_in"] + g["dirn"] * h_) for (tt, h_) in g["hand"]]; keysR += [(g["t_touch"], g["R_in"]), (g["t_end"], g["R_in"])]
            if gj + 1 < len(gk):                                                              # hover above the next point between two gestures when the gap allows
                g2 = gk[gj + 1]; gap = g2["t_touch"] - g["t_end"]; tm = 0.5 * (g["t_end"] + g2["t_touch"])
                if gap > 0.30: keysW.append((tm, 0.5 * ((g["W_in"] + g["dirn"] * g["hover"]) + (g2["W_in"] + g2["dirn"] * g2["hover"]))))
                if gap > 0.16:
                    if g2["kind"] == "pluck":
                        for dg, ks in g2["tips"].items(): keysTip[dg].append((tm, g2["Pax"] + sh * ks[0][1][0] + C.w_hat * ks[0][1][1] + nh * (ks[0][1][2] + 0.025)))
                    elif g2["md"] == "knock_tip": keysTip[1].append((tm, g2["P"] + g2["nu"] * 0.035))
        if have_next:
            t_ret1 = next_start - 0.02; W_b, R_b = Wb[int(round(t_ret1 * HZ))], Rb[int(round(t_ret1 * HZ))]; dist2 = float(np.linalg.norm(W_end - W_b)); T_need2 = max(0.45, 1.875 * dist2 / SWITCH_PEAK_V) + 0.05; avail2 = t_ret1 - t_f_end; too2 = avail2 < T_need2
            T_ret = max(avail2, 0.20) if too2 else T_need2; t_r0 = t_ret1 - T_ret
            sw_rep.append(dict(kind=mode_of(last_n) + "->arco", t_pizz_end=round(t_f_end, 3), t_arco=round(next_start, 3), available_s=round(avail2, 3), needed_s=round(T_need2, 3), too_fast=bool(too2), dist_m=round(dist2, 3), used_s=round(T_ret, 3), peak_v_m_s=round(1.875 * dist2 / max(T_ret, 1e-3), 2)))
            keysW += [(gL["t_end"], gL["W_in"] + gL["dirn"] * 0.5 * gL["hover"] + (gL["dirn"] * 0.0)), (max(t_r0, gL["t_end"] + 0.02), W_end), (0.5 * (t_r0 + t_ret1), 0.5 * (W_end + W_b) + nh * 0.075), (t_ret1, W_b)]; keysR += [(max(t_r0, gL["t_end"] + 0.02), gL["R_in"]), (t_ret1, R_b)]
            for dt_ in (0.05, 0.10): keysW.append((t_ret1 + dt_, Wb[min(N - 1, int(round((t_ret1 + dt_) * HZ)))]))
            t_stop = t_ret1 + 0.10
        else:
            keysW.append((t_f_end, W_end)); keysR.append((t_f_end, gL["R_in"])); t_stop = min(T, t_f_end + 0.3)
        i0, i1 = max(0, int(round(t_start * HZ))), min(N, int(round(t_stop * HZ)) + 1); tt_ = t[i0:i1]
        Wr[i0:i1] = HG.path([a for a, _ in keysW], np.array([v for _, v in keysW]), tt_); Rr[i0:i1] = HG.rot_path([a for a, _ in keysR], np.stack([v for _, v in keysR]), tt_)
        phi_keys.append((t_start - (0.0 if have_prev else 1.0), t_stop, [(0.5 * (g['t_touch'] + g['t_end']), g['dphi']) for g in gk])); grp_win.append((t_start, t_stop, [k for k, _ in grp]))
        if have_prev and too: redo.update({g["k"]: "arco-pizz switch too fast" for g in gk if g["t_touch"] - (0.10 if g["kind"] == "pluck" else 0.02) - prev_end < T_need})
        if have_next and too2: redo.update({g["k"]: "arco-pizz switch too fast" for g in gk if g["t_end"] + 0.05 > t_ret1 - T_need2})
        for gj_, g_ in enumerate(gk): gwin.append((t_start if gj_ == 0 else g_["t_touch"] - 0.25, t_stop if gj_ == len(gk) - 1 else g_["t_end"] + 0.15, g_["k"]))
        a_on = int(round((t_start + 0.04) * HZ)) if have_prev else i0; a_off = int(round((t_stop - 0.14) * HZ)) if have_next else i1; off_str[a_on:a_off] = True
        for dg in free_digits:
            ks = sorted(keysTip[dg], key=lambda a: a[0]); kinds0, kindsL = gk[0]["kind"], gk[-1]["kind"]; a0 = ks[0][0] - 0.12; a1 = ks[-1][0] + 0.12
            ks2 = [(a0, ks[0][1] + (nh * 0.03 if kinds0 == "pluck" else gk[0]["nu"] * 0.04))] + ks + [(a1, ks[-1][1] + (nh * 0.03 if kindsL == "pluck" else gk[-1]["nu"] * 0.04))]
            ja, jb = max(0, int(round(a0 * HZ))), min(N, int(round(a1 * HZ)) + 1); tipT[ja:jb, dg] = HG.path([a for a, _ in ks2], np.array([v for _, v in ks2]), t[ja:jb]); free_w[ja:jb, dg] = np.minimum(smooth((t[ja:jb] - a0) / 0.12), smooth((a1 - t[ja:jb]) / 0.12))
        for g in gk:
            ge_rep.append(dict(mode=g["md"], t=round(g["n"]["t0"], 3), vel=g["n"]["vel"], string=(STR_ID[g["string"]] if g["kind"] == "pluck" else None), spot=g.get("spot"), W_in=[round(float(v), 4) for v in g["W_in"]], pull_mm=(round(g["prm"]["pull"] * 1000, 1) if g["kind"] == "pluck" else None), hover_mm=round(g["hover"] * 1000, 1)))
    if redo and attempt < 2: return None, redo
    same = np.abs(Wr - Wb).max(1) < 1e-9; air2 = air | off_str
    # ---- the right hand's fingers: the bow hold, the free digits by IK onto their tip targets
    qfR = np.repeat(HP.curl_q()[None], N, 0); missR = np.zeros((N, 5)); fist = HP.curl_q()
    for dg in range(2):
        if free_w[:, dg].max() > 0:
            m = free_w[:, dg] > 0; idx = np.nonzero(m)[0]; p = np.einsum("nji,nj->ni", Rr[idx], tipT[idx, dg] - Wr[idx]); qd, ms = ik_track(Hb, dg, p, idx); qfR[idx, dg] = fist[dg][None] * (1 - free_w[idx, dg][:, None]) + qd * free_w[idx, dg][:, None]; missR[idx, dg] = ms * (free_w[idx, dg] > 0.999)
    ends_h = np.concatenate(G.bow_ends(Wr, Rr), 1)                                                   # the bow follows the hand: ends from the grip
    ends_a2 = np.where(same[:, None], ends_arco, ends_h); ends_dif = float(np.abs(ends_h - ends_arco)[same].max() * 1000) if same.any() else 0.0
    # ---- the stopping hand: fingering frames, the ornaments, vibrato
    keys_f = keys_used; bank = Bank6(S, stop_h, f"{lab}_{'left' if left_handed else 'right'}_{fp.stem}", verbose); post = {key: bank.get(*key) for key in keys_f}; cs_ = {key: bank.case(*key) for key in keys_f}; pose = {key: cs_[key].pose(np.asarray(post[key], float)[:, None]) for key in keys_f}
    n_pulls0 = len(pulls); gate_log = []
    for it_ in range(GATE_ITERS):
        del pulls[n_pulls0:]
        frames = []; fidx = {}
        lhk = {k: (fing_p[k]["string"], fing_p[k]["b"]) for k in lh_i}
        if OPEN_HOLD:
            stp = [k for k in lh_i if fing_p[k]["f"] > 0]
            for k in lh_i:
                if fing_p[k]["f"] == 0 and stp: kb = [q for q in stp if q < k]; lhk[k] = lhk[kb[-1]] if kb else lhk[stp[0]]
        for k in lh_i:
            key = lhk[k]
            if not frames or frames[-1] != key: frames.append(key)
            fidx[k] = len(frames) - 1
        u_t = np.zeros(N); tin = {k: notes_p[k]["t0"] for k in lh_i}; prev_end = 0.0; shift_wins = []; slides = {}
        for a_, k in enumerate(lh_i[1:], 1):
            kp = lh_i[a_ - 1]
            if fidx[k] != fidx[kp]:
                te = tin[k] - 0.03; ln = min(0.35, max(0.12, 0.7 * (tin[k] - tin[kp]))); ts = max(te - ln, prev_end + 0.005, tin[kp] + 0.02)
                if notes_p[kp].get("orn", {}) and notes_p[kp]["orn"].get("type") == "slide":          # a portamento: the hand shifts WITH the finger from soon after the first note's onset to the second note's
                    ts = max(tin[kp] + 0.12, tin[k] - 0.02 - notes_p[kp]["orn"].get("dur", 0.30)); te = tin[k] - 0.02; slides[kp] = (ts, te, k)
                te = max(te, ts + 0.06); prev_end = te; u_t += smooth((t - ts) / (te - ts)); shift_wins.append((kp, ts, te))
        u_t = np.clip(u_t, 0, len(frames) - 1)
        Wf = np.stack([pose[k][0][0] for k in frames]); Hf = np.stack([pose[k][1][0] for k in frames]); Tf = np.stack([cs_[k].targets for k in frames])
        j0 = np.clip(np.floor(u_t).astype(int), 0, max(0, len(frames) - 2)); lam = u_t - j0; j1 = np.minimum(j0 + 1, len(frames) - 1)
        W_s = Wf[j0] * (1 - lam)[:, None] + Wf[j1] * lam[:, None]; T_s = Tf[j0] * (1 - lam)[:, None, None] + Tf[j1] * lam[:, None, None]; Hm_s = np.zeros((N, 3, 3))
        if len(frames) > 1:
            from scipy.spatial.transform import Slerp
            for jj in range(len(frames) - 1):
                m = (j0 == jj)
                if m.any(): Hm_s[m] = Slerp([0, 1], Rot.from_matrix(np.stack([Hf[jj], Hf[jj + 1]])))(lam[m]).as_matrix()
        else: Hm_s[:] = Hf[0]
        down = np.zeros((N, 5)); orn_rep = []; tap = np.zeros((N, 5))
        for kk, k in enumerate(lh_i):
            n = notes_p[k]; f = fing_p[k]
            if f["f"] == 0: continue
            nx = notes_p[lh_i[kk + 1]] if kk + 1 < len(lh_i) else None; t_rel = (nx["t0"] + 0.05) if (nx and nx["t0"] - n["t1"] < 0.03) else n["t1"] + 0.03
            up = smooth((t - (n["t0"] - 0.22)) / 0.20); rel = smooth((t - t_rel) / 0.12); down[:, f["f"]] = np.maximum(down[:, f["f"]], up * (1 - rel))
            if k in slides:                                                                     # the finger stays down through the slide and until the next note ends
                kn_ = slides[k][2]; n2 = notes_p[kn_]; nx2 = notes_p[lh_i[lh_i.index(kn_) + 1]] if lh_i.index(kn_) + 1 < len(lh_i) else None; t_rel2 = (nx2["t0"] + 0.05) if (nx2 and nx2["t0"] - n2["t1"] < 0.03) else n2["t1"] + 0.03
                down[:, f["f"]] = np.maximum(down[:, f["f"]], up * (1 - smooth((t - t_rel2) / 0.12)))
            orn = n.get("orn")
            if orn and orn.get("type") in ("trill", "mordent", "grace"):
                to = orn.get("to", 2); gf = f["f"] + to if (1 <= f["f"] + to <= 4) else None
                if gf is None:
                    orn_rep.append(dict(note=k, type=orn["type"], error=f"no finger for +{to} from finger {f['f']} in frame b{f['b']}")); continue
                if orn["type"] == "trill":
                    hz = orn.get("hz", TRILL_HZ[0] + (TRILL_HZ[1] - TRILL_HZ[0]) * ((k * 0.618) % 1.0)); ts_, te_ = n["t0"] + 0.12, n["t1"] - 0.10; tp = HG.tap_curve(t, ts_, te_, hz)
                elif orn["type"] == "mordent": hz = 11.0; ts_ = n["t0"] + 0.05; te_ = ts_ + 1.0 / hz * 1.0; tp = HG.tap_curve(t, ts_ - 0.5 / hz, te_, hz)
                else: hz = 0.0; tp = smooth((t - (n["t0"] - 0.11)) / 0.03) * (1 - smooth((t - (n["t0"] - 0.012)) / 0.02))              # a grace note: the upper finger lands just before the main note's onset and is gone on it
                tap[:, gf] = np.maximum(tap[:, gf], tp); down[:, gf] = np.maximum(down[:, gf], tp); orn_rep.append(dict(note=k, type=orn["type"], finger=f["f"], upper_finger=gf, to=to, hz=round(hz, 2)))
        lift_amp = np.full((N, 5), LIFT)                                                         # a finger lifts 20 mm off the string, except a trilling / grace finger: a 9 mm tap
        for k in lh_i:
            orn = notes_p[k].get("orn")
            if orn and orn.get("type") in ("trill", "mordent", "grace") and 1 <= fing_p[k]["f"] + orn.get("to", 2) <= 4:
                gf = fing_p[k]["f"] + orn.get("to", 2); w_ = (t >= notes_p[k]["t0"] - 0.2) & (t < notes_p[k]["t1"] + 0.05); lift_amp[w_, gf] = 0.016
        tgt = T_s.copy()
        for dg in range(1, 5): tgt[:, dg] = T_s[:, dg] + (lift_amp[:, dg] * (1 - down[:, dg]))[:, None] * C.n_hat[None]
        H_s = Hs
        def ik_all(Wx, Hx):
            qf_ = np.zeros((N, 5, 3)); ms_ = np.zeros((N, 5)); ms_ik = np.zeros((N, 5)); ps_ = []
            for i in range(5):
                p_ = np.einsum("nji,nj->ni", Hx, tgt[:, i] - Wx); ps_.append(p_)
                if i == 0 or not CONT: qf_[:, i], ms_[:, i] = H_s.ik(i, p_); ms_ik[:, i] = ms_[:, i]; continue
                # round 6: a lifted fingertip's target is out of reach and a fresh IK per frame flips the abduction to its limit in one frame (2.5-3.7x the cap). The finger is solved on its CONTACT target (reachable, continuous) and
                # lifted in joint space by the lift weight x a fixed extension (LDQ: MCP, abduction, PIP), a hovering finger's pose: the pose follows the lift continuously
                pc_ = np.einsum("nji,nj->ni", Hx, tgt[:, i] - (lift_amp[:, i] * (1 - down[:, i]))[:, None] * C.n_hat[None] - Wx); qc_, mc_ = H_s.ik(i, pc_); ms_ik[:, i] = mc_
                qf_[:, i] = H_s.clamp(i, qc_ + (lift_amp[:, i] / LIFT * (1 - down[:, i]))[:, None] * LDQ[None])
            STASH["qpre"] = qf_.copy()
            if LIMIT:                                                                              # R-417 / R-441: the joints follow the IK through a speed- and acceleration-limited tracker (tools/r6/limiter.py); a finger that cannot get there in time arrives late (the gate below cuts the note)
                qf_ = LM.track(qf_, 0.92 * CAPN, 0.92 * HD.FC["step_deg"], lead=LEAD, clamp=lambda q_: np.stack([H_s.clamp(i, q_[i].copy()) for i in range(5)]))
            STASH["qpost"] = qf_.copy()
            Jl_, _ = H_s.fk(qf_)
            for i in range(5): ms_[:, i] = np.linalg.norm(Jl_[:, i, 3] - ps_[i], axis=-1)
            return qf_, ms_, ms_ik
        # left-hand pizzicato: the stopping finger pulls the string sideways (along -w, the side its pad faces) over 0.05 s as the note ends, then leaves: the right hand plays nothing
        lhp = []
        for kk, k in enumerate(lh_i):
            n = notes_p[k]
            if mode_of(n) == "lhpizz" and fing_p[k]["f"] > 0:
                f = fing_p[k]["f"]; tr = n["t1"]; A = 0.006 + 0.008 * HG.vf_of(n["vel"]); pb = smooth((t - (tr - 0.07)) / 0.06) * (1 - smooth((t - tr) / 0.03)); tgt[:, f] += (C.w_hat * SIDE * -1.0)[None] * (A * pb)[:, None]
                down[:, f] = np.maximum(down[:, f], smooth((t - (n["t0"] - 0.22)) / 0.20) * (1 - smooth((t - (tr + 0.04)) / 0.08))); lhp.append(dict(note=k, t=round(tr, 3), pull_mm=round(A * 1000, 1), finger=f)); pulls.append((tr - 0.07, tr, A * 1.0, False, fing_p[k]["string"]))
        qf, miss, miss_ik = ik_all(W_s, Hm_s); J0, _ = H_s.fk(qf)
        # ---- vibrato: the forearm drives the hand ALONG the string; the finger joints flex so the stopped fingertip only rolls on its stop
        vib = []; W_0, Hm_0 = W_s.copy(), Hm_s.copy(); Wv = W_s.copy(); Hv = Hm_s.copy(); sh_n = C.s_hat
        if spec.get("vibrato", True):
            for kk, k in enumerate(lh_i):
                n = notes_p[k]; f = fing_p[k]; dur = n["t1"] - n["t0"]
                if f["f"] == 0 or dur < P3.VIB_MIN_S or mode_of(n) != "arco" or (n["artic"] or "sustain") not in VIB_ARTICS or (n.get("orn") and n["orn"].get("type") in ("trill", "mordent")): continue
                ts, te = n["t0"] + 0.15, n["t1"]
                for (kp, sa, sb) in shift_wins:
                    if kp == k: te = min(te, sa - 0.02)
                if te - ts < 0.45: continue
                win = (t >= ts) & (t < te); fi = min(int(round((ts + 0.3) * HZ)), N - 1); vf = float(np.clip((n["vel"] - 40) / 80.0, 0, 1)); lf = float(np.clip((dur - 0.7) / 1.5, 0, 1)); ex_ = 1.25 if n["artic"] == "espressivo" else 1.0
                Aw = min(0.0090, (4.0 + 5.0 * vf) * (0.85 + 0.40 * lf) * ex_ * 1e-3); At = min(0.0018, 0.22 * Aw); rate = 5.2 + 1.1 * ((k * 0.6180339) % 1.0); env = smooth((t - ts) / 0.30) * smooth((te - t) / 0.12) * win; ph = np.sin(2 * np.pi * rate * (t - ts)) * env
                kn = Hm_s[fi] @ J0[fi, f["f"], 0] + W_s[fi]; wv_ = W_s[fi] - kn; ax = C.w_hat; lever = float(np.dot(np.cross(ax, wv_), sh_n)); th_max = float(np.clip(0.30 * Aw / max(abs(lever), 0.02), 0, rad(3.0))) * (1.0 if lever >= 0 else -1.0)
                Rv = Rot.from_rotvec((th_max * ph)[:, None] * ax[None]); trans = (0.78 * Aw * ph)[:, None] * sh_n[None]
                Wk = kn + Rv.apply(W_s - kn) + trans; Hk = np.einsum("nij,njk->nik", Rv.as_matrix(), Hm_s)
                for dg in range(5):
                    if dg == f["f"]: tgt[win, dg] = (tgt[:, dg] + (At * ph)[:, None] * sh_n[None])[win]
                    else: tgt[win, dg] = (kn + Rv.apply(tgt[:, dg] - kn) + trans)[win]
                Wv = np.where(win[:, None], Wk, Wv); Hv = np.where(win[:, None, None], Hk, Hv)
                vib.append(dict(note=k, t0=round(ts, 3), t1=round(te, 3), finger=f["f"], rate_hz=round(rate, 2), wrist_mm_set=round(Aw * 1000, 2), knuckle_mm_set=round(0.78 * Aw * 1000, 2), tip_mm_set=round(At * 1000, 2), rock_deg=round(float(np.degrees(abs(th_max))), 2), vel=n["vel"], dur=round(dur, 2)))
            if vib: W_s, Hm_s = Wv, Hv; qf, miss, miss_ik = ik_all(W_s, Hm_s)
        J, _ = H_s.fk(qf); tipS = np.einsum("nij,nkj->nki", Hm_s, J[:, :, 3]) + W_s[:, None]
        # ---- round 6, R-417: the finger gate. The joints are speed- and acceleration-limited (above); a stop the limited finger reaches more than 1 mm later than the IK says (it arrives late, off its stop at the note's onset + 0.05 s) is a note the hand
        # cannot play at this speed: the note is cut (the bow still plays it; the hand moves on to the next playable note, R-529) and the stopping hand is solved again, until every kept stop lands or GATE_ITERS passes
        rr_ = (np.abs(np.diff(qf, axis=0)) * HZ / CAPN).max(2); newcut = set()
        if os.environ.get("B6_DBG") and it_ == 0: np.savez(os.environ["B6_DBG"], t=t, qf=qf, miss=miss, miss_ik=miss_ik, down=down, onsets=np.array([n["t0"] for n in notes_p]), fing=np.array([[f["string"], f["b"], f["f"]] for f in fing_p]), u_t=u_t, W_s=W_s, qpre=STASH["qpre"])
        for k_ in lh_i:
            f_ = fing_p[k_]["f"]
            if f_ == 0: continue
            fr_ = min(N - 1, int(round((notes_p[k_]["t0"] + 0.05) * HZ)))
            if miss[fr_, f_] - miss_ik[fr_, f_] > GATE_LAG_MM / 1000.0: newcut.add(k_)
        gate_log.append(dict(it=it_, late=len(newcut), speed_x_cap=jr(rr_.max(), 2), notes_left=len(lh_i)))
        if not GATE or not newcut or it_ == GATE_ITERS - 1 or len(newcut) >= len(lh_i): break
        for k_ in newcut: lh_off.add(k_); cutlog.setdefault(k_, dict(reason="finger speed"))
        lh_i = [k for k in lh_i if k not in newcut]
    cut = sorted(cutlog)
    # ---- the arms
    dp_k = [stop_swivel_offset(S, stop_h, pose[k][0][0], pose[k][1][0]) for k in frames]; dp_f = np.array(dp_k, float); dpt = dp_f[j0] * (1 - lam) + dp_f[j1] * lam
    rs = S.rig[stop_h]; S0, _ = rs.shoulder(np.zeros(N), np.zeros(N)); phi_s = deg(rs.prior(S0, rs.to_chest(W_0))) + dpt
    fist_c = np.repeat(HP.FIST[None], N, 0); BOW_DPHI = float(os.environ.get("B6_BOWPHI", BOW_DPHI0)); rb = S.rig[bow_h]; S0b, _ = rb.shoulder(np.zeros(N), np.zeros(N))
    phi_b = deg(rb.prior(S0b, rb.to_chest(Wb))) + _dsmooth(dphi_of_s(s)) + BOW_DPHI                  # round 6 (step 5): the bow arm's swivel (the elbow's place) follows the hair position (dphi_of_s); the rig's own comfort plan let the elbow sink and the wrist bend to its comfort limit
    if phi_keys:                                                                           # through an excursion the swivel the posture was solved with (the probe's best offset from the prior): the plan alone lets the forearm twist run past its limit (pronation 77 <-> -36 deg flips)
        prior_b = deg(rb.prior(S0b, rb.to_chest(Wr)))
        for (ta, tb_, kk) in phi_keys:
            tt_k = [a for a, _ in kk]; dv = np.array([[v] for _, v in kk]); dph = HG.path([ta] + tt_k + [tb_], np.concatenate([dv[:1], dv, dv[-1:]]), t)[:, 0]
            wph = np.minimum(smooth((t - ta) / 0.30), smooth((tb_ - t) / 0.50)) * ((t >= ta) & (t <= tb_)); phi_b = (1 - wph) * phi_b + wph * (prior_b + dph)
    pB, _ = arm_perf2(S, bow_h, Wr, Rr, fist_c, "hand5_bow", qf=qfR, phi=phi_b); pS, _ = arm_perf2(S, stop_h, W_s, Hm_s, np.zeros((N, 5)), "hand5_stop", qf=qf, phi=phi_s); perf = {bow_h: pB, stop_h: pS}
    Wa, Ha = pB["pts"]["W"], pB["Hw"]; fl = pB["flags"]; sw = fl["swing_clamp"] | fl["twist_clamp"]; chB = pB["ch"]
    if os.environ.get("B6_DBG"): np.savez(os.environ["B6_DBG"], t=t, reach=fl["reach_ratio"], grp=np.array([(a_, b_) for a_, b_, _ in grp_win]), off=off_str)
    if attempt < 2 and grp_win:                                                                  # R-417: a pluck / knock whose posture the arm cannot reach (reach over 0.97) is cut: the bow plays the note instead
        for (ta_, tb_, k_) in gwin:
            ia_, ib_ = max(0, int(round(ta_ * HZ))), min(N, int(round(tb_ * HZ)) + 1)
            if (fl["reach_ratio"][ia_:ib_] > 0.97).any(): redo[k_] = "reach"
        if redo: return None, redo
    if os.environ.get('DBG'): np.savez('/tmp/strings_midi2motion_dbg5.npz', t=t, Wr=Wr, Rr=Rr, Wb=Wb, Rb=Rb, off=off_str, same=same, sw=sw, pron=chB['pron'], ell=np.sqrt(fl['wrist_ellipse']), reach=fl['reach_ratio'], Wsol=pB['pts']['W'], Hw=pB['Hw'], qfR=qfR)
    # the planned bow vs the solved one (arco frames only): contact drift along the string
    dev = Wa + np.einsum("nij,nj->ni", Ha, G.g[None] + (s - G.sg)[:, None] * G.dh[None]) - Cpl; drift = dev @ C.s_hat; nrm = dev @ C.n_hat; err = deg(np.arccos(np.clip((np.einsum("nij,j->ni", Ha, G.dh) * d).sum(1), -1, 1)))
    arc = same; sounding = np.zeros(N)
    for u in U: sounding[(t >= u["t0"] + 0.02) & (t < u["t1"] - 0.02)] = 1
    on = sounding > 0
    ep_, wp_, sp_ = pB["pts"]["E"], pB["pts"]["W"], pB["pts"]["S"]; armst = dict(elbow_flex=[jr(chB["elbow"][on].min(), 1), jr(chB["elbow"][on].max(), 1)] if on.any() else None, wrist_flex=[jr(chB["wrist_flex"][on].min(), 1), jr(chB["wrist_flex"][on].max(), 1), jr(chB["wrist_flex"][on].mean(), 1)] if on.any() else None, wrist_dev=[jr(chB["wrist_dev"][on].min(), 1), jr(chB["wrist_dev"][on].max(), 1)] if on.any() else None,
                 swivel=[jr(chB["swivel"][on].min(), 1), jr(chB["swivel"][on].max(), 1)] if on.any() else None, elbow_above_wrist_mm=jr(float((ep_[on, 2] - wp_[on, 2]).mean() * 1000), 1) if on.any() else None, elbow_above_wrist_mm_range=[jr(float((ep_[on, 2] - wp_[on, 2]).min() * 1000), 1), jr(float((ep_[on, 2] - wp_[on, 2]).max() * 1000), 1)] if on.any() else None,
                 elbow_above_shoulder_mm=jr(float((ep_[on, 2] - sp_[on, 2]).mean() * 1000), 1) if on.any() else None, sh_flex=[jr(chB["sh_flex"][on].min(), 1), jr(chB["sh_flex"][on].max(), 1)] if on.any() else None, sh_abd=[jr(chB["sh_abd"][on].min(), 1), jr(chB["sh_abd"][on].max(), 1)] if on.any() else None, bow_dphi=BOW_DPHI)
    bowm = dict(bow_axis_err_deg_max=jr(err[arc].max()), contact_drift_along_string_mm_max=jr(np.abs(drift[arc]).max() * 1000, 1), contact_normal_miss_mm_max=jr(np.abs(nrm[arc]).max() * 1000, 1), reach_ratio_max=jr(fl["reach_ratio"].max(), 3), frames_over_0_97=int(fl["reach_over"].sum()),
                unattained_mm_max=jr(fl["unattained_m"].max() * 1000, 1), wrist_clamp_frames=int(sw.sum()), wrist_clamp_frames_excursions=int(sw[off_str].sum()), pron_range_deg=[jr(chB["pron"].min(), 1), jr(chB["pron"].max(), 1)], wrist_ellipse_max=jr(np.sqrt(fl["wrist_ellipse"].max()), 3),
                hair_zone_m=[jr(zlo, 3), jr(zhi, 3)], stroke_len_m=([jr(min(i_["length_m"] for i_ in uinfo), 3), jr(float(np.mean([i_["length_m"] for i_ in uinfo])), 3), jr(max(i_["length_m"] for i_ in uinfo), 3)] if uinfo else [0, 0, 0]), bow_speed_peak_m_s=jr(binfo["speed_max"], 3), budget_clipped_units=binfo["clipped"], trunk_lean_deg=jr(seat["lean"], 1),
                ends_vs_arco_mm_max=jr(ends_dif, 2), arm=armst)
    chk, _ = SE.arm_checks(pB, bow_h, bow_h); a2, _ = SE.arm_checks(pS, stop_h, stop_h); chk.update(a2); mmc = BP.mm_checks5(notes_a, U, uinfo, s, t, ex)
    def put(nm, ok, val, lim, tx, hand): chk[nm] = {"pass": bool(ok), "value": val, "limit": lim, "frames": 0, "hand": hand, "text": tx}
    put("bow-line straightness", err[arc].max() <= 3.0, bowm["bow_axis_err_deg_max"], 3.0, "angle between the solved bow axis and the bridge direction on the arco frames (deg)", bow_h)
    put("contact drift along string", np.abs(drift[arc]).max() <= 0.005, bowm["contact_drift_along_string_mm_max"], 5.0, "the solved bow line's contact vs the planned one, along the string (mm), arco frames", bow_h)
    put("wrist clamp frames", sw.sum() == 0, bowm["wrist_clamp_frames"], 0, "frames where the wrist ellipse or the twist budget was hit (120 Hz), whole clip", bow_h)
    for fam, r_ in mmc.items():
        if r_["n"]: put(f"motion map: {fam}", not r_["bad"], f"{r_['n'] - len(r_['bad'])}/{r_['n']}", "all units", f"units of the {fam} row passing its checks; failing: {r_['bad'][:4]}", bow_h)
    over = np.array([max(0.0, -LH.margins(H_s, qf[f]).min()) for f in range(0, N, 4)]); spd = np.abs(np.diff(qf, axis=0)) * HZ; cap = HD.FC["speed_caps"]; capn = np.array([[cap["thumb_cmc"], cap["thumb_cmc"], cap["thumb_mcp"]]] + [[cap["mcp"], cap["abd"], cap["pip"]]] * 4); d2 = np.abs(np.diff(qf, 2, axis=0))
    put("C-FNG-1 joint range", over.max() <= CFG["margin_deg"], jr(over.max()), CFG["margin_deg"], "deg over a hard finger limit, stopping hand, worst frame", stop_h)
    put("C-FNG-2 finger speed", (spd / capn).max() <= 1.0, jr((spd / capn).max()), 1.0, "worst finger joint speed (x its hard cap), stopping hand", stop_h); put("C-FNG-3 finger continuity", d2.max() <= HD.FC["step_deg"], jr(d2.max()), HD.FC["step_deg"], "second difference per 120 Hz frame (deg), stopping hand", stop_h)
    spdR = np.abs(np.diff(qfR, axis=0)) * HZ; d2R = np.abs(np.diff(qfR, 2, axis=0)); capR = capn
    put("C-FNG-2 finger speed (bow hand)", (spdR / capR).max() <= 1.0, jr((spdR / capR).max()), 1.0, "worst finger joint speed of the bow hand's free digits (x its hard cap): the pluck, the pinch, the knock", bow_h)
    put("C-FNG-3 finger continuity (bow hand)", d2R.max() <= HD.FC["step_deg"], jr(d2R.max()), HD.FC["step_deg"], "second difference per 120 Hz frame (deg), bow hand", bow_h)
    # ---- the pluck / knock checks on the solved bow hand: the free tip's miss, the wrist speed, the bow's clearance
    wv = np.linalg.norm(np.gradient(pB["pts"]["W"], axis=0), axis=1) * HZ; wv_peak = float(wv.max())
    bp = G.bow_pts(pB["pts"]["W"], pB["Hw"], 9); sol = [so for so in C.solids() if so["name"] != "endpin"]; bclr = np.full(N, 9.9)
    for so in sol: bclr = np.minimum(bclr, (C.sdf(bp, so) - Y["bow"]["stick_radius"]).min(-1))
    off_clr = float(bclr[off_str].min() * 1000) if off_str.any() else None
    put("bow clear of the cello (excursions)", (off_clr is None) or off_clr >= 10.0, jr(off_clr, 1) if off_clr is not None else None, 10.0, "closest the held bow comes to the cello's solids while the right hand is away from the string (mm)", bow_h)
    put("switch time", not any(r["too_fast"] for r in sw_rep), f"{sum(1 for r in sw_rep if r['too_fast'])} of {len(sw_rep)} too fast", 0, "arco <-> pizz / knock switches that need more time than the notes leave (the hand travels at <= 1.4 m/s peak)", bow_h)
    pen_l = np.zeros(N); fbs = next(so for so in sol if so["name"] == "fingerboard"); nks = next(so for so in sol if so["name"] == "neck"); RFd = HD.FC["radius"]
    for i in range(1, 5):
        for kj in (0, 1, 2):
            for so in (fbs, nks): pen_l = np.maximum(pen_l, -(C.sdf(J[:, i, kj], so) - RFd) * 1000)
    vwin = np.zeros(N, bool)
    for v_ in vib: vwin |= (t >= v_["t0"]) & (t < v_["t1"])
    pen_v = float(np.maximum(pen_l[vwin], 0).max()) if vwin.any() else 0.0; pen_all = float(np.maximum(pen_l, 0).max())
    put("fingers vs fingerboard / neck", pen_all <= 2.0, jr(pen_all, 2), 2.0, "deepest the stopping fingers' joints (knuckle, PIP, DIP) go into the fingerboard or the neck, finger radius included (mm), whole clip; vibrato frames: %.2f" % pen_v, stop_h)
    vm = []
    for v_ in vib:
        a, b = int(round((v_["t0"] + 0.35) * HZ)), int(round((v_["t1"] - 0.12) * HZ)); f_ = v_["finger"]
        if b - a < 12: continue
        Kn = np.einsum("nij,nj->ni", Hm_s[a:b], J[a:b, f_, 0]) + W_s[a:b]; ks = Kn @ C.s_hat; ws = W_s[a:b] @ C.s_hat; tsx = tipS[a:b, f_] @ C.s_hat
        def rate_of(x, fs):
            x = x - x.mean(); n_ = max(len(x) * 8, 512); F = np.abs(np.fft.rfft(x * np.hanning(len(x)), n_)); fr = np.fft.rfftfreq(n_, 1.0 / fs); m = (fr > 3) & (fr < 9); return float(fr[m][np.argmax(F[m])])
        amp = lambda x: float((x.max() - x.min()) / 2 * 1000); fu = np.rad2deg(np.arccos(np.clip((Hm_s[a:b, :, 1] * Hm_s[a:b, :, 1].mean(0)).sum(1) / np.linalg.norm(Hm_s[a:b, :, 1].mean(0)), -1, 1)))
        vm.append(dict(note=v_["note"], rate_hz_120=round(rate_of(ks, HZ), 2), rate_hz_30fps=round(rate_of(ks[::EV], HZ / EV), 2), planned_hz=v_["rate_hz"], knuckle_halfwidth_mm=round(amp(ks), 2), wrist_halfwidth_mm=round(amp(ws), 2), tip_halfwidth_mm=round(amp(tsx), 2), tip_miss_max_mm=round(float(miss[a:b, f_].max() * 1000), 2),
                       finger_joint_swing_deg=round(float((qf[a:b, f_].max(0) - qf[a:b, f_].min(0)).max() / 2), 1), hand_rock_deg=round(float(fu.max() / 2 if len(fu) else 0), 2), vel=v_["vel"], dur=v_["dur"]))
    if vm:
        vml = [v_ for v_ in vm if v_["dur"] >= 1.2] or vm; put("vibrato rate", all(5.0 <= v_["rate_hz_120"] <= 6.5 for v_ in vml), f"{min(v_['rate_hz_120'] for v_ in vml)}-{max(v_['rate_hz_120'] for v_ in vml)} Hz", "5.0-6.5 Hz", "vibrato rate on the solved knuckle track (FFT peak), notes >= 1.2 s (a shorter window cannot resolve the rate)", stop_h)
        put("vibrato width (wrist)", all(v_["wrist_halfwidth_mm"] >= 3.5 for v_ in vm), f"{min(v_['wrist_halfwidth_mm'] for v_ in vm)}-{max(v_['wrist_halfwidth_mm'] for v_ in vm)} mm", ">= 3.5 mm", "half-width of the wrist along the string; the knuckle and the tip are in meta.hand_vibrato", stop_h)
        put("vibrato tip rolls", all(v_["tip_miss_max_mm"] <= 2.0 and v_["tip_halfwidth_mm"] <= 2.6 for v_ in vm), f"miss {max(v_['tip_miss_max_mm'] for v_ in vm)} mm, tip travel {max(v_['tip_halfwidth_mm'] for v_ in vm)} mm", "miss <= 2.0, tip <= 2.6 mm", "the stopped fingertip follows its (slightly moving) target within 2 mm and travels at most 2.6 mm half-width on the string while the hand moves more", stop_h)
    # ---- events, notes rows
    ev = []; rows = []; fingers_hit = 0; plucks_ok = 0; n_plucks = 0; lh_set = set(lh_i)
    for k, (n, f) in enumerate(zip(notes_p, fing_p)):
        md = mode_of(n); art_lab = md if md != "arco" else (n["artic"] or "sustain"); o_ = n.get("orn"); art_lab = o_["type"] if (o_ and md == "arco" and o_["type"] in ("trill", "mordent", "grace", "slide")) else art_lab
        name = STR_ID[f["string"]] if f else ""; fr = min(int(round((n["t0"] + 0.05) * HZ)), N - 1)
        if f and f["f"] and k in lh_set:
            m_ = float(miss[fr, f["f"]] * 1000); ev.append(dict(t=round(n["t0"] - 0.05, 3), hand=stop_h, kind="stop", string=name, finger=f["f"], pos=f"b{f['b']}", note=int(n.get("midi0", n["midi"])), target=[round(float(v_), 4) for v_ in tgt[fr, f["f"]]], miss_mm=jr(m_, 2), ok=bool(m_ <= 2.0), artic=art_lab, standin=bool(n.get("standin"))))
            ev.append(dict(t=round(n["t1"] + 0.03, 3), hand=stop_h, kind="release", string=name, finger=f["f"], pos="", note=int(n.get("midi0", n["midi"])), target=[round(float(v_), 4) for v_ in tgt[fr, f["f"]]], miss_mm=0.0, ok=True, artic=art_lab))
        rows.append([round(float(n["t0"]), 3), int(n.get("midi0", n["midi"])) if n.get("midi") is not None else 36, int(n["vel"]), name, int(f["f"]) if (f and k in lh_set) else 0, art_lab, int(n.get("slur") or 0), next((v_["rate_hz"] for v_ in vib if v_["note"] == k), 0.0), round(float(n["t1"] - n["t0"]), 3), md, (o_ or {}).get("type", ""), cutlog.get(k, {}).get("reason", "")])
    for g in ge_rep:
        n_plucks += 1; ev_t = g["t"]; fr = min(int(round(ev_t * HZ)), N - 1); dg = 0 if g["mode"] == "pizz_thumb" else 1
        if g["mode"] in ("pizz", "pizz_thumb", "bartok"):
            mt = float(missR[max(0, fr - int(0.08 * HZ)):fr + 1, dg].max() * 1000) if free_w[:, dg].max() > 0 else 0.0
            if g["mode"] == "bartok": mt = max(mt, float(missR[max(0, fr - int(0.06 * HZ)):fr + 1, 0].max() * 1000))
            ok_ = mt <= 2.0; plucks_ok += ok_; ev.append(dict(t=round(ev_t, 3), hand=bow_h, kind="snap" if g["mode"] == "bartok" else "pluck", string=g["string"], finger=0, pos=g["mode"], note=-1, target=[round(float(v_), 4) for v_ in tipT[fr, dg]], miss_mm=jr(mt, 2), ok=bool(ok_), artic=g["mode"], digit="thumb" if g["mode"] == "pizz_thumb" else "index" if g["mode"] == "pizz" else "thumb+index", pull_mm=g["pull_mm"]))
        else:
            ok_ = True; plucks_ok += 1; ev.append(dict(t=round(ev_t, 3), hand=bow_h, kind="knock", string="", finger=0, pos=g["mode"], note=-1, target=[round(float(v_), 4) for v_ in (tipT[fr, 1] if g["mode"] == "knock_tip" else g["W_in"])], miss_mm=0.0, ok=True, artic=g["mode"], spot=g["spot"]))
    for ui, (u, ui_) in enumerate(zip(U, uinfo)):
        a = int(round(ui_["t0"] * HZ)); b = min(N - 1, int(round(ui_["t1"] * HZ))); f0 = fing_a[u["idx"][0]]; fm = min(N - 1, a + 6); dr = abs(drift[fm]) * 1000; ok_b = bool(dr <= 5.0 and err[fm] <= 3.0 and not sw[a:b + 1].any())
        ev.append(dict(t=round(ui_["t0"], 3), hand=bow_h, kind="stroke_start", string=STR_ID[f0["string"]], finger=0, pos=ui_["direction"], note=int(notes_a[u["idx"][0]]["midi"]), target=[round(float(v_), 4) for v_ in Cpl[fm]], miss_mm=jr(np.linalg.norm(dev[fm]) * 1000, 2), ok=ok_b, artic=ui_["kind"], len_m=ui_["length_m"], notes=ui_["notes"]))
        ev.append(dict(t=round(ui_["t1"], 3), hand=bow_h, kind="stroke_end", string=STR_ID[fing_a[u["idx"][-1]]["string"]], finger=0, pos="tip" if ui_["direction"] == "down" else "frog", note=int(notes_a[u["idx"][-1]]["midi"]), target=[round(float(v_), 4) for v_ in Cpl[b]], miss_mm=jr(np.linalg.norm(dev[b]) * 1000, 2), ok=True, artic=ui_["kind"]))
        for kk in u["idx"][1:]: ev.append(dict(t=round(notes_a[kk]["t0"], 3), hand=stop_h, kind="change", string=STR_ID[fing_a[kk]["string"]], finger=fing_a[kk]["f"], pos="", note=int(notes_a[kk]["midi"]), target=[0.0, 0.0, 0.0], miss_mm=0.0, ok=True, artic=notes_a[kk]["artic"]))
        if ui + 1 < len(U) and fing_a[U[ui + 1]["idx"][0]]["string"] != fing_a[u["idx"][-1]]["string"]:
            tc = U[ui + 1]["t0"] - 0.05; ev.append(dict(t=round(tc, 3), hand=bow_h, kind="crossing", string=STR_ID[fing_a[U[ui + 1]["idx"][0]]["string"]], finger=0, pos="", note=-1, target=[round(float(v_), 4) for v_ in Cpl[min(N - 1, int(tc * HZ))]], miss_mm=0.0, ok=True))
    for r in sw_rep: ev.append(dict(t=r.get("t_hover", r.get("t_pizz_end", 0)), hand=bow_h, kind="switch", string="", finger=0, pos=r["kind"], note=-1, target=[0.0, 0.0, 0.0], miss_mm=0.0, ok=not r["too_fast"], available_s=r["available_s"], needed_s=r["needed_s"]))
    ev.sort(key=lambda e: e["t"]); stops_ok = sum(e["ok"] for e in ev if e["kind"] == "stop" and not e.get("standin")); n_stops = sum(e["kind"] == "stop" and not e.get("standin") for e in ev); strokes_ok = sum(e["ok"] for e in ev if e["kind"] == "stroke_start")
    # ---- round 6, R-529: is any limb static for more than 0.5 s while the score runs? (the bow hand: the solved wrist; the stopping hand: wrist, fingertips, finger joints; 0.5 s windows, 120 Hz)
    onsets = [n["t0"] for n in notes_p]; frz = dict(bow=static_spans(pB["pts"]["W"], None, None, t, onsets, 0.006), left=static_spans(W_s, tipS, qf, t, onsets, 0.003))
    # ---- 30 fps
    sl30 = slice(0, N, EV); N30 = len(range(0, N, EV)); M = SE.full_deltas(S, perf["L"], perf["R"]); pen_, pairs = SE.cello_pen(S, perf, N30); col = SE.collision_runs(pen_, pairs)
    ends = ends_a2[sl30]; air2 = air | off_str; bc = np.stack([np.where(air2, -1.0, np.round(q))[sl30], s[sl30], np.where(air2, 0.0, pres)[sl30]], 1)
    # the string the bow hand is plucking: (string index or -1, point along the string from the nut in m, pull in m) per 30 fps frame: a new channel (hand_string_pull)
    sp_arr = np.zeros((N, 3)); sp_arr[:, 0] = -1
    for (ta, tr, A, snap, si) in pulls:
        wv_ = HG.string_pull(t, [(ta, tr, A, snap)]); act = np.abs(wv_) > 5e-5; ss = (C.fb_len - PLUCK_S_BACK) if si is not None else 0.0
        upd = act & (np.abs(wv_) >= np.abs(sp_arr[:, 2])); sp_arr[upd, 0] = si; sp_arr[upd, 1] = ss; sp_arr[upd, 2] = wv_[upd]
    for lh_ in lhp:
        pass
    ordr = [1, 2, 3, 4, 0]; JR, _ = Hb.fk(qfR); tipR = np.einsum("nij,nkj->nki", pB["Hw"], JR[:, :, 3]) + pB["pts"]["W"][:, None]; thumbB = tipR[sl30][:, 0]; indexB = tipR[sl30][:, 1]
    tgtB = np.stack([np.where(free_w[:, 0:1] > 0.5, tipT[:, 0], tipR[:, 0]), np.where(free_w[:, 1:2] > 0.5, tipT[:, 1], tipR[:, 1])], 1)[sl30]
    handsd = {stop_h: dict(role="stop", digits=["index", "middle", "ring", "little", "thumb"], tips=b64(q16(tipS[sl30][:, ordr], 10000)), targets=b64(q16(tgt[sl30][:, ordr], 10000)), miss_mm=b64(q16(miss[sl30][:, ordr] * 1000, 10))),
              bow_h: dict(role="bow", digits=["thumb", "index"], tips=b64(q16(np.stack([thumbB, indexB], 1), 10000)), targets=b64(q16(tgtB, 10000)), miss_mm=b64(q16(missR[sl30][:, [0, 1]] * 1000, 10)))}
    hname = "left-handed" if left_handed else "right-handed"; key = spec["key"].format(h="left" if left_handed else "right", lab=lab)
    modes = {m: sum(1 for n in notes_p if mode_of(n) == m) for m in sorted({mode_of(n) for n in notes_p})}
    rpost_rep = {k_: dict(cost=round(v_["cost"], 2), **{a: v_["rep"][a] for a in ("miss_mm", "bow_pen_mm", "hand_pen_mm", "arm_pen_mm", "arm_ratio", "arm_ellipse", "bow_dir")}) for k_, v_ in RP.cache.items()}
    frz_s = round(sum(b_ - a_ for lim_ in frz.values() for (a_, b_, _) in lim_), 2)
    meta = dict(test="play", case=spec["name"], scale=scale, handedness=hname, placement=S.placement, lean=seat["lean"], turn=seat["turn"], summary=bowm, piece=spec.get("piece", spec["name"]), bow_hand=bow_h, stop_hand=stop_h, seat_fit=fp.name, source=spec.get("source", ""),
                frames_used=[f"{STR_ID[i]}/b{b}" for i, b in keys_used], units=uinfo, cut_notes=[dict(i=int(k), midi=int(notes[k].get("midi0", notes[k]["midi"])), t=round(notes[k]["t0"], 3), reason=cutlog[k]["reason"], standin_midi=(int(notes[k]["midi"]) if notes[k].get("standin") else None)) for k in cut], cuts_by_reason={r_: sum(1 for k in cut if cutlog[k]["reason"] == r_) for r_ in sorted({cutlog[k]["reason"] for k in cut})}, gate_log=gate_log, artic_counts={a: sum(1 for r_ in rows if r_[5] == a) for a in sorted({r_[5] for r_ in rows})},
                cut_notes_n=len(cut), freeze=frz, hand_modes=modes, zones={STR_ID[i]: [round(v, 3) for v in z] for i, z in zones.items()}, bars=spec.get("bars", []), vibrato_planned=vib, vibrato=vm, hand_vibrato=vm, hand_switches=sw_rep, hand_gestures=ge_rep, hand_orn=orn_rep, hand_lhpizz=lhp, hand_postures=rpost_rep,
                hand_stats=dict(bow_clear_mm_min_excursions=jr(off_clr, 1) if off_clr is not None else None, wrist_speed_peak_m_s=jr(wv_peak, 2), finger_pen_mm_max=jr(pen_all, 2), finger_pen_mm_vibrato=jr(pen_v, 2), off_string_frames_120=int(air2.sum())),
                artic_motion=dict(off_string_frames_120=int(air2.sum()), lift_peak_mm=jr(lift.max() * 1000, 1), pitch_deg=[jr(psi.min(), 1), jr(psi.max(), 1)], roll_lag_deg=[jr(dlt.min(), 1), jr(dlt.max(), 1)], vib_min_note_s=P3.VIB_MIN_S))
    clip = dict(key=key, title=spec["title"].format(h=hname, sc=scale), frames=N30, delta=M, pen_mm=pen_ * 1000, collisions=col, bow_ends=ends, bow_contact=bc, hands=handsd, events=ev, checks=chk, notes=rows, meta=meta)
    meta["bow5"] = BP.stats5(U, uinfo, ex, pB, t, s, d, C, notes_a, th) if U else []; obj = SE.pack(S, clip); obj["handedness"] = "left" if left_handed else "right"; obj["notes_columns"] = ["t", "midi", "velocity", "string", "finger", "articulation", "slur_group", "vibrato_hz", "dur", "hand_mode", "hand_orn", "cut_reason"]; obj.update(BP.file_channels(ex, sl30, th))
    obj["hand_string_pull"] = dict(columns=["string", "s_m", "pull_mm"], data=[[int(round(a)), round(float(b), 4), round(float(c) * 1000, 2)] for a, b, c in sp_arr[sl30]])
    json.dump(obj, open(OUTW / f"{key}.motion.json", "w"), separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    pen_max = float(pen_.max() * 1000) if len(pen_) else 0.0
    stats = dict(key=key, title=clip["title"], handedness=obj["handedness"], scale=scale, bow=bowm, strokes_ok=int(strokes_ok), n_strokes=len(U), stops_ok=int(stops_ok), n_stops=int(n_stops), plucks_ok=int(plucks_ok), n_gestures=int(n_plucks), n_notes=len(notes), notes_cut=len(cut), finger_miss_max_mm=jr(miss[:, 1:].max() * 1000, 2),
                 finger_miss_hold_max_mm=jr(max([float(miss[min(N - 1, int((n['t0'] + 0.05) * HZ)), f['f']] * 1000) for k_, (n, f) in enumerate(zip(notes_p, fing_p)) if f and f['f'] and k_ in lh_set and not n.get('standin')] or [0.0]), 2), collision_runs=len(col), pen_max_mm=jr(pen_max, 1), motion_map_checks=mmc,
                 collision_pairs={k_: [v_[0], jr(v_[1] * 1000, 1)] for k_, v_ in pairs.items()}, checks={k_: dict(pass_=v_["pass"], value=v_["value"], frames=v_.get("frames"), detail=v_.get("detail")) for k_, v_ in chk.items()}, cuts_by_reason=meta["cuts_by_reason"], gate_log=gate_log, freeze=frz, finger_speed_max=jr(rr_.max(), 2), switches=sw_rep, gestures=ge_rep, orn=orn_rep, vibrato=vm, hand_stats=meta["hand_stats"], frames_used=meta["frames_used"], seconds=round(time.time() - t0_))
    json.dump(stats, open(OUTW / f"{key}.stats.json", "w"), indent=1, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))
    print(key, json.dumps(bowm), f"{strokes_ok}/{len(U)} strokes ok;", f"{stops_ok}/{n_stops} stops ok; gestures {plucks_ok}/{n_plucks}; cut {meta['cuts_by_reason']}; static spans {frz_s} s; collisions {len(col)} (max {pen_max:.1f} mm) [{time.time() - t0_:.0f}s]", flush=True)
    return stats, {}


def static_spans(W, tips, qf, t, onsets, eps_mm, h_s=0.25, min_s=0.5, min_onsets=2):
    """spans (t0, t1, onsets) where a limb sits still for >= min_s while >= min_onsets notes start: still = the wrist, (fingertips, finger joints) all moved less than eps over +-h_s"""
    N = len(t); h = int(h_s * HZ); i = np.arange(N); a = np.maximum(i - h, 0); b = np.minimum(i + h, N - 1); mv = np.linalg.norm(W[b] - W[a], axis=1) * 1000 > eps_mm
    if tips is not None: mv = mv | (np.linalg.norm(tips[b] - tips[a], axis=2).max(1) * 1000 > eps_mm)
    if qf is not None: mv = mv | (np.abs(qf[b] - qf[a]).reshape(N, -1).max(1) > 3.0)
    on = [o for o in onsets]; lo, hi = (min(on), max(on)) if on else (0, 0); st = (~mv) & (t >= lo) & (t <= hi); out = []; idx = np.nonzero(st)[0]
    if not len(idx): return out
    for run in np.split(idx, np.nonzero(np.diff(idx) > 1)[0] + 1):
        ta, tb = t[run[0]], t[run[-1]]
        if tb - ta < min_s: continue
        n_on = sum(1 for o in on if ta < o < tb)
        if n_on >= min_onsets: out.append((round(float(ta), 2), round(float(tb), 2), n_on))
    return out


def build(spec, scale, left_handed, fit_key="fit2", verbose=True):
    """one planner for every clip: arco notes through round 5's bow plan, pizzicato / knocks / ornaments through the hand pieces. A pluck / knock the arm cannot reach, or one that comes before an arco <-> pizz switch can be made (the switch needs >= 0.5 s), is CUT (mode skip: nobody plays it, logged) and the clip is planned again
    (R-417; 'decide, never hesitate': the hands keep going with the next playable note). Returns the stats."""
    spec = dict(spec); spec["notes"] = sorted([dict(n) for n in spec["notes"]], key=lambda n: n["t0"])
    for attempt in range(3 if not os.environ.get("B6_NOREDO") else 1):
        st, redo = _build(spec, scale, left_handed, fit_key, verbose, attempt + (2 if os.environ.get("B6_NOREDO") else 0))
        if st is not None:
            return st
        keep = []
        for k, n in enumerate(spec["notes"]):
            if k in redo:
                n = dict(n, mode="skip", _from=n.get("mode"), _cut=redo[k])
            keep.append(n)
        spec["notes"] = keep
        if verbose: print("  re-plan:", redo, flush=True)


# ====================================================================== the showcase phrase
def showcase_spec():
    """one technique per bar, 100 bpm-ish, first position, D and A strings (the strings of the earlier showcase): 1 long notes with wide vibrato, 2 pizz (index), 3 loud thumb pizz, 4 Bartok, 5 knocks (fingertip), 6 trill, 7 mordent + grace, 8 portamento, 9 left-hand pizz, 10 arco -> pizz -> arco switch."""
    ns = []; bars = []; t = 0.8; beat = [0.0]
    def note(dt, dur, midi, vel, art="detache", mode="arco", **kw):
        nonlocal t
        ns.append(dict(t0=round(t, 3), t1=round(t + dur, 3), b0=float(round(beat[0])), midi=midi, vel=vel, artic=art, src="spec", slur=kw.pop("slur", None), slur_pos=None, mode=mode, **kw)); t += dt; beat[0] += 1
    def bar(label, rest=0.7):
        nonlocal t
        bars.append(dict(label=label, t0=ns[bar.i]["t0"], t1=ns[-1]["t1"])); bar.i = len(ns); t += rest
    bar.i = 0
    # 1 vibrato: three long notes, soft / mid / loud (the width follows velocity and length)
    note(1.9, 1.8, 54, 60, "legato", slur=1); note(1.9, 1.8, 59, 84, "legato", slur=1); note(2.3, 2.2, 52, 112, "espressivo"); bar("vibrato (soft, mid, loud espressivo)", rest=0.9)
    # 2 pizzicato, index, piano -> forte, then a run on two strings
    for m, v in ((50, 56), (52, 72), (54, 88), (55, 104)): note(0.62, 0.55, m, v, mode="pizz")
    for m, v in ((57, 70), (54, 70), (57, 84), (50, 84)): note(0.40, 0.35, m, v, mode="pizz")
    bar("pizzicato (index, p -> f; then two strings)", rest=0.9)
    # 3 loud thumb pizz
    for m, v in ((50, 118), (57, 124), (52, 112), (59, 127)): note(0.78, 0.65, m, v, mode="pizz_thumb")
    bar("loud thumb pizzicato", rest=0.9)
    # 4 Bartok snap
    for m, v in ((50, 118), (57, 124), (54, 120)): note(0.85, 0.5, m, v, mode="bartok")
    bar("Bartok (snap) pizzicato", rest=0.9)
    # 5 knocks: fingertips on the top plate (two places) and on the rim of the upper bout (the knuckle knock failed: the held bow hits the cello, work/round5_hands_v001.md)
    for sp, md, v in (("top_d", "knock_tip", 70), ("top_d", "knock_tip", 96), ("top_a", "knock_tip", 100), ("top_a", "knock_tip", 120), ("rib", "knock_tip", 110), ("rib", "knock_tip", 126)): note(0.55, 0.2, None, v, md, mode=md, spot=sp)
    bar("knocks (fingertip: top plate, rim)", rest=0.9)
    # 6 trill (two fingers alternating, the hand still), a tone and a semitone
    note(2.0, 1.9, 52, 80, "sustain", orn=dict(type="trill", to=2), fing=(2, 1)); note(2.0, 1.9, 53, 90, "sustain", orn=dict(type="trill", to=1), fing=(2, 2)); bar("trill (+2, +1)", rest=0.9)
    # 7 mordent and grace notes
    note(1.0, 0.9, 51, 80, "sustain", orn=dict(type="mordent", to=1), fing=(1, 1)); note(1.0, 0.9, 52, 86, "sustain", orn=dict(type="mordent", to=2), fing=(2, 1)); note(1.0, 0.9, 53, 90, "sustain", orn=dict(type="grace", to=2), fing=(2, 2)); note(1.0, 0.9, 52, 90, "sustain", orn=dict(type="grace", to=1), fing=(2, 1)); bar("mordent, grace notes", rest=0.9)
    # 8 portamento: slides up and down, same finger
    note(1.5, 1.5, 51, 78, "legato", slur=2, orn=dict(type="slide", dur=0.36), fing=(1, 1)); note(1.5, 1.5, 53, 82, "legato", slur=2, orn=dict(type="slide", dur=0.30), fing=(3, 1)); note(1.6, 1.5, 52, 78, "legato", slur=2, fing=(2, 1)); bar("portamento (up two semitones, down one; the finger slides, the hand goes with it)", rest=0.9)
    # 9 left-hand pizz
    for m, v in ((52, 90), (54, 100), (53, 110)): note(0.8, 0.55, m, v, mode="lhpizz")
    bar("left-hand pizzicato", rest=0.9)
    # 10 the switch: arco, pizz, arco
    note(0.9, 0.85, 50, 80, "detache"); note(1.7, 0.85, 52, 80, "detache"); note(1.0, 0.45, 54, 90, mode="pizz"); note(0.45, 0.40, 57, 100, mode="pizz"); note(1.5, 0.40, 55, 96, mode="pizz"); note(1.8, 0.85, 52, 80, "detache"); note(1.2, 1.15, 50, 80, "detache"); bar("arco -> pizz -> arco")
    return dict(name="show_hands", key="show_hands_{h}_{lab}_v011", title="Hands showcase v011: vibrato, pizzicato, thumb pizz, Bartok, knocks, trill, mordent, grace, portamento, left-hand pizz, arco-pizz-arco ({h}, {sc} cello)",
                piece="Synthetic phrase, one technique per bar: " + ", ".join(f"{i + 1} {b['label']}" for i, b in enumerate(bars)) + "; first position, D and A strings", notes=ns, lead=0.8, tail=1.0, bars=bars)
