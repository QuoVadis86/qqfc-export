"""Build a local, level-by-level pet catalog from the installed data bundle.

Usage: python -m qqfc.catalog.pets .analysis/a6.ab
Only uses the standard library plus lz4 for the UnityFS LZ4 blocks.
"""

import argparse
import json
import struct
from pathlib import Path

from qqfc.catalog.names import unity_data


def bundle_payload(path):
    return unity_data(path.read_bytes())


def tables(raw):
    (offset,) = struct.unpack_from(">I", raw, 12)
    (name_len,) = struct.unpack_from("<I", raw, offset)
    base = offset + 4 + ((name_len + 3) & ~3) + 4
    (count,) = struct.unpack_from("<I", raw, base)
    pos = base + 4
    files = {}
    for _ in range(count):
        length = raw[pos]
        key = raw[pos + 1 : pos + 1 + length].decode()
        pos += length + 2
        start, size = struct.unpack_from("<II", raw, pos)
        files[key] = (base + start, size)
        pos += 8
    return files


def records(raw, entry):
    start, length = entry
    magic, version, size, count = struct.unpack_from("<4sIII", raw, start)
    if magic != b"MSES" or version != 7 or size + 140 != length:
        raise ValueError("Unsupported Pet configuration table")
    pos = start + 140
    for _ in range(count):
        (size,) = struct.unpack_from(">I", raw, pos)
        pos += 4
        yield raw[pos : pos + size]
        pos += size
    if pos != start + length:
        raise ValueError("Config size does not match row lengths")


def string_at(row, p):
    (size,) = struct.unpack_from(">I", row, p)
    end = p + 4 + size
    if size < 1 or end > len(row) or row[end - 1] != 0:
        raise ValueError("Invalid config string")
    return row[p + 4 : end - 1].decode(), end


def level_skill(r):
    pet_id, level, slot = struct.unpack_from(">IBB", r)
    _, p = string_at(r, 12)
    _, count = struct.unpack_from(">II", r, p)
    p += 8 + 6 * count
    feature, feature2, nparam = struct.unpack_from(">III", r, p)
    p += 12
    params = []
    for _ in range(nparam):
        param_id, value = struct.unpack_from(">If", r, p)
        params.append(dict(id=param_id, value=float(format(value, ".7g"))))
        p += 8
    desc, p = string_at(r, p)
    _, p = string_at(r, p)
    if p + 4 != len(r):
        raise ValueError("Unknown PetLevelUpCfg tail")
    for i, param in enumerate(params):
        desc = desc.replace("{%d}" % i, format(param["value"], ".7g"))
    return pet_id, dict(
        level=level,
        slot=slot,
        feature_id=feature,
        feature_id_alt=feature2,
        description=desc,
        params=params,
    )


def extract(path):
    raw = bundle_payload(path)
    index = tables(raw)
    names = {}
    for key in ("BWHomePetSkillCfg", "PbPetConfig", "PbPetAdjustConfig"):
        for row in records(raw, index[key + ".bytes"]):
            (pid,) = struct.unpack_from(">I", row)
            name, _ = string_at(row, 4)
            if name:
                names.setdefault(pid, {})[key] = name
    shapes = {}
    for row in records(raw, index["PetShapeCfg.bytes"]):
        pid, stage = struct.unpack_from(">IB", row)
        name, _ = string_at(row, 11)
        shapes.setdefault(pid, []).append(dict(stage=stage, name=name))
    by_pet = {}
    for row in records(raw, index["PetLevelUpCfg.bytes"]):
        pid, skill = level_skill(row)
        by_pet.setdefault(pid, []).append(skill)
    result = []
    for pid, skills in sorted(by_pet.items()):
        labels = names.get(pid, {})
        name = next(iter(labels.values()), f"宠物 #{pid}")
        skills.sort(key=lambda s: s["level"])
        if len({s["level"] for s in skills}) != len(skills):
            raise ValueError(f"Repeated skill level for pet {pid}")
        result.append(
            dict(
                id=pid,
                name=name,
                named=bool(labels),
                name_sources=labels,
                max_level=skills[-1]["level"],
                shapes=shapes.get(pid, []),
                skills=skills,
            )
        )
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--output", type=Path, default=Path("exports/catalog/pets.json"))
    opt = parser.parse_args()
    pets = extract(opt.bundle)
    opt.output.parent.mkdir(exist_ok=True, parents=True)
    opt.output.write_text(
        json.dumps(pets, ensure_ascii=False, allow_nan=False, separators=(",", ":")),
        encoding="utf8",
    )
    print(
        len(pets),
        "pets,",
        sum(p["named"] for p in pets),
        "named,",
        sum(len(p["skills"]) for p in pets),
        "skill levels",
    )
