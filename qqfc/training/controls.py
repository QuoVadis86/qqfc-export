"""Build fixed-clock driving examples from one race and its static map."""

import argparse
import hashlib
import json
import statistics
from bisect import bisect_right
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS
from qqfc.training import baseline, lookahead
from qqfc.viewer import load, rows

SCHEMA = "qqfc.controls.v1"
STEP_MS = 100
MAX_GAP_MS = 150
BUTTONS = ("drift", "side_drift", "brake", "mini", "prop1", "prop2", "reset")
KEYS = ("left", "right", *BUTTONS)
CONTROLS = ("direction", *BUTTONS)
INPUTS = (
    *baseline.FEATURES,
    *lookahead.FEATURES,
    "fork",
    "truncated",
    "dt_ms",
    "age_ms",
    *("current_" + k for k in CONTROLS),
)
TARGETS = (*CONTROLS, *(edge + k for k in KEYS for edge in ("press_", "release_")))


def keys(frame):
    """Only snapshot key bits count as evidence of input."""
    result = {}
    for k in KEYS:
        v = frame.get("key_" + k)
        if v in ("", None):
            result[k] = None
        elif v in ("0", "1", 0, 1):
            result[k] = int(v)
        else:
            raise ValueError(f"Invalid key_{k}")
    left, right = result["left"], result["right"]
    if None in (left, right) or left == right == 1:
        result["left"] = result["right"] = result["direction"] = None
    else:
        result["direction"] = right - left
    return result


def masked(values):
    return (
        {k: 0 if v is None else v for k, v in values.items()},
        {k: int(v is not None) for k, v in values.items()},
    )


def observe(previous, current, tick_ms, road):
    """Shared offline/runtime encoder. Only two already observed frames are needed."""
    dt = int(current["time_ms"]) - int(previous["time_ms"])
    age = tick_ms - int(current["time_ms"])
    if not (0 < dt <= MAX_GAP_MS and 0 <= age < MAX_GAP_MS):
        raise ValueError("Invalid observation times")
    motion = baseline.features(previous, current)
    geometry, fork, short = road.observe(current)
    held = keys(current)
    features = (*motion, *geometry, int(fork), int(short), dt, age, *(held[k] for k in CONTROLS))
    return masked(dict(zip(INPUTS, features, strict=True)))


def targets(window):
    """Last observed levels and any observed edges, including taps within one tick."""
    states = [keys(frame) for frame in window]
    if len(states) < 2:
        return masked(dict.fromkeys(TARGETS))
    values = {k: states[-1][k] for k in CONTROLS}
    for k in KEYS:
        levels = [s[k] for s in states]
        # Missing intermediate observations make a negative edge label uncertain.
        absent = None if None in levels else 0
        changes = set(zip(levels, levels[1:]))
        values["press_" + k] = 1 if (0, 1) in changes else absent
        values["release_" + k] = 1 if (1, 0) in changes else absent
    return masked(values)


def segments(frames):
    race = [r for r in frames if int(r["after_score"]) == 0]
    if not race or len({r["player"] for r in race}) != 1:
        raise ValueError("Expected one player's race frames")
    group = []
    for frame in race:
        if group:
            prev = group[-1]
            dt = int(frame["time_ms"]) - int(prev["time_ms"])
            if dt <= 0:
                raise ValueError("Non-increasing time_ms")
            if dt > MAX_GAP_MS or (int(frame["seq"]) - int(prev["seq"])) % 65536 != 1:
                yield group
                group = []
        group.append(frame)
    yield group


def examples(frames, road):
    for segment, group in enumerate(segments(frames)):
        if len(group) < 3:
            continue
        times = [int(r["time_ms"]) for r in group]
        first = -(-times[1] // STEP_MS) * STEP_MS
        for tick in range(first, times[-1] - STEP_MS + 1, STEP_MS):
            i = bisect_right(times, tick) - 1
            j = bisect_right(times, tick + STEP_MS) - 1
            inputs, input_mask = observe(group[i - 1], group[i], tick, road)
            target, target_mask = targets(group[i : j + 1])
            yield dict(
                segment=segment,
                tick_ms=tick,
                observed_ms=times[i],
                target_ms=times[j] if j > i else None,
                horizon_ms=times[j] - times[i] if j > i else None,
                inputs=inputs,
                input_mask=input_mask,
                target=target,
                target_mask=target_mask,
            )


def build(folder, maps):
    meta = load(folder / "summary.json")
    if (
        meta["protocol"] not in MOVEMENT_PROTOCOLS
        or meta["players"] != 1
        or not meta.get("score_ms")
        or not meta.get("byte_exact")
        or meta.get("warning")
        or not meta.get("data_sha256")
        or meta.get("finish_score_ms", meta["score_ms"]) != meta["score_ms"]
        or meta.get("result_map_id", meta["map_id"]) != meta["map_id"]
    ):
        raise ValueError("Expected a verified, finished single-player export")
    raw_config = (maps / str(meta["map_id"]) / "config.json").read_bytes()
    config = json.loads(raw_config)
    if config["MapId"] != meta["map_id"]:
        raise ValueError("Map ID mismatch")
    frames = rows(folder / "frames.csv")
    if any(int(r["after_score"]) != int(int(r["time_ms"]) > meta["score_ms"]) for r in frames):
        raise ValueError("Inconsistent finish boundary")
    samples = list(examples(frames, lookahead.Road(config)))
    horizons = [s["horizon_ms"] for s in samples if s["horizon_ms"] is not None]
    if not horizons:
        raise ValueError("No complete control windows")
    header_path = folder / "private" / "header.json"
    header = load(header_path) if header_path.is_file() else {}
    report = dict(
        map_id=meta["map_id"],
        protocol=meta["protocol"],
        mode=[header.get(k) for k in ("match_type", "race_type", "game_play")],
        car_id=header.get("car_id") or None,
        client=header.get("client"),
        config_crc=config.get("Crc32"),
        config_sha256=hashlib.sha256(raw_config).hexdigest(),
        step_ms=STEP_MS,
        max_gap_ms=MAX_GAP_MS,
        ticks=len(samples),
        empty_ticks=len(samples) - len(horizons),
        horizon_ms=[min(horizons), statistics.median(horizons), max(horizons)],
        masked_levels={k: sum(not s["target_mask"][k] for s in samples) for k in CONTROLS},
        press_windows={k: sum(s["target"]["press_" + k] for s in samples) for k in KEYS},
    )
    return dict(
        schema=SCHEMA,
        data_sha256=meta["data_sha256"],
        report=report,
        input_order=INPUTS,
        target_order=TARGETS,
        samples=samples,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--maps", type=Path, default=Path("exports/maps"))
    cli.add_argument("--out", type=Path, help="New JSON file. Default: print report only.")
    args = cli.parse_args()
    try:
        data = build(args.folder, args.maps)
        if args.out:
            payload = json.dumps(data, allow_nan=False, separators=(",", ":"))
            args.out.parent.mkdir(parents=True, exist_ok=True)
            with args.out.open("x", encoding="utf8") as stream:
                stream.write(payload + "\n")
        print(json.dumps(data["report"], indent=2))
    except (KeyError, TypeError, ValueError, OSError) as exc:
        cli.error(str(exc))
