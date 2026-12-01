#!/usr/bin/env python3
"""bow_fit2.py (round 3): the bow seat fitted for PLAYING, not for the full hair. Round 2 fitted the grip and the seat so the whole hair (frog -> tip) was reachable, which at the real 3/4
put the stroke where the arm just reached (0.24-0.47 m from the frog) with the upper arm raised ~70 deg. Here the cost is over the stretch a cellist plays in:
  core zone     = 30-70 % of the contact range (mid-hair +- 0.12 m): hard (limits, clearance, 3 x the worst sample)
  extended zone = 10-90 % (slurs and long notes): softer (0.5 x the worst sample) -- the fit does not need the tip, it needs the middle comfortable
  comfort terms = mean reach ratio over the core above 0.74; the upper arm's mean angle from hanging down above 30 deg and its SWEEP over the core (the elbow swings the forearm,
                  the upper arm moves less); trunk lean above 12 deg (a cellist leans a few degrees; round 2 needed 19)
Bounds widened where round 2 sat on them: bridge x (-0.12, 0.05), tilt back (20, 38), trunk lean (0, 24).
    python tools/bow_fit2.py 0.93 [--left] [maxiter]    -> out/static/bow_fit2_0.93[_lefty].json
"""
import json, pathlib, sys, time
sys.dont_write_bytecode = True
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import bow as BW, cello_lib as CL
from cello_lib import AR, deg, Y
from scipy.optimize import differential_evolution
import paths as PTH
OUT = PTH.DATA
CORE = (0.30, 0.70); EXT = (0.10, 0.90)
GRIP_B = BW.GRIP_BOUNDS
PLACE_B = [(20, 38), (-0.12, 0.05), (0.56, 0.74), (-0.02, 0.03), (0.14, 0.26), (8.0, 30.0)]
TRUNK_B = [(0.0, 24.0), (-5.0, 25.0)]


def zone_samples(C, nc=7, ne=4):
    lo, hi = np.array(Y["bow"]["contact_range"]) * C.bow_scale; f = lambda a: lo + a * (hi - lo)
    core = np.linspace(f(CORE[0]), f(CORE[1]), nc); ext = np.concatenate([np.linspace(f(EXT[0]), f(CORE[0]), ne, endpoint=False), np.linspace(f(CORE[1]), f(EXT[1]), ne + 1)[1:]]); return core, ext


def arm_geom(pr):
    ua = pr["E"] - pr["S"]; un = ua / np.linalg.norm(ua, axis=1, keepdims=True); down = deg(np.arccos(np.clip(-un[:, 2], -1, 1)))
    sweep = deg(np.arccos(np.clip((un[:1] * un).sum(1), -1, 1))).max() if len(un) > 1 else 0.0
    sweep = max(deg(np.arccos(np.clip(un @ un[k], -1, 1))).max() for k in range(len(un)))
    return down, float(sweep)


def cost(z, scale, mirror, i=2):
    C, P = CL.seated(scale, lean=z[13], turn=z[14], mirror=mirror, tilt_back_deg=z[7], bridge_x=z[8], bridge_z=z[9], back_gap=z[10], feet_x=z[11], knee_swivel_deg=z[12])
    rig = AR.ArmRig(P.chest_T, P.caps, "L" if mirror else "R"); core, ext = zone_samples(C); s = np.concatenate([core, ext]); x = z[:7]
    W, R, *_ = BW.targets(C, i, x, s); pr, dp, v, pen = CL.probe_best(rig, C, P, W, R); nc = len(core)
    vc = v[:nc]; ve = v[nc:]; down, sweep = arm_geom({k: pr[k][:nc] for k in ("E", "S")})
    comfort = np.mean(np.maximum(0, np.sqrt(pr["ellipse"][:nc]) - 0.6))
    c = 3 * vc.max() + vc.mean() + 0.5 * ve.max() + 0.2 * ve.mean() + comfort
    c += 25.0 * np.mean(np.maximum(0, pr["ratio"][:nc] - 0.74)) + 0.05 * max(0.0, down.mean() - 30.0) + 0.04 * sweep + 0.15 * max(0.0, z[13] - 12.0)
    c += 150.0 * 3 * BW.leg_pen(C, P)
    return float(c)


def fit(scale, mirror=False, maxiter=70, pop=12, seed=1):
    hh = "L" if mirror else "R"; BW.set_hand(hh); old = json.load(open(OUT / (f"bow_fit_{scale}_lefty.json" if mirror else f"bow_fit_{scale}.json")))[str(scale)]
    pl = old["seat"]["placement"]; x0 = list(old["grip"]) + [pl["tilt_back_deg"], pl["bridge_x"], pl["bridge_z"], pl["back_gap"], pl["feet_x"], pl["knee_swivel_deg"], old["seat"]["lean"], old["seat"]["turn"]]
    B = GRIP_B + PLACE_B + TRUNK_B; x0 = [min(max(v, b[0]), b[1]) for v, b in zip(x0, B)]
    c0 = cost(np.array(x0), scale, mirror); t = time.time()
    r = differential_evolution(cost, B, args=(scale, mirror), maxiter=maxiter, popsize=pop, seed=seed, tol=1e-6, polish=False, x0=x0)
    z = r.x; out = {str(scale): dict(grip=[float(v) for v in z[:7]], seat=dict(placement=dict(tilt_back_deg=float(z[7]), bridge_x=float(z[8]), bridge_z=float(z[9]), back_gap=float(z[10]), feet_x=float(z[11]), knee_swivel_deg=float(z[12])),
               lean=float(z[13]), turn=float(z[14])), cost=float(r.fun), cost_round2_seat=c0, seconds=round(time.time() - t))}
    json.dump(out, open(OUT / f"bow_fit2_{scale}{'_lefty' if mirror else ''}.json", "w"), indent=1); print(scale, "mirror" if mirror else "right", "cost", round(c0, 2), "->", round(r.fun, 2), round(time.time() - t), "s", flush=True); return out
