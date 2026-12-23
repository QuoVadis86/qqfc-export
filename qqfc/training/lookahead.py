"""Compare steering with and without static road geometry on a held-out map."""

import argparse
import csv
import json
import math
from dataclasses import replace
from pathlib import Path

from qqfc.training import baseline
from qqfc.viewer import load

DISTANCES = (25, 60, 120)
FEATURES = ("lateral_offset", "road_heading_sin", "road_heading_cos") + tuple(
    name for distance in DISTANCES for name in (f"right_{distance}", f"forward_{distance}")
)


class Road:
    def __init__(self, config):
        self.points = {p["PointID"]: p for p in config["TrackPointDataList"]}
        self.xyz = {k: tuple(p["Position"][axis] for axis in "xyz") for k, p in self.points.items()}
        if not self.points:
            raise ValueError("No reference points")

    def ahead(self, start):
        """Walk the reference line. Fork choice uses static tangents, never future frames."""
        source = start
        traveled = 0.0
        fork = False
        targets = []
        seen = set()
        while len(targets) < len(DISTANCES) and source not in seen:
            seen.add(source)
            point = self.points[source]
            next_ids = [k for k in point["Children"] if k in self.points]
            if not next_ids:
                break
            fork |= len(next_ids) > 1

            def score(k):
                return sum(point["Direction"][a] * self.points[k]["Direction"][a] for a in "xz")

            dest = max(next_ids, key=score)
            a, b = self.xyz[source], self.xyz[dest]
            span = math.dist(a, b)
            while len(targets) < len(DISTANCES) and traveled + span >= DISTANCES[len(targets)]:
                ratio = (DISTANCES[len(targets)] - traveled) / span
                targets.append(tuple(x + (y - x) * ratio for x, y in zip(a, b)))
            traveled += span
            source = dest
        short = len(targets) < len(DISTANCES)
        targets.extend([self.xyz[source]] * (len(DISTANCES) - len(targets)))
        return targets, fork, short

    def _project(self, frame):
        car = tuple(float(frame[axis]) for axis in "xyz")
        nearest = min(self.xyz, key=lambda k: math.dist(self.xyz[k], car))
        point = self.points[nearest]
        x, _, z = self.xyz[nearest]
        dx, dz = (point["Direction"][a] for a in "xz")
        tangent = math.atan2(dx, dz)
        yaw = math.radians(float(frame["rot_y_deg"]))
        lateral = (car[0] - x) * math.cos(tangent) - (car[2] - z) * math.sin(tangent)
        values = [lateral, math.sin(tangent - yaw), math.cos(tangent - yaw)]
        targets, fork, short = self.ahead(nearest)
        for distance, (tx, _, tz) in zip(DISTANCES, targets):
            xz = (tx - car[0]) / distance, (tz - car[2]) / distance
            values.extend(
                [
                    xz[0] * math.cos(yaw) - xz[1] * math.sin(yaw),
                    xz[0] * math.sin(yaw) + xz[1] * math.cos(yaw),
                ]
            )
        if not all(map(math.isfinite, values)):
            raise ValueError("Invalid road coordinates")
        return tuple(values), fork, short, point

    def observe(self, frame):
        """Static road features available without a replay checkpoint."""
        values, fork, short, _ = self._project(frame)
        return values, fork, short

    def encode(self, frame):
        values, fork, short, point = self._project(frame)
        return values, fork, short, int(frame["checkpoint"]) == point["LocatedCheckPointID"]


def enrich(folder, meta, samples, maps):
    config = load(maps / str(meta["map_id"]) / "config.json")
    if config["MapId"] != meta["map_id"]:
        raise ValueError("Map ID mismatch")
    road = Road(config)
    with (folder / "frames.csv").open(encoding="utf-8-sig", newline="") as f:
        frames = {int(r["time_ms"]): r for r in csv.DictReader(f) if r["after_score"] == "0"}
    enriched = []
    forks = shorts = matches = 0
    for sample in samples:
        extra, fork, short, match = road.encode(frames[sample.time_ms])
        enriched.append(replace(sample, state=sample.state + extra))
        forks += fork
        shorts += short
        matches += match
    return enriched, dict(
        map_id=meta["map_id"],
        protocol=meta["protocol"],
        samples=len(samples),
        config_crc=config.get("Crc32"),
        forks=forks,
        truncated=shorts,
        checkpoint_matches=matches,
    )


def compare(train_dir, test_dir, maps, k=15):
    a, train = baseline.load(train_dir)
    b, test = baseline.load(test_dir)
    if a["map_id"] == b["map_id"] or a["data_sha256"] == b["data_sha256"] or train == test:
        raise ValueError("Expected two independent races on different maps")
    train_road, train_meta = enrich(train_dir, a, train, maps)
    test_road, test_meta = enrich(test_dir, b, test, maps)
    scores = {"hold": baseline.metrics(test, [r.previous for r in test])}
    for name, source, target in (("state", train, test), ("road", train_road, test_road)):
        for previous in (False, True):
            guesses = baseline.predict(source, target, k, condition_on_previous=previous)
            scores[name + ("_previous" if previous else "")] = baseline.metrics(target, guesses)
    return dict(train=train_meta, test=test_meta, k=k, added_features=FEATURES, scores=scores)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("train", type=Path)
    cli.add_argument("test", type=Path)
    cli.add_argument("--maps", type=Path, default=Path("exports/maps"))
    cli.add_argument("--k", type=int, default=15)
    cli.add_argument("--out", type=Path)
    args = cli.parse_args()
    try:
        text = json.dumps(
            compare(args.train, args.test, args.maps, args.k), indent=2, allow_nan=False
        )
        if args.out:
            with args.out.open("x", encoding="utf8") as stream:
                stream.write(text + "\n")
        print(text)
    except (OSError, KeyError, ValueError) as exc:
        cli.error(str(exc))
