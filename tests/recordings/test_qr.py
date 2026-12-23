import csv
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from qqfc.qr import download, replay_url
from qqfc.replay import rebuild

BASE = "http://gamecenter.qq.com/gcjump?appid=1104922185&gamedata=QsmShareRecord-"
HOST = "qsm-30034.sz.gfp.tencent-cloud.com"
NAME = "RenewableRecord-20260101-000000-11111-22222.rep"
URL = BASE + HOST + "%2F" + NAME
SRC = Path("exports/tiangong_84510/private")


class TestQR(unittest.TestCase):
    def test_link(self):
        self.assertEqual(replay_url(URL), "https://" + HOST + "/" + NAME)
        for invalid in (
            URL.replace(HOST, "example.com"),
            URL + "%3Fa=b",
            URL + "&gamedata=2",
            URL.replace("1104922185", "1"),
            URL.replace("%2F", "%2F..%2F"),
            URL.replace("qq.com", "qq.com.evil.com"),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                replay_url(invalid)

    @unittest.skipUnless((SRC / "original.rep").exists(), "local share sample absent")
    def test_poster_to_race(self):
        import cv2
        import numpy as np

        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            qr = cv2.QRCodeEncoder_create().encode(URL)
            qr = cv2.resize(qr, (460, 460), interpolation=cv2.INTER_NEAREST)
            poster = np.full((1080, 1920), 85, dtype=np.uint8)
            poster[210:730, 700:1220] = 255
            poster[240:700, 730:1190] = qr
            path = root / "poster.png"
            path.write_bytes(cv2.imencode(".png", poster)[1].tobytes())
            out = root / "export"
            with patch("qqfc.qr.build_opener") as mock:
                mock.return_value.open.return_value = io.BytesIO(
                    (SRC / "original.rep").read_bytes()
                )
                summary = download(path, out)
                mock.return_value.open.assert_called_once_with(replay_url(URL), timeout=20)
            self.assertEqual(summary["protocol"], 14924)
            self.assertEqual(summary["score_ms"], 84510)
            self.assertEqual(summary["finish_score_ms"], 84510)
            self.assertEqual(summary["result_map_id"], 206)
            self.assertEqual(summary["race_frames"], 1268)
            self.assertEqual(summary["sequence_breaks"], 0)
            self.assertEqual(summary["packets"], 2066)
            self.assertEqual(summary["pet"]["pet_ids"], [27484])
            self.assertEqual(summary["pet"]["empty_status_packets"], 61)
            with (out / "pet_effects.csv").open(encoding="utf-8-sig") as f:
                effects = list(csv.DictReader(f))
            self.assertEqual(
                [(e["feature_id"], e["start_ms"], e["end_ms"]) for e in effects],
                [("11", "120", ""), ("327484", "120", "30111"), ("327484", "120", "5135")],
            )
            if (Path.cwd() / "exports/maps/206/config.json").exists():
                self.assertEqual(summary["track"]["matching_checkpoint"], 1206)
                self.assertEqual(summary["track"]["forks"], 4)
                with (out / "race_with_track.csv").open(encoding="utf-8-sig") as f:
                    samples = list(csv.DictReader(f))
                self.assertEqual(len(samples), 1268)
                for sample in samples:
                    ms = int(sample["elapsed_ms"])
                    self.assertEqual("27484/327484/1" in sample["pet_status_ids"], 120 <= ms < 5135)
                    self.assertEqual(
                        "27484/327484/0" in sample["pet_status_ids"], 120 <= ms < 30111
                    )
            self.assertEqual(rebuild(out / "private"), (SRC / "data.bin").read_bytes())
            for name, n in {
                "frames": 1299,
                "events": 203,
                "race_frames": 1268,
                "behavior": 168,
                "ecu_energy": 25,
                "active_feature": 25,
                "collision": 1,
            }.items():
                with (out / (name + ".csv")).open(encoding="utf-8-sig") as f:
                    rows = list(csv.DictReader(f))
                self.assertEqual(len(rows), n)
                if name == "race_frames":
                    self.assertTrue(all(int(r["time_ms"]) <= 84510 for r in rows))
                    self.assertTrue(all(0 <= float(r["power_1000"]) <= 1000 for r in rows))


if __name__ == "__main__":
    unittest.main()
