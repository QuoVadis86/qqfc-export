"""Generated fixtures only. No game files or optional packages required."""

import json
import struct
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

from qqfc.catalog.inventory import inventory
from qqfc.catalog.models import MESH_HEADER, candidate
from qqfc.catalog.vehicles import item_records
from qqfc.viewer import asset_data


class AssetTests(TestCase):
    def test_config_detection(self):
        tables = b"RoadMapConfig.bytes VehicleConfig.bytes PetLevelUpCfg.bytes"
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("qqfc.catalog.inventory.unity_data", return_value=tables),
        ):
            path = Path(tmp) / "index"
            first = ("one", b"UnityFS-a")
            self.assertEqual(inventory([first], path, find_config=True), first[1])
            with self.assertRaises(ValueError):
                inventory([first, ("two", b"UnityFS-b")], path, find_config=True)

    def test_prefab_is_not_body_geometry(self):
        name = b"\x0d\0\0\0Car_Lod0_Mesh\0\0\0"
        self.assertIsNone(MESH_HEADER.search(name + b"\0\0\x01\0"))
        self.assertIsNotNone(MESH_HEADER.search(name + b"\x03\0\0\0"))

    def test_item_bounds_and_byte_order(self):
        data = bytearray(159)
        struct.pack_into("<8sI8xI", data, 0, b"LUFEIJI ", 1, len(data))
        struct.pack_into("<III", data, 112, 1, 35, 124)
        struct.pack_into(">III19xI", data, 124, 77, 0, 1, 99)
        self.assertEqual(list(item_records(data, (0, len(data)))), [(77, 0, 1, 99)])
        for offset in (0, 123, 125):
            struct.pack_into("<I", data, 120, offset)
            with self.assertRaises(ValueError):
                list(item_records(data, (0, len(data))))

    def test_bundle_names_cross_blocks(self):
        for chunks, expected in [
            ([b"/01nc", b"ar/example", b"Car_Lod", b"0_Mesh\0"], True),
            ([b"/01ncar/", b"ncar_00001_paint_p", b"br.png"], True),
            ([b"/01ncar/", b"Car_Lod0_Mesh02\0"], False),
            ([b"/other/", b"Car_Lod0_Mesh\0"], False),
        ]:
            with patch("qqfc.catalog.models.unity_blocks", return_value=chunks):
                self.assertEqual(candidate(b""), expected)

    def test_embed_shared_icons_and_reject_unrelated_paths(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            catalog = root / "catalog"
            catalog.mkdir()
            folder = root / "assets" / "icons"
            folder.mkdir(parents=True)
            (folder / "example.webp").write_bytes(b"123")
            index = catalog / "icons.json"
            index.write_text(json.dumps([{"file": "icons/example.webp", "id": i} for i in (1, 2)]))
            data = asset_data(root)
            self.assertEqual(data["art"], {"icons/example.webp": "MTIz"})
            self.assertEqual(len(data["icons"]), 2)
            self.assertEqual(data["models"], [])
            for path in ("../private.webp", "icons/example.txt", "models/example.glb"):
                index.write_text(json.dumps([{"file": path}]))
                with self.assertRaises(ValueError):
                    asset_data(root)
