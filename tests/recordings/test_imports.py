import io
import json
import tempfile
import unittest
import zipfile
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import patch

from qqfc.example import sample
from qqfc.recordings.imports import PUBLIC_FILES
from qqfc.recordings.library import organize
from qqfc.serve import create_server

SAMPLE = Path("exports/tiangong_84510/private/original.rep")


class ImportTests(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.server = create_server(self.root, 0)
        self.addCleanup(self.server.server_close)
        Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        self.addCleanup(self.server.shutdown)
        self.headers = {
            "Origin": f"http://127.0.0.1:{self.server.server_port}",
            "X-QQFC-Import": "1",
        }

    def request(self, path, body=None, headers=None):
        with_connection = HTTPConnection("127.0.0.1", self.server.server_port, timeout=20)
        try:
            with_connection.request(
                "GET" if body is None else "POST",
                path,
                body,
                headers if headers is not None else self.headers,
            )
            res = with_connection.getresponse()
            return res.status, res.read()
        finally:
            with_connection.close()

    def test_reject_invalid(self):
        for payload in (b"bad", b"PK\x03\x04bad", b"QQSpeedMobile\0"):
            self.assertEqual(self.request("/api/import/rep", payload)[0], 422)
        self.assertEqual(self.request("/api/import/rep", b"data", {})[0], 403)
        self.assertEqual(
            self.request(
                "/api/import/rep", b"data", {**self.headers, "Origin": "https://example.org"}
            )[0],
            403,
        )
        self.assertEqual(self.request("/api/import/rep", b"", self.headers)[0], 413)
        self.assertEqual(self.request("/api/runs")[1], b"[]")
        self.assertEqual(self.request("/api/runs/" + "a" * 64 + "/private/original.rep")[0], 404)
        self.assertEqual(self.request("/api/runs/../../summary.json")[0], 404)

    def test_clean_install_upload(self):
        payload = sample()
        status, response = self.request("/api/import/rep", payload)
        self.assertEqual(status, 201, response[:200])
        entry = json.loads(response)["entry"]
        self.assertEqual(entry["frame_count"], 81)
        self.assertEqual(entry["packets"], 86)
        url = "/api/runs/" + entry["run"] + "/analysis.zip"
        with zipfile.ZipFile(io.BytesIO(self.request(url)[1])) as files:
            self.assertFalse(set(files.namelist()) - set(PUBLIC_FILES))
            self.assertTrue(json.loads(files.read("audit.json"))["byte_exact"])
            self.assertEqual(len(files.read("skills.csv").splitlines()), 5)
            nitro = json.loads(files.read("nitro_summary.json"))
            self.assertEqual((nitro["onsets"], nitro["matched"]), (2, 1))
        self.assertEqual(self.request("/api/import/rep", payload)[0], 200)

    def test_driver_display_and_map_folders(self):
        payload = bytearray(sample())
        name = "\u2068测试/车手<甲>\ue810".encode()
        payload[18:22] = (int.from_bytes(payload[18:22], "big") + len(name)).to_bytes(4, "big")
        payload[75:79] = len(name).to_bytes(4, "big")
        payload[79:79] = name
        status, response = self.request("/api/import/rep", payload)
        self.assertEqual(status, 201, response[:200])
        entry = json.loads(response)["entry"]
        self.assertEqual(entry["driver"], "测试/车手<甲>")
        self.assertEqual(json.loads(self.request("/api/runs")[1]), [entry])
        folder = self.root / "uploads" / entry["run"]
        self.assertNotIn("driver", json.loads((folder / "trajectory.json").read_bytes()))
        self.assertNotIn("player_uid", entry)
        (copy,) = (self.root / "影子文件").glob("*/*.rep")
        self.assertEqual(copy.parent.name, "地图 (900001)")
        self.assertIn("测试_车手_甲_", copy.name)
        self.assertEqual(copy.read_bytes(), payload)
        self.assertEqual(self.request("/api/import/rep", payload)[0], 200)
        self.assertEqual(organize(self.root), {copy})
        payload[38:42] = (206).to_bytes(4, "big")
        self.assertEqual(self.request("/api/import/rep", payload)[0], 201)
        self.assertEqual(len({f.parent for f in organize(self.root)}), 2)
        (folder / "private/header.json").rename(folder / "private/old.json")
        entries = json.loads(self.request("/api/runs")[1])
        self.assertEqual(next(r for r in entries if r["run"] == entry["run"])["driver"], "")

    @unittest.skipUnless(SAMPLE.is_file(), "requires local REP")
    def test_roundtrip(self):
        rep = SAMPLE.read_bytes()
        status, response = self.request("/api/import/rep", rep)
        self.assertEqual(status, 201, response[:200])
        entry = json.loads(response)["entry"]
        self.assertEqual(entry["frame_count"], 1268)
        self.assertFalse(entry["aligned"])
        self.assertEqual(json.loads(self.request("/api/runs")[1]), [entry])
        path = "/api/runs/" + entry["run"] + "/"
        self.assertEqual(self.request(path + "private/header.json")[0], 404)
        ghost = json.loads(self.request(path + "trajectory.json")[1])
        self.assertEqual(len(ghost["frames"]), 1268)
        side = [f for f in ghost["frames"] if f.get("dazzle_skill") == 21]
        self.assertEqual([(f["t"], f["key_side_drift"]) for f in side], [(57469, 1)])
        self.assertEqual(len(ghost["effects"]), 3)
        self.assertTrue(ghost["audit"]["byte_exact"])
        with zipfile.ZipFile(io.BytesIO(self.request(path + "analysis.zip")[1])) as files:
            self.assertFalse(set(files.namelist()) - set(PUBLIC_FILES))
            self.assertEqual(files.read("transitions.csv").count(b"boost_n2o,"), 23)
            self.assertEqual(len(files.read("skills.csv").splitlines()), 139)
            self.assertEqual(files.read("skills.csv").count(b"AdvancedBoostOutCorners"), 5)
            self.assertEqual(
                files.read("race_frames.csv"), self.request(path + "race_frames.csv")[1]
            )
        with patch("qqfc.qr.fetch_poster", return_value=rep):
            status, response = self.request("/api/import/poster", b"\x89PNG\r\n\x1a\n")
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(response)["reused"])
        self.assertEqual(len(list((self.root / "uploads").iterdir())), 1)
