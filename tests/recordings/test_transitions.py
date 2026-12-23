import unittest

from qqfc.recordings.transitions import compare


def frame(t, seq, **updates):
    row = dict(
        player="1",
        time_ms=str(t),
        seq=str(seq),
        after_score="0",
        key_drift="0",
        key_mini="0",
        key_prop1="0",
        state_drifting="0",
    )
    return dict(row, **updates)


def event(t, **updates):
    row = dict(player="1", time_ms=str(t), after_score="0", boost_n2o="0", boost_mini="0")
    return dict(row, **updates)


class TransitionTests(unittest.TestCase):
    def test_inclusive_window_and_clock(self):
        frames = [
            frame(10, 65535),
            frame(60, 0, key_drift="1", state_drifting="1"),
            frame(110, 1, key_prop1="1"),
            frame(210, 2),
            frame(310, 3, key_prop1="1"),
        ]
        events = [event(20), event(210, boost_n2o="1", elapsed_ms="500")]
        drift, n2o = compare(frames, events)
        self.assertEqual(drift["key_dt_past_ms"], 0)
        self.assertEqual(n2o["key_dt_past_ms"], -100)
        self.assertEqual(n2o["key_dt_future_ms"], 100)
        self.assertEqual(n2o["last_zero_ms"], 20)

    def test_first_high_gap_cutoff_and_unmatched(self):
        frames = [
            frame(5, 1, state_drifting="1"),
            frame(10, 2, key_mini="1"),
            frame(40, 4, state_drifting="1"),
            frame(80, 5),
            frame(120, 6, after_score="1", key_mini="1", state_drifting="1"),
        ]
        events = [
            event(2, boost_n2o="1"),
            event(15),
            event(25, boost_n2o="1"),
            event(60, boost_mini="1"),
            event(110, boost_n2o="1", after_score="1"),
        ]
        gap, mini = compare(frames, events)
        self.assertEqual(gap["status"], "outside_segment")
        self.assertEqual(mini["status"], "unmatched")

    def test_reject_ambiguous_order_or_player(self):
        for events in [[event(3), event(3)], [event(3, player="2")]]:
            with self.assertRaises(ValueError):
                compare([frame(1, 1), frame(2, 2)], events)
