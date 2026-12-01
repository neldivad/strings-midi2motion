#!/usr/bin/env python3
"""bow_plan.py (round 5, R-644 / R-618): the bow stops being a straight saw. A planner for the bow side with channels beyond round 4's lift / psi / dlt:
  cx   (m, along the string, + toward the bridge): the contact-point lane (sul tasto / sul ponticello / flautando), the drift toward the bridge on loud notes and toward the fingerboard on soft ones,
       the bow's natural arc, and the lateral curve of the whip (the swerve comes in from the fingerboard side and leaves toward the bridge)
  yaw  (deg, about the cello's normal): the bow follows the arm's arc; kept inside the squareness tolerance while on the string
  tilt (deg, added to the bow's roll about its own axis): soft playing (fewer hairs, the stick toward the scroll), loud (flat hair), col legno (the bow turned so the stick meets the string)
  stick (0..1): how far the bow is turned onto its stick (the contact moves from the hair to the stick)
and the families: swerve accent, sforzando, fortepiano, spiccato (bigger), sautille (daylight), ricochet / jete, col legno battuto / tratto, sul tasto / sul ponticello / flautando, tremolo, measured tremolo.
Rows: work/format/motion_map_v003.md. play2.py / play3.py are imported, not edited.
"""
import os, sys, pathlib
sys.dont_write_bytecode = True
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import play3 as P3
from play3 import smooth, ease_bump, bow_speed, HZ, LIFT_ON, Y, rad, b64, q16, jr, EV

G = 9.81
CL_HAND_DEG = float(os.environ.get("BOW_CL_HAND", 20.0))      # the part of the col legno turn the hand carries (pronation; the wrist ellipse is at its limit at ~40 deg); the rest the fingers roll the stick (the hand stays)
CL_ROLL_DEG = float(os.environ.get("BOW_CL_ROLL", 100.0))                 # the bow turned onto its stick (deg about the bow axis, added to the playing roll); tuned against the arm's pronation (work/round5_bow_v001.md)
STICK_HAIR_M = 0.018                # hair ribbon -> stick axis [mine; a real bow 15-25 mm at the middle]
STICK_R = float(Y["bow"]["stick_radius"])
YAW_K = 1.4                         # deg: the bow's natural yaw at the ends of the usable hair (squareness tolerance 3 deg, with the crossing pitch: sqrt(1.4^2 + 2^2) = 2.4)
CROSS_PSI = 2.0                     # deg: the bow's plane follows the string change (a bump 0.3 s wide)
NAT_CX = 0.005                      # m: the contact's natural arc along the string over one stroke
WHIP_IN_S = 0.30                    # s: the swing into the string
WHIP_B = 0.034                      # m: the draw-back before a swerve (it also shrinks the usable zone at the start side)
WHIP_OUT_S = 0.16                   # s: the follow-through
FAMILY = {"sustain": "detache", "detache": "detache", "tenuto": "detache", "normale": "detache", "legato": "legato", "legato_fast": "legato", "staccato": "staccato", "staccatissimo": "staccato",
          "portato": "portato", "martele": "martele", "accent": "swerve", "marcato": "swerve", "accent_swerve": "swerve", "sforzando": "sfz", "fortepiano": "fp",
          "spiccato": "spiccato", "sautille": "sautille", "ricochet": "ricochet", "jete": "ricochet", "saltando": "ricochet",
          "col_legno_battuto": "cl_battuto", "col_legno_tratto": "cl_tratto", "sul_tasto": "detache", "flautando": "detache", "sul_ponticello": "detache", "sul_pont": "detache",
          "tremolo": "tremolo", "tremolo_measured": "tremolo_m"}
SUPPORTED5 = tuple(sorted(set(FAMILY.values())))
LANE_MM = {"sul_tasto": float(os.environ.get("BOW_TASTO", -62.0)), "flautando": -40.0, "sul_ponticello": 36.0, "sul_pont": 36.0}        # the contact point's shift from the normal place (halfway bridge-fingerboard end), mm at the 3/4 cello; scaled with the cello
SPEEDMUL = {"sul_tasto": 1.35, "flautando": 1.2, "sul_ponticello": 0.85, "sul_pont": 0.85, "col_legno_tratto": 0.7}
ZONE_FROG = {"sul_tasto": 0.11, "flautando": 0.05, "col_legno_tratto": 0.05}                      # m: how much of the frog end of the usable hair a lane gives up (the arm reaches less far toward the fingerboard)
TILT_LANE = {"sul_tasto": 6.0, "flautando": 5.0, "sul_ponticello": -4.0, "sul_pont": -4.0}
DRIFT_MM = 20.0                     # loud notes drift toward the bridge, soft ones toward the fingerboard (+-12 mm over velocity 13..127)
TILT_DYN_DEG = 9.0                  # soft: the stick tilts toward the scroll (fewer hairs); loud: flat hair


def units5(notes):
    """a slur group is one bow; every other note its own (as play3.units_of) plus the groups of the bounce / tremolo families"""
    U = []
    for k, n in enumerate(notes):
        if U and n["slur"] is not None and notes[U[-1]["idx"][-1]]["slur"] == n["slur"]: U[-1]["idx"].append(k); continue
        U.append(dict(idx=[k]))
    for u in U:
        ns = [notes[k] for k in u["idx"]]; u["t0"], u["t1"] = ns[0]["t0"], ns[-1]["t1"]; u["vel"] = float(np.mean([n["vel"] for n in ns])); fam = [FAMILY.get(n["artic"] or "sustain") for n in ns]
        if len(ns) > 1:
            if all(f == "ricochet" for f in fam): u["kind"] = "ricochet"
            elif all(f == "tremolo_m" for f in fam): u["kind"] = "tremolo_m"
            elif all(n["artic"] == "portato" for n in ns): u["kind"] = "portato"
            else: u["kind"] = "legato"
        else:
            a = ns[0]["artic"] or "sustain"; u["kind"] = FAMILY.get(a, "detache"); u["unsupported"] = a if a not in FAMILY else None
            if u["kind"] in ("ricochet", "tremolo_m"): u["kind"] = "detache" if u["kind"] == "tremolo_m" else "spiccato"      # a lone note of a group family
        u["art"] = ns[0]["artic"] or "sustain"
    return U


def arc_parab(t, ta, tb, H):
    """ballistic arc: 0 at both ends, the apex H in the middle"""
    w = np.clip((t - ta) / max(tb - ta, 1e-6), 0, 1); return H * 4.0 * w * (1.0 - w) * ((t >= ta) & (t < tb))


def drop_arc(t, ta, tb, H):
    """a fall from rest at height H to the string (the throw's first descent)"""
    w = np.clip((t - ta) / max(tb - ta, 1e-6), 0, 1); return H * (1.0 - w * w) * ((t >= ta) & (t < tb))


def H_bounce(kind, ioi, vel):
    vf = 0.75 + 0.5 * vel / 127.0
    if kind == "spiccato": return float(np.clip(0.075 * ioi, 0.012, 0.045) * vf)
    if kind == "sautille": return float(np.clip(0.065 * ioi, 0.005, 0.012) * vf)
    return float(np.clip(0.035 * ioi, 0.007, 0.016) * vf)                    # col legno battuto: the stick bounces off the string


def lane_of(art, vel, scale):
    """the contact shift (m) and tilt (deg) of one note: the colour lane + the drift with loudness"""
    drift = DRIFT_MM * float(np.clip((vel - 70.0) / 57.0, -1.0, 1.0)) * (1.0 if art not in LANE_MM else 0.5)
    cx = (LANE_MM.get(art, 0.0) + drift) * 1e-3 * scale
    tl = TILT_LANE.get(art, 0.0) + TILT_DYN_DEG * float(np.clip((70.0 - vel) / 40.0, -1.0, 1.0)) * (0.5 if art == "sul_tasto" else 1.0)
    return cx, tl


def plan_bow5(notes, U, t, zlo, zhi, max_retake=0.6, hair_mid=None, C=None, fing=None):
    """-> s(t) (m from the frog), pressure, per-unit info, bow info, channels (dict, 120 Hz arrays)"""
    N = len(t); scale = float(C.scale) if C is not None else 1.0
    pres = np.zeros(N); info = []; last_end_t = 0.0; direction = -1; clipped = 0; speed_capped = 0; vmax = 0.0; segs = []
    lift = np.zeros(N); psi = np.zeros(N); dlt = np.zeros(N); cx_ov = np.zeros(N); yaw_ov = np.zeros(N); ds_ov = np.zeros(N); arcs = []; tilt_ov = np.zeros(N)
    bpm_eq = 60.0 / max(0.15, float(np.median([n["t0"] - m["t0"] for m, n in zip(notes[:-1], notes[1:])] or [1.0])))
    for u in U: u["notes"] = [notes[k] for k in u["idx"]]
    pos = 0.5 * sum(U[0].get("zone", (zlo, zhi))) if U else 0.5 * (zlo + zhi)
    BOUNCE = ("spiccato", "sautille", "cl_battuto")
    bouncy = lambda uu: uu is not None and uu["kind"] in BOUNCE and len(uu["idx"]) == 1
    prev_out_end = 0.0; zlo0, zhi0 = zlo, zhi; mid_all = 0.5 * (zlo0 + zhi0)
    for ui, u in enumerate(U):
        zlo, zhi = u.get("zone", (zlo, zhi)); ns = u["notes"]; kind = u["kind"] if u["kind"] in SUPPORTED5 else "detache"; u["kind_used"] = kind
        gap = u["t0"] - last_end_t; rest_before = gap >= 0.6 and ui > 0; b0 = ns[0].get("b0", 0.0); strong = abs(b0 - round(b0)) < 0.05
        direction = 1 if ui == 0 else -direction
        if rest_before and strong: direction = 1
        dur = u["t1"] - u["t0"]; a_f = float(np.clip(u["vel"] / 127.0, 0.3, 1.0)); extra = {}; art = u["art"]; whip = kind in ("swerve", "sfz", "fp")
        if whip:                                                            # the draw-back and the follow-through live inside the usable hair
            if direction > 0: zlo, zhi = zlo + WHIP_B + 0.065, zhi - 0.02         # the draw-back at the frog end, with the lift, is where the wrist ellipse runs out (the left-handed seat first): keep 35 mm of hair in hand
            else: zlo, zhi = zlo + 0.055, zhi - WHIP_B - 0.04
        if art in ZONE_FROG: zlo = max(zlo, zlo0 + ZONE_FROG[art])               # over the fingerboard the wrist ellipse is out of reach at the frog end
        if ui + 1 < len(U) and U[ui + 1]["kind"] in ("tremolo", "tremolo_m") and kind not in ("tremolo", "tremolo_m") and U[ui + 1]["t0"] - u["t1"] < 0.3:      # the next unit is a tremolo that follows at once: this stroke ends where the tremolo lives (the bow cannot retake)
            c_t = zlo + 0.66 * (zhi - zlo)
            if direction > 0: zhi = min(zhi, c_t + 0.02)
            else: zlo = max(zlo, c_t - 0.02)
        mid = hair_mid if (hair_mid is not None and zlo + 0.05 <= hair_mid <= zhi - 0.05) else 0.5 * (zlo + zhi)
        if kind in ("tremolo", "tremolo_m"): mid = zlo + 0.66 * (zhi - zlo)       # tremolo lives in the upper half of the hair
        if ui == 0: pos = mid; s_init = mid
        custom = None; vmul = 1.0
        # ---- the stroke window, the speed envelope
        if kind in BOUNCE:
            pu, nu = (U[ui - 1] if ui else None), (U[ui + 1] if ui + 1 < len(U) else None)
            gp = u["t0"] - pu["t0"] if (bouncy(pu) and u["t0"] - pu["t0"] < 0.9) else None; gn = nu["t0"] - u["t0"] if (bouncy(nu) and nu["t0"] - u["t0"] < 0.9) else None
            ioi = gn or gp or max(0.2, dur * 1.2)
            if kind == "spiccato" and ioi <= 0.20: kind = u["kind_used"] = "sautille"
            a0 = max(u["t0"] - 0.5 * (gp or ioi), last_end_t); a1 = u["t0"] + 0.5 * (gn or ioi)
            if kind == "cl_battuto": cdur = 0.03; c0 = u["t0"] - 0.015
            else: cdur = float(np.clip(0.45 * min(dur, ioi), 0.035, 0.10)); c0 = u["t0"] - 0.025
            c1 = c0 + cdur + (0.0 if kind == "cl_battuto" else 0.025); Hn = H_bounce(kind, ioi, u["vel"]); extra = dict(ioi=round(ioi, 3), H_mm=round(Hn * 1000, 1), contact_s=round(c1 - c0, 3)); u["bounce"] = (c0, c1, Hn, gp is not None)
            e = np.where((t >= a0) & (t < a1), np.sin(np.pi * np.clip((t - a0) / max(a1 - a0, 1e-6), 0, 1)), 0.0); vmul = 1.15 if kind == "spiccato" else (0.8 if kind == "sautille" else 0.35)
        elif kind == "ricochet":
            tk = [n["t0"] for n in ns]; a0 = max(tk[0] - 0.03, last_end_t); a1 = tk[-1] + 0.07; ramp = np.minimum(smooth((t - a0) / 0.03), smooth((a1 - t) / 0.03)); e = np.where((t >= a0) & (t < a1), ramp, 0.0); vmul = 0.55
            cl = [(x - 0.015, x + 0.03) for x in tk]; Hs_ = []
            for k in range(len(tk)):
                tair = (tk[k + 1] - cl[k][1] - (cl[k + 1][0] - tk[k + 1])) if k + 1 < len(tk) else 0.0
                tair = (cl[k + 1][0] - cl[k][1]) if k + 1 < len(tk) else 0.0
                Hs_.append(float(np.clip(G * tair * tair / 8.0, 0.002, 0.045) * (0.8 + 0.4 * a_f)) if tair > 0.03 else 0.0)
            u["ric"] = (cl, Hs_); extra = dict(bounces=len(tk), H_mm=[round(h * 1000, 1) for h in Hs_], contact_s=0.045)
        elif kind in ("tremolo", "tremolo_m"):
            if kind == "tremolo":
                a0 = u["t0"] + 0.01; a1 = u["t1"] - 0.02; rate = 12.0 + 3.0 * a_f; f = rate / 2.0; A = 0.009 + 0.007 * a_f; w_ = np.minimum(smooth((t - a0) / 0.15), smooth((a1 - t) / 0.10)) * ((t >= a0) & (t < a1))
                sh = A * np.sin(2 * np.pi * f * (t - a0)) * w_; custom = np.gradient(sh) * HZ; extra = dict(stroke_rate_planned=round(rate, 1), amp_mm=round(A * 1000, 1)); u["trem_f"] = f; u["trem_a0"] = a0
            else:
                tk = [n["t0"] for n in ns]; a0 = tk[0]; a1 = tk[-1] + (tk[-1] - tk[-2] if len(tk) > 1 else 0.15) * 0.9; A = float(np.clip(0.2 * float(np.median(np.diff(tk))) if len(tk) > 1 else 0.02, 0.008, 0.045)); sh = np.zeros(N); dk = 1.0
                for k in range(len(tk)):
                    te = tk[k + 1] if k + 1 < len(tk) else a1; w = np.clip((t - tk[k]) / max(te - tk[k], 1e-6), 0, 1); m_ = (t >= tk[k]) & (t < te)
                    sh = np.where(m_, dk * (-A * np.cos(np.pi * w)), sh); dk = -dk
                ia_ = int(round(a0 * HZ)); sh = np.where(t >= a1, sh[min(N - 1, int(round(a1 * HZ)) - 1)], sh) - sh[ia_]; sh = np.where(t < a0, 0.0, sh); custom = np.gradient(sh) * HZ; custom = np.where((t >= a0) & (t < a1), custom, 0.0); u["trem_start"] = -A; extra = dict(strokes=len(tk), amp_mm=round(A * 1000, 1), ioi=round(float(np.median(np.diff(tk))) if len(tk) > 1 else 0.0, 3))
            e = np.zeros(N)
        elif whip:
            a0 = u["t0"]; a1 = (min(u["t1"] - 0.04, u["t0"] + 0.17) if kind == "sfz" else u["t1"] - 0.04); a1 = max(a1, a0 + 0.08); uu = np.maximum(t - a0, 0); on = (t >= a0) & (t < a1); tau_e = 0.06 if kind == "sfz" else 0.07
            shape = (1.0 + 1.6 * np.exp(-uu / 0.09)) if kind == "swerve" else ((1.0 + 1.6 * np.exp(-uu / 0.05)) if kind == "sfz" else (0.20 + 2.8 * np.exp(-uu / 0.055)))
            e = np.where(on, smooth((a1 - t) / tau_e) * shape, 0.0)                           # no ramp-in: the bow arrives from the air at this speed
        elif kind == "staccato": a0, a1 = u["t0"], u["t0"] + max(0.06, min(0.55 * dur, 0.25)); e = P3.envelope(kind, t, a0, a1, [n["t0"] for n in ns])
        elif kind == "martele": a0, a1 = u["t0"], u["t0"] + max(0.08, min(0.6 * dur, 0.40)); e = P3.envelope(kind, t, a0, a1, [n["t0"] for n in ns])
        else: a0, a1 = u["t0"], u["t1"] - (0.04 if kind in ("detache", "cl_tratto") else 0.03); e = P3.envelope("detache" if kind == "cl_tratto" else kind, t, a0, a1, [n["t0"] for n in ns])
        v = bow_speed(u["vel"], dur, bpm_eq) * (1.25 if kind == "staccato" else 1.0) * vmul * SPEEDMUL.get(art, 1.0)
        i0 = max(0, int(np.floor(a0 * HZ)) - 1); i1 = min(N, int(np.ceil(a1 * HZ)) + 2)
        if custom is not None:                                                            # tremolo: the stroke path is given; only its centre is moved (the retake brings the bow there)
            vel_s = custom; L = 0.0; ctr = mid; stroke_dir = 1
            start_off = float(u.get("trem_start", 0.0))                              # the stroke path is s = mid + (path - its first value) + start_off: the measured tremolo starts at one end of its stroke
            can = max_retake * max(0.0, gap - 0.06); want = mid + start_off; new = pos + min(max(want - pos, -can), can)
            if abs(new - pos) > 1e-6: segs.append((last_end_t, a0, pos, new)); pos = new
            Ls = float(np.abs(vel_s[i0:i1]).sum() / HZ); sp = np.abs(vel_s); vel_s = vel_s.copy(); s_end = pos + float(vel_s[i0:i1].sum() / HZ); segs.append((a0, a1, pos, s_end, "stroke", i0, i1, vel_s)); vmax = max(vmax, float(sp[i0:i1].max()))
            pr = np.where((t >= a0) & (t < a1), 0.30 + 0.25 * (u["vel"] / 127.0), 0.0)
            if kind == "tremolo": psi += 1.1 * np.sin(2 * np.pi * u["trem_f"] * (t - u["trem_a0"]) + np.pi / 2) * ((t >= a0) & (t < a1))             # the fingers rock the stick in step with the strokes
            pres = np.maximum(pres, pr)
            info.append(dict(unit=ui, kind=kind, notes=len(ns), t0=round(a0, 3), t1=round(a1, 3), direction="down" if direction > 0 else "up", s0=round(pos, 3), s1=round(s_end, 3), length_m=round(Ls, 3), speed_peak=round(float(sp[i0:i1].max()), 3),
                             speed_mean=round(Ls / max(a1 - a0, 1e-6), 3), budget_clipped=False, requested_m=round(Ls, 3), art=art, **extra))
            pos = s_end; last_end_t = a1; continue
        mean_e = e[i0:i1].sum() / HZ; L = v * mean_e
        if L < 0.2 and kind not in BOUNCE and kind != "ricochet":
            v *= 1.0 + 0.6 * float(np.clip((mid - pos) / max(0.5 * (zhi - zlo), 1e-3), -1, 1)) * direction; L = v * mean_e
        Lmax = (zhi - zlo) - 0.01
        if L > Lmax and kind not in BOUNCE and kind != "ricochet": v *= Lmax / L; L = Lmax; clipped += 1                        # a stroke longer than the usable hair: slower, the whole hair
        retake_ok = (rest_before or gap >= 0.25) and kind != "martele"
        if retake_ok:
            can = max_retake * max(0.0, gap - 0.06); lo_s, hi_s = (zlo, zhi - L) if direction > 0 else (zlo + L, zhi); mid_e = min(max(mid, zlo + L / 2), zhi - L / 2) if zhi - zlo >= L else mid; want = min(max(mid_e - direction * L / 2, lo_s), hi_s) if hi_s >= lo_s else pos
            new = pos + min(max(want - pos, -can), can)
            if abs(new - pos) > 1e-6: segs.append((last_end_t, a0, pos, new)); pos = new
        room = (zhi - pos) if direction > 0 else (pos - zlo); scale_ = 1.0
        if L > room + 2e-3: scale_ = max(0.05, room / L); clipped += 1
        pk = float((v * e * scale_).max()); cap_v = 0.6 if kind in ("staccato", "spiccato", "sautille") else 0.7
        if pk > cap_v: scale_ *= cap_v / pk; speed_capped += 1
        sp = v * e * scale_; vel_s = direction * sp; Ls = float(sp.sum() / HZ); s_end = pos + direction * Ls; segs.append((a0, a1, pos, s_end, "stroke", i0, i1, vel_s)); vmax = max(vmax, float(np.abs(vel_s).max()))
        pb = 0.35 + 0.35 * (u["vel"] / 127.0)
        if kind in ("cl_tratto", "cl_battuto"): pb *= 0.45
        elif art == "sul_tasto": pb *= 0.6
        elif art in ("sul_ponticello", "sul_pont"): pb *= 1.2
        pr = np.where((t >= a0) & (t < a1), pb, 0.0)
        if kind == "swerve": pr = pr * (1.0 + 0.8 * np.exp(-np.maximum(t - a0, 0) / 0.10))
        elif kind == "sfz": pr = np.where((t >= a0) & (t < a1), pb * (1.0 + 1.2 * np.exp(-np.maximum(t - a0, 0) / 0.05)), 0.0)
        elif kind == "fp": pr = np.where((t >= a0) & (t < a1), pb * (0.45 + 1.0 * np.exp(-np.maximum(t - a0, 0) / 0.06)), 0.0)
        elif kind == "martele": pr = pr * (1.0 + 1.0 * np.exp(-np.maximum(t - a0, 0) / 0.10)); P3_psi = 4.0 * a_f * ease_bump(t, a0 - 0.14, a0 - 0.005, a0 + 0.10); psi += P3_psi; pr = np.maximum(pr, np.where((t >= a0 - 0.12) & (t < a0), pb * (0.6 + 0.9 * smooth((t - (a0 - 0.12)) / 0.12)), 0.0))
        elif kind == "staccato": pr = np.where((t >= a0 - 0.03) & (t < a1), pb * 1.25, 0.0)
        pres = np.maximum(pres, pr)
        if whip:
            # the swerve: a fast curved path through the air into the string and out of it, sized by velocity. In: the bow is drawn back and up (draw-back B, height Hs, a lateral lead from the fingerboard side), then swings down and forward
            # on an accelerating arc, arriving at the string at the stroke's speed. Out: the stroke ends, the bow lifts and swings on, away from the string (instant release for the sforzando).
            v_on = float(sp[min(N - 1, int(round(a0 * HZ)) + 1)]); w0 = max(last_end_t + 0.01, u["t0"] - WHIP_IN_S, prev_out_end); Tw = u["t0"] - w0; amp = float(np.clip(Tw / WHIP_IN_S, 0.0, 1.0)) if Tw >= 0.05 else 0.0
            # a down-bow starts at the frog, where the wrist ellipse is tight (the left-handed seat first): a lower wind-up there
            Hs = (0.010 + 0.020 * a_f) * amp * (1.2 if kind == "sfz" else 1.0) * (0.72 if direction > 0 else 1.0) * (0.68 if (C is not None and getattr(C, "mirror", False)) else 1.0); B = min(WHIP_B, 0.55 * Tw * v_on / 2.0) * amp; Cxl = 0.45 * Hs; tp = 0.45
            if amp > 0:
                tau = np.clip((t - w0) / Tw, 0, 1); inwin = (t >= w0) & (t < u["t0"]); v_ = np.clip((tau - tp) / (1 - tp), 0, 1)
                ds_in = np.where(tau <= tp, -direction * B * smooth(tau / tp), -direction * B * (1 - v_ ** 2)); ds_ov += np.where(inwin, ds_in, 0.0)
                lf = np.where(tau <= tp, Hs * smooth(tau / tp), Hs * (1 - v_) ** 1.2); lift += np.where(inwin, lf, 0.0)
                cxi = np.where(tau <= tp, -Cxl * smooth(tau / tp), -Cxl * (1 - v_) ** 1.2); cx_ov += np.where(inwin, cxi, 0.0); yaw_ov += np.where(inwin, direction * 5.0 * a_f * lf / max(Hs, 1e-6) * (lf / max(Hs, 1e-6)), 0.0)
                extra.update(windup_mm=round(Hs * 1000, 1), drawback_mm=round(B * 1000, 1), lead_mm=round(Cxl * 1000, 1), in_s=round(Tw, 3), v_on=round(v_on, 3))
            nxt_t0 = U[ui + 1]["t0"] if ui + 1 < len(U) else a1 + 0.6; Tf = float(np.clip(nxt_t0 - a1 - (WHIP_IN_S + 0.04 if (ui + 1 < len(U) and U[ui + 1]["kind"] in ("swerve", "sfz", "fp")) else 0.05), 0.0, WHIP_OUT_S))
            if Tf >= 0.06:
                ta_ = a1 - 0.02 if kind != "sfz" else a1; tc_ = a1 + Tf; tb_ = ta_ + (0.35 if kind == "sfz" else 0.5) * (tc_ - ta_); Hf = (0.5 if kind != "sfz" else 0.55) * (0.010 + 0.020 * a_f) * (1.2 if kind == "sfz" else 1.0) * min(1.0, Tf / 0.12)
                bump = ease_bump(t, ta_, tb_, tc_); lift += Hf * bump; ds_ov += direction * 0.020 * a_f * bump; cx_ov += 0.6 * Cxl * bump * (1.0 if amp > 0 else 0.0) + 0.012 * a_f * bump; prev_out_end = tc_; extra.update(follow_mm=round(Hf * 1000, 1), out_s=round(Tf, 3))
            psi += 0.0
            dlt += -(4.5 if kind == "swerve" else 6.0) * a_f * smooth((t - (a0 - 0.03)) / 0.04) * np.exp(-np.maximum(t - a0, 0) / 0.09) * (t >= a0 - 0.03)
        info.append(dict(unit=ui, kind=kind, notes=len(ns), t0=round(a0, 3), t1=round(a1, 3), direction="down" if direction > 0 else "up", s0=round(pos, 3), s1=round(s_end, 3), length_m=round(Ls, 3), speed_peak=round(float(np.abs(sp).max()), 3),
                         speed_mean=round(Ls / max(a1 - a0, 1e-6), 3), budget_clipped=bool(scale_ < 1.0), requested_m=round(L, 3), art=art, **extra))
        pos = s_end; last_end_t = a1
    # ---- the arcs of the bounce families
    bu = [(ui, u) for ui, u in enumerate(U) if "bounce" in u]
    for k, (ui, u) in enumerate(bu):
        c0, c1, Hn, chained = u["bounce"]
        if k + 1 < len(bu) and bu[k + 1][0] == ui + 1:
            n0 = bu[k + 1][1]["bounce"][0]
            if n0 - c1 >= 0.03: arcs.append((c1, n0, Hn, "bounce"))
        if not chained:
            pe = info[ui - 1]["t1"] + 0.02 if ui else max(0.0, c0 - 0.30)
            if c0 - pe >= 0.10: arcs.append((pe, c0, Hn * min(1.0, (c0 - pe) / 0.25), "bounce"))
        if ui + 1 == len(U) or "bounce" not in U[ui + 1]:                               # the last bounce of a run: the bow leaves the string in a short arc
            arcs.append((c1, c1 + 0.14, 0.5 * Hn, "bounce"))
    for ui, u in enumerate(U):
        if "ric" not in u: continue
        cl, Hs_ = u["ric"]; tk0 = cl[0][0]; Hth = float(np.clip(0.035 + 0.012 * u["vel"] / 127.0, 0.03, 0.05)); arcs.append((tk0 - 0.17, tk0, Hth, "drop")); pe_ = info[ui - 1]["t1"] + 0.03 if ui else 0.0; tr_ = max(pe_, tk0 - 0.42); lift += Hth * ease_bump(t, tr_, tk0 - 0.17, tk0 - 0.17 + 1e-6) * (t < tk0 - 0.17)      # the throw: the bow comes down from above, then bounces on, one bounce per note
        for k in range(len(cl) - 1):
            if Hs_[k] > 0: arcs.append((cl[k][1], cl[k + 1][0], Hs_[k], "bounce"))
        arcs.append((cl[-1][1], cl[-1][1] + 0.14, 0.004 + 0.4 * (Hs_[-2] if len(Hs_) > 1 else 0.004), "bounce"))
    for (ta, tb_, Hn, shp) in arcs: lift += arc_parab(t, ta, tb_, Hn) if shp == "bounce" else drop_arc(t, ta, tb_, Hn)
    # ---- assemble s(t) from the segments (as play3.plan_bow)
    s = np.zeros(N); cur = s_init if U else 0.5 * (zlo0 + zhi0); cursor = 0
    for sg in segs:
        if len(sg) == 4:
            ta, tb, p0, p1 = sg; ia, ib = max(cursor, int(round(ta * HZ))), int(round(tb * HZ)); s[cursor:ia] = cur
            if p1 != p0 and ib > ia:
                mv = abs(p1 - p0) / max_retake; ie = min(ib, ia + max(2, int(round(mv * HZ)))); w = smooth((np.arange(ia, ie) - ia) / max(1, ie - ia)); s[ia:ie] = p0 + (p1 - p0) * w; s[ie:ib] = p1
            else: s[ia:ib] = p0
            cursor = max(cursor, ib); cur = p1
        else:
            a0, a1, p0, p1, _, i0, i1, vel_s = sg; s[cursor:i0] = cur if cursor < i0 else s[cursor:i0]; seg = p0 + np.cumsum(vel_s[i0:i1]) / HZ; s[i0:i1] = seg; cursor = i1; cur = float(seg[-1]) if len(seg) else cur
    s[cursor:] = cur; s = s + ds_ov
    # ---- the bow's pitch follows the lift and the stroke (the bow pivots in the fingers: one end rises as the hair lifts)
    from scipy.ndimage import gaussian_filter1d; vs = gaussian_filter1d(np.gradient(s) * HZ, 0.035 * HZ); psi += 200.0 * lift * np.tanh(vs / 0.10)
    # ---- the natural path (every stroke): the bow follows the arm's arc: a slight yaw with the hair position and an arc of the contact along the string; only while the hair is on the string
    hh = 0.5 * (zhi0 - zlo0); xi = np.clip((s - mid_all) / hh, -1, 1); onstr = 1.0 - smooth(lift / 0.025)
    yaw = yaw_ov + YAW_K * xi * onstr; cx_nat = NAT_CX * scale * (0.5 - xi ** 2) * onstr
    # ---- the string change: the bow's plane follows the string (a bump of the pitch, 0.3 s wide), by the notes' strings
    if fing is not None:
        for ui, u in enumerate(U):
            for kk in u["idx"]:
                pv = None
                if kk == u["idx"][0] and ui: pv = fing[U[ui - 1]["idx"][-1]]["string"]
                elif kk != u["idx"][0]: pv = fing[kk - 1]["string"]
                if pv is None or pv == fing[kk]["string"]: continue
                tc = notes[kk]["t0"] - 0.05; sg_ = np.sign(fing[kk]["string"] - pv); w = np.clip((t - (tc - 0.15)) / 0.30, 0, 1); psi += sg_ * CROSS_PSI * np.sin(np.pi * w) * ((t > tc - 0.15) & (t < tc + 0.15)) * onstr
    # ---- the contact-point lane and the roll lane (per unit, smooth transitions in the gap before each stroke)
    cx_lane = np.zeros(N); tl_lane = np.zeros(N); cur_c = 0.0; cur_t = 0.0
    for ui, (u, inf) in enumerate(zip(U, info)):
        c_, tl_ = lane_of(u["art"], u["vel"], scale); a0 = inf["t0"]; prev_end = info[ui - 1]["t1"] if ui else 0.0; te = a0 - 0.01; ts = max(prev_end + 0.02, te - 1.2)
        if te - ts < 0.04: ts = te - 0.04
        w = smooth((t - ts) / (te - ts)); cx_lane += (c_ - cur_c) * w; tl_lane += (tl_ - cur_t) * w; cur_c, cur_t = c_, tl_
    # ---- col legno: the bow turned onto its stick, ramped in the gap before the first note and out after the last
    stick = np.zeros(N)
    for u, inf in zip(U, info):
        if inf["kind"] not in ("cl_battuto", "cl_tratto"): continue
        up = smooth((t - (inf["t0"] - 0.55)) / 0.40); dn = smooth(((inf["t1"] + 0.55) - t) / 0.40); stick = np.maximum(stick, np.minimum(up, dn))
    lift_tot = lift; air = lift_tot > LIFT_ON; pres = np.where(air, 0.0, pres)
    tilt = tl_lane + CL_HAND_DEG * stick + tilt_ov; tilt_fing = (CL_ROLL_DEG - CL_HAND_DEG) * stick; cx = cx_lane + cx_nat + cx_ov
    for u_, inf in zip(U, info):
        a, b = int(round(inf["t0"] * HZ)), int(round(inf["t1"] * HZ))
        if "H_mm" in inf or inf["kind"] in ("swerve", "sfz", "fp", "ricochet"):
            a2 = int(round((inf["t0"] - 0.25) * HZ)) if inf["kind"] in ("swerve", "sfz", "fp") else a
            inf["lift_peak_mm"] = round(float(lift[max(0, a2):b + 1].max() * 1000), 1); inf["air_frac"] = round(float(air[a:b + 1].mean()), 2)
    return s, pres, info, dict(clipped=clipped, speed_capped=speed_capped, speed_max=vmax, bpm_eq=bpm_eq), dict(lift=lift_tot, psi=psi, dlt=dlt, air=air, cx=cx, yaw=yaw, tilt=tilt, tilt_fing=tilt_fing, stick=stick, cx_lane=cx_lane, tl_lane=tl_lane)


def bow_frames(C, x, s, Cp, th, psi, yaw, lift, cx, stick, th_fing):
    """the bow's frame with the extra channels: the roll th (deg) about its own axis, the yaw (deg) about the cello's normal, the pitch psi (deg) about the string axis through the contact; the contact point is Cp + lift n + cx s_hat;
    with the bow turned onto its stick (stick -> 1) the contact moves from the hair to the stick: the hair line sits (stick axis - stick radius) below the string
    -> Cpl (the hair point that is at the contact), W, R, d, u, dh"""
    import bow as BW
    al, ga, r0, r1, gx, gy, gz = x; dh, uh = BW.grip_axes(al, ga); Fh = np.stack([dh, uh, np.cross(dh, uh)], 1); s = np.asarray(s, float); thr = rad(np.asarray(th, float)); ps = rad(np.asarray(psi, float)); yw = rad(np.asarray(yaw, float))
    d0 = np.broadcast_to(C.w_hat, (len(s), 3)).copy(); u0 = np.cos(thr)[:, None] * C.n_hat + np.sin(thr)[:, None] * (-C.s_hat)
    def rot(v, ax, a): return v * np.cos(a)[:, None] + np.cross(ax, v) * np.sin(a)[:, None] + ax[None] * (v @ ax)[:, None] * (1 - np.cos(a))[:, None]
    d = rot(d0, C.n_hat, yw); u = rot(u0, C.n_hat, yw); d = rot(d, C.s_hat, ps); u = rot(u, C.s_hat, ps)
    tf = rad(np.asarray(th_fing, float)); uf = u * np.cos(tf)[:, None] - np.cross(d, u) * np.sin(tf)[:, None] + d * (u * d).sum(1)[:, None] * (1 - np.cos(tf))[:, None]                                 # the stick rolled in the fingers (the hand does not follow): the bow's world roll is th + th_fing, the hand's is th. Round 6: the roll th turns u toward -s (u0 = cos th n - sin th s), a rotation of -th about d, so the finger part is a rotation of -th_fing about d too (it was +th_fing: the file's own roll left the stick 16 mm off the string)
    Cpl = Cp + np.asarray(lift)[:, None] * C.n_hat[None] + np.asarray(cx)[:, None] * C.s_hat[None] + np.asarray(stick)[:, None] * (STICK_R * C.n_hat[None] - STICK_HAIR_M * uf)
    Fw = np.stack([d, u, np.cross(d, u)], 2); R = Fw @ Fh.T; sg = Y["bow"]["grip_from_hair_start"] * C.bow_scale
    W = Cpl - np.einsum("nij,nj->ni", R, np.array([gx, gy, gz])[None] + (s - sg)[:, None] * dh[None]); return Cpl, W, R, d, u, dh


def mm_checks5(notes, U, uinfo, s, t, ex):
    """the motion-map checks of work/format/motion_map_v003.md, on the planned bow channels (120 Hz): per family, the units that fail"""
    v = np.gradient(s) * HZ; fams = SUPPORTED5; res = {k: dict(n=0, bad=[]) for k in fams}; lift, air, cx, yaw, tilt, stick, psi = ex["lift"], ex["air"], ex["cx"], ex["yaw"], ex["tilt"], ex["stick"], ex["psi"]
    for ui, (u, inf) in enumerate(zip(U, uinfo)):
        k = inf["kind"]; a, b = int(round(inf["t0"] * HZ)), int(round(inf["t1"] * HZ)); bad = []; res[k]["n"] += 1; sg = 1.0 if inf["direction"] == "down" else -1.0; seg = sg * v[a + 2:b - 1]
        onstr = ~air[a:b + 1]
        if k in ("detache", "legato", "portato", "cl_tratto") and len(seg) > 3:
            mean = float(np.abs(seg).mean()) + 1e-9
            if abs(v[a:b + 1]).max() > 0.705: bad.append("speed>0.7")
            if seg.min() < -0.02: bad.append("reverses")
            ax = np.hypot(yaw[a:b + 1], psi[a:b + 1])[onstr]
            if len(ax) and ax.max() > 3.0: bad.append(f"axis {ax.max():.1f} deg")
        if k in ("swerve", "sfz", "fp"):
            if inf.get("windup_mm", 0) and inf["windup_mm"] < 10: bad.append(f"wind-up only {inf['windup_mm']} mm")
            if inf.get("windup_mm", 0) == 0: bad.append("no room for the wind-up")
            pk = float((sg * v[a:a + int(0.15 * HZ)]).max()); mn_ = float((sg * v[a + int(0.2 * HZ):b - 1]).mean()) if b - a > int(0.35 * HZ) else 0.0
            if k == "swerve" and mn_ and pk < 1.8 * max(mn_, 1e-6): bad.append(f"spike {pk / max(mn_, 1e-6):.2f}")
            if k == "fp" and mn_ and mn_ > 0.35 * pk: bad.append(f"fp tail {mn_ / pk:.2f}")
            if k == "sfz" and inf.get("follow_mm", 0) < 5: bad.append("no release lift")
            w0 = int(round((inf["t0"] - 0.22) * HZ)); lx = cx[max(0, w0):a + 1]
            if inf.get("windup_mm", 0) and (lx.max() - lx.min()) < 0.004: bad.append("no lateral curve")
        if k in ("spiccato", "sautille", "cl_battuto") and "H_mm" in inf:
            lo, hi = {"spiccato": (15.0, 55.0), "sautille": (6.0, 16.0), "cl_battuto": (6.0, 22.0)}[k]
            if inf.get("lift_peak_mm", 0) and not (lo <= inf["lift_peak_mm"] <= hi): bad.append(f"lift {inf['lift_peak_mm']} mm outside {lo}-{hi}")
            if inf.get("air_frac", 0) < 0.25: bad.append(f"air only {inf.get('air_frac')}")
            if inf.get("contact_s", 0) > 0.55 * inf.get("ioi", 1): bad.append("contact too long")
        if k == "cl_battuto" and stick[(a + b) // 2] < 0.95: bad.append("bow not turned onto the stick")
        if k == "cl_tratto" and stick[(a + b) // 2] < 0.95: bad.append("bow not turned onto the stick")
        if k == "ricochet":
            Hs_ = inf.get("H_mm", []); pos_ = [h for h in Hs_ if h > 0]
            if len(pos_) < 3: bad.append(f"{len(pos_)} bounces")
            if any(pos_[i] < pos_[i + 1] - 0.05 for i in range(len(pos_) - 1)): bad.append("heights do not decay")
            if seg.min() < -0.02: bad.append("not one direction")
        if k == "tremolo":
            seg2 = v[a + int(0.2 * HZ):b - int(0.1 * HZ)]; zc = int((np.diff(np.sign(seg2)) != 0).sum()); dur_ = (len(seg2)) / HZ; rate = zc / max(dur_, 1e-6)
            inf["rate_measured"] = round(rate, 1)
            if not (11.0 <= rate <= 17.0): bad.append(f"rate {rate:.1f}/s")
        if k == "tremolo_m":
            tk = [notes[i]["t0"] for i in u["idx"]]; zc = [t_ for t_ in t[a:b + 1][np.nonzero(np.diff(np.sign(v[a:b + 1])))[0]]]
            if len(tk) > 2 and len(zc) < len(tk) - 2: bad.append(f"{len(zc)} turns for {len(tk)} notes")
            else:
                err = [min(abs(z - x) for z in zc) for x in tk[1:-1]] if zc else [9.0]
                if max(err) > 0.012: bad.append(f"turn {max(err) * 1000:.0f} ms off the beat")
        if u["art"] == "sul_tasto" and cx[(a + b) // 2] > -0.045 * 0.93: bad.append("not over the fingerboard")
        if u["art"] in ("sul_ponticello", "sul_pont") and cx[(a + b) // 2] < 0.025 * 0.93: bad.append("not near the bridge")
        if bad: res[k]["bad"].append((ui, bad))
    return res


def stats5(U, uinfo, ex, pB, t, s, d, C, notes, th_base):
    """per-unit numbers of the new channels and the arm: lift peak, air fraction, contact distance from the bridge, tilt, axis squareness, the wrist's path (curve), the joint ranges (tremolo: not the whole arm)"""
    import static_export as SE_; HCAP = {k_: v_ for k_, v_ in P3.CL.CFG.get("hard_ceilings", P3.CL.CFG["ceilings"]).items() if k_ in ("sh_swing", "sh_twist", "elbow", "pron", "wrist_swing", "swivel")}; SPD = SE_.checks.speeds(pB)
    out = []; W = pB["pts"]["W"]; ch = pB["ch"]; lift, air, cx, yaw, tilt, stick, psi = ex["lift"], ex["air"], ex["cx"], ex["yaw"], ex["tilt"], ex["stick"], ex["psi"]; cfb = C.contact_from_bridge
    for ui, (u, inf) in enumerate(zip(U, uinfo)):
        a, b = int(round(inf["t0"] * HZ)), int(round(inf["t1"] * HZ)); b = min(b, len(t) - 1); on = ~air[a:b + 1]; sl = slice(a, b + 1); w = W[sl]
        rec = dict(unit=ui, kind=inf["kind"], art=u["art"], t0=inf["t0"], t1=inf["t1"], from_bridge_mm=[round(float((cfb - cx[sl].max()) * 1000), 1), round(float((cfb - cx[sl].min()) * 1000), 1)], tilt_deg=[round(float(tilt[sl].min()), 1), round(float(tilt[sl].max()), 1)],
                   lift_peak_mm=round(float(lift[sl].max() * 1000), 1), air_frac=round(float(air[sl].mean()), 2), stick=round(float(stick[sl].max()), 2))
        ang = np.degrees(np.arccos(np.clip(np.abs(d[sl] @ C.w_hat), -1, 1)))
        rec["axis_vs_bridge_deg_on_string"] = round(float(ang[on].max()), 2) if on.any() else None
        if len(w) > 6:
            c = w - w.mean(0); uu_, ss, vt = np.linalg.svd(c, full_matrices=False); dev = np.linalg.norm(c - np.outer(c @ vt[0], vt[0]), axis=1); rec["wrist_path_dev_mm"] = round(float(dev.max() * 1000), 1); rec["wrist_path_len_mm"] = round(float(np.linalg.norm(np.diff(w, axis=0), axis=1).sum() * 1000), 1)
        fl = pB["flags"]; sw = (fl["swing_clamp"] | fl["twist_clamp"])[sl]; lm = np.zeros(len(sw), bool)
        for v_ in fl["limit_clamp"].values(): lm = lm | v_[sl]
        rec["clamp_frames"] = int(sw.sum()); rec["limit_frames"] = int(lm.sum()); rec["reach_max"] = round(float(fl["reach_ratio"][sl].max()), 3); rec["reach_over_frames"] = int(fl["reach_over"][sl].sum()); rec["ellipse_max"] = round(float(np.sqrt(fl["wrist_ellipse"][sl].max())), 3)
        sp_ = SPD; w0_ = max(0, a - int(0.25 * HZ)); w1_ = min(len(t) - 2, b + int(0.2 * HZ)); rec["speed_x_cap"] = {k_: round(float(sp_[k_][w0_:w1_].max() / HCAP[k_]), 2) for k_ in HCAP}; rec["speed_x_cap_max"] = max(rec["speed_x_cap"].values())
        rec["joint_range_deg"] = {kq: round(float(np.ptp(ch[kq][sl])), 1) for kq in ("sh_flex", "sh_abd", "elbow", "pron") if kq in ch}
        out.append(rec)
    return out


def file_channels(ex, sl30, th):
    """the new channels, sampled at 30 fps, for the motion file (work/format/motion_format_v006.md): bow_cx (mm along the string, + toward the bridge, int16 x10), bow_roll (deg, the bow's roll about its axis incl. soft / col legno, int16 x100),
    bow_lift (mm, x10), bow_yaw (deg, x100), bow_pitch (deg, x100), bow_stick (0..1, x1000)"""
    cols = [("bow_cx", ex["cx"] * 1000, 10), ("bow_roll", np.asarray(th) + ex["tilt"] + ex["tilt_fing"], 100), ("bow_lift", ex["lift"] * 1000, 10), ("bow_yaw", ex["yaw"], 100), ("bow_pitch", ex["psi"], 100), ("bow_stick", ex["stick"], 1000)]
    A = np.stack([q16(np.asarray(v)[sl30], sc) for _, v, sc in cols], 1)
    return dict(bow_channels=dict(names=[c[0] for c in cols], scale=[c[2] for c in cols], unit=["mm", "deg", "mm", "deg", "deg", "0..1"], frames=int(A.shape[0]), data=b64(A)))
