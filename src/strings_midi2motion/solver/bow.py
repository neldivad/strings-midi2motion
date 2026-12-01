#!/usr/bin/env python3
"""bow.py: test 2 of the strings lab round 2: can the android's right arm hold a rigid bow and draw it? (STATIC geometry: no planner, no fingers on the bow.)

The inversion (rig_audit_v001 section 3): the bow is a rigid body held at a fixed grip. For a contact point C on the string, the bow direction d
(frog -> tip, parallel to the bridge) and the hand rotation R that carries the grip's own axes onto the bow's:
        W = C - R (g + l(t) d_h)         W = the wrist target (the hand bone's head), g = the grip point in the hand frame, l = s(t) - s_grip
`s(t)` is the contact's distance from the frog end of the hair. R is fixed up to a roll about the bow axis (rho, linear in s: a free choice of the
player, within +-25 deg), so the bow line stays square to the string and parallel to the bridge by construction; what the arm cannot take shows
as a miss (reach, wrist ellipse, pronation) in the solved result and is measured on the solved hand, not the plan.

    grip x = (alpha, gamma, rho0, rho1, gx, gy, gz): alpha = the bow axis' angle in the hand's x-y plane (0 = along the knuckle row, toward the thumb side),
    gamma = the stick's roll about its own axis in the hand, rho0/rho1 = the bow's roll about its axis (deg, from the nominal 12 deg lean toward the fingerboard) at the frog / tip, g = grip point.
"""
import sys, pathlib
sys.dont_write_bytecode = True
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import cello_lib as CL
from cello_lib import AR, HD, CFG, deg, rad, Y
from scipy.optimize import differential_evolution

HAND = HD.Hand("R"); TS = HAND.ts


def set_hand(h):
    """which hand holds the bow in this process (R: the standard; L: the left-handed player)"""
    global HAND, TS
    HAND = HD.Hand(h); TS = HAND.ts
TILT0 = Y["bow"]["tilt_deg"]
GRIP_BOUNDS = [(-10, 50), (-90, 90), (-25, 25), (-25, 25), (-0.012, 0.012), (0.05, 0.11), (-0.03, -0.005)]
PLACE_BOUNDS = [(20, 34), (-0.04, 0.03), (0.58, 0.72), (-0.02, 0.03), (0.16, 0.26), (8.0, 30.0)]            # + feet_x, knee_swivel_deg: the knees hold the lower bout            # tilt_back_deg, bridge_x, bridge_z, back_gap


def grip_axes(al, ga):
    """the grip's own axes in the hand frame: d_h (bow axis, frog -> tip) and u_h (hair -> stick), both unit, orthogonal"""
    al, ga = rad(al), rad(ga); dh = np.array([TS * np.cos(al), np.sin(al), 0.0]); zh = np.array([0, 0, 1.0]); uh = np.cos(ga) * zh + np.sin(ga) * np.cross(dh, zh); return dh, uh


def stroke_samples(C, n=13):
    lo, hi = np.array(Y["bow"]["contact_range"]) * C.bow_scale; return np.linspace(lo, hi, n), lo, hi


def frames_from(C, x, s, Cp, th):
    """the generic inversion: contact points Cp (N,3), hair positions s (N,), the bow's roll th (deg, N) -> W, R, d, u, dh"""
    al, ga, r0, r1, gx, gy, gz = x; dh, uh = grip_axes(al, ga); Fh = np.stack([dh, uh, np.cross(dh, uh)], 1); s = np.asarray(s, float); th = rad(np.asarray(th, float))
    d = np.broadcast_to(C.w_hat, (len(s), 3)); u = np.cos(th)[:, None] * C.n_hat + np.sin(th)[:, None] * (-C.s_hat); Fw = np.stack([d, u, np.cross(d, u)], 2); R = Fw @ Fh.T
    sg = Y["bow"]["grip_from_hair_start"] * C.bow_scale; W = Cp - np.einsum("nij,nj->ni", R, np.array([gx, gy, gz])[None] + (s - sg)[:, None] * dh[None]); return W, R, d, u, dh


def roll_of(C, x, s):
    lo, hi = np.array(Y["bow"]["contact_range"]) * C.bow_scale; u_ = np.clip((np.asarray(s) - lo) / (hi - lo), 0, 1); return TILT0 + x[2] + (x[3] - x[2]) * u_


def contact_pt(C, i):
    return C.string_pt(i, C.L - C.contact_from_bridge) + C.n_hat * C.r_str


def targets(C, i, x, s):
    """x = (alpha, gamma, rho0, rho1, gx, gy, gz); s (N,) the contact's hair position (m from the frog end) -> W (N,3), R (N,3,3), bow frame (d, u (N,3)), contact point (N,3), d_h"""
    s = np.asarray(s, float); Cp = np.broadcast_to(contact_pt(C, i), (len(s), 3)); W, R, d, u, dh = frames_from(C, x, s, Cp, roll_of(C, x, s)); return W, R, d, u, Cp, dh


def violation(pr):
    """per sample: the worst normalised violation of a hard limit (>0 = outside), and the comfort term"""
    v = np.stack([np.maximum(0, pr["ratio"] - 0.95) * 100, pr["pron_excess"], np.maximum(0, np.sqrt(pr["ellipse"]) - 0.97) * 40] + [a for a in pr["limit_excess"].values()], 1); return v


def leg_pen(C, P):
    """penetration (m) of the thighs, shins and pelvis into the cello, less what a seated cellist presses with (knees 35 mm, chest 40 mm); the head must clear the neck, fingerboard and pegbox by 20 mm (the neck by the left of the head, not through the face)"""
    sol = C.solids(); pen = 0.0
    for n, a, b, r in P.body_caps:
        pts = np.stack([a + (b - a) * u for u in np.linspace(0, 1, 6)], 0)
        for so in sol:
            if so["name"] == "endpin" and n.startswith(("pelvis", "waist", "chest")): continue
            if n == "head":
                if so["name"] in ("neck", "fingerboard", "pegbox"): pen = max(pen, float(np.maximum(0, -(C.sdf(pts, so) - r - 0.02)).max()))
                continue
            al = 0.035 if n.startswith("thigh") else (0.04 if n in ("chest", "neck") else 0.0)
            pen = max(pen, float(np.maximum(0, -(C.sdf(pts, so) - r)).max()) - al)
    for sd in "LR":                                                    # the knees touch the ribs from both sides: the knee's thigh surface within 20 mm of the lower bout / waist
        kn = P.legs[sd]["knee"][0]; gap = min(float(C.sdf(kn, so)) for so in sol if so["name"] in ("body_lower", "body_waist", "body_upper")) - 0.075; pen = max(pen, gap - 0.02)
    return max(pen, 0.0)


def cost_grip(x, C, i, rig, n=13, P=None):
    s, _, _ = stroke_samples(C, n); W, R, *_ = targets(C, i, x, s)
    if P is None: pr = CL.probe(rig, W, R); v = violation(pr); comfort = np.mean(np.maximum(0, np.sqrt(pr["ellipse"]) - 0.6)); return float(3 * v.max() + v.mean() + comfort)
    pr, dp, v, pen = CL.probe_best(rig, C, P, W, R); comfort = np.mean(np.maximum(0, np.sqrt(pr["ellipse"]) - 0.6))
    return float(3 * v.max() + v.mean() + comfort + 150.0 * 3 * leg_pen(C, P))


def fit_grip(C, P, rig, i, seed=1, maxiter=70, pop=14, fixed=None):
    """differential evolution on the grip (7 numbers), or on rho0, rho1 only when `fixed` (a grip x) is given (the other strings: the grip is fixed, the roll is the player's)"""
    if fixed is None: r = differential_evolution(cost_grip, GRIP_BOUNDS, args=(C, i, rig, 13, P), maxiter=maxiter, popsize=pop, seed=seed, tol=1e-6, polish=False); return r.x, r.fun
    f = lambda y: cost_grip(np.array([fixed[0], fixed[1], y[0], y[1], *fixed[4:]]), C, i, rig, 13, P)
    r = differential_evolution(f, [(-25, 25), (-25, 25)], maxiter=40, popsize=12, seed=seed, tol=1e-6, polish=False); x = np.array(fixed, float); x[2:4] = r.x; return x, r.fun


TRUNK_BOUNDS = [(0.0, 20.0), (-5.0, 25.0)]      # trunk lean (forward) and turn (to its left), totals in deg; the bones' own hard limits are checked on the result


def fit_placement(scale, lean=None, i=2, seed=1, maxiter=90, pop=14, n=11, mirror=False):
    """the grip, the cello's placement and the trunk's lean and turn together (R-418: the instrument is moved to fit the performer; the trunk is a posture choice inside the bones' limits).
    -> x grip (7), dict(placement, lean, turn), cost"""
    hh = "L" if mirror else "R"; set_hand(hh)
    def f(z):
        C, P = CL.seated(scale, lean=z[13], turn=z[14], mirror=mirror, tilt_back_deg=z[7], bridge_x=z[8], bridge_z=z[9], back_gap=z[10], feet_x=z[11], knee_swivel_deg=z[12]); rig = AR.ArmRig(P.chest_T, P.caps, hh); return cost_grip(z[:7], C, i, rig, n, P)
    r = differential_evolution(f, GRIP_BOUNDS + PLACE_BOUNDS + TRUNK_BOUNDS, maxiter=maxiter, popsize=pop, seed=seed, tol=1e-6, polish=False)
    return r.x[:7], dict(placement=dict(tilt_back_deg=float(r.x[7]), bridge_x=float(r.x[8]), bridge_z=float(r.x[9]), back_gap=float(r.x[10]), feet_x=float(r.x[11]), knee_swivel_deg=float(r.x[12])), lean=float(r.x[13]), turn=float(r.x[14])), float(r.fun)
