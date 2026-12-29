"""Testes para o extrator de prefabs reais do mapa do Project Zomboid (.lotheader/.lotpack e .tbx)."""

import json
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from core.video_factory import diorama_layout, pz_map_prefabs, pz_pack_reader


def _synthetic_sprites():
    def _mk(cat, sdef=None):
        e = {
            "pack_file": "Tiles2x.pack",
            "page_index": 0,
            "page_name": "Tiles2x0",
            "x": 0,
            "y": 0,
            "w": 126,
            "h": 64,
            "offX": 0,
            "offY": 192,
            "origW": 128,
            "origH": 256,
            "category": cat,
        }
        if sdef:
            e["def"] = sdef
        return e

    return {
        "floors_interior_tilesandwood_01_0": _mk("floors"),
        "floors_interior_tilesandwood_01_1": _mk("floors"),
        "blends_natural_01_16": _mk("floors"),
        "blends_street_01_0": _mk("street"),
        "floors_exterior_street_01_16": _mk("street"),
        "walls_interior_house_01_0": _mk("walls"),
        "walls_interior_house_01_1": _mk("walls"),
        "walls_exterior_house_01_1": _mk("walls"),
        "walls_exterior_house_01_2": _mk("walls"),
        "walls_exterior_house_01_9": _mk("walls"),
        "walls_exterior_house_01_10": _mk("walls"),
        "walls_exterior_house_01_11": _mk("walls"),
        "fixtures_windows_01_1": _mk("other"),
        "fixtures_doors_01_0": _mk("appliances", {"attached": "W", "custom_name": "Door"}),
        "fixtures_doors_01_1": _mk("appliances", {"attached": "N", "custom_name": "Door"}),
        "fixtures_counters_01_13": _mk("appliances", {"facing": "S", "custom_name": "Counter", "room_tags": ["container:counter"]}),
        "appliances_cooking_01_0": _mk("appliances", {"facing": "S", "custom_name": "Microwave", "room_tags": ["container:microwave"]}),
        "appliances_cooking_01_1": _mk("appliances", {"facing": "S", "custom_name": "Stove", "room_tags": ["container:stove"]}),
        "appliances_refrigeration_01_0": _mk("appliances", {"facing": "S", "custom_name": "Fridge", "room_tags": ["container:fridge"]}),
        "furniture_seating_indoor_02_0": _mk("furniture", {"facing": "S", "custom_name": "Chair"}),
    }


def _write_synthetic_b42_cell(dir_path: Path, stem: str, sprites_list: list):
    """Escreve um par mínimo `.lotheader` (`LOTH`) + `world_<stem>.lotpack` (`LOTP`)."""
    lh_buf = bytearray()
    lh_buf += b"LOTH"
    lh_buf += struct.pack("<II", 1, len(sprites_list))
    for s in sprites_list:
        lh_buf += (s + "\n").encode("utf-8")
    # chunk_w=8, chunk_h=8, min_level=0, max_level=0, num_rooms=1
    lh_buf += struct.pack("<iiiii", 8, 8, 0, 0, 1)
    lh_buf += b"kitchen\n"
    lh_buf += struct.pack("<ii", 0, 1)
    lh_buf += struct.pack("<iiii", 0, 0, 4, 4)
    lh_buf += struct.pack("<i", 0)  # num_meta = 0
    lh_path = dir_path / f"{stem}.lotheader"
    lh_path.write_bytes(lh_buf)

    # LOTP com 1 chunk (num_chunks = 1, 1x1)
    lp_header = bytearray()
    lp_header += b"LOTP"
    lp_header += struct.pack("<II", 1, 1)
    table_off = len(lp_header) + 8
    chunk_data = bytearray()
    for lx in range(8):
        for ly in range(8):
            if 0 <= lx < 4 and 0 <= ly < 4:
                ids = [0, 1] if (lx, ly) == (1, 0) else [0]
                chunk_data += struct.pack(f"<{2 + len(ids)}i", 1 + len(ids), 0, *ids)
            else:
                chunk_data += struct.pack("<i", 0)
    lp_path = dir_path / f"world_{stem}.lotpack"
    lp_path.write_bytes(bytes(lp_header) + struct.pack("<Q", table_off) + bytes(chunk_data))
    return str(lh_path), str(lp_path)


class TestPzMapPrefabs(unittest.TestCase):
    def test_b42_lotheader_and_lotpack_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            lh_p, lp_p = _write_synthetic_b42_cell(
                Path(tmp),
                "10_10",
                ["floors_interior_tilesandwood_01_1", "appliances_cooking_01_1"],
            )
            header = pz_map_prefabs.parse_lotheader(lh_p)
            self.assertTrue(header["is_b42"])
            self.assertEqual(header["chunk_w"], 8)
            self.assertEqual(len(header["rooms"]), 1)
            self.assertEqual(header["rooms"][0]["name"], "kitchen")

            reg = pz_map_prefabs.decode_lotpack_region(lp_p, header, 0, 0, 3, 3, target_z=0)
            self.assertEqual(reg[(0, 0)], ["floors_interior_tilesandwood_01_1"])
            self.assertEqual(reg[(1, 0)], ["floors_interior_tilesandwood_01_1", "appliances_cooking_01_1"])

    def test_tbx_xml_parser_cutaway_anchors_and_walkable(self):
        sprites = _synthetic_sprites()
        tbx_xml = """<?xml version="1.0" encoding="UTF-8"?>
<building version="3" width="4" height="4">
  <tile_entry category="floors"><tile enum="0" tile="floors_interior_tilesandwood_01_1"/></tile_entry>
  <tile_entry category="walls"><tile enum="0" tile="walls_interior_house_01_1"/></tile_entry>
  <tile_entry category="windows"><tile enum="0" tile="fixtures_windows_01_1"/></tile_entry>
  <tile_entry category="furniture"><tile enum="0" tile="fixtures_counters_01_13"/></tile_entry>
  <tile_entry category="furniture"><tile enum="0" tile="appliances_cooking_01_1"/></tile_entry>
  <tile_entry category="furniture"><tile enum="0" tile="appliances_refrigeration_01_0"/></tile_entry>
  <floor>
    <tiles layer="Floor">
1,1,1,1,
1,1,1,1,
1,1,1,1,
1,1,1,1
    </tiles>
    <tiles layer="Walls">
2,2,2,2,
0,0,0,2,
0,0,0,2,
2,2,2,2
    </tiles>
    <tiles layer="Windows">
0,3,0,0,
0,0,0,0,
0,0,0,0,
0,0,0,0
    </tiles>
    <tiles layer="Furniture">
0,4,5,0,
0,0,0,6,
0,0,0,0,
0,0,0,0
    </tiles>
  </floor>
</building>"""
        with tempfile.TemporaryDirectory() as tmp:
            tbx_path = Path(tmp) / "minha_kitchen_real.tbx"
            tbx_path.write_text(tbx_xml, encoding="utf-8")
            pf = pz_map_prefabs.parse_tbx_file(str(tbx_path), sprites)

        self.assertIsNotNone(pf)
        self.assertEqual(pf["env"], "safehouse_kitchen")
        self.assertEqual(pf["source"], "tbx")
        self.assertIn("stove", pf["anchors"])
        self.assertIn("fridge", pf["anchors"])
        self.assertIn("window", pf["anchors"])
        # Wall Cutaway: nenhuma parede frontal em gx==3 ou gy==3
        front_walls = [
            p for p in pf["placements"]
            if p["kind"] == "wall" and (p["gx"] == 3 or p["gy"] == 3)
        ]
        self.assertEqual(front_walls, [])
        # Células com fogão/balcão/geladeira não podem ser walkable
        walk = {tuple(c) for c in pf["walkable_cells"]}
        self.assertNotIn((1, 0), walk)
        self.assertNotIn((2, 0), walk)
        self.assertNotIn((3, 1), walk)
        self.assertIn((1, 1), walk)

    def test_diorama_layout_uses_real_prefab_with_room_continuity_and_fallback(self):
        sprites = _synthetic_sprites()
        idx = {"total_tiles": len(sprites), "sprites": sprites}
        prefab = {
            "id": "muld:test:kitchen_0",
            "env": "safehouse_kitchen",
            "source": "lotpack",
            "coverage": 1.0,
            "score": 120,
            "grid_size": {"width": 4, "height": 4, "interior_max": 3},
            "placements": [
                {"name": "F00", "sprite": "floors_interior_tilesandwood_01_1", "gx": 0, "gy": 0, "layer": 0.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "floor"},
                {"name": "F11", "sprite": "floors_interior_tilesandwood_01_1", "gx": 1, "gy": 1, "layer": 0.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "floor"},
                {"name": "F22", "sprite": "floors_interior_tilesandwood_01_1", "gx": 2, "gy": 2, "layer": 0.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "floor"},
                {"name": "F33", "sprite": "floors_interior_tilesandwood_01_1", "gx": 3, "gy": 3, "layer": 0.0, "sub_order": 0.0, "depth_bias": 0.0, "kind": "floor"},
                {"name": "W10", "sprite": "walls_interior_house_01_1", "gx": 1, "gy": 0, "layer": 2.0, "sub_order": 0.1, "depth_bias": 0.0, "kind": "wall"},
                {"name": "MW10", "sprite": "appliances_cooking_01_0", "gx": 1, "gy": 0, "layer": 3.6, "sub_order": 0.4, "depth_bias": 0.06, "kind": "countertop"},
            ],
            "anchors": {"microwave": [1, 0], "wall": [1, 0]},
            "walkable_cells": [[1, 1], [2, 2], [3, 3]],
        }
        fake_extract = lambda tile_names=None, **kw: {
            "tiles": {t: f"C:/fake/{t}.png" for t in (tile_names or [])},
            "extracted_count": 0,
            "cached_count": len(tile_names or []),
        }
        scenes = [
            {"id": "s1", "headline": "LATA", "narration": "A lata no micro-ondas!", "scene_mood": "tense", "director": {"room_id": "k_real", "environment": "safehouse_kitchen", "focal_object": "microwave", "hazard_state": "sparks"}},
            {"id": "s2", "headline": "FOGO", "narration": "O fogo espalhou na cozinha com zumbis!", "scene_mood": "urgent", "director": {"room_id": "k_real", "environment": "safehouse_kitchen", "focal_object": "microwave", "hazard_state": "fire_small"}},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            cache_p = Path(tmp) / "pz_prefabs_cache.json"
            cache_p.write_text(json.dumps({"total_prefabs": 1, "prefabs": {"safehouse_kitchen": [prefab]}}), encoding="utf-8")
            with mock.patch("core.video_factory.diorama_layout.extract_tiles_by_prefixes", side_effect=fake_extract):
                diorama_layout._PREFABS_MEM_CACHE.clear()
                bible = diorama_layout.build_video_director_bible(scenes, index=idx)
                p1 = diorama_layout.build_diorama_plan(scene=scenes[0], cache_dir=tmp, index=idx, world_state=bible, scene_index=0)
                p2 = diorama_layout.build_diorama_plan(scene=scenes[1], cache_dir=tmp, index=idx, world_state=bible, scene_index=1)
            self.assertEqual(p1["prefab_source"], "muld:test:kitchen_0")
            self.assertEqual(p2["prefab_source"], "muld:test:kitchen_0")
            self.assertEqual((p1["effects"]["focal_gx"], p1["effects"]["focal_gy"]), (1, 0))
            self.assertIn(p1["character_cell"], prefab["walkable_cells"])
            for zc in p2["zombie_cells"]:
                self.assertIn(zc, prefab["walkable_cells"])

        # Sem cache -> fallback automático para o construtor procedural
        with tempfile.TemporaryDirectory() as empty_tmp:
            with mock.patch("core.video_factory.diorama_layout.extract_tiles_by_prefixes", side_effect=fake_extract):
                diorama_layout._PREFABS_MEM_CACHE.clear()
                bible_fb = diorama_layout.build_video_director_bible(scenes[:1], index=idx)
                p_fb = diorama_layout.build_diorama_plan(scene=scenes[0], cache_dir=empty_tmp, index=idx, world_state=bible_fb, scene_index=0)
            self.assertEqual(p_fb["prefab_source"], "procedural")

    def test_get_pz_status_exposes_pz_prefabs_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "pz_prefabs_cache.json").write_text(
                json.dumps({"total_prefabs": 7, "prefabs": {}}), encoding="utf-8"
            )
            st = pz_pack_reader.get_pz_status(game_dir="", cache_dir=tmp)
            self.assertEqual(st["pz_prefabs_count"], 7)


if __name__ == "__main__":
    unittest.main()
