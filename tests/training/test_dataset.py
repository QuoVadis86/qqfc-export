import json
import tempfile
import unittest
from pathlib import Path

from qqfc import example
from qqfc.recordings.imports import import_replay
from qqfc.training import dataset


def fixture(variant, player, map_id):
    raw = bytearray(example.sample(variant))
    raw[38:42] = map_id.to_bytes(4, "big")
    raw[54:62] = player.to_bytes(8, "big")
    return bytes(raw)


class DatasetTests(unittest.TestCase):
    def test_identity_telemetry_and_quality(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            player = 9876543210
            for payload in (
                example.sample(),
                fixture(0, player, 206),
                fixture(0, 55, 206),
                fixture(1, player, 206),
                fixture(2, 55, 1),
            ):
                import_replay(root, payload)
            (root / "unfinished").mkdir()
            (root / "unfinished" / "summary.json").write_text("{}")
            bad, _ = import_replay(root, fixture(3, 44, 1))
            (root / "uploads" / bad / "audit.json").write_text('{"sequence_breaks":1}')
            report = dataset.inventory(root)
            self.assertEqual(report["unique"], 3)
            self.assertEqual(
                report["excluded"], dict(example=1, duplicate=1, incomplete=1, invalid=1)
            )
            self.assertNotIn(str(player), json.dumps(report))
            self.assertEqual([g["runs"] for g in report["groups"]], [2, 1])
            self.assertEqual(report["groups"][0]["pilot_runs_needed"], 8)
            self.assertEqual(report["compatible_maps"], 0)

    def test_three_map_pilot(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            for i in range(3):
                for j in range(10):
                    import_replay(root, fixture(i * 10 + j, 1 + j % 3, i + 1))
            report = dataset.inventory(root)
            self.assertEqual(report["compatible_maps"], 3)
            self.assertEqual(report["map_pools"][0]["maps"], [1, 2, 3])
