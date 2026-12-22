"""Find CheckPointConfig bundle candidates without extracting archive paths."""

import argparse
import subprocess
import tarfile
import tempfile
import zipfile
from pathlib import Path

from qqfc.catalog.courses import AB_ROOT, MEMBER
from qqfc.catalog.names import unity_data


def apk_members(apk):
    prefix = "assets/IFS/AssetBundles/"
    with zipfile.ZipFile(apk) as archive:
        for item in archive.infolist():
            if item.filename.startswith(prefix) and MEMBER.fullmatch(item.filename[len(prefix) :]):
                yield item.filename, archive.read(item)


def device_members():
    for prefix in "0123456789abcdef":
        yield from device_group(prefix)


def device_group(prefix):
    if prefix not in tuple("0123456789abcdef"):
        raise ValueError("Invalid bundle prefix")
    command = f"cd {AB_ROOT} && tar cf - {prefix}[0-9a-f]"
    # Keep the adb stream draining while Python processes other bundles on Windows.
    with tempfile.TemporaryFile() as stream:
        for attempt in range(3):
            stream.seek(0)
            stream.truncate()
            try:
                subprocess.run(["adb", "exec-out", command], stdout=stream, check=True, timeout=40)
                break
            except (subprocess.TimeoutExpired, subprocess.CalledProcessError):
                if attempt == 2:
                    raise
        stream.seek(0)
        with tarfile.open(fileobj=stream, mode="r:") as archive:
            for item in archive:
                if item.isfile() and MEMBER.fullmatch(item.name):
                    yield item.name, archive.extractfile(item).read()


def inventory(members, path):
    found = []
    skipped = 0
    for name, blob in members:
        if not blob.startswith(b"UnityFS"):
            continue
        try:
            raw = unity_data(blob)
        except ValueError:
            skipped += 1
            continue
        if b"TrackPointDataList" in raw and b"CheckPointConfig" in raw:
            found.append(name + " CheckPointConfig")
    path.write_text("".join(s + "\n" for s in found), encoding="utf8")
    print(path, len(found), "candidates,", skipped, "unsupported bundles")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apk", type=Path, default=Path(".analysis/base.apk"))
    parser.add_argument("--output", type=Path, default=Path(".analysis"))
    parser.add_argument("--device", action="store_true", help="also read installed bundles via adb")
    args = parser.parse_args()
    args.output.mkdir(exist_ok=True, parents=True)
    inventory(apk_members(args.apk), args.output / "listapk")
    if args.device:
        inventory(device_members(), args.output / "listext")
