import json
import struct
import tempfile
import unittest
from pathlib import Path

from qqfc import example, replay
from qqfc.recordings.imports import import_replay
from qqfc.training import controls
from qqfc.training.lookahead import Road
from qqfc.viewer import load

CONFIG = dict(
    MapId=900001,
    TrackPointDataList=[
        dict(
            PointID=i,
            Children=[1] if i == 0 else [],
            Position=dict(x=0, y=0, z=i * 200),
            Direction=dict(x=0, z=1),
        )
        for i in range(2)
    ],
)


def frames(*times):
    return [
        dict(
            player=1,
            after_score=0,
            seq=i,
            time_ms=t,
            x=0,
            y=0,
            z=t / 100,
            rot_y_deg=0,
            vx=0,
            vz=10,
            speed=10,
            state_drifting=0,
            state_airborne=0,
            **{"key_" + key: "0" for key in controls.KEYS},
        )
        for i, t in enumerate(times)
    ]


def sample_15327(score=8000):
    # Artificial movement stream plus the single-player extension and two cross-checks.
    data = bytearray(example.sample())
    end, _ = replay.read_header(data)
    extension = struct.pack(">IIIIBI", 123, 1, 0, 0, 0, 0)
    struct.pack_into(">II", data, 14, 15327, end - 22 + len(extension))
    struct.pack_into(">I", data, 70, 15327)
    data[end:end] = extension
    for msg, fields in (
        (3043, struct.pack(">QBIBI", 1, 1, score, 0, score)),
        (3045, struct.pack(">BBIB", 0, 0, CONFIG["MapId"], 1)),
    ):
        header = struct.pack(">4xIIQIHHQIBQ", 15327, 49 + len(fields), 1, 0, msg, 0, 0, 0, 0, 0)
        data.extend(replay.PACKET.pack(msg, 8000, len(header + fields)) + header + fields)
    return bytes(data)


class ControlsTests(unittest.TestCase):
    def test_causal_clock_and_runtime_parity(self):
        road = Road(CONFIG)
        stream = frames(0, 67, 132, 198, 267, 334)
        before = list(controls.examples(stream, road))
        self.assertEqual([s["tick_ms"] for s in before], [100, 200])
        s = before[0]
        self.assertEqual((s["observed_ms"], s["target_ms"], s["horizon_ms"]), (67, 198, 131))
        self.assertEqual(s["inputs"]["age_ms"], 33)
        self.assertEqual(tuple(s["inputs"]), controls.INPUTS)
        self.assertEqual(tuple(s["target"]), controls.TARGETS)
        self.assertEqual(controls.observe(*stream[:2], 100, road), (s["inputs"], s["input_mask"]))
        for f in stream[2:]:
            f.update(speed=300, rot_y_deg=60, x=120, key_right=1, state_drifting=1)
        stream[1].update(dazzle_skill=99, state_n2o=1, score_ms=42, key_bit_6=1)
        after = next(controls.examples(stream, road))
        self.assertEqual(s["inputs"], after["inputs"])
        self.assertEqual(s["input_mask"], after["input_mask"])
        self.assertEqual(after["target"]["direction"], 1)
        self.assertEqual(after["target"]["drift"], 0)

    def test_combo_and_tap_between_ticks(self):
        stream = frames(0, 100, 135, 200, 300)
        stream[2].update(key_mini=1, key_left=1, key_drift=1, key_prop1=1, key_prop2=1)
        stream[3].update(key_left=1, key_drift=1)
        first, second = list(controls.examples(stream, Road(CONFIG)))
        y = first["target"]
        self.assertEqual((y["direction"], y["drift"], y["mini"]), (-1, 1, 0))
        for key in ("mini", "prop1", "prop2"):
            self.assertEqual((y["press_" + key], y["release_" + key]), (1, 1))
        self.assertEqual(second["inputs"]["current_direction"], -1)
        self.assertEqual(second["target"]["release_drift"], 1)
        self.assertEqual(second["target"]["release_left"], 1)

    def test_ambiguous_direction_and_missing_key_are_local(self):
        stream = frames(0, 100, 150, 200, 300)
        stream[2]["key_brake"] = ""
        stream[3].update(key_left=1, key_right=1, key_reset=1)
        del stream[3]["key_mini"]
        a, b = list(controls.examples(stream, Road(CONFIG)))
        mask = a["target_mask"]
        for k in ("direction", "press_left", "release_right", "mini", "press_brake"):
            self.assertEqual(mask[k], 0)
        self.assertEqual((mask["brake"], mask["reset"], a["target"]["reset"]), (1, 1, 1))
        self.assertEqual(b["input_mask"]["current_direction"], 0)
        self.assertEqual(b["target_mask"]["direction"], 1)
        self.assertEqual(b["target_mask"]["press_left"], 0)

    def test_empty_tick_gap_wrap_and_finish(self):
        stream = frames(0, 100, 201, 300, 400, 500, 600, 700, 900, 1000, 1100)
        stream[0]["seq"] = 65535
        for i, r in enumerate(stream[1:]):
            r["seq"] = i + (i >= 3)
        stream[-1]["after_score"] = 1
        samples = list(controls.examples(stream, Road(CONFIG)))
        self.assertEqual([s["tick_ms"] for s in samples], [100, 200, 500, 600])
        self.assertIsNone(samples[0]["target_ms"])
        self.assertFalse(any(samples[0]["target_mask"].values()))
        self.assertEqual(samples[2]["segment"], 1)
        for key, value in (("time_ms", 100), ("player", 2), ("speed", float("nan"))):
            invalid = frames(0, 100, 200, 300)
            invalid[2][key] = value
            with self.assertRaises(ValueError):
                list(controls.examples(invalid, Road(CONFIG)))

    def test_export_profiles_and_finish_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ids = [
                import_replay(root, raw)[0]
                for raw in (example.sample(), sample_15327(), sample_15327(7777))
            ]
            maps = root / "maps"
            config = maps / "900001/config.json"
            config.parent.mkdir(parents=True)
            config.write_text(json.dumps(CONFIG))
            a, b, bad = [root / "uploads" / key for key in ids]
            for folder, version in ((a, 4006), (b, 15327)):
                data = controls.build(folder, maps)
                self.assertEqual(data["report"]["protocol"], version)
                self.assertEqual(data["report"]["ticks"], 79)
                self.assertEqual(data["report"]["press_windows"]["drift"], 2)
                self.assertNotIn("player_uid", json.dumps(data))
            self.assertIn("warning", load(bad / "summary.json"))
            with self.assertRaises(ValueError):
                controls.build(bad, maps)
            config.write_text(json.dumps(dict(CONFIG, MapId=1)))
            with self.assertRaisesRegex(ValueError, "Map ID"):
                controls.build(a, maps)
