import unittest

from qqfc.recordings.audit import analyze
from qqfc.replay import KEYS


def frame(t, seq, x, z, yaw, **changes):
    row = {
        "time_ms": t,
        "seq": seq,
        "player": 1,
        "x": x,
        "z": z,
        "rot_y_deg": yaw,
        "state_drifting": "0",
        **{"key_" + k: "0" for k in KEYS},
    }
    return dict(row, **changes)


class AuditTests(unittest.TestCase):
    def test_turn_wrap_gap_and_cutoff(self):
        rows = [
            frame(10, 65535, 0, 0, 359, key_right="1"),
            frame(80, 0, 0, 1, 1, state_drifting="1"),
            frame(220, 2, 0, 2, 2, key_drift="1"),
            frame(290, 3, 0, 3, 3, key_left="1"),
        ]
        result = analyze(rows, 220)
        self.assertEqual(result["turn_agreement"]["right"], {"agree": 1, "checked": 1})
        self.assertEqual(result["sequence_breaks"], 1)
        self.assertEqual(result["excluded_frames"], 1)
        self.assertEqual(result["drift_without_key"], 1)
        self.assertEqual(result["rising_edges"]["drift"], 0)
        self.assertAlmostEqual(result["median_heading_error_deg"], 1)

    def test_duplicate_time(self):
        with self.assertRaises(ValueError):
            analyze([frame(5, 0, 0, 0, 0), frame(5, 1, 0, 1, 0)], 100)
