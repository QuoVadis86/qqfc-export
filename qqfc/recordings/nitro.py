"""Compare N2O effect onsets, sampled controls and independent feature notifications."""

import csv
import json
import statistics
import struct
from bisect import bisect_left, bisect_right
from collections import defaultdict

from qqfc import MOVEMENT_PROTOCOLS

WINDOW = 100
CAR_ICON = b"UITextures/ID_FeatureIcon/ID_FeatureIcon_167087\0"
# Exact observed 14924 ECUSkill unit: type, display, icon, feature id.
USE_UNIT = struct.pack(">5I", 5, 1, 0, 0, 20043)
ACTIVE_UNIT = struct.pack(">5I", 5, 3, 24, 20040, 20048)


def _configured(start, unit, trigger, atom):
    """Only accept the observed single-trigger, two-parameter configuration."""
    offset = start.find(unit)
    if offset < 49 or start.find(unit, offset + 1) >= 0 or offset + 120 > len(start):
        return False
    count, actual, params = struct.unpack_from(">III", start, offset + 48)
    return (count, actual, params) == (1, trigger, 2) and struct.unpack_from(
        ">I", start, offset + 116
    )[0] == atom


def _controls(folder, header):
    signals = defaultdict(list)
    if header["protocol"] != 14924 or header.get("player_uid") is None:
        return signals
    use = active = False
    with (folder / "private/packets.jsonl").open(encoding="utf8") as f:
        for p in map(json.loads, f):
            kind = p["kind"]
            if kind not in {"start", "feature_start", "behavior", "ecu_energy"}:
                continue
            data = bytes.fromhex(p["payload_hex"])
            if kind == "start":
                use = _configured(data, USE_UNIT, 2001, 1030)
                active = _configured(data, ACTIVE_UNIT, 1028, 1035)
                continue
            t = int(p["elapsed_ms"])
            if len(data) < 57 or struct.unpack_from(">II", data, 4) != (14924, len(data)):
                continue
            if kind == "behavior":
                fields = p.get("fields", {})
                if fields.get("operation") != 1 or header.get("car_id") != 67087:
                    continue
                body = data[93:]
                tag = struct.pack(">I", len(CAR_ICON)) + CAR_ICON
                if fields.get("behavior_type") == 2 and body[8:].startswith(tag):
                    signals["car_tip"].append(t)
                if fields.get("behavior_type") == 4 and body[4:].startswith(tag):
                    suffix = body[4 + len(tag) :]
                    if len(suffix) in (19, 20) and suffix[13:-5].isdigit():
                        signals["charge"].append((t, int(suffix[13:-5])))
                continue
            if struct.unpack_from(">Q", data, 49)[0] != header["player_uid"]:
                continue
            if kind == "ecu_energy" and len(data) == 69:
                signals["energy"].append(t)
            if kind != "feature_start" or len(data) < 82:
                continue
            unit = data[57:77]
            if use and unit == USE_UNIT and data[77:82] == struct.pack(">BI", 1, 1):
                signals["use_prop"].append(t)
            elif active and unit == ACTIVE_UNIT and data[77:82] == struct.pack(">BI", 1, 4):
                signals["active"].append(t)
            elif data[57:61] == struct.pack(">I", 2):
                signals["pet"].append(t)
    for values in signals.values():
        values.sort()
    return signals


def _unique(times, centers, t, before, after):
    """Require a unique match in both directions within the declared window."""
    i = bisect_left(times, t - before)
    if bisect_right(times, t + after) - i != 1:
        return None
    x = times[i]
    if bisect_right(centers, x + before) - bisect_left(centers, x - after) != 1:
        return None
    return x


def analyze(frames, events, signals):
    frames = [r for r in frames if not int(r["after_score"])]
    events = [r for r in events if not int(r["after_score"])]
    ts = [int(r["time_ms"]) for r in frames]
    et = [int(r["time_ms"]) for r in events]
    if not ts or any(a >= b for times in [ts, et] for a, b in zip(times, times[1:])):
        return None
    keys, gaps = [], []
    for i in range(1, len(frames)):
        a, b = frames[i - 1 : i + 1]
        if (int(b["seq"]) - int(a["seq"])) % 65536 != 1:
            gaps.append(ts[i])
        elif not int(a["key_prop1"]) and int(b["key_prop1"]):
            keys.append(ts[i])
    onsets = [
        b for a, b in zip(events, events[1:]) if not int(a["boost_n2o"]) and int(b["boost_n2o"])
    ]
    centers = [int(r["time_ms"]) for r in onsets]
    clocks = [int(r["elapsed_ms"]) for r in onsets]
    charge = dict(signals.get("charge", []))
    charge_times = [x for x, _ in signals.get("charge", [])]
    if clocks != sorted(clocks):
        return None
    rows, used = [], set()
    for t, clock in zip(centers, clocks):
        j = bisect_left(ts, t)
        gap = (
            j == 0
            or j == len(ts)
            or bisect_left(gaps, t - WINDOW) != bisect_right(gaps, t + WINDOW)
        )
        key = None if gap else _unique(keys, centers, t, WINDOW, WINDOW)
        if gap:
            status = "gap"
        elif key is not None:
            used.add(key)
            status = "matched"
        elif bisect_left(keys, t - WINDOW) < bisect_right(keys, t + WINDOW):
            status = "ambiguous"
        else:
            status = "not_observed"
        row = dict(
            time_ms=t,
            elapsed_ms=clock,
            key_status=status,
            key_dt_ms=key - t if key is not None else None,
            next_frame_dt_ms=ts[j] - t if not gap else None,
        )
        for name in ("use_prop", "energy", "car_tip", "active", "pet"):
            x = _unique(signals.get(name, []), clocks, clock, 0, WINDOW)
            row[name + "_dt_ms"] = x - clock if x is not None else None
        row["charge"] = charge.get(_unique(charge_times, clocks, clock, 0, WINDOW))
        rows.append(row)
    summary = dict(
        onsets=len(rows),
        key_rises=len(keys),
        matched=len(used),
        unmatched_key_ms=[k for k in keys if k not in used],
        active_ms=signals.get("active", []),
        window_ms=WINDOW,
    )
    for name in ("use_prop", "energy", "car_tip", "active", "pet"):
        summary[name + "_matches"] = sum(r[name + "_dt_ms"] is not None for r in rows)
    for status in ("matched", "not_observed"):
        dt = [r["next_frame_dt_ms"] for r in rows if r["key_status"] == status]
        summary[status + "_next_frame_median_ms"] = statistics.median(dt) if dt else None
    return summary, rows


def export_nitro(folder, frames=None, events=None):
    header = json.loads((folder / "private/header.json").read_text(encoding="utf8"))
    if header.get("players") != 1 or header.get("protocol") not in MOVEMENT_PROTOCOLS:
        return

    def read(name):
        with (folder / name).open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))

    if not (folder / "events.csv").exists() or not header.get("score_ms"):
        return
    result = analyze(
        frames if frames is not None else read("frames.csv"),
        events if events is not None else read("events.csv"),
        _controls(folder, header),
    )
    if not result or not result[1]:
        return
    summary, rows = result
    summary["protocol"] = header["protocol"]
    (folder / "nitro_summary.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf8"
    )
    with (folder / "nitro_audit.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
