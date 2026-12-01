#!/usr/bin/env python3
"""hand_gest.py (round 5, R-644/R-618): the gestures of the hands as keyframes, no rig in here.

    Right hand (the bow held in the palm): pluck (index, thumb), Bartok snap (thumb + index pinch), knocks (knuckle, fingertip).
    Left hand: vibrato (the forearm drives the hand along the string), trill, mordent, grace note, portamento (see hand_build.py for the slide, it rides on the frame shift).

Every number here is [mine] from how the technique looks and sounds; velocity sets the force (R-402): the louder, the bigger the pull / the harder and faster the strike.
Paths are PCHIP through keyframes (monotone between keys, no overshoot), the rotation of the hand is a slerp eased per segment.
"""
import sys, pathlib
sys.dont_write_bytecode = True
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation as Rot, Slerp

HZ = 120.0


def smooth(u):
    u = np.clip(u, 0, 1); return u * u * u * (10 - 15 * u + 6 * u * u)


def path(times, vals, t):
    """PCHIP through (times, vals (K,3)) sampled at t (N,), held before the first and after the last key"""
    times = np.asarray(times, float); vals = np.asarray(vals, float)
    o = np.argsort(times, kind="stable"); times, vals = times[o], vals[o]
    keep = np.concatenate([[True], np.diff(times) > 1e-4]); times, vals = times[keep], vals[keep]
    if len(times) == 1: return np.repeat(vals[:1], len(t), 0)
    f = PchipInterpolator(times, vals, axis=0, extrapolate=False); out = f(np.clip(t, times[0], times[-1])); return out


def rot_path(times, mats, t):
    """rotation matrices (K,3,3) at the key times; between two keys a slerp eased with smooth(); held outside"""
    times = np.asarray(times, float); o = np.argsort(times, kind="stable"); times = times[o]; mats = np.asarray(mats)[o]
    keep = np.concatenate([[True], np.diff(times) > 1e-4]); times, mats = times[keep], mats[keep]
    N = len(t); out = np.repeat(mats[:1], N, 0).astype(float)
    if len(times) == 1: return out
    tc = np.clip(t, times[0], times[-1]); j = np.clip(np.searchsorted(times, tc, side="right") - 1, 0, len(times) - 2)
    for k in range(len(times) - 1):
        m = j == k
        if not m.any(): continue
        u = smooth((tc[m] - times[k]) / (times[k + 1] - times[k])); out[m] = Slerp([0, 1], Rot.from_matrix(np.stack([mats[k], mats[k + 1]])))(u).as_matrix()
    return out


# ------------------------------------------------------------------ pluck family
def vf_of(vel): return float(np.clip(vel / 127.0, 0.0, 1.0))


def pluck_params(kind, vel):
    """kind: pizz (index), pizz_thumb, bartok (thumb + index pinch). Returns dict: pull (m, the string's displacement at the release), T_pull (s, from the touch to the release), T_follow, hover (m above the string), follow (m past the release)."""
    vf = vf_of(vel)
    if kind == "bartok": return dict(pull=0.022 + 0.012 * vf, T_pull=0.085 - 0.03 * vf, T_follow=0.06, hover=0.040, follow=0.010 + 0.008 * vf, open_w=0.004, hand_peak=0.65, hand_follow=0.65)
    if kind == "pizz_thumb": return dict(pull=0.007 + 0.011 * vf, T_pull=0.10 - 0.05 * vf, T_follow=0.07, hover=0.050, follow=0.006 + 0.006 * vf, open_w=0.004, hand_peak=0.70, hand_follow=0.70)
    return dict(pull=0.004 + 0.009 * vf, T_pull=0.11 - 0.06 * vf, T_follow=0.07, hover=0.050, follow=0.008 + 0.010 * vf, open_w=0.010, hand_peak=0.45, hand_follow=0.65)


def pluck_keys(t0, kind, vel, side):
    """One pluck as tip keyframes in the string's own frame (s along the string, w across, n out of the face), relative to the string's axis at the plucking point.
    side = +-1: the side of the string the pad starts on (the hand's side). Returns {digit: [(t, (os, ow, on)), ...]}, hand keys [(t, h)] (the wrist's rise along n, m), and the string's pull keys [(t, pull_m)] (up to the release; the wobble after it is added by string_pull())."""
    p = pluck_params(kind, vel); tp = t0 - p["T_pull"]; tf = t0 + p["T_follow"]; A = p["pull"]; ow = 0.0065 * side
    if kind == "bartok":
        # thumb and index straddle the string; both pull it up by A, the pads roll off to the sides (a wider opening than a pluck): the string slaps back onto the fingerboard
        tips = {1: [(tp, (0, side * 0.0055, 0.0)), (t0, (0, side * 0.0040, A)), (tf, (0, side * (0.0045 + p["open_w"]), A + p["follow"]))],
                0: [(tp, (0, -side * 0.0055, -0.002)), (t0, (0, -side * 0.0040, A - 0.002)), (tf, (0, -side * (0.0045 + p["open_w"]), A + p["follow"]))]}
    else:
        d = 1 if kind == "pizz" else 0
        tips = {d: [(tp, (0, ow, 0.0)), (t0, (0, 0.6 * ow, A)), (tf, (0, -side * 0.003, A + p["follow"]))]}
    hand = [(tp, 0.0), (t0, p["hand_peak"] * A + 0.001), (tf, p["hand_follow"] * (p["follow"] + A))]
    return tips, hand, [(tp, 0.0), (t0, A)], p


def string_pull(t, pulls):
    """the string's displacement (m, along n) over time: it is drawn up between the touch and the release (smooth), then it snaps back and rings down: pulls = [(t_touch, t_release, A, snap)] ->
    (N,) array; snap=True (Bartok): the release overshoots to the other side (the string hits the fingerboard: -0.4 A for 0.02 s)"""
    out = np.zeros_like(t)
    for (ta, tr, A, snap) in pulls:
        up = (t >= ta) & (t < tr); out[up] += A * smooth((t[up] - ta) / max(tr - ta, 1e-3))
        dt = t - tr; post = dt >= 0; w = 2 * np.pi * (14.0 if not snap else 11.0)
        out[post] += A * np.exp(-dt[post] / (0.07 if not snap else 0.05)) * np.cos(w * dt[post]) * (0.9 if not snap else 1.0)
        if snap: out[post & (dt < 0.045)] = np.maximum(out[post & (dt < 0.045)], -0.001)       # it cannot go below the fingerboard: the snap shows as a slap
    return out


# ------------------------------------------------------------------ knocks
def knock_params(kind, vel):
    vf = vf_of(vel)
    if kind == "knock_tip": return dict(hover=0.026 + 0.022 * vf, T_down=0.105 - 0.045 * vf, rebound=0.010 + 0.008 * vf, T_up=0.07)
    return dict(hover=0.060 + 0.050 * vf, T_down=0.135 - 0.055 * vf, rebound=0.020 + 0.018 * vf, T_up=0.08)           # knuckle / fist


def knock_keys(t0, kind, vel):
    """hand height above its strike pose along the surface normal: [(t, h)] hover -> strike (0 at t0) -> rebound. Speed at the hit = 1.875 hover / T_down (min jerk), about 0.7-1.5 m/s."""
    p = knock_params(kind, vel)
    return [(t0 - p["T_down"], p["hover"]), (t0, 0.0), (t0 + p["T_up"], p["rebound"])], p


# ------------------------------------------------------------------ trill / mordent / grace (left hand: the lifted upper finger taps on its stop)
def tap_curve(t, t_start, t_end, hz, duty=0.5, ramp=0.012):
    """1 while the tapping finger is DOWN on the string, 0 while it is lifted: a square wave of hz, soft edges (ramp s). Starts lifted at t_start and ends lifted at t_end; the first landing is half a period in."""
    per = 1.0 / hz; u = (t - t_start) / per; ph = u - np.floor(u); on = (ph >= (1 - duty)) & (t >= t_start) & (t < t_end)
    # edges: the soft ramp is a moving average of the square wave over `ramp`
    k = max(1, int(round(ramp * HZ))); ker = np.ones(k) / k; x = np.convolve(on.astype(float), ker, mode="same"); return np.clip(x, 0, 1) * ((t >= t_start - 0.01) & (t < t_end + 0.01))
