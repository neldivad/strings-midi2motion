#!/usr/bin/env python3
"""cello_lib.py: the cello as data (cello.yaml) placed on the wrapped android rig's seated body, plus the batched probes the two static tests use.

Imports the android rig vendored in strings_midi2motion/rig (arm_rig, body_rig, fingers/hand), copied unchanged from the wrapped rig-foundations lab.

    C  = Cello(scale)                    # the instrument placed against the player, world = the performer's space (x = left, y = back, z = up, faces -y)
    C.string_pt(i, s)                    # a point on string i (0 C .. 3 A) at distance s from the nut
    C.stop_s(k)                          # distance from the nut of a stop k semitones above the open string
    P  = Player(C)                       # seated body: trunk, legs, chest transform, capsules
    probe(rig, W, Hm)                    # batched arm probe: reach ratio, pronation, wrist ellipse, shoulder angles (clavicle neutral)
"""
import pathlib, sys
sys.dont_write_bytecode = True
import numpy as np, yaml

from paths import DATA
RF = pathlib.Path(__file__).resolve().parents[1] / "rig"          # the vendored android rig (was the wrapped lab, read by path)
sys.path.insert(0, str(RF)); sys.path.insert(0, str(RF / "fingers"))
import arm_rig as AR
import body_rig as BR
import hand as HD
from arm_rig import CFG, HZ, unit, dot, rad, deg

Y = yaml.safe_load(open(DATA / "cello.yaml"))
FWD = np.array([0, -1.0, 0]); UP = np.array([0, 0, 1.0])
STR = {"C": 0, "G": 1, "D": 2, "A": 3}


def cross(a, b): return np.cross(a, b)
def lerp(a, b, t): return a + (b - a) * t


class Cello:
    def __init__(self, scale=1.0, **over):
        self.scale = float(scale); k = self.scale; P = dict(Y["player"]); P.update(over); self.P = P; S = Y["string"]; N = Y["neck"]; B = Y["body"]
        self.L = S["length"] * k; self.sp_nut = S["spacing_nut"] * k; self.sp_br = S["spacing_bridge"] * k; self.r_str = S["radius"]
        self.arch_nut = np.array(S["arch_nut"]) * k; self.arch_br = np.array(S["arch_bridge"]) * k; self.open_midi = [s["open_midi"] for s in S["list"]]; self.ids = [s["id"] for s in S["list"]]
        self.fb_len = N["fingerboard_length"] * k; self.heel_s = N["heel_s"] * k; self.gap_nut = N["gap_nut"] * k; self.gap_end = N["gap_end"] * k
        self.depth_nut = N["depth_nut"] * k; self.depth_heel = N["depth_heel"] * k; self.fb_w0 = N["fingerboard_width_nut"] * k; self.fb_w1 = N["fingerboard_width_end"] * k
        self.fb_th = N["fingerboard_thickness"] * k; self.neck_w0 = N["width_back_nut"] * k; self.neck_w1 = N["width_back_heel"] * k
        self.body_len = B["length"] * k; self.body_end = self.heel_s + self.body_len; self.top_n = B["top_apex_n"] * k; self.depth = B["depth"] * k; self.n_c = self.top_n - self.depth / 2
        self.bow_scale = 0.5 + 0.5 * k; self.bow_len = Y["bow"]["length"] * self.bow_scale; self.hair = Y["bow"]["hair_length"] * self.bow_scale
        self.contact_from_bridge = Y["bridge"]["contact_from_bridge"] * k
        # ---- the frame: the string axis leans back (tilt) and to the player's left (lean); s runs nut -> bridge -> endpin
        t, l = rad(P["tilt_back_deg"]), rad(P["lean_left_deg"]); a_up = np.array([np.sin(l) * np.cos(t), np.sin(t), np.cos(l) * np.cos(t)])
        self.s_hat = -a_up; w = np.array([1.0, 0, 0]) - self.s_hat * self.s_hat[0]; self.w_hat = unit(w)          # + w = the player's left (the C-string side, [mine]); the A string is on his right
        self.n_hat = cross(self.s_hat, self.w_hat)
        assert self.n_hat[1] < 0 and self.n_hat[2] > 0, "n must face forward and up"
        self.mirror = bool(P.get("mirror", False))
        if self.mirror:            # a left-handed player: the whole instrument reflected across the body's midline (x -> -x); the strings, the bouts and the bow's side all follow
            Mx = np.array([-1.0, 1.0, 1.0]); self.s_hat, self.w_hat, self.n_hat = self.s_hat * Mx, self.w_hat * Mx, self.n_hat * Mx; P = dict(P); P["bridge_x"] = -P["bridge_x"]; self.P = P
        # ---- anchor = the bridge's centre (x, z given: the bow arm's level is the player's first concern; a smaller cello gets a longer endpin and a lower nut);
        #      y from the chest: the back plate touches the chest capsule (front at y = -0.105) at the sternum height
        z_c = P.get("chest_z", 0.915); n_back = self.n_c - self.depth / 2; chest_front = P.get("chest_front_y", -0.105) - P["back_gap"]; xa, za = P["bridge_x"], P["bridge_z"]
        s_star = self.L + (z_c - za - n_back * self.n_hat[2]) / self.s_hat[2]; ya = chest_front - (s_star - self.L) * self.s_hat[1] - n_back * self.n_hat[1]
        self.nut = np.array([xa, ya, za]) - self.L * self.s_hat; self.chest_s = float(s_star)
        # ---- endpin: the socket at the bottom edge on the body's centre line; the rod runs on to the floor
        self.button = self.pt(self.body_end + Y["endpin"]["button"] * k, 0.0, self.n_c); t_ = -self.button[2] / self.s_hat[2]
        self.endpin_tip = self.button + self.s_hat * t_; self.endpin_ext = float(t_)
        self.seat = dict(c=P["seat"]["c"], top_z=P["seat"]["top_z"], size=P["seat"]["size"], h=P["seat"]["top_z"])

    # ---- frame
    def pt(self, s, w=0.0, n=0.0):
        s = np.asarray(s, float); return self.nut + s[..., None] * self.s_hat + np.asarray(w, float)[..., None] * self.w_hat + np.asarray(n, float)[..., None] * self.n_hat

    def to_inst(self, p):
        d = np.asarray(p, float) - self.nut; return np.stack([d @ self.s_hat, d @ self.w_hat, d @ self.n_hat], -1)

    def string_wn(self, i, s):
        """string i (0 C .. 3 A) at distance s from the nut -> (w, n) in the instrument frame (the strings fan from the nut spacing to the bridge spacing)"""
        u = np.asarray(s, float) / self.L; off = 1.5 - i      # C = +1.5 spacings (the player's left), A = -1.5
        w = off * lerp(self.sp_nut, self.sp_br, u); n = lerp(self.arch_nut[i], self.arch_br[i], u); return w, n

    def string_pt(self, i, s):
        w, n = self.string_wn(i, s); return self.pt(s, w, n)

    def stop_s(self, k):
        """distance from the nut of the stop k semitones above the open string (equal temperament)"""
        return self.L * (1.0 - 2.0 ** (-np.asarray(k, float) / 12.0))

    def fb_n(self, s):
        """the fingerboard's top surface n at distance s from the nut (it falls away from the strings toward the bridge)"""
        return -(self.gap_nut + (self.gap_end - self.gap_nut) * np.clip(np.asarray(s, float) / self.fb_len, 0, 1.2))

    def neck_back_n(self, s):
        return -(self.depth_nut + (self.depth_heel - self.depth_nut) * np.clip(np.asarray(s, float) / self.heel_s, 0, 1.0))

    def neck_back_pt(self, s, w=0.0): return self.pt(s, w, self.neck_back_n(s))

    # ---- solids (world): ellipsoids {c, R (cols s,w,n), half}, boxes, capsules
    def solids(self):
        k = self.scale; B = Y["body"]; R = self.R_solid(); out = []
        for nm, e in B["ellipsoids"].items():
            out.append(dict(name=f"body_{nm}", kind="ellipsoid", c=self.pt(e["c_s"] * k, 0.0, self.n_c), R=R, half=np.array(e["half"]) * k))
        wst = B["waist"]; s0, s1 = wst["s0"] * k, wst["s1"] * k
        out.append(dict(name="body_waist", kind="box", c=self.pt((s0 + s1) / 2, 0.0, self.n_c), R=R, half=np.array([(s1 - s0) / 2, wst["half_w"] * k, wst["half_n"] * k])))
        fb_c = (self.fb_len) / 2; out.append(dict(name="fingerboard", kind="box", c=self.pt(fb_c, 0.0, -(self.gap_end + self.gap_nut) / 2 - self.fb_th / 2), R=R, half=np.array([fb_c, (self.fb_w0 + self.fb_w1) / 4, self.fb_th / 2])))
        out.append(dict(name="neck", kind="capsule", a=self.pt(0.0, 0.0, -0.5 * (self.depth_nut)), b=self.pt(self.heel_s, 0.0, -0.5 * (self.depth_heel)), r=0.5 * (self.neck_w0 + self.neck_w1) / 2 * 0.9))
        out.append(dict(name="pegbox", kind="capsule", a=self.pt(0.0, 0.0, -0.01 * self.scale), b=self.pt(-0.13 * self.scale, 0.0, -0.01 * self.scale), r=0.035 * self.scale))
        out.append(dict(name="endpin", kind="capsule", a=self.button, b=self.endpin_tip, r=0.004))
        return out

    def R_solid(self):
        """the solids' axes as a proper rotation (a mirrored cello flips the sign of w: every solid is symmetric about it)"""
        R = np.stack([self.s_hat, self.w_hat, self.n_hat], 1); return R if np.linalg.det(R) > 0 else np.stack([self.s_hat, -self.w_hat, self.n_hat], 1)

    def export_instrument(self):
        r6 = lambda a: [round(float(x), 5) for x in np.asarray(a).reshape(-1)]
        body = []
        for s in self.solids():
            if s["kind"] == "capsule": body.append(dict(kind="capsule", name=s["name"], a=r6(s["a"]), b=r6(s["b"]), r=round(float(s["r"]), 5)))
            else:
                from scipy.spatial.transform import Rotation as Rot
                q = Rot.from_matrix(s["R"]).as_quat(); q = [q[3], q[0], q[1], q[2]]      # scipy gives x, y, z, w; the page reads [w, x, y, z]
                body.append(dict(kind=s["kind"], name=s["name"], c=r6(s["c"]), **({"axes": r6(s["half"])} if s["kind"] == "ellipsoid" else {"size": r6(2 * s["half"])}), q=r6(q)))
        strings = [dict(id=self.ids[i], nut=r6(self.string_pt(i, 0.0)), bridge=r6(self.string_pt(i, self.L)), open_midi=self.open_midi[i]) for i in range(4)]
        neck = dict(nut=r6(self.pt(0.0, 0.0, 0.0)), heel=r6(self.pt(self.heel_s, 0.0, 0.0)), width_nut=round(self.fb_w0, 5), width_heel=round(lerp(self.fb_w0, self.fb_w1, self.heel_s / self.fb_len), 5))
        return dict(scale=self.scale, endpin=[r6(self.endpin_tip), r6(self.button)], endpin_extension=round(self.endpin_ext, 4), body=body, neck=neck, fingerboard_end=r6(self.pt(self.fb_len, 0.0, 0.0)), strings=strings,
                    seat=dict(c=[self.seat["c"][0], self.seat["c"][1], self.seat["top_z"]], h=self.seat["top_z"]), bow_length=round(self.bow_len, 4), bow_hair=round(self.hair, 4), source="cello.yaml")

    # ---- signed distance to solids (negative inside); used for the collision pass
    def sdf(self, p, solid):
        p = np.asarray(p, float)
        if solid["kind"] == "capsule":
            a, b = solid["a"], solid["b"]; ab = b - a; t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1); return np.linalg.norm(p - (a + t[..., None] * ab), axis=-1) - solid["r"]
        q = (p - solid["c"]) @ solid["R"]
        if solid["kind"] == "box":
            d = np.abs(q) - solid["half"]; return np.linalg.norm(np.maximum(d, 0), axis=-1) + np.minimum(d.max(-1), 0)
        z = q / solid["half"]; return (np.linalg.norm(z, axis=-1) - 1.0) * solid["half"].min()      # an ellipsoid's approximate distance (exact on a sphere)


def cello_caps(C):
    """the cello's body as capsules for the arm planner and the C-COL-1 check: rows of capsules across the width (axis along w) that approximate the bouts and the waist"""
    k = C.scale; B = Y["body"]; out = []
    def row(name, c_s, half_s, half_w, half_n, fr=(-0.7, 0.0, 0.7)):
        for j, f in enumerate(fr):
            ds = f * half_s; hw = half_w * np.sqrt(max(0.0, 1 - f * f)); r = half_n; l = max(0.0, hw - r); out.append((f"cello_{name}{j}", C.pt(c_s + ds, -l, C.n_c), C.pt(c_s + ds, l, C.n_c), r))
    e = B["ellipsoids"]; row("upper", e["upper"]["c_s"] * k, e["upper"]["half"][0] * k, e["upper"]["half"][1] * k, e["upper"]["half"][2] * k); row("lower", e["lower"]["c_s"] * k, e["lower"]["half"][0] * k, e["lower"]["half"][1] * k, e["lower"]["half"][2] * k)
    w = B["waist"]; s0, s1 = w["s0"] * k, w["s1"] * k; row("waist", (s0 + s1) / 2, (s1 - s0) / 2, w["half_w"] * k, w["half_n"] * k, fr=(-0.8, 0.0, 0.8)); return out


class Player:
    """the seated android: trunk at a fixed lean, legs on the floor with the knees splayed around the cello, the chest transform and the body capsules"""
    def __init__(self, C, lean=None, turn=0.0, side=0.0):
        P = C.P; self.C = C; top = P["seat"]["top_z"]; dz = top + 0.095 - 0.93; root = np.array([0.0, 0.0, dz])
        self.body = BR.Body(True, root); self.body.pivot = np.array([0.0, 0.02, top + 0.025]) - root
        lean = P["trunk_lean_deg"] if lean is None else lean; z1 = np.zeros(1)
        K = self.body.trunk(dict(lean=z1 + lean, side=z1 + side, turn=z1 + turn, shift=np.zeros((1, 3)), nod=z1, tilt=z1, look=z1)); self.T = {b: m[0] for b, m in K["T"].items()}; self.trunk_ch = {k: float(v[0]) for k, v in K["ch"].items()}
        self.legs = {}; self.feet = {}
        for s in "LR":
            sg = 1.0 if s == "L" else -1.0; ball = np.array([sg * P["feet_x"], P["feet_y"], 0.035]); hinge = ball + np.array([0, 0.16, -0.035])
            f = self.body.foot_on_board(s, hinge, np.zeros(1), np.zeros(1), turnout_deg=P.get("foot_turnout_deg", 15.0)); self.feet[s] = f
            L = self.body.leg(s, K["T"]["hips"], f["ankle"], f["foot_dir"], f["toe_dir"], swivel_deg=np.array([P["knee_swivel_deg"]]), foot_x=f["foot_x"]); self.legs[s] = L
        self.caps = [(n, a[0], b[0], r) for n, a, b, r in self.body.caps(K["T"], self.legs)]; self.body_caps = list(self.caps); self.caps = self.caps + cello_caps(C)
        self.Kt = K["T"]; cc = BR.pt(K["T"]["chest"], (0, 0, 1.27))[0]; self.chest_front_y = float(cc[1] - 0.105); self.chest_z = float(cc[2])
        self.chest_T = self.T["chest"]

    def leg_rows(self):
        return {s: {k: float(v[0]) for k, v in self.legs[s]["ch"].items()} for s in "LR"}

    def body_deltas(self):
        """{bone: 4x4 delta} for the trunk, head and both legs (constant)"""
        D = {b: self.T[b] for b in BR.TRUNK + BR.HEADB}
        for s in "LR": D.update(BR.Body.leg_delta(self.legs[s], 0))
        return D


# ---- batched arm probe: a hand target (W, Hm) in character space -> the joint values the rig would need (clavicle refined like arm_rig.solve's passes, swivel from the prior)
def probe(rig, W, Hm, passes=2, dphi=0.0):
    W = np.atleast_2d(W); Hm = np.asarray(Hm); Hm = Hm if Hm.ndim == 3 else Hm[None]; N = len(W); Wc = rig.to_chest(W); Hc = rig.rot_chest(Hm); CL = CFG["clavicle"]
    el = np.zeros(N); pr = np.zeros(N)
    for it in range(passes + 1):
        S, _ = rig.shoulder(el, pr); u, L, Lc = rig.reach(S, Wc); ph = rig.prior(S, Wc) + rad(dphi); E, We, info = rig.elbow(S, Wc, ph)
        if it == passes: break
        hel = deg(np.arccos(np.clip(dot(unit(E - S), AR.DOWN), -1, 1))); el = rad(np.clip(np.maximum(0, hel - 30) * CL["elev_per_deg_above_30"], *CFG["limits"]["clav_elev"]["hard"]))
        q = np.clip((L / AR.L_ARM - CL["prot_start"]) / (CL["prot_full"] - CL["prot_start"]), 0, 1); pr = rad(CL["prot_max"] * q * q * (3 - 2 * q))
    ch = rig.analyze(S, E, We, Hc); w, fl = rig.split_wrist(ch["tau_raw"], ch["sw_raw"]); Lm = CFG["limits"]
    out = dict(ratio=L / AR.L_ARM, pron=rig.sg * deg(ch["tau_raw"]), flex=deg(w["wrist_flex"]), dev=deg(w["wrist_dev"]), ellipse=fl["ellipse"], twist_spill=deg(np.abs(w["wrist_twist"])), sh_flex=deg(ch["sh_flex"]), sh_abd=deg(ch["sh_abd"]),
               sh_twist=deg(ch["sh_twist"]), elbow=deg(ch["elbow"]), swivel=deg(ph), clav_elev=deg(el), clav_prot=deg(pr), E=E, S=S, We=We, unattained=np.linalg.norm(We - Wc, axis=-1))
    out["limit_excess"] = {k: np.maximum(0, np.maximum(Lm[k]["hard"][0] - out[k], out[k] - Lm[k]["hard"][1])) for k in ("sh_flex", "sh_abd", "sh_twist", "elbow")}
    out["pron_excess"] = np.maximum(0, np.maximum(Lm["pron"]["hard"][0] - out["pron"], out["pron"] - Lm["pron"]["hard"][1]))
    return out


def hand_rot(rv):
    """rotation vectors (...,3) -> matrices"""
    return AR.rv(np.asarray(rv, float))


def seated(scale, lean=None, turn=0.0, mirror=False, **over):
    """the cello placed against the chest of the player at THIS trunk posture (the chest moves with a lean or a turn; the cello rests on it) -> (Cello, Player)"""
    turn = -turn if mirror else turn; over = dict(over, mirror=mirror)
    P0 = Player(Cello(scale, **over), lean=lean, turn=turn); C = Cello(scale, chest_front_y=P0.chest_front_y, chest_z=P0.chest_z, **over); return C, Player(C, lean=lean, turn=turn)


DPHI = (-60.0, -30.0, 0.0, 30.0, 60.0, 90.0)


def arm_clearance(C, P, out, r_up=0.043, r_fo=0.038, skip=("endpin",)):
    """penetration (m, >= 0) of the posed arm (upper arm, forearm: sample points along E-S and E-W) into the cello's solids and the player's own body capsules, per sample"""
    S_, E_, W_ = out["S"], out["E"], out["We"]; sol = C.solids(); N = len(S_); pen = np.zeros(N)
    ch = lambda a, b: np.stack([a + (b - a) * u for u in np.linspace(0, 1, 6)], -2)
    for pts, r in ((ch(S_ + (E_ - S_) * 0.45, E_), r_up), (ch(E_, W_), r_fo)):
        for so in sol:
            if so["name"] in skip: continue
            pen = np.maximum(pen, np.maximum(0, -(C.sdf(pts, so) - r)).max(-1))
    for n, a, b, r0 in P.body_caps:
        if n in ("chest", "neck", "head"): continue
        for (p0, p1), r in (((S_ + (E_ - S_) * 0.45, E_), r_up), ((E_, W_), r_fo)):
            d, _, _ = AR.seg_seg(p0, p1, np.broadcast_to(a, p0.shape), np.broadcast_to(b, p0.shape)); pen = np.maximum(pen, np.maximum(0, r + r0 - d))
    return pen


def _gather(prs, idx):
    """per-candidate pick of one probe result out of a list (idx (S,) into prs)"""
    out = {}
    for k in prs[0]:
        if isinstance(prs[0][k], dict): out[k] = {kk: np.choose(idx, [p[k][kk] for p in prs]) for kk in prs[0][k]}
        elif prs[0][k].ndim == 1: out[k] = np.choose(idx, [p[k] for p in prs])
        else: out[k] = np.stack([prs[0][k][i] for i in range(len(idx))]) if False else np.einsum("sk,ks...->s...", (idx[:, None] == np.arange(len(prs))[None]).astype(float), np.stack([p[k] for p in prs]))
    return out


def violation_vec(pr, pen):
    return np.stack([np.maximum(0, pr["ratio"] - 0.95) * 100, pr["pron_excess"], np.maximum(0, np.sqrt(pr["ellipse"]) - 0.97) * 40] + [a for a in pr["limit_excess"].values()], 1).max(1) + 150.0 * np.maximum(0, pen - 0.003)


def probe_best(rig, C, P, W, Hm, skip=("endpin",)):
    """ONE swivel offset for the whole clip (the planner picks one smooth channel): min over DPHI of the worst sample's [limit violations + 150 x arm-into-cello/body penetration] -> (probe result, dphi, per-sample violation, per-sample penetration)"""
    best = None
    for dp in DPHI:
        pr = probe(rig, W, Hm, dphi=dp); pen = arm_clearance(C, P, pr, skip=skip); v = violation_vec(pr, pen); c = float(v.max())
        if best is None or c < best[0]: best = (c, pr, dp, v, pen)
    return best[1], best[2], best[3], best[4]


def probe_each(rig, C, P, W, Hm, skip=("endpin", "neck", "fingerboard", "pegbox")):
    """for a batch of independent static poses (the left hand's search): each candidate takes its own best swivel offset -> probe result (gathered), per-candidate penetration"""
    prs = []; pens = []; vs = []
    for dp in DPHI:
        pr = probe(rig, W, Hm, dphi=dp); pen = arm_clearance(C, P, pr, skip=skip); prs.append(pr); pens.append(pen); vs.append(violation_vec(pr, pen))
    idx = np.argmin(np.stack(vs), 0); pr = _gather(prs, idx); pen = np.choose(idx, pens); pr["dphi"] = np.array(DPHI)[idx]; return pr, pen
