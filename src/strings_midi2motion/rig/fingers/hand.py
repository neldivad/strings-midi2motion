#!/usr/bin/env python3
# strings-midi2motion: vendored unchanged from nelvids/lab/wrapped/3d/2026-11-16-rig-foundations/tools/fingers/hand.py (a wrapped lab, read-only source).
"""fingers/hand.py: the finger rig on the existing android hand (R-403: anatomy per digit, in rig.yaml `fingers`), numpy, vectorised over frames.

Per finger (index..pinky) three free channels: MCP flexion, MCP abduction (+ toward the thumb side), PIP flexion; the DIP is 2/3 of the PIP (a hard coupling).
The thumb: CMC flexion (palmar: the tip goes down toward the palm), CMC abduction (in the palm's plane: + away from the index, - under the palm), MCP; the IP is 0.6 of the MCP.
Three free channels a digit = a fingertip position has one answer inside the limits (no per-frame search between branches; the seed is one fixed curved posture).

    H = Hand("L")
    H.fk(q)            q (..., 5, 3) degrees -> joints (..., 5, 4, 3) in the hand's frame (MCP/CMC, PIP/MCP, DIP/IP, tip), rotations (..., 5, 3, 3, 3)
    H.ik(i, p)         digit i, tip targets (..., 3) in the hand's frame -> q (..., 3) degrees inside the limits, the miss (m)
    H.full(q)          the four stored angles per digit (..., 5, 4): fingers mcp, abd, pip, dip; thumb cmc_flex, cmc_abd, mcp, ip
    H.neutral(posture) the five-finger position's tips in the hand's frame, on the keys (one white key apart), for a keyboard's hand carriage
    H.bones(Hw, W, q)  one frame's finger bone matrices in the performer's space (what arm_rig.hand_bones returns for a curl)
Hand frame (arm_rig): x = across the palm, y = forward along the fingers, z = out of the back of the hand; origin at the wrist.
"""
import pathlib, sys
import numpy as np
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import arm_rig as AR
from arm_rig import CFG
FC = CFG["fingers"]; FN = AR.FINGERS; R_F = FC["radius"]; rad = np.radians
ENV_VER = 9                                          # bump when neutral() or envelope() change: the planner's cached reach tables are rebuilt
SEED = np.array([[8.0, -8.0, 18.0], [30.0, 0.0, 40.0], [30.0, 0.0, 40.0], [30.0, 0.0, 40.0], [30.0, 0.0, 40.0]])


def axis_rot(u, a):
    """Rodrigues: unit axis u (3,), angles a (...) rad -> (..., 3, 3)"""
    a = np.asarray(a, float); c, s = np.cos(a)[..., None, None], np.sin(a)[..., None, None]; K = np.array([[0, -u[2], u[1]], [u[2], 0, -u[0]], [-u[1], u[0], 0]]); return c * np.eye(3) + s * K + (1 - c) * np.outer(u, u)


class Hand:
    def __init__(self, side):
        self.s = side; Hi = AR.RINV[f"hand.{side}"]; self.B = {}; self.h = np.zeros((5, 3, 3)); self.X = np.zeros((5, 3, 3)); self.Z = np.zeros((5, 3)); self.tail = np.zeros((5, 3)); self.cs = np.zeros((5, 3)); rig = AR.ArmRig(side=side)
        for i, fn in enumerate(FN):
            for k in (1, 2, 3):
                b = f"{fn}.{k:02d}.{side}"; M = Hi @ AR.REST[b]; self.B[b] = M; self.h[i, k - 1] = M[:3, 3]; self.X[i, k - 1] = M[:3, 0]; self.cs[i, k - 1] = rig.CURL[b]
                if k == 1: self.Z[i] = M[:3, 2]
            self.tail[i] = (Hi @ np.append(AR.TAIL[f"{fn}.03.{side}"], 1))[:3]
        self.k3 = np.array([FC["thumb_ip_over_mcp"]] + [FC["dip_over_pip"]] * 4)
        self.ts = float(np.sign(self.h[1, 0, 0] - self.h[4, 0, 0]))                    # the thumb side of the palm along the hand's x (+1 on the left hand)
        self.sa = np.ones(5)                                                           # the sign that makes +abd go toward the thumb side (fingers) / away from the index (thumb), found on the rig
        for i in range(5):
            q = np.zeros((5, 3)); q[i, 1] = 10.0; t1 = self.fk(q)[0][i, 3, 0]; t0 = self.fk(np.zeros((5, 3)))[0][i, 3, 0]
            if (t1 - t0) * self.ts < 0: self.sa[i] = -1.0
        L = FC["limits"]; self.lo = np.zeros((5, 3)); self.hi = np.zeros((5, 3))
        self.lo[0] = [L["thumb_cmc_flex"][0], L["thumb_cmc_abd"][0], L["thumb_mcp"][0]]; self.hi[0] = [L["thumb_cmc_flex"][1], L["thumb_cmc_abd"][1], L["thumb_mcp"][1]]
        for i in range(1, 5): self.lo[i] = [L["mcp"][0], L["abd"][FN[i]][0], L["pip"][0]]; self.hi[i] = [L["mcp"][1], L["abd"][FN[i]][1], L["pip"][1]]

    def abd_scale(self, flex):
        a = FC["limits"]["abd_at_flexion"]; return np.clip(1 - (np.asarray(flex, float) - a["from_deg"]) / (a["to_deg"] - a["from_deg"]), a["floor"], 1.0)

    def clamp(self, i, q):
        q = np.clip(q, self.lo[i], self.hi[i])
        if i > 0: s = self.abd_scale(q[..., 0]); q[..., 1] = np.clip(q[..., 1], self.lo[i, 1] * s, self.hi[i, 1] * s)
        return q

    def _digit(self, i, q):
        """q (..., 3) degrees -> joints (..., 4, 3), cumulative rotations (..., 3, 3, 3)"""
        a = rad(q); R1 = axis_rot(self.Z[i], self.sa[i] * a[..., 1]) @ axis_rot(self.X[i, 0], self.cs[i, 0] * a[..., 0])
        R2 = R1 @ axis_rot(self.X[i, 1], self.cs[i, 1] * a[..., 2]); R3 = R2 @ axis_rot(self.X[i, 2], self.cs[i, 2] * a[..., 2] * self.k3[i]); h = self.h[i]
        p1 = np.broadcast_to(h[0], a.shape[:-1] + (3,)); p2 = p1 + np.einsum("...ij,j->...i", R1, h[1] - h[0]); p3 = p2 + np.einsum("...ij,j->...i", R2, h[2] - h[1]); p4 = p3 + np.einsum("...ij,j->...i", R3, self.tail[i] - h[2])
        return np.stack([p1, p2, p3, p4], -2), np.stack([R1, R2, R3], -3)

    def fk(self, q):
        q = np.asarray(q, float); J = []; R = []
        for i in range(5): j, r = self._digit(i, q[..., i, :]); J.append(j); R.append(r)
        return np.stack(J, -3), np.stack(R, -4)

    def tip(self, i, q): return self._digit(i, q)[0][..., 3, :]

    def ik(self, i, p, seed=None, iters=30, lam=2e-9):
        p = np.asarray(p, float); q = np.broadcast_to(SEED[i] if seed is None else seed, p.shape[:-1] + (3,)).astype(float).copy(); eps = 0.5
        for _ in range(iters):
            t = self.tip(i, q); e = p - t; J = np.zeros(p.shape[:-1] + (3, 3))
            for k in range(3): dq = q.copy(); dq[..., k] += eps; J[..., :, k] = (self.tip(i, dq) - t) / eps
            A = np.swapaxes(J, -1, -2) @ J + lam * np.eye(3); step = np.linalg.solve(A, (np.swapaxes(J, -1, -2) @ e[..., None]))[..., 0]; n = np.linalg.norm(step, axis=-1, keepdims=True); step = step * np.minimum(1.0, 25.0 / np.maximum(n, 1e-9))
            q = self.clamp(i, q + step)
        return q, np.linalg.norm(p - self.tip(i, q), axis=-1)

    def full(self, q):
        q = np.asarray(q, float); return np.concatenate([q, (q[..., 2] * self.k3)[..., None]], -1)

    def neutral(self, posture, pitch_white=0.0235):
        """the five-finger position for a hand carried `wrist_above_keys` over the key tops and pitched `pitch_deg`: tips one white key apart, on the keys -> (5, 3) hand frame, q (5, 3)"""
        p = rad(posture["pitch_deg"]); hgt = posture["wrist_above_keys"]; mid_x = self.h[2, 0, 0]; fwd = [0.072, 0.117, 0.123, 0.117, 0.103]; out = np.zeros((5, 3)); fr_ = posture.get("finger_reach", 1.0); fwd = [fwd[0]] + [0.085 + (y - 0.085) * fr_ for y in fwd[1:]]      # finger_reach: how far ahead of the knuckles the fingertips rest (a hand pitched down onto the keys has straighter fingers)
        for i in range(5):
            x = mid_x + self.ts * (2 - i) * pitch_white * (1.0 if i else 0.98); y = fwd[i]; out[i] = [x, y, (-hgt - y * np.sin(p)) / np.cos(p)]         # the performer's z of a hand point = y sin(pitch) + z cos(pitch)
        q = np.stack([self.ik(i, out[i])[0] for i in range(5)]); return out, q

    def bones(self, Hw, W, q):
        """one frame -> {bone: 4x4 in the performer's space}, tips {finger: (3,)}"""
        Ph = np.eye(4); Ph[:3, :3] = Hw; Ph[:3, 3] = W; J, R = self.fk(q); P = {}; tips = {}
        for i, fn in enumerate(FN):
            for k in (1, 2, 3):
                b = f"{fn}.{k:02d}.{self.s}"; M = np.eye(4); M[:3, :3] = R[i, k - 1]; M[:3, 3] = J[i, k - 1] - R[i, k - 1] @ self.h[i, k - 1]; P[b] = Ph @ M @ self.B[b]
            tips[fn] = Hw @ J[i, 3] + W
        return P, tips

    def world(self, Hw, W, q):
        """frames: Hw (N,3,3), W (N,3), q (N,5,3) -> joints (N,5,4,3) in the performer's space"""
        J, _ = self.fk(q); return np.einsum("nij,nfkj->nfki", Hw, J) + W[:, None, None, :]

    def envelope(self, posture, levels, step=0.004, half=(0.072, 0.064)):
        """where each digit's tip can go around its neutral place, at each level (m above the white tops): {level: (5, nx, ny) bool}, the grid axes (lateral toward the thumb side, forward)"""
        nt, _ = self.neutral(posture); p = rad(posture["pitch_deg"]); ax = np.arange(-half[0], half[0] + 1e-9, step); ay = np.arange(-half[1], half[1] + 1e-9, step); GX, GY = np.meshgrid(ax, ay, indexing="ij"); env = {}
        for lv in levels:
            m = np.zeros((5,) + GX.shape, bool)
            for i in range(5):
                y = nt[i, 1] + GY; x = nt[i, 0] + self.ts * GX; z = (-posture["wrist_above_keys"] + lv - y * np.sin(p)) / np.cos(p); q, miss = self.ik(i, np.stack([x, y, z], -1))
                m[i] = (miss < 0.0008) & (q[..., 2] > self.lo[i, 2] + 4) & (q[..., 2] < self.hi[i, 2] - 4) & (q[..., 0] > self.lo[i, 0] + 4) & (q[..., 0] < self.hi[i, 0] - 4)      # the planner stays 4 deg inside the flexion limits: a digit at full stretch is at a singularity (a small target move = a large joint move)
            env[lv] = m
        return env, ax, ay


if __name__ == "__main__":
    import kbd
    for side in "LR":
        H = Hand(side); print(side, "thumb side", H.ts, "abd signs", H.sa)
        for name in ("full88", "lanes7"):
            K = kbd.Keyboard(name); nt, q = H.neutral(K.posture); J, _ = H.fk(q); print(" ", name, "neutral tips", np.round(nt, 3).tolist(), "\n   q", np.round(q, 1).tolist(), "miss mm", np.round(np.linalg.norm(J[:, 3] - nt, axis=1) * 1000, 2))
            env, ax, ay = H.envelope(K.posture, (0.0, -0.01, 0.012))
            for lv, m in env.items(): print("   level", lv, "lateral reach mm (toward thumb side) per digit:", [(round(float(ax[np.nonzero(m[i].any(1))[0]].min() * 1000)) if m[i].any() else None, round(float(ax[np.nonzero(m[i].any(1))[0]].max() * 1000)) if m[i].any() else None) for i in range(5)],
                                            "forward:", [(round(float(ay[np.nonzero(m[i].any(0))[0]].min() * 1000)) if m[i].any() else None, round(float(ay[np.nonzero(m[i].any(0))[0]].max() * 1000)) if m[i].any() else None) for i in range(5)])
