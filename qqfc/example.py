"""Generate two deterministic parser fixtures without game files or player data."""

import argparse
import math
import struct
from pathlib import Path

from qqfc.replay import MAGIC, MOVE, PACKET


def _component(value):
    whole, fraction = divmod(round(abs(value) * 100), 100)
    return ((value < 0) << 20) | (whole << 7) | fraction


def _transfer(t, kind, body):
    size = len(body) + 34
    head = struct.pack(">H14xBHBQIH", size, 6 if kind == 3 else 2, 3019, 1, 1, t, kind)
    return PACKET.pack(3019, t, size) + head + body


def sample(variant=0):
    """A short sine-shaped path and artificial controls. Only for local tests."""
    info = struct.pack(">QQIBBBQB", 0, 0, 900001, 0, 0, 0, 1, 1)
    info += struct.pack(">QIIIBI", 1, 0, 1, 4006, 0, 0)
    info += struct.pack(">BBBIBBB", 0, 0, 1, 8000, 0, 1, 0)
    result = bytearray(MAGIC + struct.pack(">II", 4006, len(info)) + info)
    for i in range(81):
        t = i * 100
        angle = i / 9 + variant * 0.3
        x = 12 * math.sin(angle)
        vx = 12 / 0.9 * math.cos(angle)
        yaw = round(math.degrees(math.atan2(vx, 20))) % 360
        drift = 10 <= i <= 19 or 41 <= i <= 49
        keys = 2 if math.sin(angle) > 0.25 else 4 if math.sin(angle) < -0.25 else 0
        if drift:
            keys |= 1 << 14
        if i == 25:
            keys |= 1 << 4
        state = (drift << 14) | ((25 <= i < 36 or 60 <= i < 71) << 8)
        skill = {12: 22, 21: 29, 43: 3, 51: 66}.get(i, 0)
        if i in (0, 25, 36, 60, 71):
            bits = 2 if i in (25, 60) else 0
            body = struct.pack(">HI", 1, 8) + struct.pack("<fI", t / 1000, bits)
            result.extend(_transfer(t, 2, body))
        position = (_component(x) << 42) | _component(2 * i)
        velocity = (_component(vx) << 42) | _component(20)
        result.extend(
            _transfer(
                t,
                3,
                MOVE.pack(
                    position,
                    yaw << 9,
                    velocity,
                    0,
                    0,
                    0,
                    0,
                    0,
                    keys,
                    state,
                    0,
                    0,
                    0,
                    i,
                    1,
                    skill,
                    i // 10,
                    0,
                ),
            )
        )
    return bytes(result)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("exports"))
    out = parser.parse_args().out
    out.mkdir(exist_ok=True, parents=True)
    for variant, name in enumerate(("example-a.rep", "example-b.rep")):
        path = out / name
        payload = sample(variant)
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(payload)
        elif path.read_bytes() != payload:
            parser.error(f"Refusing to overwrite {path}. Choose another --out directory.")
        print(path)
