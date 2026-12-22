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
from qqfc.imports import PUBLIC_FILES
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
