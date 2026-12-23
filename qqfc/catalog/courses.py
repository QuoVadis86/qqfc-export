"""Export CheckPointConfig tables and build the track preview index.

The inventory comes from the existing local UnityFS listing under .analysis.
The --rebuild option reads only already exported JSON and needs no packages.
"""

import argparse
import collections
import json
import math
import re
import subprocess
import zipfile
from pathlib import Path

from qqfc.recordings.track import csv_out

ROOT = Path.cwd()
AB_ROOT = "/sdcard/Android/data/com.tencent.tmgp.speedmobile/files/IFS/AssetBundles/"
MEMBER = re.compile(r"[a-f0-9]{2}/[a-f0-9]{32}")


def bundle_names(index, prefix):
    for line in index.read_text(encoding="utf8").splitlines():
        if "checkpointconfig" not in line.lower() and "TrackPointDataList" not in line:
            continue
        name = line.split()[0]
        if name.startswith(prefix) and MEMBER.fullmatch(name[len(prefix) :]):
            yield name


def external_blob(analysis, name):
    """Read a pinned local snapshot when available instead of mixing client versions."""
    if not MEMBER.fullmatch(name):
        raise ValueError("Unexpected bundle name")
    cached = analysis / "raw" / name.split("/")[-1]
    if cached.is_file():
        return cached.read_bytes()
    return subprocess.check_output(["adb", "exec-out", "cat", AB_ROOT + name], timeout=30)


def bundles(analysis, apk, external):
    if external:
        for name in bundle_names(analysis / "listext", ""):
            yield name, external_blob(analysis, name)
    with zipfile.ZipFile(apk) as archive:
        for name in bundle_names(analysis / "listapk", "assets/IFS/AssetBundles/"):
            yield name, archive.read(name)


def configurations(blob):
    import UnityPy

    env = UnityPy.load(blob)
    for obj in env.objects:
        if obj.type.name != "MonoBehaviour" or b"CheckPointConfig" not in obj.get_raw_data()[:100]:
            continue
        data = obj.read_typetree()
        if data.get("m_Name", "").startswith("CheckPointConfig") and data.get("TrackPointDataList"):
            yield data


def flattened(point):
    row = {}
    for key, value in point.items():
        if isinstance(value, dict) and set(value) in (set("xyz"), set("xyzw")):
            row.update({key + "_" + axis: round(x, 7) for axis, x in value.items()})
        elif isinstance(value, (list, dict)):
            row[key] = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
        else:
            row[key] = round(value, 7) if isinstance(value, float) else value
    return row


def save(folder, data):
    folder.mkdir(exist_ok=True, parents=True)
    for field, name in (
        ("TrackPointDataList", "track"),
        ("CheckPointDataList", "checkpoints"),
        ("ResetPointDataList", "resets"),
    ):
        if data.get(field):
            csv_out(folder / f"{name}.csv", [flattened(p) for p in data[field]])
    (folder / "config.json").write_text(
        json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf8",
    )


def preview(data):
    points = data["TrackPointDataList"]
    curves = collections.defaultdict(list)
    for pt in points:
        curves[pt["CurveID"]].append(pt)
    lines = []
    for key in sorted(curves):
        curve = sorted(curves[key], key=lambda pt: pt["CurveDistance"])
        count = min(250, len(curve))
        step = (len(curve) - 1) / max(1, count - 1)
        samples = [curve[round(i * step)]["Position"] for i in range(count)]
        lines.append([[round(p["x"], 2), round(p["z"], 2)] for p in samples])
    return dict(
        id=data["MapId"],
        length=round(data["MainCurveLength"], 2),
        points=len(points),
        checkpoints=len(data.get("CheckPointDataList", [])),
        resets=len(data.get("ResetPointDataList", [])),
        forks=sum(len(p["Children"]) > 1 for p in points),
        lines=lines,
    )


def index_exports(exports):
    items = []
    for path in (exports / "maps").glob("*/config.json"):
        if not path.parent.name.isdecimal():
            continue
        data = json.loads(path.read_text(encoding="utf8"))
        if data["MapId"] != int(path.parent.name):
            raise ValueError(f"MapId mismatch in {path}")
        items.append(preview(data))
    if not items:
        raise ValueError("No map configurations to index")
    items.sort(key=lambda item: item["id"])
    catalog = exports / "catalog"
    catalog.mkdir(parents=True, exist_ok=True)
    (catalog / "courses.json").write_text(
        json.dumps(items, separators=(",", ":"), allow_nan=False), encoding="utf8"
    )
    print("Courses:", len(items), "points:", sum(i["points"] for i in items))


def extract(analysis, apk, exports, external):
    manifest, problems, unassigned = [], [], []
    for i, (member, blob) in enumerate(bundles(analysis, apk, external), 1):
        try:
            if not blob.startswith(b"UnityFS\0"):
                raise ValueError("Not a local UnityFS member")
            for data in configurations(blob):
                mid = int(data["MapId"])
                if mid < 0:
                    unassigned.append(dict(id=mid, member=member))
                    continue
                # Preserve unknown progress without fabricating a physical location.
                missing_pct = []
                for pt in data["TrackPointDataList"]:
                    if not math.isfinite(pt["MapPercent"]):
                        pt["MapPercent"] = None
                        missing_pct.append(pt["PointID"])
                preview(data)
                folder = exports / "maps" / str(mid)
                path = folder / "config.json"
                if not path.exists():
                    save(folder, data)
                crc = data["Crc32"]
                selected = json.loads(path.read_text(encoding="utf8"))["Crc32"] == crc
                manifest.append(
                    dict(
                        id=mid,
                        member=member,
                        name=data["m_Name"],
                        crc=crc,
                        unknown_map_percent_points=missing_pct,
                        matches_export=selected,
                    )
                )
        except Exception as exc:
            problems.append(dict(member=member, error=str(exc)))
        if i % 50 == 0:
            print(
                i,
                "bundles checked,",
                len(manifest),
                "configs,",
                len(problems),
                "errors",
                flush=True,
            )
    folder = exports / "catalog"
    folder.mkdir(exist_ok=True, parents=True)
    report = dict(sources=manifest, errors=problems, unassigned=unassigned)
    (folder / "course_sources.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(
        "Errors:",
        len(problems),
        "different versions skipped:",
        sum(not m["matches_export"] for m in manifest),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=ROOT / ".analysis")
    parser.add_argument("--apk", type=Path)
    parser.add_argument("--exports", type=Path, default=ROOT / "exports")
    parser.add_argument(
        "--rebuild", action="store_true", help="Index existing config.json files only"
    )
    parser.add_argument("--apk-only", action="store_true", help="Skip emulator files")
    args = parser.parse_args()
    if not args.rebuild:
        extract(
            args.analysis, args.apk or args.analysis / "base.apk", args.exports, not args.apk_only
        )
    index_exports(args.exports)
