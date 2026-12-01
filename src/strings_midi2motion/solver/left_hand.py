#!/usr/bin/env python3
"""left_hand.py: test 1 of the strings lab round 2: can the android's left hand stop a cello string? (STATIC: a posture, no motion planner.)

Four fingertips on the D string at consecutive semitones (index, middle, ring, little), the thumb behind the neck, run through the rig's own per-digit IK
(`Hand.ik`, damped least squares, joint limits clamped). The only free thing is where the hand is: the wrist position and orientation (6 numbers) are searched
(differential evolution, vectorised: one IK call per generation) so that the arm can take it (reach, forearm pronation, wrist ellipse, shoulder/elbow limits,
probed with the rig's own analytic arm), no phalanx goes through the neck or fingerboard, and no two fingers collide. The score is then read off the best pose.

    python tools/left_hand.py                  # the case table -> out/static/left_cases_v001.json (+ a printed table)
"""
import json, pathlib, sys, time
sys.dont_write_bytecode = True
import numpy as np
HERE = pathlib.Path(__file__).resolve().parent; sys.path.insert(0, str(HERE))
import cello_lib as CL
from cello_lib import AR, HD, CFG, deg, rad
from scipy.optimize import differential_evolution

FN = AR.FINGERS; DIG = {"index": 1, "middle": 2, "ring": 3, "little": 4}
PAD_MAX = 55.0; THUMB_MAX = 70.0      # [mine]: a cellist's fingertip comes down within about 45-60 deg of the board normal (a flatter finger mutes the string)
FC = HD.FC; LIM = FC["limits"]; RF_ = FC["radius"]; PM = CFG["penetration_mm"] / 1000


def hard_limits(H):
    """lo, hi (5,3) and the abduction narrowing: the rig's own table"""
    return H.lo, H.hi


def margins(H, q):
    """q (5,3) deg -> per digit, per channel: distance to the nearest hard limit (deg) [flexion MCP, abduction, PIP] (DIP follows the PIP by the 2/3 coupling: its limit 67 = 2/3 x 100 is the PIP's)"""
    out = np.zeros((5, 3))
    for i in range(5):
        lo, hi = H.lo[i].copy(), H.hi[i].copy()
        if i > 0: s = float(H.abd_scale(q[i, 0])); lo[1] *= s; hi[1] *= s
        out[i] = np.minimum(q[i] - lo, hi - q[i])
    return out


def rot_from_rv(rv): return AR.rv(rv)


def finger_world(H, Hm, W, q):
    """joints in world: Hm (S,3,3), W (S,3), q (S,5,3) -> (S,5,4,3)"""
    J, _ = H.fk(q); return np.einsum("sij,sdkj->sdki", Hm, J) + W[:, None, None, :]


def phalanx_pairs(J):
    return [(i, J[:, i, k], J[:, i, k + 1]) for i in range(5) for k in range(3)]


class Case:
    def __init__(self, scale, semis, name, string=2, placement=None, lean=None, turn=0.0, scene=None, hand="L"):
        self.scale = scale; self.semis = list(semis); self.name = name; self.string = string
        if scene is None: self.C = CL.Cello(scale, **(placement or {})); self.P = CL.Player(self.C, lean=lean, turn=turn); self.rig = AR.ArmRig(self.P.chest_T, self.P.caps, hand); self.H = HD.Hand(hand)
        else: self.C, self.P, self.rig, self.H = scene.C, scene.P, scene.rig[hand], scene.H[hand]
        C = self.C
        self.s_stop = C.stop_s(np.array(self.semis, float)); self.tip_world = {}
        for d, s in zip(("index", "middle", "ring", "little"), self.s_stop):
            w, n = C.string_wn(string, s); self.tip_world[d] = C.pt(s, w, n + C.r_str + 0.004)       # the tail of the distal phalanx 4 mm outside the string's top: the pad is on the string (the finger radius is 7 mm) [mine]
        s_th = float(np.mean(self.s_stop[1:3])); self.s_thumb = s_th; self.thumb_world = C.pt(s_th, 0.0, C.neck_back_n(s_th) - 0.004)
        self.targets = np.stack([self.thumb_world] + [self.tip_world[d] for d in ("index", "middle", "ring", "little")])     # (5,3) in the digit order of the rig (thumb, index, middle, ring, pinky)
        self.sol = C.solids(); self.fb = next(s for s in self.sol if s["name"] == "fingerboard"); self.neck = next(s for s in self.sol if s["name"] == "neck")
        self.span_mm = float((self.s_stop[3] - self.s_stop[0]) * 1000); self.gap_mm = [float(x * 1000) for x in np.diff(self.s_stop)]

    # ---- the evaluator (batched over S candidate hand poses)
    def pose(self, X):
        """X (6,S): wrist offset from the stops' centre (m) and a rotation vector (rad) -> W (S,3), Hm (S,3,3)"""
        c = self.C.pt(float(np.mean(self.s_stop)), *self.C.string_wn(self.string, float(np.mean(self.s_stop)))); W = c[None] + X[:3].T; return W, rot_from_rv(X[3:].T)

    def pad_angles(self, J):
        """angle (deg) between each digit's last phalanx direction and the board normal it should press against (fingers: -n, thumb: +n, since it presses the neck's back from behind): (S,5)"""
        d = J[:, :, 3] - J[:, :, 2]; d = d / (np.linalg.norm(d, axis=-1, keepdims=True) + 1e-12); n = self.C.n_hat
        c = d @ n; c = np.concatenate([c[:, :1], -c[:, 1:]], 1); return deg(np.arccos(np.clip(c, -1, 1)))

    def fingers(self, W, Hm):
        S = len(W); q = np.zeros((S, 5, 3)); miss = np.zeros((S, 5))
        for i in range(5):
            p = np.einsum("sji,sj->si", Hm, self.targets[i][None] - W); q[:, i], miss[:, i] = self.H.ik(i, p)
        return q, miss

    def evaluate(self, X, detail=False):
        W, Hm = self.pose(X); q, miss = self.fingers(W, Hm); S = len(W); J = finger_world(self.H, Hm, W, q); pr, apen = CL.probe_each(self.rig, self.C, self.P, W, Hm)
        # fingertip misses (mm), squared; the thumb is allowed 3 mm, the fingers 1
        m = miss * 1000; cost = (np.maximum(0, m[:, 1:] - 0.5) ** 2).sum(1) + (np.maximum(0, m[:, 0] - 2.0) ** 2)
        # joint margins: stay >= 2 deg inside the hard limits (a pose AT a limit has no slack to move)
        mg = np.stack([margins(self.H, q[s]) for s in range(S)]); cost += (np.maximum(0, 2.0 - mg) ** 2).sum((1, 2)) * 0.5
        # finger x finger (different digits, same hand), as fchecks.py
        segs = phalanx_pairs(J); dep = np.zeros(S)
        for x in range(len(segs)):
            for y in range(x + 1, len(segs)):
                if segs[x][0] == segs[y][0]: continue
                if x % 3 == 0 and y % 3 == 0 and min(segs[x][0], segs[y][0]) > 0: continue
                d, _, _ = AR.seg_seg(segs[x][1], segs[x][2], segs[y][1], segs[y][2]); dep = np.maximum(dep, 2 * RF_ - 0.002 - d)
        cost += (np.maximum(0, dep * 1000 - 1.0) ** 2) * 2
        # phalanges x fingerboard and neck (knuckles, PIP, DIP, the middle of the last phalanx: not the tip, which is the contact)
        pen = np.zeros(S)
        for i in range(5):
            pts = [J[:, i, 0], J[:, i, 1], J[:, i, 2], 0.5 * (J[:, i, 2] + J[:, i, 3])]
            for p in pts:
                d1 = self.C.sdf(p, self.fb) - RF_; d2 = self.C.sdf(p, self.neck) - RF_
                if i > 0: pen = np.maximum(pen, -np.minimum(d1, d2))
        cost += (np.maximum(0, pen * 1000 - 1.0) ** 2) * 2
        # pad orientation (the rig does not control it, so it is a test condition): each finger's last phalanx points into the board within PAD_MAX deg of the board normal; the thumb's points at the neck's back within THUMB_MAX deg
        ang = self.pad_angles(J); cost += (np.maximum(0, ang[:, 1:] - PAD_MAX) ** 2).sum(1) * 0.3 + np.maximum(0, ang[:, 0] - THUMB_MAX) ** 2 * 0.3
        # the wrist and the palm must not be inside the neck either
        wp = np.maximum(0, -(np.minimum(self.C.sdf(W, self.neck), self.C.sdf(W, self.fb)) - 0.02)); cost += (wp * 1000) ** 2 * 0.05
        # the arm
        v = np.concatenate([np.maximum(0, pr["ratio"] - 0.97)[:, None] * 100, pr["pron_excess"][:, None], (np.maximum(0, np.sqrt(pr["ellipse"]) - 1.0) * 40)[:, None]] + [a[:, None] for a in pr["limit_excess"].values()], 1)
        cost += 4.0 * v.max(1) ** 2 * 0.2 + v.sum(1) + (np.maximum(0, apen * 1000 - 3.0) ** 2) * 0.5
        cost += 0.6 * np.maximum(0, np.sqrt(pr["ellipse"]) - 0.7) + 0.02 * np.maximum(0, np.abs(pr["pron"]) - 40)      # a light pull toward comfort
        if detail: return cost, dict(W=W, Hm=Hm, q=q, miss=miss, J=J, pr=pr, margin=mg, ff=dep, pen=pen)
        return cost

    def solve(self, seed=0, maxiter=160, pop=36):
        c = self.C.pt(float(np.mean(self.s_stop)), *self.C.string_wn(self.string, float(np.mean(self.s_stop))))
        # the box for the wrist: around the stops' centre, mostly on the player's side of the neck; the orientation: the whole ball
        sh = np.array([0.175, 0.0, 1.0]) - c; bounds = [(-0.30, 0.30)] * 3 + [(-3.14, 3.14)] * 3
        r = differential_evolution(lambda X: self.evaluate(X), bounds, popsize=pop, maxiter=maxiter, seed=seed, tol=1e-7, polish=False, vectorized=True, updating="deferred", mutation=(0.4, 0.9), recombination=0.8)
        from scipy.optimize import minimize          # a local polish of the best pose: the DE's population stalls a millimetre or two short
        f1 = lambda x: float(self.evaluate(np.asarray(x, float)[:, None])[0]); x = r.x; fx = r.fun
        for _ in range(3):
            m = minimize(f1, x, method="Nelder-Mead", options=dict(maxiter=500, xatol=1e-5, fatol=1e-6))
            if m.fun < fx - 1e-9: x, fx = m.x, m.fun
            else: break
        r.x, r.fun = x, fx
        return r

    def report(self, x):
        cost, D = self.evaluate(np.asarray(x, float)[:, None], detail=True); q = D["q"][0]; pr = D["pr"]; mg = D["margin"][0]
        names = ["mcp", "abd", "pip"]; out = dict(case=self.name, scale=self.scale, semitones=self.semis, finger_gaps_mm=[round(g, 1) for g in self.gap_mm], span_1_to_4_mm=round(self.span_mm, 1), cost=float(cost[0]), x=[float(v) for v in x], digits={})
        for i, fn in enumerate(FN):
            j = int(np.argmin(mg[i])); out["digits"][fn] = dict(miss_mm=round(float(D["miss"][0, i] * 1000), 2), q_deg=[round(float(v), 1) for v in q[i]], min_margin_deg=round(float(mg[i, j]), 1), at_limit=names[j] if i else ["cmc_flex", "cmc_abd", "mcp"][j])
        for k in ("ratio", "pron", "flex", "dev", "ellipse", "sh_flex", "sh_abd", "sh_twist", "elbow", "swivel", "clav_elev"): out["arm_" + k] = round(float(pr[k][0]) if k != "ellipse" else float(np.sqrt(pr[k][0])), 3)
        ang = self.pad_angles(D["J"])[0]; out["pad_angle_deg"] = {fn: round(float(ang[i]), 1) for i, fn in enumerate(FN)}; out["finger_finger_pen_mm"] = round(float(D["ff"][0] * 1000), 2); out["finger_board_pen_mm"] = round(float(D["pen"][0] * 1000), 2)
        out["arm_limit_excess_deg"] = {k: round(float(v[0]), 2) for k, v in pr["limit_excess"].items()}; out["pron_excess_deg"] = round(float(pr["pron_excess"][0]), 2)
        return out, D


FRAMES = {"normal_1st": [2, 3, 4, 5], "normal_4th": [7, 8, 9, 10], "extended_1st": [2, 3, 4, 6], "extended_4th": [7, 8, 9, 11]}


def run_table(scales=(1.0, 0.93, 0.85, 0.75), frames=("normal_1st", "normal_4th", "extended_1st"), seeds=(0, 1), maxiter=140, verbose=True):
    rows = []; t0 = time.time()
    for sc in scales:
        for fr in frames:
            case = Case(sc, FRAMES[fr], f"{fr}@{sc}"); best = None
            for sd in seeds:
                r = case.solve(seed=sd, maxiter=maxiter)
                if best is None or r.fun < best.fun: best = r
            rep, D = case.report(best.x); rows.append(rep)
            if verbose:
                d = rep["digits"]; print(f"{fr:13s} scale {sc:4.2f} gaps {rep['finger_gaps_mm']} cost {rep['cost']:8.1f} miss(mm) T{d['thumb']['miss_mm']:5.1f} I{d['index']['miss_mm']:5.1f} M{d['middle']['miss_mm']:5.1f} R{d['ring']['miss_mm']:5.1f} P{d['pinky']['miss_mm']:5.1f}  "
                                          f"min margin {min(v['min_margin_deg'] for v in d.values()):5.1f}  ratio {rep['arm_ratio']:.2f} pron {rep['arm_pron']:5.0f} ell {rep['arm_ellipse']:.2f}  ff {rep['finger_finger_pen_mm']:.1f} fb {rep['finger_board_pen_mm']:.1f}  [{time.time() - t0:.0f}s]", flush=True)
    return rows
