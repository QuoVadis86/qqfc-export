"""Inventory independently recorded runs before training. Player IDs stay in memory."""

import argparse
import csv
import hashlib
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS
from qqfc.viewer import load

PILOT_RUNS = 10
PILOT_PLAYERS = 3
PILOT_MAPS = 3


def inspect_run(folder):
    meta = load(folder / "summary.json")
    header = load(folder / "private/header.json")
    audit = load(folder / "audit.json")
    if (
        meta["protocol"] not in MOVEMENT_PROTOCOLS
        or meta["players"] != 1
        or not meta.get("score_ms")
        or header.get("finish") != 1
        or header.get("lost") != 0
        or meta.get("warning")
        or meta.get("finish_score_ms", meta["score_ms"]) != meta["score_ms"]
        or meta.get("result_map_id", meta["map_id"]) != meta["map_id"]
        or not meta.get("byte_exact")
        or not audit.get("byte_exact")
        or not audit.get("movement_count_matches")
        or audit["sequence_breaks"]
        or any(meta[k] != header[k] for k in ("map_id", "protocol", "score_ms"))
        or any(meta[k] != audit[k] for k in ("map_id", "protocol"))
    ):
        raise ValueError("unverified")
    # Deduplicate equivalent telemetry even when container or player header differs.
    signature = hashlib.sha256()
    count = 0
    last = None
    switches = 0
    marks = Counter()
    with (folder / "frames.csv").open(encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            t = int(row["time_ms"])
            if t > meta["score_ms"]:
                continue
            seq = int(row["seq"])
            keys = (row["key_left"], row["key_right"])
            if last:
                if t <= last[0] or (seq - last[1]) % 65536 != 1:
                    raise ValueError("gap")
                if last[2] != ("1", "1") and keys != ("1", "1"):
                    switches += int(keys != last[2])
            else:
                first = t
            last = (t, seq, keys)
            count += 1
            if int(row["dazzle_skill"]):
                marks[int(row["dazzle_skill"])] += 1
            signature.update(f"{t}|{row['pos_hex']}|{row['rot_hex']}|{row['keys_hex']}\n".encode())
    if count < 3 or count != audit["race_frames"]:
        raise ValueError("frame count")
    median = audit["interval_ms"][1]
    if first > max(500, 3 * median) or meta["score_ms"] - last[0] > max(500, 3 * median):
        raise ValueError("partial race")
    group = (
        meta["map_id"],
        meta["protocol"],
        header["match_type"],
        header["race_type"],
        header["game_play"],
    )
    return dict(
        group=group,
        player=header.get("player_uid"),
        car=header.get("car_id") or None,
        digest=meta["data_sha256"],
        signature=signature.hexdigest(),
        duration=meta["score_ms"],
        frames=count,
        switches=switches,
        marks=marks,
        median=median,
        checked=audit.get("checkpoint_checked", 0),
        correct=audit.get("checkpoint_matches", 0),
    )


def summarize(key, runs):
    map_id, protocol, match, race, mode = key
    players = Counter(r["player"] for r in runs if r["player"])
    cars = Counter(r["car"] for r in runs if r["car"])
    marks = Counter()
    for run in runs:
        marks.update(run["marks"])
    durations = [r["duration"] for r in runs]
    return dict(
        map_id=map_id,
        protocol=protocol,
        mode=[match, race, mode],
        runs=len(runs),
        players=len(players),
        unknown_players=len(runs) - sum(players.values()),
        most_runs_per_player=max(players.values(), default=0),
        cars=dict(cars),
        unknown_cars=len(runs) - sum(cars.values()),
        frames=sum(r["frames"] for r in runs),
        switches=sum(r["switches"] for r in runs),
        fastest_ms=min(durations),
        slowest_ms=max(durations),
        interval_ms=statistics.median(r["median"] for r in runs),
        skills=dict(marks),
        aligned_runs=sum(bool(r["checked"]) for r in runs),
        checkpoint_checked=sum(r["checked"] for r in runs),
        checkpoint_matches=sum(r["correct"] for r in runs),
        pilot_runs_needed=max(0, PILOT_RUNS - len(runs)),
        pilot_players_needed=max(0, PILOT_PLAYERS - len(players)),
    )


def inventory(root):
    """Return aggregates only, including local CLI exports and browser uploads."""
    paths = sorted((root / "uploads").glob("*/summary.json")) + sorted(root.glob("*/summary.json"))
    groups = defaultdict(list)
    seen = set()
    traces = set()
    reasons = Counter()
    for path in paths:
        try:
            r = inspect_run(path.parent)
        except FileNotFoundError:
            reasons["incomplete"] += 1
            continue
        except (KeyError, ValueError, TypeError, IndexError, csv.Error, OSError):
            reasons["invalid"] += 1
            continue
        if r["group"][0] == 900001:
            reasons["example"] += 1
            continue
        if r["digest"] in seen or r["signature"] in traces:
            reasons["duplicate"] += 1
            continue
        seen.add(r["digest"])
        traces.add(r["signature"])
        groups[r["group"]].append(r)
    summary = dict(
        total=len(paths),
        unique=len(seen),
        excluded=dict(reasons),
        target_runs=PILOT_RUNS,
        target_players=PILOT_PLAYERS,
        target_maps=PILOT_MAPS,
        groups=[
            summarize(k, v)
            for k, v in sorted(
                groups.items(), key=lambda item: (-len(item[1]), item[0][0] != 206, item[0])
            )
        ],
    )
    pools = defaultdict(list)
    for group in summary["groups"]:
        if not group["pilot_players_needed"] and not group["pilot_runs_needed"]:
            pools[(group["protocol"], *group["mode"])].append(group["map_id"])
    summary["compatible_maps"] = max(map(len, pools.values()), default=0)
    summary["map_pools"] = [
        dict(protocol=k[0], mode=k[1:], maps=sorted(v)) for k, v in pools.items()
    ]
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports", type=Path, default=Path("exports"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = json.dumps(inventory(args.exports), indent=2)
    if args.out:
        with args.out.open("x", encoding="utf8") as f:
            f.write(report + "\n")
    print(report)
