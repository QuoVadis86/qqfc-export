"""Extract CheckPointConfig from a local Unity bundle and match replay coordinates."""

import argparse
import csv
import json
import math
import statistics
from pathlib import Path


def csv_out(path, rows):
    with path.open("w", newline="", encoding="utf-8-sig") as f:
        out = csv.DictWriter(f, fieldnames=list(rows[0]))
        out.writeheader()
        out.writerows(rows)


def csv_in(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def extract(bundle, root):
    import UnityPy

    env = UnityPy.load(str(bundle))
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour" or b"CheckPointConfig" not in obj.get_raw_data()[:100]:
            continue
        data = obj.read_typetree()
        if data.get("m_Name") != "CheckPointConfig" or not data.get("TrackPointDataList"):
            continue
        folder = root / str(data["MapId"])
        folder.mkdir(exist_ok=True, parents=True)
        (folder / "config.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf8")
        for kind, name in [
            ("TrackPoint", "track"),
            ("CheckPoint", "checkpoints"),
            ("ResetPoint", "resets"),
        ]:
            points = data[kind + "DataList"]
            table = []
            for p in points:
                row = {}
                for k, value in p.items():
                    if isinstance(value, dict) and set(value) in (set("xyz"), set("xyzw")):
                        row.update({k + "_" + axis: round(num, 7) for axis, num in value.items()})
                    elif isinstance(value, (dict, list)):
                        row[k] = json.dumps(value, separators=(",", ":"))
                    elif isinstance(value, float):
                        row[k] = round(value, 7)
                    else:
                        row[k] = value
                table.append(row)
            if table:
                csv_out(folder / (name + ".csv"), table)
        return data
    raise ValueError("未找到赛道配置")


def match(folder, config):
    meta = json.loads((folder / "summary.json").read_text(encoding="utf8"))
    if meta["map_id"] != config["MapId"] or meta["players"] != 1:
        raise ValueError("地图编号不匹配或不是单人录像")
    points = config["TrackPointDataList"]
    xyz = [tuple(p["Position"][a] for a in "xyz") for p in points]
    by_id = {p["PointID"]: p for p in points}
    effects = csv_in(folder / "pet_effects.csv") if (folder / "pet_effects.csv").exists() else []
    rows = csv_in(folder / "race_frames.csv")
    counts = {}
    for r in rows:
        car = tuple(float(r[c]) for c in "xyz")
        i = min(range(len(points)), key=lambda j: math.dist(xyz[j], car))
        p = points[i]
        delta = [a - b for a, b in zip(car, xyz[i])]
        dx, dz = (p["Direction"][a] for a in "xz")
        norm = math.hypot(dx, dz)
        lateral = (delta[0] * dz - delta[2] * dx) / norm if norm else None
        # Direction change between local neighbors along this curve only.
        prev = [
            by_id[k] for k in p["Parents"] if k in by_id and by_id[k]["CurveID"] == p["CurveID"]
        ]
        nxt = [
            by_id[k] for k in p["Children"] if k in by_id and by_id[k]["CurveID"] == p["CurveID"]
        ]
        curvature = None
        if len(prev) == len(nxt) == 1:
            a, b = prev[0], nxt[0]
            span = b["CurveDistance"] - a["CurveDistance"]
            u, v = a["Direction"], b["Direction"]
            if span > 0:
                curvature = round(
                    math.atan2(u["z"] * v["x"] - u["x"] * v["z"], u["x"] * v["x"] + u["z"] * v["z"])
                    / span,
                    7,
                )
        r.update(
            point_id=p["PointID"],
            curve_id=p["CurveID"],
            map_percent=round(p["MapPercent"], 3) if p["MapPercent"] is not None else None,
            map_checkpoint=p["LocatedCheckPointID"],
            cp_match=int(int(r["checkpoint"]) == p["LocatedCheckPointID"]),
            distance_3d=round(math.dist(car, xyz[i]), 3),
            height_delta=round(delta[1], 3),
            lateral_right=round(lateral, 3) if lateral is not None else None,
            left_width_signed=round(p["LeftWidth"], 3),
            right_width_signed=round(p["RightWidth"], 3),
            curvature_xz=curvature,
            branch_count=len(p["Children"]),
        )
        ms = int(r["elapsed_ms"])
        active = [
            e
            for e in effects
            if int(e["start_ms"]) <= ms and (not e["end_ms"] or ms < int(e["end_ms"]))
        ]
        r["pet_status_ids"] = "|".join(
            "%s/%s/%s" % (e["pet_id"], e["feature_id"], e["status_index"]) for e in active
        )
        r["pet_no_end_count"] = sum(not e["end_ms"] for e in active)
        counts[p["CurveID"]] = counts.get(p["CurveID"], 0) + 1
    csv_out(folder / "race_with_track.csv", rows)
    report = dict(
        map_id=config["MapId"],
        main_curve_length=config["MainCurveLength"],
        points=len(points),
        checkpoints=len(config["CheckPointDataList"]),
        resets=len(config["ResetPointDataList"]),
        curves=len({p["CurveID"] for p in points}),
        forks=sum(len(p["Children"]) > 1 for p in points),
        matched_frames=len(rows),
        matching_checkpoint=sum(r["cp_match"] for r in rows),
        nearest_curve_samples=counts,
        median_point_distance=statistics.median(r["distance_3d"] for r in rows),
    )
    (folder / "track_summary.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("replay", type=Path)
    ap.add_argument("--bundle", type=Path)
    ap.add_argument("--maps", type=Path, default=Path("exports/maps"))
    opt = ap.parse_args()
    if opt.bundle:
        cfg = extract(opt.bundle, opt.maps)
    else:
        mid = json.loads((opt.replay / "summary.json").read_text(encoding="utf8"))["map_id"]
        cfg = json.loads((opt.maps / str(mid) / "config.json").read_text(encoding="utf8"))
    print(json.dumps(match(opt.replay, cfg), indent=2))
