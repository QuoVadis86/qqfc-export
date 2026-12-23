import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from qqfc import example, qr
from qqfc.leaderboard.rank_player import Player, collect
from qqfc.leaderboard.rank_screen import Row, consistent, score_ms
from qqfc.leaderboard.top100 import Collection, select, source_rows

DAY = "2026-12-23"
LINK = "https://qsm-123.sz.gfp.tencent-cloud.com/RenewableRecord-20261223-123456-1-2.rep"


def row(rank, **updates):
    return {
        "board": "national_plus",
        "map_id": 900001,
        "Rank": rank,
        "FinishTime": 8000,
        "RecordUrl": LINK,
        **updates,
    }


class Top100Tests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.c = Collection(self.root, 900001, "qq", DAY)

    def selected(self, rows):
        return select(rows, 900001, "qq", DAY, 1, 100)

    def test_filter_board_scope_and_candidates(self):
        path = self.root / "list.json"
        data = [
            row(1),
            row(2, board="zone"),
            row(3, channel="wechat"),
            row(4, observed_on="2026-12-22"),
            row(5, map_id=206),
            row(6, observed_rank="", candidate_rank=6),
            row(100),
            row(101),
        ]
        path.write_text(json.dumps({"records": data}))
        self.assertEqual(list(self.selected(source_rows(str(path)))), [1, 100])
        with self.assertRaises(ValueError):
            self.selected([row(1), row(1)])

    def test_resume_and_check_scores_without_leaking_urls(self):
        entries = self.selected([row(4), row(5, FinishTime=7900)])
        with (
            patch("qqfc.qr.fetch_record", return_value=example.sample()) as fetch,
            patch("qqfc.leaderboard.top100.time.sleep"),
        ):
            self.assertEqual(self.c.fetch(entries), 1)
            self.assertEqual(fetch.call_count, 2)
            again = Collection(self.root, 900001, "qq", DAY)
            self.assertTrue(again.done(4))
            self.assertFalse(again.done(5))
            self.assertEqual(again.fetch(self.selected([row(4)])), 0)
            self.assertEqual(fetch.call_count, 2)
            self.assertNotIn("tencent-cloud", again.path.read_text("utf8"))
            self.assertNotIn("player_uid", again.path.read_text("utf8"))

    def test_same_time_distinct_replays_and_duplicate(self):
        self.c.save(4, 8000, example.sample(0), "test")
        self.c.save(5, 8000, example.sample(1), "test")
        with self.assertRaises(ValueError):
            self.c.save(6, 8000, example.sample(0), "test")
        wrong_map = Collection(self.root, 206, "qq", DAY)
        with self.assertRaises(ValueError):
            wrong_map.save(1, 8000, example.sample(0), "test")
        self.c.report()
        report = json.loads((self.c.folder / "summary.json").read_text())
        self.assertEqual(report["collected"], 2)
        self.assertEqual(len(report["missing"]), 98)

    def test_direct_url_validation_before_network(self):
        with patch("qqfc.qr.build_opener") as opener:
            for url in (
                LINK + "?token=x",
                LINK.replace("https", "http"),
                LINK.replace(".com/", ".com.bad/"),
                LINK.replace("qsm-123.", "127.0.0.1/"),
                "https://example.org/other.rep",
            ):
                with self.assertRaises(ValueError):
                    qr.fetch_record(url)
            opener.assert_not_called()

    def test_ui_needs_independent_rank_and_exact_dialog(self):
        a, b, c = Row(9, 79420, 520), Row(10, 79460, 686), Row(17, 79460, 852)
        self.assertEqual(consistent([a, b, c]), [a, b])
        self.assertEqual(consistent([a]), [])
        self.assertEqual(score_ms("01:19:46"), 79460)
        self.assertIsNone(score_ms("01:79:46"))
        player = Player.__new__(Player)
        player.capture = Mock()
        player.tap = Mock()
        player.screen = Mock()
        player.screen.dialog.return_value = "exit"
        with patch("qqfc.leaderboard.rank_player.time.sleep"), self.assertRaises(RuntimeError):
            player.confirm("play")
        player.tap.assert_not_called()

    def test_ui_new_rep_and_resume(self):
        player = Player.__new__(Player)
        item = Row(10, 8000, 686)
        player.files = Mock(side_effect=[set(), {"a.rep"}])
        player.payload = Mock(return_value=({}, example.sample()))
        player.page = Mock(return_value=[item])
        player.tap = Mock()
        player.confirm = Mock()
        player.return_to_board = Mock()
        with patch("qqfc.leaderboard.rank_player.time.sleep"):
            player.collect_one(self.c, item)
        player.confirm.assert_called_once_with("play")
        player.return_to_board.assert_called_once()
        self.assertTrue(self.c.done(10))
        opts = SimpleNamespace(serial=None, preview=False, start=10, end=10)
        with patch("qqfc.leaderboard.rank_player.Player") as factory:
            self.assertEqual(collect(self.c, "course", opts), 0)
            factory.return_value.locate.assert_not_called()
