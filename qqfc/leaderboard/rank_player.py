"""Optional foreground-only fallback for the official free replay UI."""

import re
import subprocess
import time
import unicodedata
from datetime import date

from qqfc.leaderboard.rank_screen import Screen
from qqfc.leaderboard.top100 import read_rep

PACKAGE = "com.tencent.tmgp.speedmobile"
BASE = f"/sdcard/Android/data/{PACKAGE}/files"


def clean(name):
    return "".join(c for c in unicodedata.normalize("NFKC", name) if c.isalnum())


class Player:
    def __init__(self, serial, course, mid):
        self.adb = ["adb"] + (["-s", serial] if serial else [])
        self.mid = mid
        self.size = None
        self.screen = Screen(course)

    def command(self, *args):
        try:
            return subprocess.run(
                [*self.adb, *args], capture_output=True, timeout=14, check=True
            ).stdout
        except (subprocess.SubprocessError, OSError):
            raise RuntimeError("ADB 失败，请核对 adb devices 和 --serial") from None

    def focus(self):
        if (PACKAGE + "/").encode() not in self.command(
            "shell", "dumpsys window windows | grep mCurrentFocus"
        ):
            raise RuntimeError("游戏已离开前台，停止操作")

    def capture(self):
        self.focus()
        im, size = self.screen.decode(self.command("exec-out", "screencap", "-p"))
        if self.size and size != self.size:
            raise RuntimeError("模拟器分辨率改变")
        self.size = size
        return im

    def point(self, x, y):
        return str(round(x * self.size[0] / 1920)), str(round(y * self.size[1] / 1080))

    def tap(self, x, y):
        self.focus()
        self.command("shell", "input", "tap", *self.point(x, y))

    def scroll(self, delta):
        self.focus()
        n = abs(delta)
        distance = min(620, 90 * n)
        a, b = (867, 867 - distance) if delta > 0 else (520, 520 + min(490, distance))
        self.command(
            "shell",
            "input",
            "swipe",
            *self.point(625, a),
            *self.point(625, b),
            "380" if n >= 6 else "660",
        )
        time.sleep(1.25)

    def page(self):
        for _ in range(3):
            im = self.capture()
            if self.screen.board(im):
                rows = self.screen.rows(im)
                if rows:
                    return rows
            time.sleep(0.6)
        raise RuntimeError("未确认目标赛道全国排行+及相邻名次，已停止")

    def locate(self, rank):
        recent = []
        for _ in range(36):
            rows = self.page()
            row = next((r for r in rows if r.rank == rank), None)
            if row:
                # The list can still be coasting after a swipe.
                check = next((r for r in self.page() if r.rank == rank), None)
                if (
                    check
                    and check.score_ms
                    and check.score_ms == row.score_ms
                    and abs(check.y - row.y) < 5
                ):
                    return check
                continue
            middle = rows[len(rows) // 2].rank
            if rows[0].rank < rank < rows[-1].rank:
                return None
            recent.append(middle)
            if len(recent) >= 4 and len(set(recent[-4:])) == 1:
                raise RuntimeError("榜单已到底或无法继续滚动")
            self.scroll(rank - middle)
        raise RuntimeError(f"无法可靠定位第 {rank} 名")

    def files(self):
        found = set()
        for folder in ("TempMatchVideos", "MatchVideos"):
            for name in self.command("shell", "ls", f"{BASE}/{folder}").decode().split():
                if re.fullmatch(rf"{self.mid}_[0-9]+\.rep", name):
                    found.add(f"{BASE}/{folder}/{name}")
        return found

    def payload(self, path):
        data = self.command("exec-out", "cat", path)
        h, _ = read_rep(data)
        if path.rsplit("/", 1)[1] != f"{h['map_id']}_{h['video_mark']}.rep":
            raise RuntimeError("文件名与录像标记不一致")
        return h, data

    def confirm(self, expected):
        time.sleep(0.55)
        if self.screen.dialog(self.capture()) != expected:
            raise RuntimeError("未识别到预期的免费回放提示，未确认")
        self.tap(1190, 750)

    def return_to_board(self):
        # Tap an empty part of the track to reveal the overlay, never the top right.
        deadline = time.monotonic() + 55
        revealed = 0
        while time.monotonic() < deadline:
            time.sleep(0.6)
            im = self.capture()
            if self.screen.board(im):
                return
            if self.screen.dialog(im) == "exit":
                self.confirm("exit")
                break
            state = self.screen.replay(im)
            if state == "toolbar":
                self.tap(96, 42)
                self.confirm("exit")
                break
            if state == "replay" and revealed < 3:
                self.tap(970, 360)
                revealed += 1
        else:
            raise RuntimeError("未识别回放工具栏，请手动退出回放后恢复")
        deadline = time.monotonic() + 40
        while time.monotonic() < deadline:
            time.sleep(1)
            if self.screen.board(self.capture()):
                return
        raise RuntimeError("未返回原赛道全国榜")

    def collect_one(self, collection, row):
        before = self.files()
        fresh = next((r for r in self.page() if r.rank == row.rank), None)
        if not fresh or fresh.score_ms != row.score_ms or abs(fresh.y - row.y) > 5:
            raise RuntimeError("榜单发生变化，未点播")
        self.tap(901, fresh.y)
        self.confirm("play")
        print(f"#{row.rank:03} 等待游戏缓存…", flush=True)
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            time.sleep(0.6)
            added = self.files() - before
            if added:
                break
        try:
            if len(added) == 1:
                time.sleep(0.4)
                _, data = self.payload(added.pop())
                collection.save(row.rank, row.score_ms, data, "national_ui_new_file")
                return
            if not added and len(clean(row.name)) >= 2:
                matches = []
                for path in before:
                    h, data = self.payload(path)
                    if h.get("score_ms") == row.score_ms and clean(h.get("name", "")) == clean(
                        row.name
                    ):
                        matches.append(data)
                if len(matches) == 1:
                    collection.save(
                        row.rank, row.score_ms, matches[0], "national_ui_cached_name_score"
                    )
                    return
            collection.write(row.rank, status="缓存无唯一匹配，待核对")
        finally:
            self.return_to_board()


def collect(collection, course, opts):
    player = Player(opts.serial, course, collection.mid)
    if opts.preview:
        for row in player.page():
            print(f"{course} 全国排行+ #{row.rank} {row.score_ms} ms")
        return 0
    failures = 0
    for rank in range(opts.start, opts.end + 1):
        if collection.done(rank):
            continue
        if date.today() != opts.day:
            raise RuntimeError("日期已变更，请重开快照")
        print(f"定位全国榜第 {rank} 名", flush=True)
        row = player.locate(rank)
        if row:
            player.collect_one(collection, row)
        else:
            collection.write(rank, status="未识别到可用的回放按钮")
        if not collection.done(rank):
            failures += 1
    return int(bool(failures))
