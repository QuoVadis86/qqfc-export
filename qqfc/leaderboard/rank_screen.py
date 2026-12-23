"""Recognize the 16:9 national leaderboard and the two free replay dialogs locally."""

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Row:
    rank: int
    score_ms: int | None
    y: int
    name: str = ""


def score_ms(text):
    match = re.fullmatch(r"(\d\d)[:.：]([0-5]\d)[:.：](\d\d)", text)
    if match:
        minutes, seconds, hundredths = map(int, match.groups())
        return minutes * 60000 + seconds * 1000 + hundredths * 10
    return None


def consistent(rows):
    """Admit a row only if another independent number confirms its position."""
    valid = []
    for row in rows:
        if any(
            other.rank != row.rank and abs(other.y - row.y - 166 * (other.rank - row.rank)) < 9
            for other in rows
        ):
            valid.append(row)
    return sorted(valid, key=lambda r: r.rank)


class Screen:
    def __init__(self, course):
        import cv2
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR

        self.cv = cv2
        self.np = np
        self.ocr = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)
        self.course = course.replace(" ", "")
        # Generic ring and triangle, drawn at the normalized 1920 x 1080 scale.
        self.icon = np.zeros((56, 56), np.uint8)
        cv2.ellipse(self.icon, (28, 28), (23, 23), 0, 32, 335, 255, 4, cv2.LINE_AA)
        cv2.fillConvexPoly(self.icon, np.array([[23, 18], [39, 28], [23, 38]]), 255)
        cv2.fillConvexPoly(self.icon, np.array([[40, 19], [51, 12], [51, 24]]), 255)

    def decode(self, data):
        im = self.cv.imdecode(self.np.frombuffer(data, self.np.uint8), 1)
        if im is None:
            raise RuntimeError("ADB 截图失败")
        h, w = im.shape[:2]
        if w * 9 != h * 16 or h < 720:
            raise RuntimeError("仅支持 16:9 横屏，至少 1280×720")
        return self.cv.resize(im, (1920, 1080), interpolation=self.cv.INTER_AREA), (w, h)

    def read(self, part, threshold=0.8):
        result, _ = self.ocr(part.copy(), use_det=False, use_cls=False)
        if result and result[0][1] >= threshold:
            return result[0][0].replace(" ", "")
        return ""

    def board(self, im):
        return (
            im[122:162, 290:358].mean() > 175
            and im[122:162, 672:750].mean() < 110
            and self.read(im[112:176, 356:560]) == "全国排行+"
            and self.read(im[6:74, 534:730]) == "极速之巅"
            and self.read(im[420:470, 272:690]) == self.course
        )

    def dialog(self, im):
        if not (im[716:776, 1020:1090, 2].mean() > 185 and im[130:160, 300:355].mean() < 120):
            return ""
        text = self.read(im[490:570, 780:1140], 0.94).rstrip("？?")
        action = {"是否播放玩家录像": "play", "您确定要退出录像吗": "exit"}.get(text)
        if (
            action
            and self.read(im[712:776, 1130:1248], 0.94) == "确定"
            and self.read(im[718:776, 678:780], 0.94) == "取消"
        ):
            return action
        return ""

    def replay(self, im):
        # Check toolbar independently. Never touch the challenge button.
        if self.read(im[12:72, 1660:1872], 0.94) == "实时挑战":
            if re.fullmatch(r"\d+:\d+/\d+:\d+", self.read(im[986:1060, 706:950])):
                return "toolbar"
        if self.read(im[20:80, 860:1108], 0.75).startswith("录像回放中"):
            return "replay"
        return ""

    def centers(self, im):
        cv = self.cv
        strip = cv.cvtColor(im[476:946, 860:942], cv.COLOR_BGR2GRAY)
        high = cv.subtract(strip, cv.GaussianBlur(strip, (0, 0), 4))
        matches = cv.matchTemplate(high, self.icon, cv.TM_CCOEFF_NORMED)
        for _ in range(3):
            _, score, _, (x, y) = cv.minMaxLoc(matches)
            if score < 0.50:
                break
            if abs(x - 13) < 6:
                yield y + 504
            matches[max(0, y - 90) : y + 90] = 0

    def cyan(self, im):
        hsv = self.cv.cvtColor(im, self.cv.COLOR_BGR2HSV)
        return 255 - self.cv.inRange(hsv, (78, 48, 122), (110, 255, 255))

    def rows(self, im):
        result = []
        for y in self.centers(im):
            part = im[y - 46 : y + 28, 302:374]
            num = self.read(part, 0.80)
            if not re.fullmatch(r"[1-9]\d?|100", num):
                num = self.read(self.cyan(im[y - 46 : y + 28, 282:392]), 0.86)
            if not re.fullmatch(r"[1-9]\d?|100", num):
                num = self.read(self.cyan(part), 0.86)
            if not re.fullmatch(r"[1-9]\d?|100", num):
                continue
            clock = im[y + 2 : y + 47, 722:866]
            ms = score_ms(self.read(clock)) or score_ms(self.read(self.cyan(clock)))
            name = self.read(im[y - 52 : y - 6, 626:872])
            result.append(Row(int(num), ms, y, name))
        return consistent(result)
