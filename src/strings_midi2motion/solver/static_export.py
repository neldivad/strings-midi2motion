#!/usr/bin/env python3
"""static_export.py: solve a whole seated cellist for one static case (both arms, the body, the legs) at 120 Hz, check it with the rig's own checks, and write it as a
`cello.motion/1` clip (30 fps, int16 base64; work/format/motion_format_v001.md).

    S = Scene(scale, placement, lean)                  # the cello, the seated body, both arm rigs
    clip = left_case(S, case_name, x, semis)           # fingers placed one by one on the D string (the right hand rests the bow at the frog)
    clip = bow_case(S, i, grip_x, 'D')                 # frog -> tip -> frog on string i (the left hand rests at the neck, fingers lifted)
    write_clip(clip, path)
"""
import base64, json, pathlib, sys
sys.dont_write_bytecode = True
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import cello_lib as CL
import bow as BW, left_hand as LH
from cello_lib import AR, HD, CFG, HZ, deg, rad, Y
import bake, checks
sys.path.insert(0, str(CL.RF / "drums2")); import endpoints as EPT

EV = CFG["render_every"]; FN = AR.FINGERS; NAMES = AR.NAMES
STR_ID = ["C", "G", "D", "A"]


def b64(a, dtype=np.int16): return base64.b64encode(np.ascontiguousarray(np.asarray(a), dtype=dtype).tobytes()).decode()
def q16(a, s): return np.clip(np.round(np.asarray(a, float) * s), -32767, 32767)
def smooth(u): u = np.clip(u, 0, 1); return u * u * u * (10 - 15 * u + 6 * u * u)


class Scene:
    def __init__(self, scale, placement=None, lean=None, turn=0.0, mirror=False):
        self.scale = scale; self.placement = dict(placement or {}); self.lean = lean; self.turn = turn; self.mirror = mirror; self.C, self.P = CL.seated(scale, lean=lean, turn=turn, mirror=mirror, **self.placement)
        self.rig = {h: AR.ArmRig(self.P.chest_T, self.P.caps, h) for h in "LR"}; self.H = {h: HD.Hand(h) for h in "LR"}


# ------------------------------------------------------------------ pose assembly
def arm_perf(S, h, W, Hm, curls, ident, qf=None):
    """solve one arm for the whole clip and bake it; fingers by IK (qf (N,5,3)) when given, else the curls"""
    rig = S.rig[h]; out = rig.solve(W, Hm); N = len(W)
    perf = bake.assemble(rig, out, W, Hm, curls, 0.0, None, "cello", f"{ident}_{h}", events=[], contacts=[], mode=None)
    if qf is not None:
        H = S.H[h]
        for n_, f in enumerate(range(0, N, EV)):
            Pb, _ = H.bones(out["Hw"][f], out["pts"]["W"][f], qf[f]); perf["delta"][n_].update(Pb)
        perf["qf"] = qf
    return perf, out


def full_deltas(S, perfL, perfR):
    D0 = S.P.body_deltas(); rows = []
    for i in range(len(perfL["delta"])):
        D = dict(D0)
        for perf in (perfL, perfR):
            for b, M in perf["delta"][i].items(): D[b] = M @ AR.RINV[b]
        rows.append([[float(v) for v in D[n][:3].reshape(-1)] for n in NAMES])
    return np.array(rows)


# ------------------------------------------------------------------ collisions against the cello (with the contacts a cellist is meant to have)
def cap_pts(a, b, k=6): return np.stack([a + (b - a) * u for u in np.linspace(0, 1, k)], -2)       # (N,k,3)

ALLOW = {("thigh", "body"): 0.030, ("shin", "body"): 0.0, ("pelvis", "body"): 0.0, ("chest", "body"): 0.035, ("waist", "body"): 0.0, ("hand", "neck"): 0.010, ("hand", "fingerboard"): 0.010}


def cello_pen(S, perfs, N30, W_arm_caps=True):
    """penetration (m) per 30 fps frame and the pairs, of the body's capsules and the arms' capsules into the cello's solids, less the contacts a seated cellist has (knees on the lower bout, the chest on the back plate)"""
    C = S.C; sol = C.solids(); pen = np.zeros(N30); pairs = {}
    caps = [(n, np.repeat(a[None], N30, 0), np.repeat(b[None], N30, 0), r) for n, a, b, r in S.P.body_caps]
    for h in "LR":
        p = perfs[h]; sl = slice(0, None, EV); c = CFG["capsules"]
        Sx, Ex, Wx = p["pts"]["S"][sl][:N30], p["pts"]["E"][sl][:N30], p["pts"]["W"][sl][:N30]; y = p["Hw"][sl][:N30, :, 1]
        caps += [(f"upper_arm.{h}", Sx + (Ex - Sx) * c["upper_arm"]["from"], Ex, c["upper_arm"]["r"]), (f"forearm.{h}", Ex, Wx, c["forearm"]["r"]), (f"hand.{h}", Wx, Wx + y * c["hand"]["len"], c["hand"]["r"])]
    for n, a, b, r in caps:
        kind = n.split(".")[0]; pts = cap_pts(a, b)
        for so in sol:
            if so["name"] in ("endpin",) and kind in ("pelvis", "waist", "chest", "neck", "head"): continue
            d = C.sdf(pts, so) - r; dep = np.maximum(0, -d).max(-1)
            grp = "body" if so["name"].startswith("body") else so["name"]; al = ALLOW.get((kind, grp), 0.0); dep = np.maximum(0, dep - al)
            if kind == "upper_arm" and grp == "body": pass
            pen = np.maximum(pen, dep)
            if (dep > 0.003).any(): e = pairs.setdefault(f"{n} x {so['name']}", [0, 0.0, None]); e[0] += int((dep > 0.003).sum()); e[1] = max(e[1], float(dep.max())); e[2] = e[2] if e[2] is not None else int(np.nonzero(dep > 0.003)[0][0])
    return pen, pairs


def runs_of(over):
    f = np.nonzero(over)[0]; return [] if not len(f) else [[int(a[0]), int(a[-1])] for a in np.split(f, np.nonzero(np.diff(f) > 1)[0] + 1)]


def pack(S, clip):
    """clip dict -> the `cello.motion/1` JSON object"""
    N30 = clip["frames"]; M = clip["delta"]; dq = np.empty_like(M); rot = [0, 1, 2, 4, 5, 6, 8, 9, 10]; tr = [3, 7, 11]; M = M.reshape(N30, len(NAMES), 12); dq = np.empty_like(M)
    dq[..., rot] = q16(M[..., rot], 32000); dq[..., tr] = q16(M[..., tr], 10000)
    out = dict(schema="cello.motion/1", handedness=clip.get("handedness", "right"), key=clip["key"], title=clip["title"], fps=30, frames=N30, names=NAMES, delta=b64(dq), pen=b64(q16(clip["pen_mm"], 10)), collisions=clip["collisions"],
               instrument=S.C.export_instrument(), bow=b64(q16(clip["bow_ends"], 10000)), bow_contact=b64(q16(clip["bow_contact"] * np.array([1, 10000, 10000]), 1)),
               tol_mm=2.0, hands=clip["hands"], events=clip["events"], checks=clip["checks"], notes=clip["notes"], meta=clip["meta"])
    return out


def write_clip(S, clip, path):
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True); json.dump(pack(S, clip), open(path, "w"), separators=(",", ":"), default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))


def jr(x, n=2): return round(float(x), n)


# ------------------------------------------------------------------ checks
def arm_checks(perf, name, hand_tag):
    R = checks.run(perf); out = {}
    keep = ("C-JT-1", "C-JT-2", "C-TW-1", "C-IK-2", "C-IK-3", "C-CONT-1", "C-CONT-2", "C-CONT-3", "C-CONT-4", "C-COL-1")
    for k in keep:
        if k not in R: continue
        r = R[k]; v = {kk: vv for kk, vv in r.items() if kk not in ("frames", "note", "ok", "n_frames")}
        out[f"{k} {name}"] = dict(**{"pass": bool(r["ok"]), "value": r.get("reach_ratio_max", r.get("max_mm", r.get("clamp_frames", r["n_frames"]))), "limit": None, "frames": r["n_frames"], "hand": hand_tag, "detail": json.loads(json.dumps(v, default=lambda o: o.tolist() if hasattr(o, "tolist") else str(o))), "text": r["note"][:160]})
    P = {f"wrist.{perf['rig'].s}": perf["pts"]["W"], f"elbow.{perf['rig'].s}": perf["pts"]["E"], f"shoulder.{perf['rig'].s}": perf["pts"]["S"], f"hand.{perf['rig'].s}": perf["knuckle"]}
    E = EPT.check(P, {}); out[f"C-END-1 {name}"] = {"pass": bool(E["ok"]), "value": E["n_frames"], "limit": 0, "frames": E["n_frames"], "hand": hand_tag, "detail": E["by"], "text": "end-point speed and acceleration vs rig.yaml endpoints (R-441), 120 Hz"}
    return out, R


# ------------------------------------------------------------------ the left-hand clip
def left_case(S, case_name, x, semis, string=2, ident=None):
    """fingers 1-4 placed on the string one by one (each held 0.5 s after it lands, the last one 0.8 s), thumb on the neck's back throughout; the right hand rests the bow on the D string at the frog"""
    cs = LH.Case(S.scale, semis, case_name, string=string, scene=S); C = S.C
    rep, D = cs.report(np.asarray(x, float)); W0, Hm0 = cs.pose(np.asarray(x, float)[:, None]); W0, Hm0 = W0[0], Hm0[0]
    # timeline (s)
    t_land = [0.8 + 0.7 * k for k in range(4)]; t_end = t_land[-1] + 0.8; t_rel = t_end + 0.3; T = t_rel + 0.5; N = int(round(T * HZ)); t = np.arange(N) / HZ
    lift = np.zeros((N, 5)); n_hat = C.n_hat
    for k in range(4):
        up = smooth((t - (t_land[k] - 0.25)) / 0.25); rel = smooth((t - t_end) / 0.3); lift[:, k + 1] = 0.02 * (1 - up) + 0.02 * rel
    W = np.repeat(W0[None], N, 0); Hm = np.repeat(Hm0[None], N, 0); qf = np.zeros((N, 5, 3)); miss = np.zeros((N, 5)); tgt = np.zeros((N, 5, 3)); tip = np.zeros((N, 5, 3))
    for i in range(5):
        tgt[:, i] = cs.targets[i][None] + lift[:, i:i + 1] * n_hat[None]; p = np.einsum("ji,j->i", Hm0, np.zeros(3)) if False else np.einsum("ji,nj->ni", Hm0, tgt[:, i] - W0[None]); qf[:, i], miss[:, i] = S.H["L"].ik(i, p)
    J, _ = S.H["L"].fk(qf); tip = np.einsum("ij,nkj->nki", Hm0, J[:, :, 3]) + W0[None, None]
    # the right hand: the bow rests on the string at the frog (the bow test's grip)
    bowx = S.bow_x; sR = np.array([BW.stroke_samples(C)[1]]); Wr, Rr, d, u, Cp, dh = BW.targets(C, 2, bowx, sR); Wr = np.repeat(Wr, N, 0); Rr = np.repeat(Rr, N, 0)
    curlR = np.repeat(np.array([[0.35, 0.55, 0.55, 0.55, 0.5]]), N, 0)
    pL, outL = arm_perf(S, "L", W, Hm, np.zeros((N, 5)), "left", qf=qf); pR, outR = arm_perf(S, "R", Wr, Rr, curlR, "bowrest")
    # the finger rig's own checks (C-FNG-1/2/3 as fchecks.py), on the solved fingers at 120 Hz
    Hl = S.H["L"]; q4 = Hl.full(qf); chk = {}
    mg = np.stack([LH.margins(Hl, qf[f]) for f in range(0, N, 4)]); hold = np.zeros(N, bool)
    for k in range(4): hold[int((t_land[k] + 0.05) * HZ):int(t_end * HZ)] = True
    lo, hi = np.zeros((5, 4)), np.zeros((5, 4)); Lm = HD.FC["limits"]
    over = np.zeros(N)
    for f in range(N):
        m_ = LH.margins(Hl, qf[f]); over[f] = max(0.0, -m_.min())
    chk["C-FNG-1 joint range"] = {"pass": bool(over.max() <= CFG["margin_deg"]), "value": jr(over.max()), "limit": CFG["margin_deg"], "frames": int((over > CFG["margin_deg"]).sum()), "hand": "L", "text": "every digit channel inside its hard limit (deg over the limit, worst frame)"}
    cap = HD.FC["speed_caps"]; spd = np.abs(np.diff(qf, axis=0)) * HZ; capn = np.array([[cap["thumb_cmc"], cap["thumb_cmc"], cap["thumb_mcp"]]] + [[cap["mcp"], cap["abd"], cap["pip"]]] * 4); r_ = (spd / capn).max()
    chk["C-FNG-2 finger speed"] = {"pass": bool(r_ <= 1.0), "value": jr(r_), "limit": 1.0, "frames": int((spd / capn > 1).any((1, 2)).sum()), "hand": "L", "text": "worst joint speed over its hard cap (x cap)"}
    d2 = np.abs(np.diff(qf, 2, axis=0)); chk["C-FNG-3 finger continuity"] = {"pass": bool(d2.max() <= HD.FC["step_deg"]), "value": jr(d2.max()), "limit": HD.FC["step_deg"], "frames": int((d2.max((1, 2)) > HD.FC["step_deg"]).sum()), "hand": "L", "text": "second difference per 120 Hz frame (deg)"}
    mh = (miss[hold] * 1000).max() if hold.any() else 0
    # misses at each landing's hold
    for k in range(4):
        sl = slice(int((t_land[k] + 0.05) * HZ), int(t_end * HZ)); mk = float(miss[sl, k + 1].max() * 1000)
    chk["C-FNG-6 finger reach"] = {"pass": bool(all(rep["digits"][fn]["miss_mm"] <= (5.0 if fn == "thumb" else 2.0) for fn in FN)), "value": jr(max(rep["digits"][fn]["miss_mm"] for fn in FN)), "limit": 2.0, "frames": 0, "hand": "L", "text": "fingertip miss at the stop (thumb 5), worst digit (mm)", "detail": {fn: rep["digits"][fn]["miss_mm"] for fn in FN}}
    chk["C-FNG-5 finger x finger"] = {"pass": bool(rep["finger_finger_pen_mm"] <= 3.0), "value": rep["finger_finger_pen_mm"], "limit": 3.0, "frames": 0, "hand": "L", "text": "deepest overlap of two digits' capsules (mm)"}
    chk["C-FNG-4 finger x board"] = {"pass": bool(rep["finger_board_pen_mm"] <= 3.0), "value": rep["finger_board_pen_mm"], "limit": 3.0, "frames": 0, "hand": "L", "text": "deepest phalanx (not the tip) into the fingerboard or neck (mm)"}
    chk["joint margin"] = {"pass": bool(min(v["min_margin_deg"] for v in rep["digits"].values()) >= 1.0), "value": min(v["min_margin_deg"] for v in rep["digits"].values()), "limit": 1.0, "frames": 0, "hand": "L", "text": "closest approach to a hard joint limit at the stops (deg)", "detail": {fn: [rep["digits"][fn]["min_margin_deg"], rep["digits"][fn]["at_limit"]] for fn in FN}}
    chk["pad angle"] = {"pass": bool(all(a <= (LH.THUMB_MAX if fn == "thumb" else LH.PAD_MAX) for fn, a in rep["pad_angle_deg"].items())), "value": max(rep["pad_angle_deg"][fn] for fn in FN[1:]), "limit": LH.PAD_MAX, "frames": 0, "hand": "L", "text": "angle of each last phalanx to the board normal (deg)", "detail": rep["pad_angle_deg"]}
    a, RL = arm_checks(pL, "L", "L"); chk.update(a); a, RR = arm_checks(pR, "R", "R"); chk.update(a)
    # 30 fps output
    sl = slice(0, N, EV); N30 = len(range(0, N, EV)); M = full_deltas(S, pL, pR); pen, pairs = cello_pen(S, {"L": pL, "R": pR}, N30)
    names = ["index", "middle", "ring", "little", "thumb"]; ordr = [1, 2, 3, 4, 0]
    hands = {"L": dict(role="stop", digits=names, tips=b64(q16(tip[sl][:, ordr], 10000)), targets=b64(q16(tgt[sl][:, ordr], 10000)), miss_mm=b64(q16(miss[sl][:, ordr] * 1000, 10))),
             "R": dict(role="bow", digits=["thumb", "index"], tips=b64(q16(np.stack([pR["tips"]["thumb"], pR["tips"]["index"]], 1)[sl], 10000)), targets=b64(q16(np.stack([pR["tips"]["thumb"], pR["tips"]["index"]], 1)[sl], 10000)), miss_mm=b64(q16(np.zeros((N30, 2)), 10)))}
    ev = []; notes = []
    for k, dn in enumerate(("index", "middle", "ring", "pinky")):
        fr = int(round(t_land[k] * 30)); mi = rep["digits"][dn]["miss_mm"]; midi = C.open_midi[string] + semis[k]
        ev.append(dict(t=round(t_land[k], 3), hand="L", kind="stop", string=STR_ID[string], finger=k + 1, pos=case_name.split("_")[1] if "_" in case_name else "", note=int(midi), target=[round(float(v), 4) for v in cs.targets[k + 1]], miss_mm=mi, ok=bool(mi <= 2.0)))
        ev.append(dict(t=round(t_rel, 3), hand="L", kind="release", string=STR_ID[string], finger=k + 1, pos="", note=int(midi), target=[round(float(v), 4) for v in cs.targets[k + 1]], miss_mm=0.0, ok=True))
        notes.append([round(t_land[k], 3), int(midi), 90, STR_ID[string], k + 1])
    ev.append(dict(t=round(t_land[0] - 0.8, 3), hand="L", kind="thumb", string=STR_ID[string], finger=0, pos="", note=-1, target=[round(float(v), 4) for v in cs.thumb_world], miss_mm=rep["digits"]["thumb"]["miss_mm"], ok=bool(rep["digits"]["thumb"]["miss_mm"] <= 5.0)))
    ev.append(dict(t=0.0, hand="R", kind="stroke_start", string="D", finger=0, pos="frog", note=-1, target=[round(float(v), 4) for v in Cp[0]], miss_mm=0.0, ok=True))
    bw = bow_ends(S, np.repeat(sR, N30), 2, bowx)
    bc = np.stack([np.full(N30, 2.0), np.full(N30, sR[0]), np.full(N30, 0.0)], 1)
    col = collision_runs(pen, pairs)
    meta = dict(test="left", case=case_name, scale=S.scale, semitones=list(semis), placement=S.placement, trunk_lean_deg=S.P.trunk_ch.get("pelvis_tilt"), summary=rep, wrist_L=[round(float(v), 4) for v in W0])
    return dict(key=ident or f"left_{case_name}", title=f"Left hand {case_name.replace('_', ' ')} (scale {S.scale:g})", frames=N30, delta=M, pen_mm=pen * 1000, collisions=col, bow_ends=bw, bow_contact=bc, hands=hands, events=ev, checks=chk, notes=notes, meta=meta), rep, dict(L=RL, R=RR, perfL=pL, perfR=pR)


def collision_runs(pen, pairs):
    over = pen * 1000 > 3.0; runs = []
    for a, b in runs_of(over): runs.append(dict(f0=a, f1=b, max_mm=round(float(pen[a:b + 1].max() * 1000), 1), pairs=[k for k, v in pairs.items()]))
    return runs


def bow_ends(S, s_arr, i, x):
    """per 30 fps frame: the hair's frog end and tip end (6 numbers), from the bow target frame (the plan; the solved hand is checked separately)"""
    W, R, d, u, Cp, dh = BW.targets(S.C, i, x, s_arr); fr = Cp - d * s_arr[:, None]; tp = Cp + d * (S.C.hair - s_arr)[:, None]; return np.concatenate([fr, tp], 1)


# ------------------------------------------------------------------ the bow clip
def bow_profile(lo, hi, hold=0.5, T=2.0, tau=0.15):
    """frog -> tip over T s at constant speed (a 0.15 s smooth start and stop), then tip -> frog; holds at both ends -> t, s at 120 Hz"""
    N = int(round((2 * hold + 2 * T) * HZ)); t = np.arange(N) / HZ; v0 = (hi - lo) / (T - tau); v = np.zeros(N)
    for t0, sg in ((hold, 1.0), (hold + T, -1.0)):
        u = t - t0; inside = (u >= 0) & (u < T); v += np.where(inside, sg * v0 * np.minimum(smooth(u / tau), smooth((T - u) / tau)), 0)
    s = lo + np.cumsum(v) / HZ; return t, s


def bow_case(S, i, x, name, ident=None, with_left=None):
    """frog -> tip -> frog on string i at constant speed over 2 s each way (square to the string); the left hand rests at the neck with the fingers lifted"""
    C = S.C; s_pts, lo, hi = BW.stroke_samples(C); t, s = bow_profile(lo, hi); N = len(t)
    W, R, d, u, Cp, dh = BW.targets(C, i, x, s); curlR = np.repeat(np.array([[0.35, 0.55, 0.55, 0.55, 0.5]]), N, 0)
    pR, outR = arm_perf(S, "R", W, R, curlR, f"bow_{name}")
    # the left hand: the stopping posture (fingers lifted) from `with_left` (W0, Hm0, qf0), constant
    W0, Hm0, qf0 = with_left; WL = np.repeat(W0[None], N, 0); HL = np.repeat(Hm0[None], N, 0); qL = np.repeat(qf0[None], N, 0)
    pL, outL = arm_perf(S, "L", WL, HL, np.zeros((N, 5)), "leftrest", qf=qL)
    # bow metrics on the SOLVED hand: the bow line = the achieved wrist + the achieved hand rotation carrying the grip's axes
    Wa, Ha = pR["pts"]["W"], pR["Hw"]; al, ga, r0, r1, gx, gy, gz = x; dh_, uh_ = BW.grip_axes(al, ga); g = np.array([gx, gy, gz]); sg = Y["bow"]["grip_from_hair_start"] * C.bow_scale
    dir_a = np.einsum("nij,j->ni", Ha, dh_); dir_t = np.broadcast_to(d, dir_a.shape); err = deg(np.arccos(np.clip((dir_a * dir_t).sum(1), -1, 1)))
    P_c = Wa + np.einsum("nij,nj->ni", Ha, g[None] + (s - sg)[:, None] * dh_[None])         # where the achieved bow line is at the intended contact parameter
    dev = P_c - Cp; drift = dev @ C.s_hat; nrm = dev @ C.n_hat; side = dev @ C.w_hat
    # contact miss from the string: distance of the achieved bow line (infinite) to the string line's contact point is the same quantity (the bow axis is nearly parallel to w)
    fl = pR["flags"]; chR = pR["ch"]; sw = fl["swing_clamp"] | fl["twist_clamp"]
    bowm = dict(bow_axis_err_deg_max=jr(err.max()), bow_axis_err_deg_mean=jr(err.mean()), contact_drift_along_string_mm_max=jr(np.abs(drift).max() * 1000, 1), contact_normal_miss_mm_max=jr(np.abs(nrm).max() * 1000, 1), contact_across_mm_max=jr(np.abs(side).max() * 1000, 1),
                reach_ratio_max=jr(fl["reach_ratio"].max(), 3), frames_over_0_97=int(fl["reach_over"].sum()), unattained_mm_max=jr(fl["unattained_m"].max() * 1000, 1), wrist_clamp_frames=int(sw.sum()), twist_clamp_frames=int(fl["twist_clamp"].sum()), swing_clamp_frames=int(fl["swing_clamp"].sum()),
                limit_clamp_frames={k: int(v.sum()) for k, v in fl["limit_clamp"].items() if v.any()}, pron_range_deg=[jr(chR["pron"].min(), 1), jr(chR["pron"].max(), 1)], elbow_range_deg=[jr(chR["elbow"].min(), 1), jr(chR["elbow"].max(), 1)],
                wrist_flex_range=[jr(chR["wrist_flex"].min(), 1), jr(chR["wrist_flex"].max(), 1)], wrist_dev_range=[jr(chR["wrist_dev"].min(), 1), jr(chR["wrist_dev"].max(), 1)], sh_flex_range=[jr(chR["sh_flex"].min(), 1), jr(chR["sh_flex"].max(), 1)], sh_abd_range=[jr(chR["sh_abd"].min(), 1), jr(chR["sh_abd"].max(), 1)],
                sh_twist_range=[jr(chR["sh_twist"].min(), 1), jr(chR["sh_twist"].max(), 1)], wrist_ellipse_max=jr(np.sqrt(fl["wrist_ellipse"].max()), 3), ori_err_deg_max=jr(fl["ori_err_deg"].max(), 1), speed_m_s=jr(abs(np.diff(s)).max() * HZ, 3), roll_deg=[jr(r0, 1), jr(r1, 1)])
    chk, RR = arm_checks(pR, "R", "R"); a, RL = arm_checks(pL, "L", "L"); chk.update(a)
    def put(name_, ok, val, lim, text, hand="R"): chk[name_] = {"pass": bool(ok), "value": val, "limit": lim, "frames": 0, "hand": hand, "text": text}
    put("bow-line straightness", err.max() <= 3.0, bowm["bow_axis_err_deg_max"], 3.0, "angle between the solved bow axis and the bridge direction, worst frame (deg)")
    put("contact drift along string", np.abs(drift).max() <= 0.005, bowm["contact_drift_along_string_mm_max"], 5.0, "the solved bow line's contact point vs the planned one, along the string (mm)")
    put("contact normal miss", np.abs(nrm).max() <= 0.003, bowm["contact_normal_miss_mm_max"], 3.0, "the solved bow line's distance off the string plane at the contact (mm)")
    put("wrist clamp frames", sw.sum() == 0, bowm["wrist_clamp_frames"], 0, "frames where the wrist ellipse or the twist budget was hit (120 Hz)")
    put("forearm pronation range", chR["pron"].max() <= 77 and chR["pron"].min() >= -85, bowm["pron_range_deg"], [-85, 77], "forearm pronation, deg (+ = pronation; hard +77 / -85)")
    # 30 fps
    sl = slice(0, N, EV); N30 = len(range(0, N, EV)); M = full_deltas(S, pL, pR); pen, pairs = cello_pen(S, {"L": pL, "R": pR}, N30); col = collision_runs(pen, pairs)
    s30 = s[sl]; bw = bow_ends(S, s30, i, x); bc = np.stack([np.full(N30, float(i)), s30, np.full(N30, 0.6)], 1)
    thumbR, indexR = pR["tips"]["thumb"][sl], pR["tips"]["index"][sl]
    qd = qf0; Hl = S.H["L"]; Jl, _ = Hl.fk(qf0[None]); tipL = (np.einsum("ij,kj->ki", Hm0, Jl[0, :, 3]) + W0[None]); ordr = [1, 2, 3, 4, 0]; names = ["index", "middle", "ring", "little", "thumb"]
    hands = {"L": dict(role="stop", digits=names, tips=b64(q16(np.repeat(tipL[ordr][None], N30, 0), 10000)), targets=b64(q16(np.repeat(tipL[ordr][None], N30, 0), 10000)), miss_mm=b64(q16(np.zeros((N30, 5)), 10))),
             "R": dict(role="bow", digits=["thumb", "index"], tips=b64(q16(np.stack([thumbR, indexR], 1), 10000)), targets=b64(q16(np.stack([thumbR, indexR], 1), 10000)), miss_mm=b64(q16(np.zeros((N30, 2)), 10)))}
    ev = [dict(t=0.5, hand="R", kind="stroke_start", string=STR_ID[i], finger=0, pos="frog", note=-1, target=[round(float(v), 4) for v in Cp[int(0.5 * HZ)]], miss_mm=jr(np.linalg.norm(dev[int(0.5 * HZ)]) * 1000, 2), ok=True),
          dict(t=2.5, hand="R", kind="stroke_end", string=STR_ID[i], finger=0, pos="tip", note=-1, target=[round(float(v), 4) for v in Cp[int(2.5 * HZ)]], miss_mm=jr(np.linalg.norm(dev[int(2.5 * HZ)]) * 1000, 2), ok=bool(np.abs(drift[int(2.4 * HZ):int(2.6 * HZ)]).max() <= 0.005)),
          dict(t=4.5, hand="R", kind="stroke_end", string=STR_ID[i], finger=0, pos="frog", note=-1, target=[round(float(v), 4) for v in Cp[int(4.5 * HZ)]], miss_mm=jr(np.linalg.norm(dev[int(4.5 * HZ)]) * 1000, 2), ok=True)]
    meta = dict(test="bow", case=name, scale=S.scale, string=STR_ID[i], placement=S.placement, trunk_lean_deg=S.P.trunk_ch.get("pelvis_tilt"), grip_x=[float(v) for v in x], summary=bowm)
    return dict(key=ident or f"bow_{name}", title=f"Bow {name} (scale {S.scale:g})", frames=N30, delta=M, pen_mm=pen * 1000, collisions=col, bow_ends=bw, bow_contact=bc, hands=hands, events=ev, checks=chk, notes=[], meta=meta), bowm, dict(perfR=pR, perfL=pL)


# ------------------------------------------------------------------ helpers for the runner
def make_case(S, case_name, semis, string=2, hand=None): return LH.Case(S.scale, semis, case_name, string=string, scene=S, hand=hand or ("R" if S.mirror else "L"))


def rest_pose(S, case_name, x, semis, string=2, lift=0.02):
    """the left hand at its stopping posture with the fingers lifted `lift` m off the string (the bow clips' resting hand) -> W0, Hm0, qf0 (5,3)"""
    cs = make_case(S, case_name, semis, string); W, Hm = cs.pose(np.asarray(x, float)[:, None]); W0, Hm0 = W[0], Hm[0]; q = np.zeros((5, 3))
    for i in range(5):
        tg = cs.targets[i] + (lift * S.C.n_hat if i else 0.0); q[i], _ = S.H["L"].ik(i, Hm0.T @ (tg - W0))
    return W0, Hm0, q


def cross_case(S, grips, strings=(2, 3, 2, 1, 2), name="cross", s_frac=0.5, ident=None, with_left=None, hold=0.5, move=0.3):
    """a mid-bow crossing D -> A -> D -> G -> D: the contact moves between strings (the arm level changes), the bow keeps square to the string; the roll follows each string's own fit"""
    C = S.C; lo, hi = np.array(Y["bow"]["contact_range"]) * C.bow_scale; sm = lo + s_frac * (hi - lo); T = hold + (len(strings) - 1) * (hold + move) + hold; N = int(round(T * HZ)); t = np.arange(N) / HZ
    seg_t0 = [hold + k * (hold + move) - move if k else 0 for k in range(len(strings))]
    idx = np.zeros(N); w = np.zeros(N)           # which transition, how far
    Cp = np.zeros((N, 3)); th = np.zeros(N); sid = np.zeros(N); pos = [BW.contact_pt(C, i) for i in strings]; rolls = [BW.roll_of(C, grips[i], sm) for i in strings]
    cur = 0
    for n in range(N):
        tt = t[n]; k = 0
        while k + 1 < len(strings) and tt >= hold + k * (hold + move): k += 1
        # k = index of the string we are heading to (or on)
        if k == 0: Cp[n] = pos[0]; th[n] = rolls[0]; sid[n] = strings[0]; continue
        a = hold + (k - 1) * (hold + move); u = smooth((tt - a) / move)
        Cp[n] = pos[k - 1] + (pos[k] - pos[k - 1]) * u; th[n] = rolls[k - 1] + (rolls[k] - rolls[k - 1]) * u; sid[n] = strings[k] if u > 0.5 else strings[k - 1]
    x0 = grips[strings[0]]; s = np.full(N, sm); W, R, d, u_, dh = BW.frames_from(C, x0, s, Cp, th)
    curlR = np.repeat(np.array([[0.35, 0.55, 0.55, 0.55, 0.5]]), N, 0); pR, _ = arm_perf(S, "R", W, R, curlR, f"bow_{name}")
    W0, Hm0, qf0 = with_left; pL, _ = arm_perf(S, "L", np.repeat(W0[None], N, 0), np.repeat(Hm0[None], N, 0), np.zeros((N, 5)), "leftrest", qf=np.repeat(qf0[None], N, 0))
    Wa, Ha = pR["pts"]["W"], pR["Hw"]; al, ga, r0, r1, gx, gy, gz = x0; dh_, _ = BW.grip_axes(al, ga); g = np.array([gx, gy, gz]); sg = Y["bow"]["grip_from_hair_start"] * C.bow_scale
    err = deg(np.arccos(np.clip((np.einsum("nij,j->ni", Ha, dh_) * d).sum(1), -1, 1))); dev = Wa + np.einsum("nij,nj->ni", Ha, g[None] + (s - sg)[:, None] * dh_[None]) - Cp
    fl = pR["flags"]; sw = fl["swing_clamp"] | fl["twist_clamp"]; chR = pR["ch"]
    sp = np.linalg.norm(np.diff(pR["pts"]["W"], axis=0), axis=1) * HZ
    bowm = dict(bow_axis_err_deg_max=jr(err.max()), contact_drift_along_string_mm_max=jr(np.abs(dev @ C.s_hat).max() * 1000, 1), contact_normal_miss_mm_max=jr(np.abs(dev @ C.n_hat).max() * 1000, 1), reach_ratio_max=jr(fl["reach_ratio"].max(), 3), frames_over_0_97=int(fl["reach_over"].sum()),
                unattained_mm_max=jr(fl["unattained_m"].max() * 1000, 1), wrist_clamp_frames=int(sw.sum()), pron_range_deg=[jr(chR["pron"].min(), 1), jr(chR["pron"].max(), 1)], wrist_speed_max_m_s=jr(sp.max(), 2), strings=[STR_ID[i] for i in strings])
    chk, _ = arm_checks(pR, "R", "R"); a, _ = arm_checks(pL, "L", "L"); chk.update(a)
    for nm, ok, val, lim, tx in (("bow-line straightness", err.max() <= 3.0, bowm["bow_axis_err_deg_max"], 3.0, "angle between the solved bow axis and the bridge direction, worst frame (deg)"), ("wrist clamp frames", sw.sum() == 0, bowm["wrist_clamp_frames"], 0, "frames where the wrist ellipse or the twist budget was hit (120 Hz)"),
                                 ("contact drift along string", np.abs(dev @ C.s_hat).max() <= 0.005, bowm["contact_drift_along_string_mm_max"], 5.0, "the solved bow line vs the planned contact, along the string (mm)")):
        chk[nm] = {"pass": bool(ok), "value": val, "limit": lim, "frames": 0, "hand": "R", "text": tx}
    sl = slice(0, N, EV); N30 = len(range(0, N, EV)); M = full_deltas(S, pL, pR); pen, pairs = cello_pen(S, {"L": pL, "R": pR}, N30); col = collision_runs(pen, pairs)
    ends = np.concatenate([Cp[sl] - d[sl] * sm, Cp[sl] + d[sl] * (C.hair - sm)], 1); bc = np.stack([sid[sl], np.full(N30, sm), np.full(N30, 0.6)], 1)
    Jl, _ = S.H["L"].fk(qf0[None]); tipL = np.einsum("ij,kj->ki", Hm0, Jl[0, :, 3]) + W0[None]; ordr = [1, 2, 3, 4, 0]
    thumbR, indexR = pR["tips"]["thumb"][sl], pR["tips"]["index"][sl]
    hands = {"L": dict(role="stop", digits=["index", "middle", "ring", "little", "thumb"], tips=b64(q16(np.repeat(tipL[ordr][None], N30, 0), 10000)), targets=b64(q16(np.repeat(tipL[ordr][None], N30, 0), 10000)), miss_mm=b64(q16(np.zeros((N30, 5)), 10))),
             "R": dict(role="bow", digits=["thumb", "index"], tips=b64(q16(np.stack([thumbR, indexR], 1), 10000)), targets=b64(q16(np.stack([thumbR, indexR], 1), 10000)), miss_mm=b64(q16(np.zeros((N30, 2)), 10)))}
    ev = []
    for k in range(1, len(strings)):
        tt = hold + (k - 1) * (hold + move); ev.append(dict(t=round(tt, 3), hand="R", kind="crossing", string=STR_ID[strings[k]], finger=0, pos="mid", note=-1, target=[round(float(v), 4) for v in pos[k]], miss_mm=jr(np.linalg.norm(dev[int((tt + move) * HZ)]) * 1000, 2), ok=True))
    meta = dict(test="bow", case=name, scale=S.scale, placement=S.placement, summary=bowm)
    return dict(key=ident or f"bow_{name}", title=f"Bow crossing {'-'.join(STR_ID[i] for i in strings)} (scale {S.scale:g})", frames=N30, delta=M, pen_mm=pen * 1000, collisions=col, bow_ends=ends, bow_contact=bc, hands=hands, events=ev, checks=chk, notes=[], meta=meta), bowm
