"""limiter.py (round 6, R-417 / R-441): the finger joints follow their IK solution through a speed- and acceleration-limited tracker, so no joint passes its hard speed cap or the continuity step (the second difference per 120 Hz frame).
A critically damped PD tracker with the target's velocity fed forward, its acceleration and speed clipped per joint; the target is read `lead` frames ahead (the finger prepares: it does not wait for the onset to start moving),
which cancels the tracker's lag on a ramp (2 / omega frames), so a slow, smooth target is followed with no error and only a target the limits cannot follow arrives late."""
import numpy as np


def track(T, vmax, amax, hz=120.0, lead=4, omega=0.5, clamp=None):
    """T (N, ...) target joint angles (deg); vmax (...) deg/s, amax (...) deg/frame^2 (scalar or broadcastable). -> q (N, ...) with |dq| <= vmax/hz and |d2q| <= amax every frame"""
    T = np.asarray(T, float); N = len(T); q = np.empty_like(T); vm = np.asarray(vmax, float) / hz; am = np.asarray(amax, float); kp, kd = omega ** 2, 2.0 * omega
    cur = T[0].copy(); v = np.zeros_like(cur); q[0] = cur
    for n in range(1, N):
        i1 = min(n + lead, N - 1); i0 = max(i1 - 1, 0); tg = T[i1]; vT = T[i1] - T[i0]
        a = np.clip(kp * (tg - cur) + kd * (vT - v), -am, am); v = np.clip(v + a, -vm, vm); nxt = cur + v
        if clamp is not None: nxt = clamp(nxt); v = nxt - cur                      # a joint at its range limit stops there (the speed it had is gone)
        cur = nxt; q[n] = cur
    return q
