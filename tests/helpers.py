"""helpers.py: compare two cello.motion/1 files. Floats within 1e-3, the int16 base64 channels within 2 steps of their quantisation, everything else equal; `key`, `title` and `library` are left out
(a re-solve names itself)."""
import base64, binascii, json, re

SKIP = {"key", "title", "library"}
B64 = re.compile(r"^[A-Za-z0-9+/]{16,}={0,2}$")


def _i16(s):
    import numpy as np
    return np.frombuffer(base64.b64decode(s), dtype="<i2").astype(int)


def diff(a, b, path="", out=None, tol_steps=2):
    out = [] if out is None else out
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if not path and k in SKIP: continue
            if k not in a or k not in b: out.append(f"{path}/{k}: only in one file"); continue
            diff(a[k], b[k], f"{path}/{k}", out, tol_steps)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b): out.append(f"{path}: length {len(a)} vs {len(b)}"); return out
        for i, (x, y) in enumerate(zip(a, b)): diff(x, y, f"{path}[{i}]", out, tol_steps)
    elif isinstance(a, str) and isinstance(b, str):
        if a != b:
            if B64.match(a) and B64.match(b) and len(a) == len(b):
                try:
                    d = abs(_i16(a) - _i16(b)).max()
                    if d > tol_steps: out.append(f"{path}: int16 channel differs by {d} steps")
                    return out
                except (binascii.Error, ValueError): pass
            out.append(f"{path}: text differs")
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        if abs(a - b) > 1e-3: out.append(f"{path}: {a} vs {b}")
    elif a != b: out.append(f"{path}: {a!r} vs {b!r}")
    return out
