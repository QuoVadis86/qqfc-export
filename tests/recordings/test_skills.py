import csv
import tempfile
import unittest
from pathlib import Path

from qqfc.recordings.skills import DRIFT_IDS, SKILLS, write_skills


class SkillTests(unittest.TestCase):
    def test_complete_marker_range(self):
        self.assertEqual(set(SKILLS), set(range(1, 104)))
        self.assertEqual(len(set(symbol for _, symbol in SKILLS.values())), 103)

    def test_markers_do_not_require_active_drift(self):
        frames = [
            dict(time_ms=t, dazzle_skill=code, after_score=int(t >= 6), state_drifting=0)
            for t, code in enumerate([0, 66, 84, 68, 68, 254, 22])
        ]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            write_skills(folder, frames)
            with (folder / "skills.csv").open(encoding="utf-8-sig", newline="") as f:
                rows = list(csv.DictReader(f))
        self.assertEqual([r["time_ms"] for r in rows], list("12345"))
        self.assertEqual(rows[0]["skill_name"], "进阶氮气出弯")
        self.assertEqual(rows[1]["skill_name"], "小漂双喷")
        self.assertEqual(rows[1]["skill_enum"], "AdvancedDualBoost")
        self.assertEqual(rows[2]["skill_name"], "弹射甩尾")
        self.assertEqual(rows[-1]["dazzle_skill"], "254")
        self.assertEqual(rows[-1]["skill_enum"], "")
        self.assertTrue(set(DRIFT_IDS).issubset(SKILLS))
