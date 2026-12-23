import unittest
from pathlib import Path

from qqfc.recordings.nitro import _controls, analyze
from qqfc.viewer import load, rows

SAMPLE = Path("exports/tiangong_84510")


def frame(t, seq, key=0):
    return dict(time_ms=t, seq=seq, key_prop1=key, after_score=0)


def boost(t, on, after=0):
    return dict(time_ms=t, elapsed_ms=t + 500, boost_n2o=on, after_score=after)


class NitroTests(unittest.TestCase):
    def test_overlap_and_clock(self):
        frames = [frame(1, 1), frame(120, 2, 1), frame(190, 3)]
        events = [boost(5, 0), boost(80, 1), boost(90, 0), boost(140, 1)]
        summary, report = analyze(frames, events, {"use_prop": [600, 690]})
        self.assertEqual([r["key_status"] for r in report], ["ambiguous"] * 2)
        self.assertEqual(summary["matched"], 0)
        self.assertEqual([r["use_prop_dt_ms"] for r in report], [20, 50])

    def test_exclude_gaps_initial_and_post_finish(self):
        frames = [frame(5, 1), frame(60, 3, 1), frame(120, 4)]
        events = [boost(3, 1), boost(10, 0), boost(50, 1), boost(61, 0), boost(90, 1, 1)]
        summary, report = analyze(frames, events, {})
        self.assertEqual(summary["onsets"], 1)
        self.assertEqual(report[0]["key_status"], "gap")
        self.assertEqual(summary["key_rises"], 0)
        self.assertIsNone(analyze(frames, events[::-1], {}))

    @unittest.skipUnless((SAMPLE / "private/packets.jsonl").exists(), "requires local replay")
    def test_tiangong_controls(self):
        signals = _controls(SAMPLE, load(SAMPLE / "private/header.json"))
        summary, report = analyze(rows(SAMPLE / "frames.csv"), rows(SAMPLE / "events.csv"), signals)
        self.assertEqual(summary["onsets"], 23)
        self.assertEqual(summary["key_rises"], 14)
        self.assertEqual(summary["matched"], 13)
        self.assertEqual(summary["unmatched_key_ms"], [33874])
        self.assertEqual(summary["matched_next_frame_median_ms"], 10)
        self.assertEqual(summary["not_observed_next_frame_median_ms"], 45.5)
        self.assertEqual(summary["active_ms"], [6318, 28427])
        self.assertEqual(summary["active_matches"], 0)
        self.assertEqual(summary["pet_matches"], 0)
        self.assertEqual([r["charge"] for r in report[:12]], list(range(3, 34, 3)) + [35])
        self.assertTrue(
            all(
                r["use_prop_dt_ms"] == r["energy_dt_ms"] is not None
                and r["car_tip_dt_ms"] is not None
                for r in report
            )
        )
