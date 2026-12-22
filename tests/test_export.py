import csv
import json
import math
import statistics
import tempfile
import unittest
from pathlib import Path

from qqfc import replay as rep

SAMPLE = Path("exports/teach_4006/private")


class TestReplay(unittest.TestCase):
    def test_signed_components(self):
        self.assertEqual(rep.vector(0x00176C00C4406F02), (11.91, 12.34, 222.02))
        self.assertEqual(rep.vector(0x40003000001002C6), (-0.12, 0, -5.7))
        self.assertEqual(rep.signed_decimal(0x801E, 15), -0.3)
        self.assertEqual(rep.milli(95), 0.095)

    def test_packet_truncation(self):
        with self.assertRaises(ValueError):
            list(rep.records(rep.PACKET.pack(3019, 102, 100) + bytes(99), 0))
        with self.assertRaises(ValueError):
            list(rep.records(bytes(9), 0))

    @unittest.skipUnless((SAMPLE / "original.rep").is_file(), "local teaching replay absent")
    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "export"
            summary = rep.export(SAMPLE / "original.rep", dest)
            self.assertEqual(summary["packets"], 1199)
            self.assertEqual(
                summary["counts"], dict(start=1, countdown=1, move=995, boost=201, result=1)
            )
            self.assertEqual(summary["sequence_breaks"], 0)
            self.assertEqual(summary["interval_ms"], [74, 100, 125])
            self.assertEqual(rep.rebuild(dest / "private"), (SAMPLE / "data.bin").read_bytes())
            with (dest / "frames.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
            self.assertEqual([int(r["seq"]) for r in rows], list(range(1, 996)))
            self.assertEqual(sum(int(r["after_score"]) for r in rows), 10)
            self.assertEqual(
                sum(int(r["state_drifting"]) and r["key_drift"] == "0" for r in rows), 227
            )
            self.assertEqual(
                [rows[8][k] for k in ("time_ms", "key_left", "key_drift", "state_drifting")],
                ["901", "1", "0", "1"],
            )
            ratios = []
            for a, b in zip(rows, rows[1:]):
                if float(b["speed"]) > 10:
                    dist = math.dist([float(a[k]) for k in "xyz"], [float(b[k]) for k in "xyz"])
                    ratios.append(dist * 1000 / float(b["dt_ms"]) / float(b["speed"]))
            self.assertAlmostEqual(statistics.median(ratios), 1, delta=0.01)
            with (dest / "events.csv").open(encoding="utf-8-sig") as f:
                events = list(csv.DictReader(f))
            self.assertEqual(events[2]["time_ms"], "1305")
            self.assertEqual(events[2]["boost_mini"], "1")
            with (dest / "private/packets.jsonl").open() as f:
                control = [p["fields"] for p in map(json.loads, f) if "fields" in p]
            self.assertEqual(control[-1]["map_id"], summary["map_id"])

    def test_unknown_version_raw_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "new.rep"
            buf = (
                rep.MAGIC
                + bytes.fromhex("0000100000000000")
                + rep.PACKET.pack(3019, 10, 100)
                + bytes(100)
            )
            path.write_bytes(buf)
            out = Path(temp) / "out"
            self.assertIn("warning", rep.export(path, out))
            self.assertEqual(rep.rebuild(out / "private"), buf)
            self.assertFalse((out / "frames.csv").exists())


if __name__ == "__main__":
    unittest.main()
