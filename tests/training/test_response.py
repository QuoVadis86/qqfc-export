import importlib.util
import math
import unittest

from qqfc.training import response


def frame(i, held, drifting):
    row = dict(time_ms=i * 67, seq=i, vx=0, vz=80, x=0, z=i * 5.36, rot_y_deg=0)
    row.update({"key_" + k: 0 for k in response.BUTTONS})
    row.update({"state_" + k: 0 for k in response.FLAGS})
    row.update(key_drift=held, state_drifting=drifting)
    return row


class ApproachTests(unittest.TestCase):
    def test_approach_uses_distance_and_speed(self):
        self.assertEqual(response.approach(8, 100, 0.1), "due")
        self.assertEqual(response.approach(8, 60, 0.1), "wait")
        self.assertEqual(response.approach(15, 100, 0.1), "wait")
        self.assertEqual(response.approach(-5, 100, 0.1), "replan")
        self.assertEqual(response.approach(5, -100, 0.1), "replan")
        with self.assertRaises(ValueError):
            response.approach(math.nan, 60, 0.1)


@unittest.skipUnless(importlib.util.find_spec("torch"), "requires train extra")
class ResponseTests(unittest.TestCase):
    def test_release_and_drift_are_independent(self):
        import torch

        race = response.encode(
            [frame(0, 0, 0), frame(1, 1, 1), frame(2, 0, 1), frame(3, 1, 1), frame(4, 0, 0)]
        )
        _, s, a = race
        self.assertEqual(a[2, response.BUTTONS.index("drift")], 0)
        self.assertEqual(s[2, 8], 1)
        counts = response.release_counts(lambda x: torch.ones((len(x), 7)), race)
        self.assertEqual(
            counts,
            dict(
                releases=2,
                active_before=2,
                still_active=1,
                predicted_still_correct=1,
                predicted_exit_correct=0,
            ),
        )

    def test_no_clock_position_or_future_in_features(self):
        import torch

        rows = [frame(i, 1, 1) for i in range(3)]
        t, s, a = response.encode(rows)
        for row in rows:
            row["time_ms"] += 2755
            row["z"] += 30
        rows[-1]["vx"] = 100
        t2, s2, a2 = response.encode(rows)
        torch.testing.assert_close(
            response.features(s[:-1], a[1:], t.diff() / 1000),
            response.features(s2[:-1], a2[1:], t2.diff() / 1000),
        )

    def test_step_tracks_hold_without_forcing_exit(self):
        import torch

        _, s, a = response.encode([frame(0, 0, 0), frame(1, 1, 1)])
        dt = torch.tensor([0.08])

        def model(x):
            return torch.tensor([[0, 0, 0, 5, -5, -5, -5]], dtype=x.dtype)

        held = response.step(model, s[:1], a[1:], dt)
        released = response.step(model, held, a[:1], dt)
        k = 8 + len(response.FLAGS) + response.BUTTONS.index("drift")
        self.assertAlmostEqual(float(held[0, k]), 0.08)
        self.assertEqual(float(released[0, k]), 0)
        self.assertGreater(float(released[0, 8]), 0.9)
        self.assertAlmostEqual(float(released[0, 1]), 12.8, places=5)

    def test_discontinuous_input_and_yaw_wrap(self):
        with self.assertRaises(ValueError):
            response.encode([frame(0, 0, 0), frame(2, 0, 0)])
        a, b = frame(0, 0, 0), frame(1, 0, 0)
        a["rot_y_deg"] = 359
        b["rot_y_deg"] = 1
        _, s, _ = response.encode([a, b])
        self.assertAlmostEqual(float(s[1, 7]), math.radians(2) / 0.067, places=5)
