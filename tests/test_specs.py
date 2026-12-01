"""The score reader: every bundled stress window, cut from its shipped score with the CLI's reader, gives exactly the note list the preset was solved from (presets/sources/stress/). Fast (no solve)."""
import json, pathlib, pytest
from strings_midi2motion.solve import spec_from_score

ROOT = pathlib.Path(__file__).resolve().parents[1] / "presets"
DEFS = [d for d in json.load(open(ROOT / "presets.json"))["definitions"] if d["source"].get("rebuilds_from_score")]
UNIQUE = {d["source"]["spec"]: d for d in DEFS}


@pytest.mark.parametrize("spec_path", sorted(UNIQUE))
def test_window_reads_back_to_its_frozen_note_list(spec_path):
    s = UNIQUE[spec_path]["source"]
    spec = spec_from_score(ROOT / s["score"], **{k: v for k, v in s.items() if k in ("mvt", "bars", "track", "bpb", "bpm", "vibrato")})
    ref = json.load(open(ROOT / spec_path))
    assert len(spec["notes"]) == len(ref["notes"])
    for a, b in zip(spec["notes"], ref["notes"]):
        for k, v in b.items():
            assert (abs(a[k] - v) < 1e-6) if isinstance(v, float) else (a[k] == v), (k, a[k], v)
    assert spec["vibrato"] == ref["vibrato"] and spec["lead"] == ref["lead"] and spec["tail"] == ref["tail"]
