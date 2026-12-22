"""Read track metadata from the local RoadMapConfig table in a UnityFS bundle.

Usage: python -m qqfc.catalog.names [path/to/databin.ab]
Requires lz4. Emits only catalog data, without textures, prefabs, or models.
"""

import argparse
import json
import struct
from pathlib import Path


def unity_data(blob):
    raw = bytearray()
    for block in unity_blocks(blob):
        raw.extend(block)
    return raw


def unity_blocks(blob):
    # Observed UnityFS 7, directory before data, uncompressed or LZ4 blocks.
    import lz4.block

    def decompress(data, flags, size):
        method = flags & 63
        if method in (2, 3):
            data = lz4.block.decompress(data, uncompressed_size=size)
        elif method:
            raise ValueError(f"Unsupported UnityFS block compression {method}")
        if len(data) != size:
            raise ValueError("UnityFS block length mismatch")
        return data

    if blob[:12] != b"UnityFS\0\0\0\0\x07":
        raise ValueError("Expected UnityFS v7")
    p = blob.index(b"\0", blob.index(b"\0", 12) + 1) + 1
    size, clen, ulen, flags = struct.unpack_from(">QIII", blob, p)
    if flags & 0x80 or size != len(blob):
        raise ValueError("Unsupported UnityFS layout or size")
    p = (p + 20 + 15) & ~15
    directory = decompress(blob[p : p + clen], flags, ulen)
    p += clen
    if flags & 0x200:
        p = (p + 15) & ~15
    (count,) = struct.unpack_from(">I", directory, 16)
    for i in range(count):
        ulen, clen, flags = struct.unpack_from(">IIH", directory, 20 + i * 10)
        yield decompress(blob[p : p + clen], flags, ulen)
        p += clen


def road_table(raw):
    # The embedded file index uses offsets relative to the start of the
    # packed data, not the start of the Unity object.
    marker = b"\x13RoadMapConfig.bytes\0"
    idx = raw.index(marker) + len(marker)
    offset, length = struct.unpack_from("<II", raw, idx)
    p = offset
    while True:
        p = raw.find(b"MSES", p, offset + 65536)
        if p == -1:
            raise ValueError("No matching RoadMapConfig directory entry")
        if struct.unpack_from("<I", raw, p + 8)[0] + 140 == length and p + length <= len(raw):
            return raw[p : p + length]
        p += 4


def parse_record(record):
    p = 0

    def take(fmt):
        nonlocal p
        x = struct.unpack_from(">" + fmt, record, p)
        p += struct.calcsize(">" + fmt)
        return x

    def string():
        nonlocal p
        (n,) = take("I")
        if n < 1 or p + n > len(record) or record[p + n - 1]:
            raise ValueError("Invalid RoadMapConfig string")
        p += n
        return record[p - n : p - 1].decode("utf-8")

    (map_id,) = take("I")
    name, level = string(), string()
    string()  # loading background
    fields = take("8BH10Bf")
    string()  # descriptive copy
    take("BB")
    fixed_tags = [string() for _ in range(3)]
    take("iii")
    string(), string()  # version range
    take("I")
    string()
    take("ff")
    put_on_time = string()
    (tag_count,) = take("I")
    tags = [string() for _ in range(tag_count)]
    if p != len(record):
        raise ValueError(f"Unexpected record layout for map {map_id}")
    # Retain bEnableLoad as its native numeric flag (0, 1, or 2).
    return dict(
        id=map_id,
        name=name,
        level=level,
        laps=fields[0],
        loadEnabled=fields[1],
        testTrigger=bool(fields[3]),
        stars=fields[4],
        difficulty=fields[5],
        isBigMap=bool(fields[7]),
        sort=fields[8],
        mirror=bool(fields[14]),
        rally=bool(fields[15]),
        tags=tags or [t for t in fixed_tags if t],
        putOnTime=put_on_time,
    )


def read_tracks(data):
    version, length, count = struct.unpack_from("<III", data, 4)
    (p,) = struct.unpack_from("<I", data, 132)
    if version != 7 or length + p != len(data) or p != 140:
        raise ValueError("Unknown RoadMapConfig header")
    tracks = []
    for _ in range(count):
        (size,) = struct.unpack_from(">I", data, p)
        p += 4
        tracks.append(parse_record(data[p : p + size]))
        p += size
    if p != len(data) or len({row["id"] for row in tracks}) != count:
        raise ValueError("RoadMapConfig length or ID uniqueness check failed")
    return sorted(tracks, key=lambda x: x["id"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path, nargs="?", default=Path(".analysis/a6.ab"))
    parser.add_argument("--output", type=Path, default=Path("exports/catalog/names.json"))
    opts = parser.parse_args()
    tracks = read_tracks(road_table(unity_data(opts.bundle.read_bytes())))
    opts.output.parent.mkdir(exist_ok=True, parents=True)
    opts.output.write_text(json.dumps(tracks, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
    print(f"{len(tracks)} map records -> {opts.output}")
