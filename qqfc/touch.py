"""Manual, time-limited BlueStacks touch capture for a foreground QQSpeed practice run."""

import argparse
import csv
import queue
import re
import subprocess
import threading
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

GAME = "com.tencent.tmgp.speedmobile/"
LINE = re.compile(
    r"^\[\s*(\d+)\.(\d{6})\]\s+(?:/dev/input/event\d+:\s+)?"
    r"([\da-f]{4})\s+([\da-f]{4})\s+([\da-f]{8})$",
    re.I,
)


def query(adb, *args):
    return subprocess.check_output(
        [*adb, "shell", *args],
        timeout=5,
        encoding="utf8",
        errors="replace",
        stderr=subprocess.STDOUT,
    )


def display(adb):
    info = query(adb, "dumpsys", "input")
    focus = re.search(r"FocusedWindow:.*", info)
    if not focus or GAME not in focus[0]:
        raise ValueError("QQ 飞车手游未在安卓前台，停止采集")
    dims = [
        re.search(rf"Surface{field}: (\d+)", info) for field in ("Width", "Height", "Orientation")
    ]
    if not all(dims) or int(dims[2][1]) or min(int(m[1]) for m in dims[:2]) < 2:
        raise ValueError("未识别到未旋转的蓝叠触摸屏")
    return int(dims[0][1]), int(dims[1][1])


def device(info):
    for part in re.split(r"add device \d+: ", info):
        node = re.match(r"/dev/input/event\d+\b", part)
        if not node or not re.search(r'name:\s+"BlueStacks Virtual Touch"', part):
            continue
        axes = {}
        for name in ["SLOT", "POSITION_X", "POSITION_Y", "TRACKING_ID"]:
            span = re.search(rf"ABS_MT_{name}\s*:.*?min 0, max (\d+)", part)
            if not span or int(span[1]) < 1:
                break
            axes[name] = int(span[1])
        if len(axes) == 4:
            return node[0], axes["SLOT"] + 1, axes["POSITION_X"], axes["POSITION_Y"]
    raise ValueError("没有找到可读取的 BlueStacks Virtual Touch 多点触摸设备")


class TouchStream:
    """Type B multitouch. Only consume ABS_MT and SYN, never keyboard events."""

    def __init__(self, slots, x_max, y_max, width, height):
        self.points = [[None, None, None] for _ in range(slots)]
        self.published = {}
        self.slot = 0
        self.scale = ((width - 1) / x_max, (height - 1) / y_max)
        self.origin = None

    def feed(self, line):
        match = LINE.match(line.strip())
        if not match:
            return []
        sec, us, typ, code, value = match.groups()
        typ, code, value = (int(v, 16) for v in (typ, code, value))
        if typ == 3:
            if code == 0x2F:
                if value >= len(self.points):
                    raise ValueError("触点编号超出设备范围")
                self.slot = value
            elif code == 0x39:
                self.points[self.slot][0] = None if value == 0xFFFFFFFF else value
            elif code in (0x35, 0x36):
                self.points[self.slot][code - 0x34] = value
        if typ == 0 and code == 3:
            raise ValueError("触摸事件丢失，本次采集已停止")
        if typ or code:
            return []
        stamp = int(sec) * 1_000_000 + int(us)
        rows = []
        for slot, (track, x, y) in enumerate(self.points):
            old = self.published.get(slot)
            if old and old[0] != track:
                rows.append(("up", slot, *old))
                del self.published[slot]
                old = None
            if track is None:
                continue
            # The first contact after opening a device can lack an unchanged axis.
            point = (
                track,
                round(x * self.scale[0]) if x is not None else None,
                round(y * self.scale[1]) if y is not None else None,
            )
            if old != point:
                rows.append(("move" if old else "down", slot, *point))
                self.published[slot] = point
        if rows and self.origin is None:
            self.origin = stamp
        return [(stamp, (stamp - self.origin) / 1000, *row) for row in rows]


def record(adb, spec, size, seconds, folder):
    node, slots, xmax, ymax = spec
    parser = TouchStream(slots, xmax, ymax, *size)
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / datetime.now().strftime("touch-%Y%m%d-%H%M%S-%f.csv")
    lines = queue.SimpleQueue()
    counts = Counter()
    with path.open("x", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "device_us",
                "since_first_ms",
                "action",
                "slot",
                "contact",
                "x",
                "y",
                "width",
                "height",
            ]
        )
        proc = subprocess.Popen(
            [*adb, "shell", "getevent", "-qt", node],
            stdout=subprocess.PIPE,
            text=True,
            errors="replace",
        )

        def read():
            for line in proc.stdout:
                lines.put(line)

        worker = threading.Thread(target=read, daemon=True)
        print(f"开始采集，最长 {seconds} 秒。Ctrl+C 提前停止。文件 {path}", flush=True)
        worker.start()
        end = time.monotonic() + seconds
        try:
            while time.monotonic() < end:
                time.sleep(min(0.5, max(0, end - time.monotonic())))
                if proc.poll() is not None:
                    raise ValueError("触摸设备已断开或 getevent 退出")
                # Hold the batch until the next foreground check succeeds.
                batch = lines.qsize()
                if display(adb) != size:
                    raise ValueError("屏幕尺寸改变，停止采集")
                for _ in range(batch):
                    for row in parser.feed(lines.get()):
                        writer.writerow((*row, *size))
                        counts[row[2]] += 1
                f.flush()
        except KeyboardInterrupt:
            pass
        finally:
            proc.kill()
            proc.wait(timeout=5)
            worker.join(timeout=2)
            proc.stdout.close()
            print(f"按下 {counts['down']}，移动 {counts['move']}，松开 {counts['up']}")
            if parser.published:
                print("停止时存在未松开的触点，末尾动作可能不完整")
            if not counts:
                print("没有采到触摸。请分别测试鼠标点击与模拟器按键映射。")


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--serial", default="emulator-5554")
    cli.add_argument("--record", type=int, metavar="SECONDS", help="显式开始采集，默认仅检查")
    args = cli.parse_args()
    if args.record is not None and not 1 <= args.record <= 600:
        cli.error("采集时长须在 1 到 600 秒之间")
    adb = ["adb", "-s", args.serial]
    try:
        size = display(adb)
        spec = device(query(adb, "getevent", "-lp"))
        print(f"蓝叠触摸屏 {spec[0]} · {size[0]}×{size[1]} · {spec[1]} 个触点槽")
        if args.record is not None:
            record(adb, spec, size, args.record, Path("exports/touch"))
        else:
            print("仅检查设备，未开始采集")
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        cli.error(str(exc))


if __name__ == "__main__":
    main()
