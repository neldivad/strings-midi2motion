"""Parity: solving a preset's frozen note list with the packaged solver reproduces the shipped motion file (floats within 1e-3, the int16 channels within 2 steps; in practice bit for bit).
The two Ravel excerpts (right- and left-handed, about 15 s each) run by default; `pytest -m slow` also solves the bow showcase and a stress window (several minutes each)."""
import json, pathlib, pytest
from strings_midi2motion.solve import solve_spec
from helpers import diff

ROOT = pathlib.Path(__file__).resolve().parents[1]
DEFS = {d["id"]: d for d in json.load(open(ROOT / "presets" / "presets.json"))["definitions"]}


def _check(pid, tmp_path):
    d = DEFS[pid]; assert d["planner"].startswith("round 6"), "only the round-6 presets are reproducible"
    spec = json.load(open(ROOT / "presets" / d["source"]["spec"])); out = tmp_path / f"{pid}.motion.json"
    solve_spec(spec, out, hand=d["hand"], scale="3q", verbose=False)
    new = json.load(open(out)); old = json.load(open(ROOT / "web" / "public" / "presets" / d["motion"]))
    assert diff(new, old) == []


@pytest.mark.parametrize("pid", ["ex_trem_ravel_right_3q_v002", "ex_trem_ravel_left_3q_v002"])
def test_excerpt_reproduces(pid, tmp_path):
    _check(pid, tmp_path)


@pytest.mark.slow
@pytest.mark.parametrize("pid", ["show_bow_right_3q_v002", "stress_tchaik_fast_m4_b224-229_right_3q_v002"])
def test_long_preset_reproduces(pid, tmp_path):
    _check(pid, tmp_path)
