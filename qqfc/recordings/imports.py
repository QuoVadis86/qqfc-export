"""Persist only successful local replay imports, keeping raw bytes out of downloads."""

import hashlib
import re
import tempfile
import zipfile
from pathlib import Path

from qqfc import MOVEMENT_PROTOCOLS, qr, replay
from qqfc.recordings.audit import audit
from qqfc.recordings.library import course_names, file_replay
from qqfc.recordings.nitro import export_nitro
from qqfc.recordings.skills import write_skills
from qqfc.recordings.transitions import export_transitions
from qqfc.viewer import driver_name, load, make_ghost, rows

RUN_ID = re.compile(r"[0-9a-f]{64}")
PUBLIC_FILES = (
    "summary.json",
    "audit.json",
    "trajectory.json",
    "packets.csv",
    "frames.csv",
    "race_frames.csv",
    "events.csv",
    "transitions.csv",
    "skills.csv",
    "nitro_audit.csv",
    "nitro_summary.json",
    "behavior.csv",
    "collision.csv",
    "ecu_energy.csv",
    "active_feature.csv",
    "pet_summary.json",
    "pet_effects.csv",
    "track_summary.json",
    "race_with_track.csv",
)


def build_bundle(folder):
    """Include onset diagnostics only when both timelines support comparison."""
    names = list(PUBLIC_FILES)
    try:
        export_transitions(folder)
    except ValueError:
        # Non-increasing event timestamps can still be inspected in events.csv.
        names.remove("transitions.csv")
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        archive = Path(staging) / "analysis.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as bundle:
            for name in names:
                if (folder / name).is_file():
                    bundle.write(folder / name, name)
        archive.replace(folder / "analysis.zip")


def upgrade_skills(folder):
    """Refresh old reports without fetching the replay again."""
    if (folder / "skills.csv").exists() and (folder / "nitro_summary.json").exists():
        return
    meta = load(folder / "summary.json")
    if meta["protocol"] not in MOVEMENT_PROTOCOLS:
        return
    entry = load(folder / "entry.json")
    export_nitro(folder)
    make_ghost(folder, meta, entry["title"])
    write_skills(folder, rows(folder / "frames.csv"))
    build_bundle(folder)


def import_replay(root: Path, payload: bytes, *, poster=False):
    if poster:
        if not payload.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            raise ValueError("分享图需要 PNG 或 JPEG 格式")
        payload = qr.fetch_poster(payload)
    if not payload.startswith((b"PK\x03\x04", replay.MAGIC)):
        raise ValueError("没有识别到影子文件，请选择原始 REP 或官方二维码图片")
    key = hashlib.sha256(payload).hexdigest()
    library = root / "uploads"
    library.mkdir(parents=True, exist_ok=True)
    dest = library / key
    maps = course_names(root)
    if dest.exists():
        upgrade_skills(dest)
        file_replay(root, dest, maps)
        return key, True
    with tempfile.TemporaryDirectory(dir=library, prefix=".staging-") as work:
        folder = Path(work) / "run"
        meta = replay.export_bytes(payload, folder, maps=root / "maps", web=True)
        if meta.get("race_frames", 0) < 2:
            raise ValueError("录像缺少有效比赛快照，请核对协议版本和成绩")
        report = audit(folder)
        if not report["byte_exact"] or not report["movement_count_matches"]:
            raise ValueError("影子完整性检查失败，未保存结果")
        replay.write_json(folder / "audit.json", report)
        title = maps.get(meta["map_id"], "地图 #" + str(meta["map_id"])) + " · " + key[:6]
        ghost = make_ghost(folder, meta, title)
        manifest = {k: ghost[k] for k in ("title", "map_id", "protocol", "score_ms", "effects")}
        manifest.update(
            run=key,
            frame_count=len(ghost["frames"]),
            packets=meta["packets"],
            aligned=bool(meta.get("track")),
            warning=meta.get("warning", ""),
        )
        replay.write_json(folder / "entry.json", manifest)
        build_bundle(folder)
        folder.rename(dest)
    file_replay(root, dest, maps)
    return key, False


def display_entry(folder):
    """Decorate both existing and new entries without changing export files."""
    return dict(load(folder / "entry.json"), driver=driver_name(folder))


def history(root):
    files = [p for p in (root / "uploads").glob("*/entry.json") if RUN_ID.fullmatch(p.parent.name)]
    return [
        display_entry(p.parent)
        for p in sorted(files, key=lambda f: f.stat().st_mtime_ns, reverse=True)
    ]
