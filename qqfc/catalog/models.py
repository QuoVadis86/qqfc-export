"""Export verifiable local NCAR body meshes and optional matching paint to glTF 2.0."""

import argparse
import gc
import io
import json
import re
import struct
import zipfile
from pathlib import Path

from qqfc.catalog.inventory import apk_members, device_members
from qqfc.catalog.names import unity_blocks

CODE = re.compile(r"ncar_\d{5}(?:_skin_\d{5})?", re.I)
PAINT = re.compile(r"(ncar_\d{5}(?:_skin_\d{5})?)_paint(?:_pbr)?$", re.I)
# A prefab may contain an identically named GameObject. A serialized body
# starts with an aligned name, a positive submesh count and a first byte offset.
MESH_HEADER = re.compile(rb"\x0d\0\0\0Car_Lod0_Mesh\0\0\0[^\0]\0\0\0")


def windows(blob):
    """Preserve names split across compressed block boundaries."""
    tail = b""
    for block in unity_blocks(blob):
        chunk = tail + block
        yield chunk
        tail = chunk[-96:]


def candidate(blob):
    car = asset = False
    for raw in windows(blob):
        car = car or b"/01ncar/" in raw
        asset = (
            asset
            or b"Car_Lod0_Mesh\0" in raw
            or (
                b"_paint" in raw
                and re.search(rb"ncar_\d{5}(?:_skin_\d{5})?_paint(?:_pbr)?\.(?:png|tga)", raw)
            )
        )
        if car and asset:
            return True
    return False


def cache_members(analysis, device):
    """Keep a source index; cache only device bundles needed for model inspection."""
    cache = analysis / "modelraw"
    cache.mkdir(exist_ok=True)
    sources = []
    for local in [False, True] if device else [False]:
        members = device_members() if local else apk_members(analysis / "base.apk")
        for name, blob in members:
            if not blob.startswith(b"UnityFS"):
                continue
            try:
                match = candidate(blob)
            except ValueError:
                continue
            if match:
                if local:
                    (cache / name.split("/")[-1]).write_bytes(blob)
                sources.append(name)
    return sources


def glb(mesh, paint):
    """Convert Unity's left-handed geometry to right-handed glTF with top-left UVs."""
    import numpy as np
    from UnityPy.helpers.MeshHelper import MeshHandler

    h = MeshHandler(mesh)
    h.process()
    pos = np.array(h.m_Vertices, dtype="<f4")
    pos[:, 0] *= -1
    if not np.isfinite(pos).all() or len(pos) < 100:
        raise ValueError("invalid body positions")
    binary = bytearray()
    doc = {
        "asset": {"version": "2.0", "generator": "qqfc-export"},
        "scene": 0,
        "scenes": [{"nodes": [0]}],
        "nodes": [{"mesh": 0}],
        "bufferViews": [],
        "accessors": [],
        "meshes": [{"primitives": []}],
        "materials": [],
    }

    def view(data, target=None):
        binary.extend(b"\0" * (-len(binary) % 4))
        info = {"buffer": 0, "byteOffset": len(binary), "byteLength": len(data)}
        if target:
            info["target"] = target
        doc["bufferViews"].append(info)
        binary.extend(data)
        return len(doc["bufferViews"]) - 1

    def accessor(arr, kind):
        if not np.isfinite(arr).all():
            raise ValueError("nonfinite mesh data")
        indices = kind == "SCALAR"
        a = dict(
            bufferView=view(arr.tobytes(), 34963 if indices else 34962),
            componentType=5125 if indices else 5126,
            count=len(arr),
            type=kind,
        )
        if kind == "VEC3":
            a.update(min=arr.min(axis=0).tolist(), max=arr.max(axis=0).tolist())
        doc["accessors"].append(a)
        return len(doc["accessors"]) - 1

    attrs = {"POSITION": accessor(pos, "VEC3")}
    if h.m_Normals is not None and len(h.m_Normals) == len(pos):
        ns = np.array(h.m_Normals, dtype="<f4")
        ns[:, 0] *= -1
        mag = np.linalg.norm(ns, axis=1)
        ns[mag < 1e-7] = [0, 1, 0]
        ns /= np.linalg.norm(ns, axis=1)[:, None]
        attrs["NORMAL"] = accessor(ns, "VEC3")
    if h.m_UV0 is not None and len(h.m_UV0) == len(pos):
        uv = np.array(h.m_UV0, dtype="<f4")[:, :2]
        uv[:, 1] = 1 - uv[:, 1]
        attrs["TEXCOORD_0"] = accessor(uv, "VEC2")
    faces = h.get_triangles()
    groups = [np.asarray(g, dtype="<u4").reshape(-1, 3) for g in faces if len(g)]
    main = max(range(len(groups)), key=lambda i: len(groups[i]))
    if paint and "TEXCOORD_0" in attrs:
        doc["images"] = [{"bufferView": view(paint), "mimeType": "image/png"}]
        doc["textures"] = [{"source": 0}]
    for i, g in enumerate(groups):
        if g.max() >= len(pos):
            raise ValueError("index exceeds vertex count")
        pbr = dict(
            metallicFactor=0.24,
            roughnessFactor=0.48,
            baseColorFactor=[0.48, 0.68, 0.84, 1] if i == main else [0.06, 0.09, 0.13, 1],
        )
        if i == main and "images" in doc:
            pbr.update(baseColorTexture={"index": 0}, baseColorFactor=[1, 1, 1, 1])
        doc["materials"].append(dict(pbrMetallicRoughness=pbr, doubleSided=True))
        doc["meshes"][0]["primitives"].append(
            dict(attributes=attrs, indices=accessor(g[:, [0, 2, 1]].ravel(), "SCALAR"), material=i)
        )
    doc["buffers"] = [{"byteLength": len(binary)}]
    binary.extend(b"\0" * (-len(binary) % 4))
    data = json.dumps(doc, separators=(",", ":"), allow_nan=False).encode()
    data += b" " * (-len(data) % 4)
    header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(data) + len(binary), len(data), b"JSON")
    return header + data + struct.pack("<I4s", len(binary), b"BIN\0") + binary, dict(
        vertices=len(pos),
        triangles=sum(len(g) for g in groups),
        textured="images" in doc,
        parts=len(groups),
    )


def collect(analysis, sources, exports):
    import UnityPy

    output = exports / "assets" / "models"
    output.mkdir(exist_ok=True, parents=True)
    models, paints, errors = {}, {}, []
    with zipfile.ZipFile(analysis / "base.apk") as z:

        def read(source):
            if not re.fullmatch(r"(?:assets/IFS/AssetBundles/)?[a-f0-9]{2}/[a-f0-9]{32}", source):
                raise ValueError("Invalid asset name")
            if source.startswith("assets/"):
                return z.read(source)
            return (analysis / "modelraw" / source.split("/")[-1]).read_bytes()

        for source in sources:
            blob = read(source)
            if not any(MESH_HEADER.search(raw) for raw in windows(blob)):
                continue
            gc.collect()
            env = UnityPy.load(blob)
            refs = {o.path_id: k for k, o in env.container.items() if o.type.name == "Mesh"}
            codes = {
                s.lower()
                for k in env.container.keys()
                if "/01ncar/" in k
                for s in CODE.findall(k.split("/")[-1])
            }
            for o in env.objects:
                if o.type.name != "Mesh" or o.get_raw_data()[4:18] != b"Car_Lod0_Mesh\0":
                    continue
                name = refs.get(o.path_id, "").split("/")[-1]
                matches = CODE.findall(name)
                key = (
                    matches[-1].lower()
                    if matches
                    else next(iter(codes))
                    if len(codes) == 1
                    else None
                )
                if not key:
                    continue
                try:
                    mesh = o.read()
                except (MemoryError, ValueError, EOFError) as exc:
                    errors.append(dict(code=key, source=source, reason=repr(exc)))
                    continue
                size = sum(s.indexCount for s in mesh.m_SubMeshes)
                if size > 300 and (key not in models or size > models[key][0]):
                    models[key] = (size, source, o.path_id)
        targets = [(key + "_paint").encode() for key in models]
        for source in sources:
            blob = read(source)
            if not any(
                b"_paint" in raw and any(t in raw for t in targets) for raw in windows(blob)
            ):
                continue
            gc.collect()
            env = UnityPy.load(blob)
            for o in env.objects:
                if o.type.name == "Texture2D":
                    raw = o.get_raw_data()[:140]
                    if b"paint" not in raw.lower():
                        continue
                    tex = o.read()
                    match = PAINT.search(tex.m_Name)
                    if not match:
                        continue
                    key = match[1].lower()
                    if key not in models:
                        continue
                    if key not in paints or tex.m_Width > paints[key][0]:
                        buf = io.BytesIO()
                        tex.image.convert("RGB").save(buf, "PNG")
                        paints[key] = (tex.m_Width, buf.getvalue(), source)
        results = []
        for key, (_, source, oid) in sorted(models.items()):
            gc.collect()
            blob = read(source)
            env = UnityPy.load(blob)
            mesh = next(o for o in env.objects if o.path_id == oid and o.type.name == "Mesh").read()
            _, paint, origin = paints.get(key, (0, None, None))
            try:
                payload, info = glb(mesh, paint)
            except (ValueError, IndexError, TypeError) as exc:
                errors.append(dict(code=key, reason=str(exc)))
                continue
            (output / (key + ".glb")).write_bytes(payload)
            results.append(
                dict(
                    code=key,
                    model=key.split("_skin_")[0],
                    file="models/" + key + ".glb",
                    source=source,
                    paint_source=origin,
                    **info,
                )
            )
    catalog = exports / "catalog"
    catalog.mkdir(exist_ok=True, parents=True)
    (catalog / "models.json").write_text(json.dumps(results, indent=2), encoding="utf8")
    print("models", len(results), "painted", sum(r["textured"] for r in results), "errors", errors)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--analysis", type=Path, default=Path(".analysis"))
    parser.add_argument("--exports", type=Path, default=Path("exports"))
    parser.add_argument("--device", action="store_true")
    parser.add_argument("--rescan", action="store_true")
    args = parser.parse_args()
    index = args.analysis / (
        "model_sources_device.json" if args.device else "model_sources_apk.json"
    )
    if args.rescan or not index.exists():
        index.write_text(json.dumps(cache_members(args.analysis, args.device)), encoding="utf8")
    collect(args.analysis, json.loads(index.read_text(encoding="utf8")), args.exports)
