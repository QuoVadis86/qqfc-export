"""Project single-player replay snapshots into offline vehicle states."""

import argparse
import json
import math
from collections import Counter
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS
from qqfc.observation.vehicle_state import FIELDS, Reading, Stamp, VehicleState
from qqfc.training.controls import KEYS, segments
from qqfc.viewer import load, rows


def _angle(degrees):
    return (degrees + 180) % 360 - 180


def project(row, previous=None):
    """Project only the current frame and its continuous predecessor."""
    fields = {}

    def add(name, value, estimated=False):
        fields[name] = Reading(value, "rep", "estimated" if estimated else "observed")

    def flag(name, column):
        v = row.get(column)
        if v in (None, ""):
            return
        if v not in ("0", "1", 0, 1):
            raise ValueError(f"Invalid flag: {column}")
        add(name, bool(int(v)))

    for axis in "xyz":
        add(f"pose.{axis}_u", float(row[axis]))
        add(f"motion.v{axis}_u_s", float(row["v" + axis]))
    yaw = float(row["rot_y_deg"]) % 360
    vx, vz = float(row["vx"]), float(row["vz"])
    add("pose.yaw_deg", yaw)
    add("motion.speed_u_s", float(row["speed"]), True)
    add(
        "motion.lateral_u_s",
        vx * math.cos(math.radians(yaw)) - vz * math.sin(math.radians(yaw)),
        True,
    )
    if vx or vz:
        course = math.degrees(math.atan2(vx, vz)) % 360
        add("motion.course_deg", course, True)
        add("motion.slip_deg", _angle(course - yaw), True)
    if previous is not None:
        dt = (int(row["time_ms"]) - int(previous["time_ms"])) / 1000
        add("motion.yaw_rate_deg_s", _angle(yaw - float(previous["rot_y_deg"])) / dt, True)
        add("motion.accel_u_s2", (float(row["speed"]) - float(previous["speed"])) / dt, True)
    for key in KEYS:
        flag("button." + key, "key_" + key)
    for key in ("drifting", "airborne", "wall_collision", "car_collision"):
        flag("car." + key, "state_" + key)
    flag("boost.nitro_active", "state_n2o")
    flag("boost.mini_active", "state_mini")
    for name, column in (
        ("track.lap", "lap"),
        ("track.checkpoint", "checkpoint"),
        ("skill.marker_id", "dazzle_skill"),
    ):
        if row.get(column) not in ("", None):
            add(name, int(row[column]))
    for name, column, cast in (
        ("track.point_id", "point_id", int),
        ("track.curve_id", "curve_id", int),
        ("track.progress_pct", "map_percent", float),
        ("track.offset_right_u", "lateral_right", float),
    ):
        if row.get(column) not in ("", None):
            add(name, cast(row[column]), True)
    return fields


def snapshots(frames, run_id, map_id, vehicle_id=None):
    index = 0
    for group in segments(frames):
        for i, row in enumerate(group):
            ns = int(row["time_ms"]) * 1_000_000
            stamp = Stamp("replay", index, observed_ns=ns, source_clock="rep.race", source_ns=ns)
            fields = project(row, group[i - 1] if i else None)
            yield VehicleState(
                run_id, "offline", index, ns, {"rep": stamp}, fields, map_id, vehicle_id
            )
            index += 1


def from_export(folder):
    meta = load(folder / "summary.json")
    if (
        meta["protocol"] not in MOVEMENT_PROTOCOLS
        or meta["players"] != 1
        or not meta.get("byte_exact")
        or meta.get("warning")
        or not meta.get("data_sha256")
    ):
        raise ValueError("Expected a verified single-player export")
    header = folder / "private/header.json"
    vehicle_id = (load(header).get("car_id") or None) if header.is_file() else None
    aligned = folder / "race_with_track.csv"
    frames = rows(aligned if aligned.is_file() else folder / "frames.csv")
    if sum(int(f["after_score"]) == 0 for f in frames) != meta["race_frames"]:
        raise ValueError("Race frame count mismatch")
    return snapshots(frames, meta["data_sha256"], meta["map_id"], vehicle_id)


def audit(folders, stream=None):
    seen = set()
    counts = Counter()
    estimated = Counter()
    n = 0
    for folder in folders:
        previous = None
        for state in from_export(folder):
            if previous is None:
                if state.run_id in seen:
                    raise ValueError("Duplicate replay")
                seen.add(state.run_id)
            else:
                state.check_after(previous)
            previous = state
            n += 1
            counts.update(state.fields.keys())
            estimated.update(k for k, v in state.fields.items() if v.status == "estimated")
            if stream is not None:
                stream.write(state.to_json() + "\n")
    return dict(
        mode="offline",
        runs=len(seen),
        frames=n,
        fields={k: dict(present=counts[k], estimated=estimated[k]) for k in sorted(FIELDS)},
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folders", type=Path, nargs="+")
    cli.add_argument("--out", type=Path, help="New offline JSONL file, optional")
    args = cli.parse_args()
    if args.out:
        with args.out.open("x", encoding="utf8") as stream:
            report = audit(args.folders, stream)
    else:
        report = audit(args.folders)
    print(json.dumps(report, indent=2))
