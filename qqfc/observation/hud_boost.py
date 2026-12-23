"""Estimate visible QQ Speed practice HUD indicators, not engine or button states."""

from qqfc.observation.hud_speed import read_speed, speed_state
from qqfc.observation.vehicle_state import Reading, VehicleState

BOOST_FIELDS = (
    "boost.mini_ready",
    "boost.slot1_ready",
    "boost.slot2_ready",
    "boost.nitro_count",
    "boost.charge_ratio",
)


def _slot(slot):
    """Return (present, lit). A grey bottle still occupies its slot."""
    import numpy as np

    b, g, r = slot.transpose(2, 0, 1)
    gold = ((r > 193) & (r - b > 91) & (g > 67)).mean()
    edges = np.abs(np.diff(g, axis=1)).mean()
    if gold > 0.17 and edges > 10:
        return True, True
    if gold < 0.05 and edges > 8:
        grey = (slot.max(2) - slot.min(2) < 13).mean()
        if grey > 0.56:
            return True, False
    if edges < 6 and gold < 0.10:
        return False, False
    return None, None


def _mini(icon):
    b, g, r = icon.transpose(2, 0, 1)
    cyan = ((b > 215) & (b - r > 80) & (g > 115)).mean()
    # The orange start prompt is distinct from the normal blue flame.
    if ((r > 200) & (r - b > 90)).mean() > 0.25:
        return None
    if cyan < 0.09:
        return False
    if cyan > 0.32:
        # The small bright flame core separates a lit button from blue scenery.
        core = icon[35:41, 28:34].mean((0, 1))
        rim = icon[28:34, 9:15].mean((0, 1))
        if core[0] > 218 and core[1] > 175 and core[2] - rim[2] > 45:
            return True
    return None


def _charge(band):
    """Estimate the length of the continuous blue fill, ignoring isolated flashes."""
    import numpy as np

    b, g, r = band.astype(np.int16).transpose(2, 0, 1)
    blue = (b > 223) & (g > 110) & ((b - r > 84) | ((g > 225) & (b > 243)))
    filled = blue.mean(0) >= 0.65
    # Select the split minimizing holes on the left plus blue outliers on the right.
    loss = filled.sum() + np.cumsum(np.r_[0, 1 - 2 * filled.astype(int)])
    edge = int(loss.argmin())
    if loss[edge] > 0.055 * len(filled):
        return None
    return round(edge / len(filled), 3)


def read_indicators(icons, bar):
    """Local layout, 340x178 button strip and 460x94 gauge strip, BGR."""
    import numpy as np

    if icons.shape != (178, 340, 3) or bar.shape != (94, 460, 3):
        raise ValueError("Unexpected HUD crop dimensions")
    pixels = icons.astype(np.int16)
    first, ready1 = _slot(pixels[15:91, 130:208])
    second, ready2 = _slot(pixels[15:91, 245:323])
    count = None if first is None or second is None else int(first) + int(second)
    mini = _mini(pixels[82:153, 22:82])
    return dict(
        zip(BOOST_FIELDS, (mini, ready1, ready2, count, _charge(bar[67:73, 34:429])), strict=True)
    )


def read_hud(frame):
    """Reject other window sizes, menus and obscured speedometers conservatively."""
    speed = read_speed(frame)
    if speed is None:
        return speed, dict.fromkeys(BOOST_FIELDS)
    return speed, read_indicators(frame[380:558, 910:1250, :3], frame[604:698, 400:860, :3])


def hud_state(speed, indicators, **timing):
    base = speed_state(speed, **timing)
    fields = dict(base.fields)
    for name in BOOST_FIELDS:
        value = indicators[name]
        fields[name] = Reading(value, "hud", "unknown" if value is None else "estimated")
    return VehicleState(base.run_id, base.mode, base.seq, base.as_of_ns, base.sources, fields)
