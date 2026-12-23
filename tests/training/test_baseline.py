import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from qqfc import example, replay
from qqfc.training import baseline


def row(i):
    return dict(
        player="1",
        after_score="0",
        seq=i,
        time_ms=i * 100,
        key_left="0",
        key_right="0",
        rot_y_deg=0,
        vx=0,
        vz=12,
        speed=12,
        state_drifting=0,
        state_airborne=0,
    )


class BaselineTests(unittest.TestCase):
    def test_time_causality_and_turn_wrap(self):
        a, b, c = map(row, range(3))
        a["rot_y_deg"] = 359
        example1 = baseline.examples([a, b, c])[0]
        c.update(vx=300, speed=77, key_right="1", rot_y_deg=180)
        example2 = baseline.examples([a, b, c])[0]
        self.assertEqual(example1.state, example2.state)
        self.assertEqual(example1.state[2], 10)
        self.assertEqual(example2.target, "right")
        self.assertEqual(example1.previous, "neutral")
        self.assertEqual(baseline.metrics([example2], ["neutral"])["change_hits"], 0)
        self.assertEqual(baseline.metrics([example1], ["left"])["false_changes"], 1)
        self.assertEqual(
            baseline.predict([example1], [replace(example2, target="left")], 1), ["neutral"]
        )

    def test_incomplete_data(self):
        for changes in (
            dict(seq=9),
            dict(key_left="1", key_right="1"),
            dict(after_score="1"),
            dict(time_ms=0),
        ):
            with self.assertRaises(ValueError):
                baseline.examples([row(0), row(1), dict(row(2), **changes)])

    def test_independent_runs(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp) / "a", Path(tmp) / "b"
            replay.export_bytes(example.sample(), a)
            replay.export_bytes(example.sample(1), b)
            report = baseline.evaluate(a, b)
            self.assertEqual(report["test"]["samples"], 79)
            self.assertFalse(report["transfer"])
            self.assertEqual(report["hold"]["change_hits"], 0)
            with self.assertRaisesRegex(ValueError, "Duplicate"):
                baseline.evaluate(a, a)
