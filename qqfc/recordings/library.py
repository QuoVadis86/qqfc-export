"""Organize local REP copies by course without moving the private replay archive."""

import argparse
import hashlib
import re
from pathlib import Path

from qqfc.viewer import driver_name, load


def course_names(root):
    path = root / "catalog/names.json"
    return {m["id"]: m["name"] for m in load(path)} if path.is_file() else {}


def filename_part(text):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", text)[:48].strip(" .")


def file_replay(root, folder, names):
    meta = load(folder / "summary.json")
    source = folder / "private/original.rep"
    if not source.is_file() or meta.get("players") != 1 or not meta.get("score_ms"):
        return None
    mid = int(meta["map_id"])
    course = filename_part(names.get(mid, "")) or "地图"
    driver = filename_part(driver_name(folder)) or "未署名"
    minutes, ms = divmod(int(meta["score_ms"]), 60000)
    digest = meta["source_sha256"]
    stamp = f"{minutes:02d}-{ms // 1000:02d}.{ms % 1000:03d}"
    dest = root / "影子文件" / f"{course} ({mid})" / f"{stamp} · {driver} · {digest[:10]}.rep"
    payload = source.read_bytes()
    if hashlib.sha256(payload).hexdigest() != digest:
        raise ValueError("原始录像与导入摘要不符")
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        with dest.open("xb") as f:
            f.write(payload)
    except FileExistsError:
        if dest.read_bytes() != payload:
            raise
    return dest


def organize(root):
    names = course_names(root)
    paths = [*root.glob("*/summary.json"), *(root / "uploads").glob("*/summary.json")]
    return {p for path in paths if (p := file_replay(root, path.parent, names))}


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exports", type=Path, default=Path("exports"))
    files = organize(cli.parse_args().exports)
    print(f"{len(files)} replays in {len({p.parent for p in files})} map folders")
