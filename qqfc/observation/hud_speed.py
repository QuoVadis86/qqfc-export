"""Local speedometer calibration for BlueStacks 1314x758. No gameplay controls."""

from functools import lru_cache

from qqfc.observation.vehicle_state import Reading, Stamp, VehicleState

# Per-digit average brightness by cell, quantized to 4 bits. Integer and
# fractional glyphs have different sizes. Calibrated on 53 practice frames.
INTEGER = (
    "039a7a301dfd7ff75ff83ffa7ff64ffa5ff82ffc8ff55ff84ff91ffd9ff55ff84efa7ff705dbbd70",
    "500029a1d338fff5d4befff2e401dff2d400bff4d300eff0e600aff4d400dff0d300bff47000cff2",
    "04a97a301efb7fe66ff43ff949809ff70003efe3002efe40008ffa0008ff90003ffe76527ffffff4",
    "06a87b602ffc6ff74ff81ffa12215ff7000cffd10005cff72cc70ffd6ff63ff92efb6ff806dd9e91",
    "003cccb0007ffff301defff107f8efe20bf3dff36fa1fff07fc2cff5dff8eff84552cfe50000dff0",
    "5cc87cc16ff959827ff323109ffdffe46ee86ffb00005ff849930ffecff35ff97ff96ff907dc8e81",
    "05a6aa503ff98ff78ff42aa7aff366408ffefff6cff28ff78ff53ffcbff26ff87ff78ff708ebbd80",
    "0ccb5cc01aca8ff30000dfe10004ffb00006ff90000dff20000dff10006ff900009ff60000dfe200",
    "05a89a503ffa8ff67ff65ff85ff78ff60bffffc08ff9cff57ff62ffcaff26ff86ff78ff708e9ed81",
    "05a7aa403ffa8ff67ff53ff99ff44ffa7ff73ffb7ffddff704997ffd58816ff86ff78ff608e9ed70",
)
TENTHS = (
    "0069a304f9fc09f2fd0df1fb0ed3f80fa6f73f88f57f7bf14fafa0065700",
    "001a3006ef301cff0000fe0000fb0003f90006f70007f5000bf100078000",
    "003b8700ed9f04f79f0272ee0009f7002fd000cf3007f7001ffca0189880",
    "009ac506fafd08f3ed0003f8006ff2001af72f98f66f8bf25fbfc0076820",
    "0006cc000eff005efe00c9fb02f5f80aa7f70ebaf72fedf5000ee0000770",
    "02ca9b06f96607f3500bfefa0bc2fc0002fa1d75f75f87f62fade0065730",
    "0059b604f9de08f3890df6820efdf80fc3f82f97f76f78f53faed0065720",
    "06c7c507b9f4000de0002fa0008f6000df0003fa0008f6000ef100086000",
    "006aa703f9ee07f5ee07f7fa06fff40ee9f71fa7f75f88f54fbee0065830",
    "0068b503f9de08f4df0cf1ee0df2fb0dfef90277f73c78f52faed0065820",
)


@lru_cache(maxsize=1)
def _profiles():
    import numpy as np

    def unpack(rows):
        return np.array([[int(d, 16) / 15 for d in row] for row in rows], np.float32).reshape(
            10, 10, -1
        )

    # Undo the slant of the large digits, with the same sampling as calibration.
    cols = (np.arange(76)[None, :] - np.rint(np.arange(30) * 0.14).astype(int)[:, None]) % 156
    return unpack(INTEGER), unpack(TENTHS), cols


def read_speed(frame):
    """Return displayed km/h to one decimal, or None on a layout or template mismatch."""
    import numpy as np

    if (
        frame.ndim != 3
        or frame.shape[:2] != (758, 1314)
        or frame.shape[2] not in (3, 4)
        or frame.dtype != np.uint8
    ):
        return None
    large, small, cols = _profiles()
    crop = frame[604:656, 492:648, :3]
    white = np.clip((crop.min(2).astype(np.float32) - 140) / 100, 0, 1)
    # Require both decimal point and unit text before reading any digits.
    if white[34:38, 77:80].mean() < 0.53 or white[25:40, 98:146].mean() < 0.23:
        return None
    fraction = white[20:40, 82:94].reshape(10, 2, 6, 2).mean((1, 3))
    err = ((fraction - small) ** 2).mean((1, 2))
    if err.min() > 0.035:
        return None
    strip = white[np.arange(10, 40)[:, None], cols]
    windows = np.lib.stride_tricks.sliding_window_view(strip, 16, axis=1)
    cells = windows.transpose(1, 0, 2).reshape(-1, 10, 3, 8, 2).mean((2, 4))
    dist = ((cells[:, None] - large) ** 2).mean((2, 3))
    # Narrow ones can overlap a preceding glyph in the two leftmost cells.
    dist[:, 1] = ((cells[:, :, 2:] - large[1, :, 2:]) ** 2).mean((1, 2))
    start = 59
    speed = 0
    for place in (1, 10, 100):
        if place == 1:
            digit = int(dist[start].argmin())
        else:
            if cells[start].mean() < 0.08:
                break
            options = dist[start - 3 : start + 4]
            offset, digit = divmod(int(options.argmin()), 10)
            start += offset - 3
        if dist[start, digit] > 0.060:
            return None
        speed += digit * place
        start -= 12 if digit == 1 else 17
    return speed + int(err.argmin()) / 10


def speed_state(speed, *, run_id, seq, source_ns, received_ns, ready_ns):
    """Preserve raw compositor time without claiming alignment to game physics."""
    stamp = Stamp(
        "vision",
        seq,
        received_ns=received_ns,
        ready_ns=ready_ns,
        source_clock="wgc.system_relative",
        source_ns=source_ns,
    )
    reading = Reading(speed, "hud", "unknown" if speed is None else "estimated")
    return VehicleState(run_id, "live", seq, ready_ns, {"hud": stamp}, {"motion.hud_kmh": reading})
