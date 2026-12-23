"""Evaluate next-snapshot steering on an independent race using only past and current state."""

import argparse
import csv
import json
import math
import statistics
from collections import Counter
from dataclasses import dataclass
from heapq import nsmallest
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS

LABELS = ("left", "neutral", "right")
FEATURES = ("speed", "lateral_speed", "turn_deg_s", "speed_delta_s", "drifting", "airborne")


@dataclass(frozen=True)
class Sample:
    time_ms: int
    horizon_ms: int
    state: tuple[float, ...]
    previous: str
    target: str


def direction(row):
    keys = (row["key_left"], row["key_right"])
    return {("1", "0"): "left", ("0", "0"): "neutral", ("0", "1"): "right"}.get(keys)


def features(a, b):
    seconds = (int(b["time_ms"]) - int(a["time_ms"])) / 1000
    yaw = float(b["rot_y_deg"])
    angle = math.radians(yaw)
    lateral = float(b["vx"]) * math.cos(angle) - float(b["vz"]) * math.sin(angle)
    rate = ((yaw - float(a["rot_y_deg"]) + 180) % 360 - 180) / seconds
    speed = float(b["speed"])
    state = (
        speed,
        lateral,
        rate,
        (speed - float(a["speed"])) / seconds,
        float(b["state_drifting"]),
        float(b["state_airborne"]),
    )
    if not all(map(math.isfinite, state)):
        raise ValueError("Non-finite state")
    return state


def examples(rows):
    frames = [r for r in rows if r["after_score"] == "0"]
    if len({r["player"] for r in frames}) != 1:
        raise ValueError("Expected one player's race snapshots")
    times = [int(r["time_ms"]) for r in frames]
    if any(x >= y for x, y in zip(times, times[1:])):
        raise ValueError("Non-increasing race timeline")
    samples = []
    for a, b, c in zip(frames, frames[1:], frames[2:]):
        if any((int(y["seq"]) - int(x["seq"])) % 65536 != 1 for x, y in ((a, b), (b, c))):
            continue
        previous, target = direction(b), direction(c)
        if previous is None or target is None:
            continue
        t = int(b["time_ms"])
        samples.append(Sample(t, int(c["time_ms"]) - t, features(a, b), previous, target))
    if not samples:
        raise ValueError("No usable consecutive triples")
    return samples


def predict(train, test, k, *, condition_on_previous=False):
    """Euclidean kNN. Derive per-feature scales only from training frames."""
    if not 1 <= k <= len(train):
        raise ValueError("k must be between 1 and the size of the training set")
    scales = [statistics.pstdev(col) for col in zip(*(r.state for r in train))]

    def scale(row):
        return tuple(x / s for x, s in zip(row.state, scales) if s > 1e-8)

    points = [scale(r) for r in train]
    by_previous = {
        label: [i for i, r in enumerate(train) if r.previous == label] for label in LABELS
    }
    predictions = []
    for row in test:
        query = scale(row)
        candidates = by_previous[row.previous] if condition_on_previous else range(len(train))
        if len(candidates) < k:
            predictions.append(row.previous)
            continue
        nearest = nsmallest(k, candidates, key=lambda i: math.dist(query, points[i]))
        votes = Counter(train[i].target for i in nearest)
        predictions.append(votes.most_common(1)[0][0])
    return predictions


def metrics(test, predictions):
    confusion = {a: {b: 0 for b in LABELS} for a in LABELS}
    changes = change_hits = correct = false_changes = 0
    for row, guess in zip(test, predictions, strict=True):
        confusion[row.target][guess] += 1
        correct += row.target == guess
        if row.target != row.previous:
            changes += 1
            change_hits += row.target == guess
        elif guess != row.previous:
            false_changes += 1
    recall = {
        k: counts[k] / sum(counts.values()) if sum(counts.values()) else None
        for k, counts in confusion.items()
    }
    return dict(
        accuracy=correct / len(test),
        recall=recall,
        balanced_accuracy=statistics.mean(r for r in recall.values() if r is not None),
        changes=changes,
        change_hits=change_hits,
        false_changes=false_changes,
        change_accuracy=change_hits / changes if changes else None,
        confusion=confusion,
    )


def load(folder):
    meta = json.loads((folder / "summary.json").read_text(encoding="utf8"))
    if (
        meta["protocol"] not in MOVEMENT_PROTOCOLS
        or meta["players"] != 1
        or not meta.get("score_ms")
    ):
        raise ValueError("Expected a supported single-player export with a finish time")
    if not meta.get("byte_exact") or meta.get("warning") or not meta.get("data_sha256"):
        raise ValueError("Review incomplete or unverified replay before using it")
    with (folder / "frames.csv").open(encoding="utf-8-sig", newline="") as f:
        samples = examples(list(csv.DictReader(f)))
    return meta, samples


def evaluate(train_dir, test_dir, k=15, allow_transfer=False):
    a, train = load(train_dir)
    b, test = load(test_dir)
    if a["data_sha256"] == b["data_sha256"] or train == test:
        raise ValueError("Duplicate replay or identical samples across splits")
    different = any(a[x] != b[x] for x in ("map_id", "protocol"))
    if different and not allow_transfer:
        raise ValueError("Map or protocol differs. Use --allow-transfer only for a diagnostic.")
    predictions = predict(train, test, k)

    def describe(meta, rows):
        return dict(
            map_id=meta["map_id"],
            protocol=meta["protocol"],
            samples=len(rows),
            median_horizon_ms=statistics.median(r.horizon_ms for r in rows),
        )

    return dict(
        train=describe(a, train),
        test=describe(b, test),
        transfer=different,
        k=k,
        features=FEATURES,
        hold=metrics(test, [r.previous for r in test]),
        knn=metrics(test, predictions),
        knn_with_previous=metrics(test, predict(train, test, k, condition_on_previous=True)),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("train", type=Path)
    parser.add_argument("test", type=Path)
    parser.add_argument("--k", type=int, default=15)
    parser.add_argument("--allow-transfer", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    try:
        result = evaluate(args.train, args.test, args.k, args.allow_transfer)
        text = json.dumps(result, indent=2, allow_nan=False)
        if args.out:
            with args.out.open("x", encoding="utf8") as stream:
                stream.write(text + "\n")
        print(text)
    except (KeyError, ValueError, OSError) as exc:
        parser.error(str(exc))
