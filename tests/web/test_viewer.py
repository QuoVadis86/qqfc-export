import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from qqfc import viewer


class ViewerTests(TestCase):
    def test_build_without_game_or_catalog(self):
        with tempfile.TemporaryDirectory() as work, patch.object(viewer, "OUT", Path(work)):
            viewer.build()
            self.assertTrue((Path(work) / "index.html").is_file())
            self.assertEqual(viewer.local_data()["ghosts"], [])

    def test_minimal_trajectory(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "route.csv"
            path.write_text("time_ms,x,y,z,uid\n0,1,2,3,private\n25,2,3,4,private\n")
            g = viewer.trajectory(path, 123, "example")
            self.assertEqual(g["score_ms"], 25)
            self.assertEqual(g["frames"][1], dict(t=25, x=2, y=3, z=4))

    def test_bad_trajectory(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / "route.csv"
            for last in ["0,4,5,6", "1,nan,5,6", "1,4,inf,6"]:
                path.write_text("time_ms,x,y,z\n0,1,2,3\n" + last + "\n")
                with self.assertRaises(ValueError):
                    viewer.trajectory(path, 123, "example")

    def test_demo_build_no_local_data(self):
        with tempfile.TemporaryDirectory() as work, patch.object(viewer, "OUT", Path(work)):
            viewer.build(demo=True)
            html = (Path(work) / "demo.html").read_text(encoding="utf8")
            self.assertIn("trajectory.v1", html)
            self.assertNotIn("/*CATALOG*/", html)
            self.assertNotIn("/*SCRIPT*/", html)
            self.assertNotIn("/*STYLES*/", html)
            self.assertNotIn("original.rep", html)
