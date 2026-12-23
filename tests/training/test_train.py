import unittest

from qqfc.training import train


def frame(i):
    return dict(
        segment=0,
        tick_ms=i * 100,
        observed_ms=i * 100,
        target_ms=i * 100 + 100,
        inputs=dict.fromkeys(train.FEATURES, 0),
        input_mask=dict.fromkeys(train.FEATURES, 1),
        target=dict(direction=1),
        target_mask=dict(direction=1),
    )


class SteeringTests(unittest.TestCase):
    def test_split_by_driver_without_repeated_races(self):
        runs = [dict(player=i % 8 + 1, digest=f"d{i}", signature=f"s{i}") for i in range(9)]
        parts = train.split_runs(runs)
        players = [{r["player"] for r in part} for part in parts.values()]
        self.assertEqual(list(map(len, players)), [5, 1, 2])
        self.assertEqual(len(set.union(*players)), 8)
        self.assertEqual(sum(map(len, parts.values())), 9)
        for bad in [dict(player=0), dict(digest="d4"), dict(signature="s5")]:
            with self.assertRaises(ValueError):
                train.split_runs([dict(runs[0], **bad), *runs[1:]])

    def test_history_timing_and_masks(self):
        samples = [frame(i) for i in range(train.HISTORY + 1)]
        x, prev, target = next(train.windows(samples))
        self.assertEqual((len(x), prev, target), (train.HISTORY, 1, 2))
        samples[-1]["inputs"]["speed"] = 200
        samples[-2]["target"]["direction"] = -1
        self.assertEqual(next(train.windows(samples)), (x, prev, 0))
        samples[-2]["target_mask"]["direction"] = 0
        self.assertEqual(len(list(train.windows(samples))), 1)
        samples[2]["input_mask"]["current_direction"] = 0
        self.assertEqual(list(train.windows(samples)), [])
        samples[2] = dict(frame(2), segment=1)
        self.assertEqual(list(train.windows(samples)), [])
        samples[2] = dict(frame(2), observed_ms=201)
        with self.assertRaises(ValueError):
            list(train.windows(samples))
