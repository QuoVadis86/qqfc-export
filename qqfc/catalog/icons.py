"""Index local pet and racing-car textures. All decoded art stays in exports/.

Run python -m qqfc.catalog.icons --device for the installed device plus the APK.
Uses the catalog extra, no external texture downloads.
"""

import argparse
import collections
import gc
import io
import json
import re
import struct
import zipfile
from pathlib import Path

from qqfc.catalog.courses import MEMBER, external_blob
from qqfc.catalog.inventory import apk_members, device_members
from qqfc.catalog.names import unity_data
from qqfc.catalog.pets import bundle_payload, records, string_at, tables
from qqfc.catalog.vehicles import item_records

PET_PATH = re.compile(r"/id_petshape/(icon|show)/pet_(\d{5})/(\d{3})_splited\.png$")
CAR_PATH = re.compile(r"/id_car/01ncar(show)?/ncar_(\d{5})_splited\.png$")
SHAPE_ID = re.compile(rb"\x00\x00\x00\x06(\d{5})\x00|\x00\x00\x00\x0a(\d{5})_\d{3}\x00")
PREFIX = "assets/IFS/AssetBundles/"


def references(config):
    raw = bundle_payload(config)
    idx = tables(raw)
    pets = collections.defaultdict(list)
    cars = collections.defaultdict(list)
    for r in records(raw, idx["PetShapeCfg.bytes"]):
        pid, stage = struct.unpack_from(">IB", r)
        shape, _ = string_at(r, 11)
        matches = SHAPE_ID.findall(r)
        if len(matches) == 1:
            a, b = matches[0]
            pets[int(a or b), stage].append((pid, shape))
    for pid, typ, group, resource in item_records(raw, idx["ItemConfig.bytes"]):
        if (typ, group) == (0, 1) and resource:
            cars[resource].append(pid)
    return pets, cars


def candidates(items):
    for name, blob in items:
        if not blob.startswith(b"UnityFS"):
            continue
        try:
            data = unity_data(blob)
        except ValueError:
            continue
        if b"/id_thing/id_petshape/" in data or b"/id_thing/id_car/" in data:
            yield name


def member_names(analysis, device, rescan):
    for external in [True, False] if device else [False]:
        cache = analysis / ("iconext" if external else "iconapk")
        if rescan or not cache.exists():
            members = device_members() if external else apk_members(analysis / "base.apk")
            names = list(candidates(members))
            cache.write_text("".join(m + "\n" for m in names), encoding="utf8")
        else:
            names = []
            for line in cache.read_text(encoding="utf8").splitlines():
                parts = line.split()
                if parts and (len(parts) == 1 or parts[-1].endswith(("/id_petshape/", "/id_car/"))):
                    names.append(parts[0])
        for name in sorted(set(names)):
            if external and MEMBER.fullmatch(name):
                yield external, name
            if not external and name.startswith(PREFIX) and MEMBER.fullmatch(name[len(PREFIX) :]):
                yield external, name


def extract(analysis, exports, device=False, rescan=False):
    import UnityPy

    pets, cars = references(analysis / "a6.ab")
    catalog = exports / "catalog"
    labels = {
        p["id"]: p["name"] for p in json.loads((catalog / "pets.json").read_text(encoding="utf8"))
    }
    files = exports / "assets" / "icons"
    files.mkdir(exist_ok=True, parents=True)
    selected = {}
    with zipfile.ZipFile(analysis / "base.apk") as z:
        for external, member in member_names(analysis, device, rescan):
            if external:
                blob = external_blob(analysis, member)
            else:
                blob = z.read(member)
            if not blob.startswith(b"UnityFS"):
                raise ValueError(f"Unavailable UnityFS bundle: {member}")
            env = UnityPy.load(blob)
            for path, obj in env.container.items():
                pet = PET_PATH.search(path.lower())
                car = CAR_PATH.search(path.lower())
                if pet:
                    kind, resource, stage = pet.groups()
                    key = ("pet", int(resource), int(stage))
                elif car:
                    show, resource = car.groups()
                    kind = "show" if show else "icon"
                    key = ("car", int(resource), 0)
                else:
                    continue
                if obj.type.name != "Texture2D":
                    continue
                # Prefer native icon-sized textures, then the installed patch.
                priority = (kind == "icon", external)
                if key in selected and priority <= selected[key][0]:
                    continue
                texture = obj.read().image
                if texture is None:
                    continue
                encoded = io.BytesIO()
                texture.save(encoded, format="WEBP", quality=89, method=4)
                selected[key] = (priority, encoded.getvalue(), texture.size, kind, member, path)
            # UnityPy bundles can contain reference cycles holding decoded texture data.
            del env
            gc.collect()
    index = []
    for (category, rid, stage), (_, img, size, kind, member, path) in sorted(selected.items()):
        basename = f"{category}_{rid:05d}_{stage:03d}.webp"
        (files / basename).write_bytes(img)
        base = dict(
            category=category,
            resource_id=rid,
            kind=kind,
            file="icons/" + basename,
            width=size[0],
            height=size[1],
            member=member,
            source=path,
        )
        if category == "pet":
            matches = pets.get((rid, stage)) or [(None, "")]
            for pid, shape in matches:
                index.append(
                    dict(
                        **base,
                        id=pid,
                        name=labels.get(pid, f"pet_{rid:05d}"),
                        shape=shape,
                        stage=stage,
                    )
                )
        else:
            matches = cars.get(rid) or [None]
            for pid in matches:
                index.append(dict(**base, id=pid, name=f"ncar_{rid:05d}"))
    (catalog / "icons.json").write_text(
        json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
    )
    return index


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--analysis", type=Path, default=Path(".analysis"))
    p.add_argument("--exports", type=Path, default=Path("exports"))
    p.add_argument(
        "--device",
        action="store_true",
        help="Index installed bundles via adb in addition to local APK",
    )
    p.add_argument(
        "--rescan",
        action="store_true",
        help="Refresh matching bundle names after changing client versions",
    )
    opt = p.parse_args()
    entries = extract(opt.analysis, opt.exports, opt.device, opt.rescan)
    for category in ("pet", "car"):
        group = [r for r in entries if r["category"] == category]
        print(
            category,
            len({r["file"] for r in group}),
            "textures,",
            len({r["id"] for r in group if r["id"]}),
            "item IDs",
        )
