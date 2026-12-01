#!/usr/bin/env python3
"""hand_pose.py (round 5, R-644/R-618): static postures of the BOW hand with the bow held in the palm, for the pizzicato and knock gestures.

The bow hand keeps the bow (the arco grip of the seat fit, fingers 3-5 curled round the stick) and one or two digits go free: the index plucks, the thumb plucks (loud, chords),
index + thumb pinch the string (Bartok), or a knuckle / fingertip knocks on the cello. A posture = the wrist position and the hand's rotation (6 numbers) found by the same
recipe as the left hand's (differential evolution on a vectorised cost, then Nelder-Mead): the free digits' tips on their targets (IK, joint margins), the arm inside the rig's
limits and clear of the cello, the hand clear of the board, the BOW clear of the cello, the neck and the player's head (the stick points up and away).

    PP = PoseProblem(S, bow_h, x_grip, free={1: target_xyz}, contact=None)    # S = static_export.Scene
    x, rep = PP.solve(seed=0)                                                  # x (6,) = wrist offset from the first target + rotation vector
    W, Hm = PP.pose(x)
Everything is in the performer's space (x = left, y = back, z = up). Instrument frame helpers: s along the string (nut -> bridge), w across (+ = the player's left), n out of the face.
"""
import sys, pathlib, json, time
sys.dont_write_bytecode = True
import numpy as np
from scipy.optimize import differential_evolution, minimize
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import cello_lib as CL, bow as BW, left_hand as LH
from cello_lib import AR, HD, CFG, deg, rad, Y

FIST = np.array([0.35, 0.55, 0.55, 0.55, 0.5])      # the arco bow hold (play3.build's curl)
FN = AR.FINGERS


def curl_q(c=FIST):
    """curls (5,) -> joint angles q (5,3) in the finger rig's own channels (matches rig.hand_bones within 0.8 mm at the tips)"""
    q = np.zeros((5, 3))
    for i in range(1, 5): q[i] = [deg(1.35 * c[i]), 0.0, deg(1.55 * c[i])]
    q[0] = [deg(1.35 * 0.6 * c[0]), 0.0, deg(1.55 * 0.6 * c[0])]
    return q


def seg_sdf(p, a, b, r):
    ab = b - a; t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1); return np.linalg.norm(p - (a + t[..., None] * ab), axis=-1) - r


class Grip:
    """the arco grip in the hand frame: bow direction dh, grip point g, the grip's position along the bow sg"""
    def __init__(self, C, x):
        self.x = np.asarray(x, float); self.dh, self.uh = BW.grip_axes(self.x[0], self.x[1]); self.g = self.x[4:7].copy(); self.sg = Y["bow"]["grip_from_hair_start"] * C.bow_scale; self.hair = C.hair
        self.Fh = np.stack([self.dh, self.uh, np.cross(self.dh, self.uh)], 1)

    def bow_pts(self, W, Hm, n=9, l0=0.0, l1=None):
        """points along the bow at hair positions l (m from the frog end): (S, n, 3); W (S,3), Hm (S,3,3)"""
        l1 = self.hair if l1 is None else l1; l = np.linspace(l0, l1, n); loc = self.g[None] + (l - self.sg)[:, None] * self.dh[None]
        return np.einsum("sij,nj->sni", Hm, loc) + W[:, None, :]

    def bow_ends(self, W, Hm):
        p = self.bow_pts(W, Hm, 2); return p[:, 0], p[:, 1]

    def axis_world(self, Hm): return np.einsum("sij,j->si", Hm, self.dh)


class PoseProblem:
    """see the module docstring. free = {digit: target (3,) world}; contact = (p_h (3,) in the hand frame, nu_h (3,) outward direction of that hand point, target (3,), nu_surf (3,) the surface's outward normal) for a knuckle knock."""
    def __init__(self, S, bow_h, x_grip, free=None, contact=None, clear_board=0.004, prefer=None, tip_up=0.0, ref_R=None, ref_deg=35.0):
        self.S, self.h = S, bow_h; self.C, self.P, self.rig, self.H = S.C, S.P, S.rig[bow_h], S.H[bow_h]; self.G = Grip(self.C, x_grip)
        self.free = {int(k): np.asarray(v, float) for k, v in (free or {}).items()}; self.contact = contact; self.clear_board = clear_board; self.prefer = prefer
        self.q_fist = curl_q(); self.sol = [s for s in self.C.solids() if s["name"] != "endpin"]; self.sol_all = self.C.solids()
        self.ref_R, self.ref_deg = ref_R, ref_deg; self.anchor = (list(self.free.values())[0] if self.free else contact[2]).copy(); self.tip_up = tip_up
        self.bodycaps = [(n, a, b, r) for n, a, b, r in self.P.body_caps if not n.startswith(("thigh", "shin", "foot", "pelvis"))]

    def pose(self, X):
        """X (6,S) -> W (S,3), Hm (S,3,3)"""
        X = np.asarray(X, float); return self.anchor[None] + X[:3].T, AR.rv(X[3:].T)

    def fingers(self, W, Hm):
        S = len(W); q = np.repeat(self.q_fist[None], S, 0); miss = np.zeros((S, 5))
        for i, tg in self.free.items():
            p = np.einsum("sji,sj->si", Hm, tg[None] - W); q[:, i], miss[:, i] = self.H.ik(i, p)
        return q, miss

    def evaluate(self, X, detail=False):
        W, Hm = self.pose(X); S = len(W); q, miss = self.fingers(W, Hm); J = LH.finger_world(self.H, Hm, W, q); cost = np.zeros(S)
        for i in self.free:                                                                  # the free digits' tips on their targets and well inside their joint ranges
            m = miss[:, i] * 1000; cost += np.maximum(0, m - 0.5) ** 2
            mg = np.stack([LH.margins(self.H, q[s]) for s in range(S)])[:, i]; cost += (np.maximum(0, 12.0 - mg) ** 2).sum(1) * 0.3
        if self.contact is not None:
            p_h, nu_h, tg, nu_s = self.contact; pw = np.einsum("sij,j->si", Hm, p_h) + W; d = np.linalg.norm(pw - tg[None], axis=-1) * 1000; cost += d ** 2 * 0.5
            nuw = np.einsum("sij,j->si", Hm, nu_h); cost += (np.maximum(0, 0.8 + nuw @ nu_s) * 30) ** 2
        # the hand's capsule and the curled digits vs the cello (the free digits touch the strings: skipped); the hand clears the board by clear_board
        cap = CFG["capsules"]["hand"]; y = Hm[:, :, 1]; pts = np.stack([W + y * cap["len"] * u for u in np.linspace(0, 1, 7)], 1); pen = np.zeros(S)
        for so in self.sol:
            d = self.C.sdf(pts, so) - cap["r"]; pen = np.maximum(pen, (self.clear_board - d).max(-1))
        cost += (np.maximum(0, pen * 1000) ** 2) * 0.5
        for i in range(5):
            if i in self.free: continue
            for k in (1, 2, 3):
                for so in self.sol: cost += (np.maximum(0, (0.004 - (self.C.sdf(J[:, i, k], so) - HD.FC["radius"])) * 1000) ** 2) * 0.3
        # the bow: clear of the cello, the neck, the player's head and chest
        bp = self.G.bow_pts(W, Hm, 9); bpen = np.zeros(S)
        for so in self.sol: bpen = np.maximum(bpen, (0.035 - (self.C.sdf(bp, so) - Y["bow"]["stick_radius"])).max(-1))
        for n, a, b, r in self.bodycaps: bpen = np.maximum(bpen, (0.05 - seg_sdf(bp, a, b, r)).max(-1))
        cost += (np.maximum(0, bpen * 1000) ** 2) * 0.3
        d_ax = self.G.axis_world(Hm); cost += 30.0 * np.maximum(0, 0.35 - d_ax[:, 2]) ** 2                      # the stick points up and away (z of its direction)
        if self.ref_R is not None:                                                            # stay near the arco hold's orientation: the switch is a slerp between the two, and a slerp across a large turn leaves the arm's pronation / wrist range
            ang = deg(np.arccos(np.clip((np.einsum("sij,ij->s", Hm, self.ref_R) - 1) / 2, -1, 1))); cost += (np.maximum(0, ang - self.ref_deg) ** 2) * 0.4
        if self.prefer is not None: cost += self.prefer(W, Hm, q)
        # the arm: reach, pronation, wrist ellipse, joint limits, forearm and upper arm clear of the cello (the board included) and the body
        pr, apen = CL.probe_each(self.rig, self.C, self.P, W, Hm, skip=("endpin",))
        v = np.concatenate([np.maximum(0, pr["ratio"] - 0.97)[:, None] * 100, pr["pron_excess"][:, None], (np.maximum(0, np.sqrt(pr["ellipse"]) - 0.9) * 40)[:, None]] + [a[:, None] for a in pr["limit_excess"].values()], 1)
        cost += 4.0 * v.max(1) ** 2 * 0.2 + v.sum(1) + (np.maximum(0, apen * 1000 - 3.0) ** 2) * 0.5; cost += 0.6 * np.maximum(0, np.sqrt(pr["ellipse"]) - 0.6) + 0.02 * np.maximum(0, np.abs(pr["pron"]) - 40) + 0.08 * np.maximum(0, np.abs(pr["pron"]) - 60) ** 2 + 800.0 * np.maximum(0, np.sqrt(pr["ellipse"]) - 0.85) ** 2
        if detail: return cost, dict(W=W, Hm=Hm, q=q, miss=miss, J=J, pr=pr, apen=apen, hand_pen=pen, bow_pen=bpen)
        return cost

    def solve(self, seed=0, maxiter=70, pop=32, x0=None, box=0.22):
        bounds = [(-box, box)] * 3 + [(-3.14, 3.14)] * 3; f1 = lambda y: float(self.evaluate(np.asarray(y, float)[:, None])[0])
        if x0 is None:
            r = differential_evolution(lambda X: self.evaluate(X), bounds, popsize=pop, maxiter=maxiter, seed=seed, tol=1e-7, polish=False, vectorized=True, updating="deferred", mutation=(0.4, 0.9), recombination=0.8); x, fx = r.x, r.fun
        else: x = np.asarray(x0, float); fx = f1(x)
        for _ in range(4):
            m = minimize(f1, x, method="Nelder-Mead", options=dict(maxiter=500, xatol=1e-5, fatol=1e-6))
            if m.fun < fx - 1e-9: x, fx = m.x, m.fun
            else: break
        return x, float(fx), self.report(x)

    def report(self, x):
        cost, D = self.evaluate(np.asarray(x, float)[:, None], detail=True); pr = D["pr"]
        d_ax = self.G.axis_world(D["Hm"])[0]; p0, p1 = self.G.bow_ends(D["W"], D["Hm"])
        out = dict(cost=float(cost[0]), contact_mm=(round(float(np.linalg.norm(np.einsum('ij,j->i', D['Hm'][0], self.contact[0]) + D['W'][0] - self.contact[2]) * 1000), 2) if self.contact is not None else None), ref_deg=(round(float(deg(np.arccos(np.clip((np.einsum('ij,ij->', D['Hm'][0], self.ref_R) - 1) / 2, -1, 1)))), 1) if self.ref_R is not None else None), miss_mm={FN[i]: round(float(D["miss"][0, i] * 1000), 2) for i in self.free}, hand_pen_mm=round(float(D["hand_pen"][0] * 1000), 1), bow_pen_mm=round(float(D["bow_pen"][0] * 1000), 1), arm_pen_mm=round(float(D["apen"][0] * 1000), 1),
                   bow_dir=[round(float(v), 2) for v in d_ax], tip=[round(float(v), 3) for v in p1[0]], frog=[round(float(v), 3) for v in p0[0]])
        for k in ("ratio", "pron", "flex", "dev", "elbow", "sh_flex", "sh_abd", "sh_twist", "swivel"): out["arm_" + k] = round(float(pr[k][0]), 2)
        out["arm_ellipse"] = round(float(np.sqrt(pr["ellipse"][0])), 3); out["arm_limit_excess"] = {k: round(float(v[0]), 2) for k, v in pr["limit_excess"].items()}
        if self.free: out["q_free"] = {FN[i]: [round(float(v), 1) for v in D["q"][0, i]] for i in self.free}
        return out
