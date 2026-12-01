"""The command line: `solve` on a score window writes the motion and its stats and refuses to overwrite; the preset list loads. One real solve (about 40 s)."""
import json, pathlib, subprocess, sys
from helpers import diff

ROOT = pathlib.Path(__file__).resolve().parents[1]


def run(*a):
    return subprocess.run([sys.executable, "-B", "-m", "strings_midi2motion", *a], cwd=ROOT, capture_output=True, text=True, env={"PYTHONPATH": str(ROOT / "src"), "PATH": "/usr/bin:/bin", "STRINGS_MIDI2MOTION_CACHE": str(ROOT / ".cache-test")})


def test_solve_a_score_window(tmp_path):
    out = tmp_path / "ravel.motion.json"
    r = run("solve", "presets/scores/sq8482283_ravel.mxl", "--part", "cello", "--mvt", "2", "--bars", "111-116", "--hand", "right", "--scale", "3q", "-o", str(out))
    assert r.returncode == 0, r.stderr[-800:]
    assert out.exists() and out.with_name("ravel.stats.json").exists()
    new = json.load(open(out)); old = json.load(open(ROOT / "web/public/presets/stress/stress_ravel_pizz_m2_b111-116_right_3q_v002.motion.json"))
    for k in old:                                                         # the same notes give the same motion; only the names and the notes' source text differ
        if k not in ("key", "title", "meta", "library"): assert diff(new[k], old[k]) == [], k
    again = run("solve", "presets/scores/sq8482283_ravel.mxl", "--bars", "111-116", "--mvt", "2", "-o", str(out))
    assert again.returncode != 0 and "exists" in (again.stderr + again.stdout)


def test_preset_list():
    r = run("presets", "list"); assert r.returncode == 0 and "show_bow_right_3q_v002" in r.stdout
