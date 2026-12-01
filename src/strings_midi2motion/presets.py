"""presets.py: `strings-midi2motion presets list|build`. The bundled presets are listed in presets/presets.json (what each one is, its score, its licence, which planner made it).

`build` re-solves the presets the packaged solver can reproduce (the ones made by the round-6 planner: `planner` starts with "round 6") from their frozen note lists (presets/sources/*.spec.json)
into a folder, one process per preset, skipping the ones already there. The others (rounds 3 to 5: the D major scale, the articulation showcase, the Tchaikovsky excerpts, the left-handed hands showcase)
are shipped as built: the packaged solver is the round-6 one and would give a different clip from the same notes (docs/limits.md)."""
import json, pathlib, shutil, subprocess, sys, threading, time


def defs(path):
    return json.load(open(path))["definitions"]


def list_(path):
    for d in defs(path):
        print(f"{d['id']:62s} {d['kind']:9s} {d['hand']:5s} {d['licence']:14s} {d['planner']}")


def _one(d, root, out, mem):
    spec = root / d["source"]["spec"]; dst = out / d["kind"] / f"{d['id']}.motion.json"; dst.parent.mkdir(parents=True, exist_ok=True)
    cmd = [sys.executable, "-B", "-m", "strings_midi2motion", "solve", str(spec), "--hand", d["hand"], "--scale", "3q", "-o", str(dst)]
    if mem and shutil.which("systemd-run"): cmd = ["systemd-run", "--user", "--scope", "-q", "-p", f"MemoryMax={mem}", "nice", "-n", "10"] + cmd
    t0 = time.time(); r = subprocess.run(cmd, capture_output=True, text=True)
    print(f"{d['id']}: exit {r.returncode} in {time.time() - t0:.0f} s" + ("" if r.returncode == 0 else "\n" + r.stderr[-800:]), flush=True)
    return r.returncode == 0


def build(defs_path, out, only=None, jobs=1, mem="4G"):
    defs_path = pathlib.Path(defs_path); root = defs_path.parent; out = pathlib.Path(out)
    todo = [d for d in defs(defs_path) if d["planner"].startswith("round 6") and (not only or d["id"] in only) and not (out / d["kind"] / f"{d['id']}.motion.json").exists()]
    sem = threading.Semaphore(max(1, min(2, jobs)))                       # at most two solves at once (each is 1 to 3 GB)
    def work(d):
        with sem: _one(d, root, out, mem)
    ts = [threading.Thread(target=work, args=(d,)) for d in todo]
    for t in ts: t.start()
    for t in ts: t.join()
    print(f"{len(todo)} presets built into {out}")
