"""paths.py: where the solver finds its data and where it may write.

DATA  is the package's own data folder (strings_midi2motion/data): cello.yaml, the seat fits and the posture banks the solver was frozen with (read-only).
CACHE is a per-user folder (STRINGS_MIDI2MOTION_CACHE, else $XDG_CACHE_HOME/strings-midi2motion, else ~/.cache/strings-midi2motion). A posture the shipped banks do not hold
(a rare string / gesture combination) is solved once, minutes of CPU, and kept there; nothing is ever written next to the package.
"""
import json, os, pathlib

DATA = pathlib.Path(__file__).resolve().parents[1] / "data"
CACHE = pathlib.Path(os.environ.get("STRINGS_MIDI2MOTION_CACHE") or (pathlib.Path(os.environ.get("XDG_CACHE_HOME") or (pathlib.Path.home() / ".cache")) / "strings-midi2motion"))


def load_cache(name):
    """a posture bank by file name: the shipped one, then the user's cache over it (new keys only ever land in the cache)"""
    d = {}
    for p in (DATA / name, CACHE / name):
        if p.exists(): d.update(json.load(open(p)))
    return d


def save_cache(name, d):
    CACHE.mkdir(parents=True, exist_ok=True)
    shipped = json.load(open(DATA / name)) if (DATA / name).exists() else {}
    json.dump({k: v for k, v in d.items() if k not in shipped}, open(CACHE / name, "w"), indent=1)
