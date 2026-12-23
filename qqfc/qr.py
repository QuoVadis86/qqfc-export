"""Download a QQSpeedMobile replay from a game-issued share poster."""

import argparse
import json
import os
import re
import zipfile
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import HTTPRedirectHandler, build_opener

from qqfc.replay import export_bytes

LIMIT = 32 * 1024 * 1024
REPLAY = re.compile(
    r"QsmShareRecord-(qsm-[0-9]+\.[a-z0-9]+\.gfp\.tencent-cloud\.com/"
    r"RenewableRecord-[0-9]{8}-[0-9]{6}-[0-9]+-[0-9]+\.rep)"
)


def replay_url(payload):
    link = urlsplit(payload)
    if (
        link.scheme not in ("http", "https")
        or link.netloc != "gamecenter.qq.com"
        or link.path != "/gcjump"
    ):
        raise ValueError("不是已识别的 QQ 游戏中心分享码")
    params = parse_qs(link.query, max_num_fields=32)
    records = params.get("gamedata", [])
    if params.get("appid") != ["1104922185"] or len(records) != 1:
        raise ValueError("不是 QQ 飞车手游的有效分享参数")
    match = REPLAY.fullmatch(records[0])
    if not match:
        raise ValueError("分享文件地址与已验证的录像格式不同，未发起网络请求")
    return "https://" + match[1]


def from_image(path):
    return decode_image(path.read_bytes())


def decode_image(data):
    os.environ.setdefault("OPENCV_IO_MAX_IMAGE_PIXELS", "24000000")
    import cv2
    import numpy as np

    try:
        gray = cv2.imdecode(np.frombuffer(data, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
    except cv2.error:
        raise ValueError("无法读取图片，请使用不超过 2400 万像素的分享图") from None
    if gray is None:
        raise ValueError("无法读取图片")
    detector = cv2.QRCodeDetector()
    h, w = gray.shape
    r = min(h, w) // 3
    center = gray[h // 2 - r : h // 2 + r, w // 2 - r : w // 2 + r]
    poster = gray[round(h * 0.20) : round(h * 0.67), round(w * 0.365) : round(w * 0.635)]
    for crop in (gray, poster, center):
        if not crop.size:
            continue
        for scale in (1, 0.5, 0.75, 1.25):
            try:
                scaled = cv2.resize(crop, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                data = detector.detectAndDecodeBytes(scaled)[0]
            except cv2.error:
                continue
            if data:
                try:
                    return replay_url(data.decode("ascii"))
                except UnicodeDecodeError:
                    raise ValueError("二维码不属于已识别的飞车分享格式") from None
    raise ValueError("未读出二维码，请使用清晰的原图或含白边的二维码截图")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch_poster(data):
    return fetch_record(decode_image(data))


def fetch_record(url):
    """Use the same narrow origin and file format for direct game share links."""
    if (
        not isinstance(url, str)
        or not url.startswith("https://")
        or not REPLAY.fullmatch("QsmShareRecord-" + url[8:])
    ):
        raise ValueError("只支持已验证的腾讯录像分享地址")
    # No game login, browser cookies, QR attribution parameters or open redirects.
    try:
        with build_opener(NoRedirect).open(url, timeout=20) as response:
            blob = response.read(LIMIT + 1)
    except HTTPError as exc:
        raise ValueError(f"分享服务返回 HTTP {exc.code}，未取得录像") from None
    except URLError:
        raise ValueError("无法连接录像分享服务，请检查网络") from None
    if len(blob) > LIMIT or not blob.startswith(b"PK\x03\x04"):
        raise ValueError("响应不是受支持的 REP 压缩包或超过 32 MiB")
    return blob


def download(image, folder):
    if folder.exists():
        raise FileExistsError("输出目录已存在，请选择新目录")
    return export_bytes(fetch_poster(image.read_bytes()), folder)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(download(args.image, args.out), ensure_ascii=False, indent=2))
    except ImportError:
        parser.error("二维码识别需要 opencv-python 4.13 和 numpy")
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.error(str(exc))
