"""Build an offline, self-contained viewer. No game runtime or network."""

import argparse
import base64
import csv
import json
import math
import unicodedata
from pathlib import Path

from qqfc.recordings.skills import DRIFT_IDS, SKILLS

ROOT = Path(__file__).resolve().parent / "web"
OUT = Path.cwd() / "exports"
GHOST = "trajectory.v1"


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def driver_name(folder):
    """Local display only. Never use account identifiers as a fallback."""
    try:
        header = load(folder / "private" / "header.json")
    except (OSError, ValueError):
        return ""
    name = header.get("name") if isinstance(header, dict) else None
    if not isinstance(name, str):
        return ""
    # Game font decorations and bidi overrides do not render reliably in a browser.
    return (
        "".join(
            c
            for c in name
            if unicodedata.category(c) not in {"Cc", "Co", "Cs", "Zl", "Zp"}
            and (unicodedata.category(c) != "Cf" or c in "\u200c\u200d")
        )
        .strip(" \u3000\u3164")
        .strip()[:64]
    )


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def trajectory(source, map_id, title, score_ms=None):
    """Accept exported frames.csv or any time_ms,x,y,z trajectory with optional yaw."""
    frames = []
    for row in rows(source):
        t = int(row["time_ms"])
        if score_ms and t > score_ms:
            continue
        if t < 0 or frames and frames[-1]["t"] >= t:
            raise ValueError("请使用单人、时间严格递增的轨迹")
        frame = dict(t=t, **{k: float(row[k]) for k in "xyz"})
        for field, name in (
            ("rot_y_deg", "yaw"),
            ("speed_kmh_est", "speed"),
            ("checkpoint", "cp"),
            ("power_1000", "power"),
        ):
            if row.get(field):
                frame[name] = float(row[field])
        for k in (
            "key_left",
            "key_right",
            "key_drift",
            "key_side_drift",
            "dazzle_skill",
            "key_mini",
            "key_brake",
            "key_prop1",
            "state_drifting",
            "state_airborne",
            "state_n2o",
            "state_mini",
        ):
            if row.get(k):
                frame[k] = int(row[k])
        if not all(math.isfinite(n) for n in frame.values()):
            raise ValueError("轨迹中含有非有限数值")
        frames.append(frame)
    if len(frames) < 2:
        raise ValueError("至少需要两个采样点")
    return dict(
        format=GHOST,
        title=title,
        map_id=map_id,
        score_ms=score_ms or frames[-1]["t"],
        frames=frames,
        effects=[],
    )


def asset_data(root):
    """Embed each local file once, even when multiple items share its resource ID."""
    result = {}
    for key in ("icons", "vehicles", "models"):
        path = root / "catalog" / (key + ".json")
        result[key] = load(path) if path.is_file() else []
    art = {}
    for kind, extension in (("icons", ".webp"), ("models", ".glb")):
        directory = (root / "assets" / kind).resolve()
        for row in result[kind]:
            name = row["file"]
            path = (root / "assets" / name).resolve()
            if path.parent != directory or path.suffix != extension:
                raise ValueError("Unexpected asset path")
            if name not in art:
                art[name] = base64.b64encode(path.read_bytes()).decode("ascii")
    result["art"] = art
    return result


def make_ghost(folder, meta, title):
    ghost = trajectory(folder / "frames.csv", meta["map_id"], title, meta.get("score_ms"))
    ghost["protocol"] = meta.get("protocol")
    if (folder / "nitro_summary.json").exists() and (folder / "nitro_audit.csv").exists():
        ghost["nitro"] = load(folder / "nitro_summary.json")
        ghost["nitro"]["rows"] = rows(folder / "nitro_audit.csv")
    if (folder / "audit.json").exists():
        report = load(folder / "audit.json")
        if (report.get("protocol"), report.get("map_id"), report.get("race_frames")) == (
            ghost["protocol"],
            ghost["map_id"],
            len(ghost["frames"]),
        ):
            ghost["audit"] = report
    if (folder / "pet_effects.csv").exists():
        for item in rows(folder / "pet_effects.csv"):
            ghost["effects"].append(
                dict(
                    pet=int(item["pet_id"]),
                    start=int(item["start_ms"]),
                    end=int(item["end_ms"]) if item["end_ms"] else None,
                    feature=int(item["feature_id"]),
                    effect=item["effect"],
                    description=item.get("boost_types", ""),
                )
            )
    (folder / "trajectory.json").write_text(json.dumps(ghost, ensure_ascii=False), encoding="utf8")
    return ghost


def local_data():
    catalog = OUT / "catalog"
    data = {}
    for key in ("names", "pets", "courses"):
        index = catalog / (key + ".json")
        data[key] = load(index) if index.is_file() else []
    data.update(asset_data(OUT))
    if (catalog / "snapshot.json").exists():
        data["snapshot"] = load(catalog / "snapshot.json")
    comparison = OUT / "ai/tiangong-v2/comparison.json"
    if comparison.is_file():
        data["comparisons"] = load(comparison)
    ghosts = []
    for path in sorted(OUT.glob("*/summary.json")):
        folder = path.parent
        meta = load(path)
        if meta.get("players") != 1 or not (folder / "frames.csv").exists():
            continue
        title = {"tiangong_84510": "天工水城 · 分享录像", "teach_4006": "教学录像"}.get(
            folder.name, folder.name
        )
        ghost = make_ghost(folder, meta, title)
        ghost["driver"] = driver_name(folder)
        ghost["sourceId"] = meta.get("source_sha256")
        ghosts.append(ghost)
    data["ghosts"] = sorted(ghosts, key=lambda g: g["map_id"] != 206)
    return data


def synthetic_data():
    """Small original test fixture, independent of any game files."""
    line = [[round(40 * math.sin(i / 10), 3), i * 3] for i in range(81)]
    ghost = dict(
        format=GHOST,
        title="示例轨迹",
        map_id=900001,
        score_ms=8000,
        effects=[],
        frames=[dict(t=i * 100, x=x, y=0, z=z) for i, (x, z) in enumerate(line)],
    )
    return dict(
        names=[dict(id=900001, name="示例弯道", tags=["合成数据"])],
        courses=[
            dict(
                id=900001,
                length=sum(math.dist(a, b) for a, b in zip(line, line[1:])),
                points=len(line),
                checkpoints=0,
                resets=0,
                forks=0,
                lines=[line],
            )
        ],
        pets=[
            dict(
                id=900001,
                name="示例宠物",
                named=True,
                max_level=1,
                skills=[dict(level=1, slot=1, feature_id=1, description="演示技能等级与配置。")],
            )
        ],
        ghosts=[ghost],
    )


def build(demo=False):
    OUT.mkdir(exist_ok=True, parents=True)
    data = synthetic_data() if demo else local_data()
    data["skills"] = SKILLS
    data["driftIds"] = DRIFT_IDS
    template = (ROOT / "viewer.html").read_text(encoding="utf-8-sig")
    template = template.replace("/*STYLES*/", (ROOT / "style.css").read_text(encoding="utf-8-sig"))
    scripts = "\n".join(
        (ROOT / name).read_text(encoding="utf-8-sig")
        for name in ("mesh.js", "assets.js", "imports.js", "app.js")
    )
    template = template.replace("/*SCRIPT*/", scripts)
    before, after = template.split("/*CATALOG*/null")
    art = data.pop("art", {})
    data["art"] = {name: i for i, name in enumerate(art)}
    target = OUT / ("demo.html" if demo else "index.html")
    pending = target.with_suffix(".html.tmp")
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    with pending.open("w", encoding="utf8") as f:
        f.write(before)
        for chunk in encoder.iterencode(data):
            f.write(chunk.replace("<", "\\u003c"))
        init, script = after.split("<!--ASSETS-->")
        f.write(init)
        # Keep binary payloads out of the JS parser and the Unicode catalog.
        for i, encoded in enumerate(art.values()):
            f.write(f'<script id="art-{i}" type="application/octet-stream">{encoded}</script>\n')
        f.write(script)
    pending.replace(target)
    print({k: len(v) for k, v in data.items()})


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--demo", action="store_true", help="build exports/demo.html with synthetic data"
    )
    p.add_argument("--csv", type=Path)
    p.add_argument(
        "--exports", type=Path, default=OUT, help="Root containing the selected catalog and runs"
    )
    p.add_argument("--map", type=int)
    p.add_argument("--title", default="自定义轨迹")
    p.add_argument("--out", type=Path)
    args = p.parse_args()
    OUT = args.exports
    if args.csv:
        if args.map is None or not args.out:
            p.error("转换轨迹需要 --map 和 --out")
        ghost = trajectory(args.csv, args.map, args.title)
        with args.out.open("x", encoding="utf8") as f:
            json.dump(ghost, f, ensure_ascii=False)
    else:
        build(args.demo)
