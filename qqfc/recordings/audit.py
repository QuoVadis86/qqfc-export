"""Check replay fidelity, sampling, action coverage and orientation before training."""

import argparse
import csv
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS
from qqfc.replay import KEYS, rebuild


def analyze(rows, score_ms):
    if not score_ms:
        raise ValueError("Missing finish time")
    frames = [r for r in rows if int(r["time_ms"]) <= score_ms]
    if len(frames) < 2 or len({r["player"] for r in frames}) != 1:
        raise ValueError("Need at least two single-player race frames")
    intervals = []
    gaps = 0
    drift = sum(int(f["state_drifting"]) for f in frames)
    without_key = sum(f["state_drifting"] == "1" and f["key_drift"] == "0" for f in frames)
    turns = {"left": [0, 0], "right": [0, 0]}
    errors = []
    rising = Counter()
    for a, b in zip(frames, frames[1:]):
        dt = int(b["time_ms"]) - int(a["time_ms"])
        if dt <= 0:
            raise ValueError("Non-increasing snapshot times")
        intervals.append(dt)
        if (int(b["seq"]) - int(a["seq"])) % 65536 != 1:
            gaps += 1
            continue
        for key in KEYS:
            k = "key_" + key
            if a[k] == "0" and b[k] == "1":
                rising[key] += 1
        if a["state_drifting"] == "1":
            continue
        yaw = float(a["rot_y_deg"])
        delta = (float(b["rot_y_deg"]) - yaw + 180) % 360 - 180
        if a["key_left"] != a["key_right"] and delta:
            direction = "left" if a["key_left"] == "1" else "right"
            turns[direction][0] += int((delta < 0) == (direction == "left"))
            turns[direction][1] += 1
        dx, dz = (float(b[k]) - float(a[k]) for k in ("x", "z"))
        if math.hypot(dx, dz) >= 0.4:
            errors.append(abs((math.degrees(math.atan2(dx, dz)) - yaw + 180) % 360 - 180))
    return dict(
        race_frames=len(frames),
        excluded_frames=len(rows) - len(frames),
        sequence_breaks=gaps,
        interval_ms=[min(intervals), statistics.median(intervals), max(intervals)],
        drift_frames=drift,
        drift_without_key=without_key,
        rising_edges={k: rising[k] for k in KEYS},
        turn_agreement={k: dict(agree=v[0], checked=v[1]) for k, v in turns.items()},
        median_heading_error_deg=round(statistics.median(errors), 3) if errors else None,
    )


def audit(folder):
    private = folder / "private"
    summary = json.loads((folder / "summary.json").read_text(encoding="utf8"))
    if summary["protocol"] not in MOVEMENT_PROTOCOLS or summary["players"] != 1:
        raise ValueError("Unsupported replay profile")
    with (folder / "frames.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    report = analyze(rows, summary["score_ms"])
    counts = Counter()
    with (private / "packets.jsonl").open(encoding="utf8") as f:
        for packet in map(json.loads, f):
            counts[packet["kind"]] += 1
    report.update(
        protocol=summary["protocol"],
        map_id=summary["map_id"],
        byte_exact=rebuild(private) == (private / "data.bin").read_bytes(),
        packet_counts=dict(counts),
        movement_count_matches=counts["move"] == len(rows),
    )
    track = folder / "race_with_track.csv"
    if track.exists():
        with track.open(encoding="utf-8-sig", newline="") as f:
            aligned = list(csv.DictReader(f))
        report["checkpoint_matches"] = sum(r["cp_match"] == "1" for r in aligned)
        report["checkpoint_checked"] = len(aligned)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="+")
    for folder in parser.parse_args().folders:
        report = audit(folder)
        path = folder / "audit.json"
        path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf8")
        print(path, report["race_frames"], "race frames")
