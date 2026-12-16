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


def test_chords_roll_adds_the_members_before_the_top_note():
    kw = dict(bars="94-99", mvt=1)
    top = spec_from_score(ROOT / "scores" / "sq11738245_tchaikovsky1.mxl", **kw)
    roll = spec_from_score(ROOT / "scores" / "sq11738245_tchaikovsky1.mxl", chords="roll", **kw)
    rolled = [n for n in roll["notes"] if n.get("rolled")]
    assert len(roll["notes"]) == len(top["notes"]) + len(rolled) == len(top["notes"]) + roll["audit"]["rolled_chord"] > len(top["notes"])
    assert roll["audit"]["dropped_chord"] == top["audit"]["dropped_chord"] - len(rolled)
    for k, n in enumerate(roll["notes"]):
        if n.get("rolled"):
            nx = roll["notes"][k + 1]                                     # the next note is the chord's next member or its top note, in the same bow, starting as this one ends
            assert nx["midi"] > n["midi"] and nx["slur"] == n["slur"] is not None and abs(nx["t0"] - n["t1"]) < 1e-6
