import unittest

from qqfc.training import train_v2 as v2


def event(t, held, actual, guess):
    return dict(tick=t, segment=0, held=[held], actual=[0, actual], ai=[0, guess])


class CorneringTests(unittest.TestCase):
    def test_level_toggle_tap_and_unknown(self):
        for current in (0, 1):
            for expected in range(3):
                row = dict(
                    inputs=dict(current_drift=current),
                    target=dict(
                        drift=current ^ (expected == 1),
                        press_drift=int(expected == 2 or (expected == 1 and not current)),
                        release_drift=int(expected == 2 or (expected == 1 and current)),
                    ),
                    target_mask=dict(drift=1, press_drift=1, release_drift=1),
                )
                self.assertEqual(v2.transition(row, "drift"), expected)
                row["target_mask"]["release_drift"] = 0
                self.assertEqual(v2.transition(row, "drift"), -1)
        row["target_mask"]["release_drift"] = 1
        row["target"]["drift"] = 0
        with self.assertRaises(ValueError):
            v2.transition(row, "drift")

    def test_short_press_does_not_become_a_held_key(self):
        race = [event(100, 0, 2, 2), event(200, 0, 0, 1)]
        m = v2.action_metrics([race], 0)
        self.assertEqual(m["press"]["hits"], 1)
        self.assertEqual(m["release"]["hits"], 1)
        self.assertEqual(m["press"]["false_positives"], 1)
        self.assertEqual(m["level"]["actual"], 0)
        self.assertEqual(m["duration"]["complete"], 0)

    def test_edge_matching_respects_segments_masks_and_races(self):
        first = [event(100, 0, 1, 0)]
        second = [event(200, 0, 0, 1)]
        for races in (
            [first, second],
            [first + [dict(second[0], segment=1)]],
            [first + [event(200, 1, -1, 2)]],
        ):
            self.assertEqual(v2.action_metrics(races, 0)["press"]["matched"], 0)
        self.assertEqual(v2.match_events([100, 200], [200]), {200: 200})
        self.assertEqual(v2.match_events([100, 300], [200]), {100: 200})

    def test_duration_and_tolerance(self):
        race = [
            event(100, 0, 1, 1),
            event(200, 1, 0, 1),
            event(300, 1, 1, 0),
        ]
        m = v2.action_metrics([race], 0)
        self.assertEqual(m["release"]["hits"], 0)
        self.assertEqual(m["release"]["matched"], 1)
        self.assertEqual(m["duration"], dict(complete=1, matched=1, mae_ms=100))
