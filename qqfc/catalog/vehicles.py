"""Resolve VehicleConfig IDs to local model codes in a UnityFS data bundle.

Usage: python -m qqfc.catalog.vehicles .analysis/a6.ab
The resource ID is scoped to a vehicle group. A code does not imply that
the corresponding optional asset has been installed.
"""

import argparse
import json
import struct
from pathlib import Path

from qqfc.catalog.pets import bundle_payload, records, string_at, tables

# Vehicle resource directories: 01ncar, 02nskate, 03nmotor, 04nmecha.
PREFIXES = {1: "ncar", 2: "nskate", 3: "nmotor", 4: "nmecha"}


def item_records(raw, entry):
    """ItemConfig has a little-endian directory and big-endian row fields."""
    start, length = entry
    data = memoryview(raw)[start : start + length]
    if len(data) != length or length < 120:
        raise ValueError("Truncated ItemConfig")
    magic, version, total = struct.unpack_from("<8sI8xI", data)
    if (magic, version, total) != (b"LUFEIJI ", 1, length):
        raise ValueError("Unsupported ItemConfig layout")
    (count,) = struct.unpack_from("<I", data, 112)
    directory_end = 116 + count * 8
    if directory_end > length:
        raise ValueError("Truncated ItemConfig directory")
    for size, offset in struct.iter_unpack("<II", data[116:directory_end]):
        if offset < directory_end or size < 35 or offset + size > length:
            raise ValueError("Invalid ItemConfig row bounds")
        yield struct.unpack_from(">III19xI", data, offset)


def item_labels(rows, ids):
    """Read inline display names only. Ignore all remote asset URLs."""
    labels = {}
    for row in rows:
        kind, p = string_at(row, 0)
        if kind != "Item":
            continue
        (item_id,) = struct.unpack_from(">I", row, p)
        if item_id not in ids:
            continue
        _, p = string_at(row, p + 4)
        p += 1
        fields = []
        while p < len(row):
            field, p = string_at(row, p)
            fields.append(field)
        if len(fields) >= 2 and fields[-2]:
            labels[item_id] = fields[-2]
    return labels


def extract(path):
    raw = bundle_payload(path)
    index = tables(raw)
    ids = set()
    for row in records(raw, index["VehicleConfig.bytes"]):
        (vid,) = struct.unpack_from(">I", row)
        if len(row) != 18 or vid in ids:
            raise ValueError(f"Unexpected VehicleConfig record for {vid}")
        ids.add(vid)
    names = item_labels(records(raw, index["CdnURLCfg.bytes"]), ids)
    factories = {}
    for row in records(raw, index["VehicleFeatureCfg.bytes"]):
        (vid,) = struct.unpack_from(">I", row)
        code, _ = string_at(row, 28)
        if code.startswith("EVFT_") and not code.startswith("EVFT_自定义"):
            factories[vid] = code.removeprefix("EVFT_")
    result = {}
    for vid, item_type, group, resource in item_records(raw, index["ItemConfig.bytes"]):
        if vid not in ids:
            continue
        if vid in result:
            raise ValueError(f"Duplicate vehicle item {vid}")
        # Some placeholder rows have no resource or refer to another item type.
        prefix = PREFIXES.get(group)
        model = f"{prefix}_{resource:05d}" if prefix and item_type == 0 and resource else ""
        result[vid] = dict(
            id=vid,
            name=names.get(vid, f"赛车 #{vid}"),
            named=vid in names,
            group=group,
            resource_id=resource,
            model=model,
            factory=factories.get(vid, ""),
        )
    if ids != result.keys():
        raise ValueError("VehicleConfig IDs missing from ItemConfig")
    return [result[vid] for vid in sorted(ids)]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, nargs="?", default=Path(".analysis/a6.ab"))
    parser.add_argument("--output", type=Path, default=Path("exports/catalog/vehicles.json"))
    opt = parser.parse_args()
    vehicles = extract(opt.bundle)
    opt.output.parent.mkdir(exist_ok=True, parents=True)
    opt.output.write_text(
        json.dumps(vehicles, ensure_ascii=False, separators=(",", ":")), encoding="utf8"
    )
    print(
        len(vehicles),
        "vehicles,",
        sum(v["named"] for v in vehicles),
        "named,",
        sum(bool(v["model"]) for v in vehicles),
        "with model codes",
    )
